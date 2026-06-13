"""Explain panel endpoints (engine-backed tiers).

Orchestrates a highlight → explanation round trip: load the chapter, assemble
the tier's context window, enforce the monthly token budget, call the engine,
then log the answer and charge the budget. The reader layer is allowed to import
ingestion and engine; the engine never imports back.
"""

import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from auth import require_session
from database import get_db
from engine.budget import is_over_budget, record_usage
from engine.context import build_analysis_context, build_explain_context, extract_paragraphs
from engine.dictionary import define
from engine.explainer import explain, summarize_chapter
from ingestion.epub import extract_chapter_html

router = APIRouter(prefix="/explain", tags=["explain"])

_BUDGET_MESSAGE = (
    "The monthly explanation budget has been reached. "
    "Explanations will be available again on the 1st of next month."
)

# Product requirement (PRD US20): Analysis is the model's own reading, not
# scholarship. The UI surfaces this verbatim.
SYNTHESIS_LABEL = "The model's own reading — not cited scholarship."


class ExplainRequest(BaseModel):
    book_id: int
    chapter_id: int
    selected_text: str
    char_offset: int = 0


class DefineRequest(BaseModel):
    book_id: int
    chapter_id: int
    selected_text: str


# The Define tier's provenance, logged alongside the entry and returned to the UI.
DEFINE_SOURCE = "merriam-webster"


class DeeperMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class DeeperRequest(ExplainRequest):
    # Full dialogue so far, ending with the reader's newest question.
    conversation_history: list[DeeperMessage] = []
    # Identifies the explanations row to append to; absent on the first exchange.
    thread_id: Optional[int] = None


# Soft cap on rabbit-hole depth (PRD US22): five reader questions per thread.
MAX_EXCHANGES = 5


def _load_book_chapter(settings, body):
    """Load the book and chapter for a request, 404ing if either is missing."""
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
    return book, chapter


def _load_and_gate(settings, body: "ExplainRequest"):
    """Load the book and chapter, then hard-gate on the monthly budget.

    Returns ``(book, chapter)``. The budget is checked here, before any tokens are
    spent, because a call's cost can't be known in advance (this covers both the
    explanation and any lazy summary generation that follows). Define skips this
    gate entirely — it spends no tokens.
    """
    book, chapter = _load_book_chapter(settings, body)
    with get_db(settings.db_path) as conn:
        if is_over_budget(conn, settings.monthly_token_cap):
            raise HTTPException(status_code=429, detail=_BUDGET_MESSAGE)
    return book, chapter


def _charge_and_log(settings, body: "ExplainRequest", tier: str, response_text: str, tokens: int):
    """Charge the budget and log the explanation in one transaction."""
    with get_db(settings.db_path) as conn:
        record_usage(conn, tokens)
        conn.execute(
            "INSERT INTO explanations (book_id, chapter_id, selected_text, tier, response) "
            "VALUES (?, ?, ?, ?, ?)",
            (body.book_id, body.chapter_id, body.selected_text, tier, response_text),
        )


@router.post("/explain")
async def explain_passage(
    body: ExplainRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    book, chapter = _load_and_gate(settings, body)

    chapter_html = extract_chapter_html(book["file_path"], chapter["spine_id"])
    context_window = build_explain_context(chapter_html, body.selected_text, book)

    response_text, tokens = await explain("explain", body.selected_text, context_window)

    _charge_and_log(settings, body, "explain", response_text, tokens)

    return {"tier": "explain", "response": response_text}


async def _get_or_create_summary(settings, chapter_id, chapter_html, book) -> tuple[str, int]:
    """Return ``(summary, summary_tokens)`` for a chapter, generating on first use.

    The first Analysis request in a chapter pays for a summary generation; every
    subsequent one reuses the cached row and spends no tokens (returns 0).
    """
    with get_db(settings.db_path) as conn:
        row = conn.execute(
            "SELECT summary FROM chapter_summaries WHERE chapter_id = ?",
            (chapter_id,),
        ).fetchone()
    if row is not None:
        return row["summary"], 0

    chapter_text = "\n\n".join(extract_paragraphs(chapter_html))
    summary, summary_tokens = await summarize_chapter(
        chapter_text, book["title"], book["author"], book["year"]
    )
    with get_db(settings.db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO chapter_summaries (chapter_id, summary) VALUES (?, ?)",
            (chapter_id, summary),
        )
    return summary, summary_tokens


@router.post("/analysis")
async def analyze_passage(
    body: ExplainRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    book, chapter = _load_and_gate(settings, body)

    chapter_html = extract_chapter_html(book["file_path"], chapter["spine_id"])
    summary, summary_tokens = await _get_or_create_summary(
        settings, body.chapter_id, chapter_html, book
    )

    context_window = build_analysis_context(
        chapter_html, body.selected_text, book, summary
    )
    response_text, tokens = await explain("analysis", body.selected_text, context_window)

    _charge_and_log(settings, body, "analysis", response_text, summary_tokens + tokens)

    return {
        "tier": "analysis",
        "response": response_text,
        "synthesis_label": SYNTHESIS_LABEL,
    }


def _log_deeper_thread(settings, body: "DeeperRequest", history: list[dict], tokens: int) -> int:
    """Charge the budget and persist the full thread; return its explanations id.

    The whole conversation is stored as a JSON array in a single ``deeper`` row.
    First exchange inserts the row; later exchanges update it in place.
    """
    history_json = json.dumps(history)
    with get_db(settings.db_path) as conn:
        record_usage(conn, tokens)
        if body.thread_id is not None:
            conn.execute(
                "UPDATE explanations SET response = ? WHERE id = ? AND tier = 'deeper'",
                (history_json, body.thread_id),
            )
            return body.thread_id
        cur = conn.execute(
            "INSERT INTO explanations (book_id, chapter_id, selected_text, tier, response) "
            "VALUES (?, ?, ?, 'deeper', ?)",
            (body.book_id, body.chapter_id, body.selected_text, history_json),
        )
        return cur.lastrowid


@router.post("/deeper")
async def go_deeper(
    body: DeeperRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    book, chapter = _load_and_gate(settings, body)

    # Soft cap: the incoming history already includes the reader's newest question.
    reader_turns = sum(1 for m in body.conversation_history if m.role == "user")
    if reader_turns > MAX_EXCHANGES:
        raise HTTPException(
            status_code=409,
            detail="This thread has reached its depth. Continue it independently.",
        )

    chapter_html = extract_chapter_html(book["file_path"], chapter["spine_id"])
    summary, summary_tokens = await _get_or_create_summary(
        settings, body.chapter_id, chapter_html, book
    )
    context_window = build_analysis_context(
        chapter_html, body.selected_text, book, summary
    )

    history = [m.model_dump() for m in body.conversation_history]
    response_text, tokens = await explain(
        "deeper", body.selected_text, context_window, history
    )
    history = history + [{"role": "assistant", "content": response_text}]

    thread_id = _log_deeper_thread(settings, body, history, summary_tokens + tokens)

    return {
        "tier": "deeper",
        "response": response_text,
        "conversation_history": history,
        "thread_id": thread_id,
        "exchanges_remaining": MAX_EXCHANGES - reader_turns,
    }


@router.post("/define")
async def define_word(
    body: DefineRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    """Look a single word up in Merriam-Webster.

    No Anthropic call, no budget gate, no token charge — Define is a free
    dictionary lookup. The result is still logged so the curiosity record is
    complete (tier='define', source='merriam-webster').
    """
    settings = request.app.state.settings
    # 404 on a bad book/chapter, but never gate on the token budget.
    _book, _chapter = _load_book_chapter(settings, body)

    entry = await define(body.selected_text, settings.mw_api_key)

    with get_db(settings.db_path) as conn:
        conn.execute(
            "INSERT INTO explanations "
            "(book_id, chapter_id, selected_text, tier, response, source) "
            "VALUES (?, ?, ?, 'define', ?, ?)",
            (
                body.book_id,
                body.chapter_id,
                body.selected_text,
                "; ".join(entry.definitions),
                DEFINE_SOURCE,
            ),
        )

    return {
        "tier": "define",
        "word": entry.word,
        "part_of_speech": entry.part_of_speech,
        "pronunciation": entry.pronunciation,
        "definitions": entry.definitions,
        "source": DEFINE_SOURCE,
    }
