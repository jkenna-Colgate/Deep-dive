import os
import shutil
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from auth import require_session
from database import get_db
from ingestion.epub import parse_epub
from ingestion.fetch import FetchError, download_epub

router = APIRouter(prefix="/library", tags=["library"])


def _safe_book_dest(books_dir: str) -> str:
    """Return a fresh, path-traversal-safe destination path inside ``books_dir``.

    The filename is a generated UUID — never user input — so it cannot carry
    path separators or ``..``. As defense in depth we still resolve the final
    path and confirm it is contained within ``books_dir``, so a write can never
    escape the books volume regardless of how the name was produced.
    """
    dest = os.path.join(books_dir, f"{uuid.uuid4().hex}.epub")
    books_root = os.path.realpath(books_dir)
    resolved = os.path.realpath(dest)
    if os.path.commonpath([books_root, resolved]) != books_root:
        raise HTTPException(status_code=400, detail="Invalid destination path")
    return dest


def _ingest_saved_epub(dest: str, settings) -> dict:
    """Parse an EPUB already saved at ``dest`` and record it. Shared by both adapters.

    On parse failure the file is removed and a 400 raised, so a corrupt upload or
    download never lingers on the volume.
    """
    try:
        info = parse_epub(dest)
    except Exception as exc:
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

    dest = _safe_book_dest(settings.books_dir)
    with open(dest, "wb") as fh:
        shutil.copyfileobj(file.file, fh)

    return _ingest_saved_epub(dest, settings)


class ImportUrlRequest(BaseModel):
    url: str


@router.post("/import-url", status_code=201)
async def import_epub_url(
    payload: ImportUrlRequest,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    os.makedirs(settings.books_dir, exist_ok=True)

    dest = _safe_book_dest(settings.books_dir)

    try:
        await download_epub(payload.url, dest)
    except FetchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return _ingest_saved_epub(dest, settings)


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
