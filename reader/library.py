import os
import shutil

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from auth import require_session
from database import get_db
from ingestion.epub import parse_epub

router = APIRouter(prefix="/library", tags=["library"])


@router.post("/import", status_code=201)
async def import_epub(
    request: Request,
    file: UploadFile = File(...),
    _token: str = Depends(require_session),
):
    if not file.filename or not file.filename.lower().endswith(".epub"):
        raise HTTPException(status_code=400, detail="Only .epub files are supported")

    settings = request.app.state.settings
    os.makedirs(settings.books_dir, exist_ok=True)

    dest = os.path.join(settings.books_dir, file.filename)
    with open(dest, "wb") as fh:
        shutil.copyfileobj(file.file, fh)

    try:
        info = parse_epub(dest)
    except Exception as exc:
        os.unlink(dest)
        raise HTTPException(status_code=400, detail=f"Failed to parse EPUB: {exc}")

    with get_db(settings.db_path) as conn:
        cur = conn.execute(
            "INSERT INTO books (title, author, year, file_path) VALUES (?, ?, ?, ?)",
            (info.title, info.author, info.year, dest),
        )
        book_id = cur.lastrowid
        for ch in info.chapters:
            conn.execute(
                "INSERT INTO chapters (book_id, idx, spine_id, title) VALUES (?, ?, ?, ?)",
                (book_id, ch.idx, ch.spine_id, ch.title),
            )

    return {"book_id": book_id, "title": info.title, "chapters": len(info.chapters)}


@router.get("")
def list_books(
    request: Request,
    _token: str = Depends(require_session),
):
    with get_db(request.app.state.settings.db_path) as conn:
        rows = conn.execute(
            "SELECT id, title, author, year, added_at FROM books ORDER BY added_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/{book_id}")
def get_book(
    book_id: int,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    with get_db(settings.db_path) as conn:
        book = conn.execute(
            "SELECT id, title, author, year, added_at FROM books WHERE id = ?",
            (book_id,),
        ).fetchone()
        if book is None:
            raise HTTPException(status_code=404, detail="Book not found")
        chapters = conn.execute(
            "SELECT id, idx, spine_id, title FROM chapters WHERE book_id = ? ORDER BY idx",
            (book_id,),
        ).fetchall()
    return {**dict(book), "chapters": [dict(c) for c in chapters]}
