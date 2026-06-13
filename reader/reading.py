import html

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from auth import require_session
from database import get_db
from ingestion.epub import extract_chapter_html

router = APIRouter(prefix="/read", tags=["reader"])


def _load_book_and_chapters(db_path: str, book_id: int):
    with get_db(db_path) as conn:
        book = conn.execute(
            "SELECT id, title, author, year, file_path FROM books WHERE id = ?",
            (book_id,),
        ).fetchone()
        if book is None:
            raise HTTPException(status_code=404, detail="Book not found")
        chapters = conn.execute(
            "SELECT id, idx, spine_id, title FROM chapters WHERE book_id = ? ORDER BY idx",
            (book_id,),
        ).fetchall()
    return book, chapters


@router.get("/{book_id}/{chapter_index}", response_class=HTMLResponse)
def read_chapter(
    book_id: int,
    chapter_index: int,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    book, chapters = _load_book_and_chapters(settings.db_path, book_id)
    if chapter_index < 0 or chapter_index >= len(chapters):
        raise HTTPException(status_code=404, detail="Chapter not found")

    current = chapters[chapter_index]
    chapter_html = extract_chapter_html(book["file_path"], current["spine_id"])

    # Restore scroll only when re-opening the exact chapter the reader left on.
    saved_scroll_pct = 0.0
    with get_db(settings.db_path) as conn:
        pos = conn.execute(
            "SELECT chapter_id, scroll_pct FROM reading_positions WHERE book_id = ?",
            (book_id,),
        ).fetchone()
    if pos is not None and pos["chapter_id"] == current["id"]:
        saved_scroll_pct = pos["scroll_pct"]

    return HTMLResponse(
        render_reader_page(
            book, chapters, chapter_index, chapter_html, saved_scroll_pct
        )
    )


class PositionUpdate(BaseModel):
    chapter_id: int
    scroll_pct: float


@router.patch("/{book_id}/position", status_code=204)
def save_position(
    book_id: int,
    body: PositionUpdate,
    request: Request,
    _token: str = Depends(require_session),
):
    settings = request.app.state.settings
    with get_db(settings.db_path) as conn:
        book = conn.execute("SELECT id FROM books WHERE id = ?", (book_id,)).fetchone()
        if book is None:
            raise HTTPException(status_code=404, detail="Book not found")
        conn.execute(
            """
            INSERT INTO reading_positions (book_id, chapter_id, scroll_pct, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(book_id) DO UPDATE SET
                chapter_id = excluded.chapter_id,
                scroll_pct = excluded.scroll_pct,
                updated_at = excluded.updated_at
            """,
            (book_id, body.chapter_id, body.scroll_pct),
        )
    return None


@router.get("/{book_id}", response_class=HTMLResponse)
def open_book(
    book_id: int,
    request: Request,
    _token: str = Depends(require_session),
):
    """Resume reading: redirect to the last-read chapter, or the first chapter."""
    settings = request.app.state.settings
    book, chapters = _load_book_and_chapters(settings.db_path, book_id)
    if not chapters:
        raise HTTPException(status_code=404, detail="Book has no chapters")

    target_idx = 0
    with get_db(settings.db_path) as conn:
        pos = conn.execute(
            "SELECT chapter_id FROM reading_positions WHERE book_id = ?",
            (book_id,),
        ).fetchone()
    if pos is not None and pos["chapter_id"] is not None:
        for ch in chapters:
            if ch["id"] == pos["chapter_id"]:
                target_idx = ch["idx"]
                break

    return RedirectResponse(url=f"/read/{book_id}/{target_idx}", status_code=303)


_PAGE_TEMPLATE = """<!doctype html>
<html lang="en" x-data="reader()" :style="`filter: brightness(${brightness}%)`">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
<script defer src="https://unpkg.com/alpinejs@3.x.x/dist/cdn.min.js"></script>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  :root { color-scheme: dark; }
  html, body { background: #0d0d0d; color: #cfc9be; }
  body { font-family: Georgia, "Times New Roman", serif; line-height: 1.7; }
  .layout { display: flex; min-height: 100vh; }
  .reading {
    flex: 1 1 60%; max-width: 70ch; margin: 0 auto;
    padding: 3.5rem 2rem 6rem; font-size: __FONTSIZE__px;
  }
  .reading .content h1, .reading .content h2, .reading .content h3 {
    font-weight: normal; color: #e6ddca; margin: 1.5rem 0 1rem; line-height: 1.3;
  }
  .reading .content p { margin: 0 0 1.1rem; text-align: justify; hyphens: auto; }
  .panel-placeholder { flex: 0 0 38%; border-left: 1px solid #1c1c1c; }
  @media (orientation: portrait), (max-width: 820px) {
    .panel-placeholder { display: none; }
    .reading { flex-basis: 100%; }
  }
  .chapter-nav {
    display: flex; justify-content: space-between; gap: 1rem; margin-top: 3rem;
  }
  .chapter-nav a {
    color: #9a9486; text-decoration: none; border: 1px solid #2a2a2a;
    padding: 0.5rem 1rem; border-radius: 4px;
  }
  .chapter-nav a:hover { background: #1a1a1a; }
  .controls {
    position: fixed; left: 0; right: 0; bottom: 0; z-index: 20;
    display: flex; align-items: center; gap: 1.25rem;
    padding: 0.6rem 1rem; background: rgba(18,18,18,0.92);
    border-top: 1px solid #222; backdrop-filter: blur(4px);
  }
  .controls button {
    background: #222; color: #cfc9be; border: 1px solid #333;
    padding: 0.4rem 0.8rem; border-radius: 4px; cursor: pointer; font-size: 0.85rem;
  }
  .controls label { display: flex; align-items: center; gap: 0.4rem; font-size: 0.85rem; color: #8a8478; }
  .controls input[type=range] { accent-color: #6a6456; }
  .toc {
    position: fixed; top: 0; bottom: 0; left: 0; z-index: 30; width: min(320px, 85vw);
    background: #111; border-right: 1px solid #222; padding: 1.5rem 1rem;
    overflow-y: auto;
  }
  .toc h2 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.1em; color: #6a6456; margin-bottom: 1rem; }
  .toc a {
    display: block; color: #b3ada0; text-decoration: none;
    padding: 0.5rem 0.4rem; border-radius: 3px;
  }
  .toc a:hover { background: #1c1c1c; }
  .toc a.current { color: #e6ddca; background: #1c1c1c; }
  .scrim { position: fixed; inset: 0; z-index: 25; background: rgba(0,0,0,0.5); }
</style>
</head>
<body>
  <div class="layout">
    <main class="reading">
      <article class="content">__CHAPTER_HTML__</article>
      <nav class="chapter-nav">__PREV____NEXT__</nav>
    </main>
    <aside class="panel-placeholder"></aside>
  </div>

  <div class="scrim" x-show="tocOpen" @click="tocOpen=false" x-cloak></div>
  <nav class="toc" x-show="tocOpen" x-cloak>
    <h2>Contents</h2>
    __TOC__
  </nav>

  <div class="controls">
    <button @click="tocOpen=!tocOpen">Contents</button>
    <label>A<input type="range" min="14" max="32" step="1" x-model.number="fontSize"></label>
    <label>&#9788;<input type="range" min="40" max="100" step="1" x-model.number="brightness"></label>
  </div>

  <script>
    const BOOK_ID = __BOOK_ID__;
    const CHAPTER_ID = __CHAPTER_ID__;
    const SAVED_SCROLL_PCT = __SAVED_SCROLL__;

    function reader() {
      return {
        tocOpen: false,
        fontSize: Number(localStorage.getItem('rc-font-size')) || __FONTSIZE__,
        brightness: Number(localStorage.getItem('rc-brightness')) || 100,
        _saveTimer: null,

        init() {
          this.$watch('fontSize', v => {
            localStorage.setItem('rc-font-size', v);
            document.querySelector('.reading').style.fontSize = v + 'px';
          });
          this.$watch('brightness', v => localStorage.setItem('rc-brightness', v));
          document.querySelector('.reading').style.fontSize = this.fontSize + 'px';

          if (SAVED_SCROLL_PCT > 0) {
            requestAnimationFrame(() => {
              const max = document.documentElement.scrollHeight - window.innerHeight;
              window.scrollTo(0, max * SAVED_SCROLL_PCT);
            });
          }
          window.addEventListener('scroll', () => this.queueSave(), { passive: true });
        },

        queueSave() {
          clearTimeout(this._saveTimer);
          this._saveTimer = setTimeout(() => this.savePosition(), 1500);
        },

        savePosition() {
          const max = document.documentElement.scrollHeight - window.innerHeight;
          const pct = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
          fetch(`/read/${BOOK_ID}/position`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chapter_id: CHAPTER_ID, scroll_pct: pct }),
          });
        },
      };
    }
  </script>
  <style>[x-cloak] { display: none !important; }</style>
</body>
</html>"""

_DEFAULT_FONT_SIZE = 20


def render_reader_page(book, chapters, current_idx, chapter_html, saved_scroll_pct=0.0):
    book_id = book["id"]
    current = chapters[current_idx]

    prev_html = ""
    if current_idx > 0:
        prev_html = (
            f'<a rel="prev" href="/read/{book_id}/{current_idx - 1}">&larr; Previous</a>'
        )
    next_html = ""
    if current_idx < len(chapters) - 1:
        next_html = (
            f'<a rel="next" href="/read/{book_id}/{current_idx + 1}">Next &rarr;</a>'
        )

    toc_links = []
    for ch in chapters:
        label = html.escape(ch["title"] or f"Chapter {ch['idx'] + 1}")
        cls = " class=\"current\"" if ch["idx"] == current_idx else ""
        toc_links.append(f'<a{cls} href="/read/{book_id}/{ch["idx"]}">{label}</a>')
    toc_html = "\n    ".join(toc_links)

    return (
        _PAGE_TEMPLATE.replace("__TITLE__", html.escape(book["title"] or "Reading"))
        .replace("__CHAPTER_HTML__", chapter_html)
        .replace("__PREV__", prev_html)
        .replace("__NEXT__", next_html)
        .replace("__TOC__", toc_html)
        .replace("__BOOK_ID__", str(book_id))
        .replace("__CHAPTER_ID__", str(current["id"]))
        .replace("__SAVED_SCROLL__", repr(float(saved_scroll_pct)))
        .replace("__FONTSIZE__", str(_DEFAULT_FONT_SIZE))
    )
