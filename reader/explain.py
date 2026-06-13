"""Explain panel endpoints (engine-backed tiers).

Orchestrates a highlight → explanation round trip: load the chapter, assemble
the tier's context window, enforce the monthly token budget, call the engine,
then log the answer and charge the budget. The reader layer is allowed to import
ingestion and engine; the engine never imports back.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from auth import require_session
from database import get_db
from engine.budget import is_over_budget, record_usage
from engine.context import build_explain_context
from engine.explainer import explain
from ingestion.epub import extract_chapter_html

router = APIRouter(prefix="/explain", tags=["explain"])

_BUDGET_MESSAGE = (
    "The monthly explanation budget has been reached. "
    "Explanations will be available again on the 1st of next month."
)


class ExplainRequest(BaseModel):
    book_id: int
    chapter_id: int
    selected_text: str
    char_offset: int = 0


@router.post("/explain")
async def explain_passage(
    body: ExplainRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings

    with get_db(settings.db_path) as conn:
        book = conn.execute(
            "SELECT id, title, author, year, file_path FROM books WHERE id = ?",
            (body.book_id,),
        ).fetchone()
        if book is None:
            raise HTTPException(status_code=404, detail="Book not found")
        chapter = conn.execute(
            "SELECT id, spine_id FROM chapters WHERE id = ? AND book_id = ?",
            (body.chapter_id, body.book_id),
        ).fetchone()
        if chapter is None:
            raise HTTPException(status_code=404, detail="Chapter not found")
        # Hard-block before spending any tokens (the call cost is unknown ahead).
        if is_over_budget(conn, settings.monthly_token_cap):
            raise HTTPException(status_code=429, detail=_BUDGET_MESSAGE)

    chapter_html = extract_chapter_html(book["file_path"], chapter["spine_id"])
    context_window = build_explain_context(chapter_html, body.selected_text, book)

    response_text, tokens = await explain("explain", body.selected_text, context_window)

    with get_db(settings.db_path) as conn:
        record_usage(conn, tokens)
        conn.execute(
            "INSERT INTO explanations (book_id, chapter_id, selected_text, tier, response) "
            "VALUES (?, ?, ?, ?, ?)",
            (body.book_id, body.chapter_id, body.selected_text, "explain", response_text),
        )

    return {"tier": "explain", "response": response_text}
