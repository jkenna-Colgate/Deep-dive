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
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0d0d0d">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Reading">
<link rel="apple-touch-icon" href="/icons/icon-192.png">
<script>
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
</script>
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
  .explain-panel {
    flex: 0 0 38%; border-left: 1px solid #1c1c1c; background: #111;
    display: flex; flex-direction: column; max-height: 100vh; position: sticky; top: 0;
  }
  .explain-panel .panel-head {
    display: flex; justify-content: space-between; align-items: center;
    padding: 1rem 1.25rem; border-bottom: 1px solid #1c1c1c;
  }
  .explain-panel .panel-head h2 { font-size: 0.95rem; color: #e6ddca; font-weight: normal; }
  .explain-panel .panel-close {
    background: none; border: none; color: #8a8478; font-size: 1.3rem; cursor: pointer;
  }
  .explain-panel .selection-echo {
    margin: 0 1.25rem; padding: 0.75rem; background: #161616; border-left: 2px solid #6a6456;
    color: #b3ada0; font-style: italic; font-size: 0.9rem; max-height: 6rem; overflow-y: auto;
  }
  .explain-panel .tiers { display: flex; gap: 0.4rem; padding: 1rem 1.25rem 0.5rem; flex-wrap: wrap; }
  .explain-panel .tiers button {
    background: #1c1c1c; color: #b3ada0; border: 1px solid #2a2a2a;
    padding: 0.35rem 0.7rem; border-radius: 4px; cursor: pointer; font-size: 0.8rem;
  }
  .explain-panel .tiers button.active { background: #2e2a22; color: #e6ddca; border-color: #6a6456; }
  .explain-panel .panel-body { padding: 0.75rem 1.25rem 2rem; overflow-y: auto; flex: 1; }
  .explain-panel .panel-body p { margin: 0 0 1rem; }
  .explain-panel .synthesis-note { color: #6a6456; font-size: 0.75rem; margin-top: 1rem; }
  .explain-panel .define-head { color: #d8d2c4; margin-bottom: 0.5rem; }
  .explain-panel .define-head em { color: #9a9484; font-size: 0.85rem; }
  .explain-panel .define-pron { color: #8a8473; font-size: 0.85rem; }
  .explain-panel .define-list { margin: 0; padding-left: 1.25rem; line-height: 1.5; }
  .explain-panel .deeper { display: flex; flex-direction: column; gap: 0.75rem; }
  .explain-panel .deeper-thread { display: flex; flex-direction: column; gap: 0.6rem; }
  .explain-panel .deeper-hint { color: #6a6456; font-style: italic; font-size: 0.85rem; }
  .explain-panel .deeper-msg {
    padding: 0.6rem 0.8rem; border-radius: 8px; font-size: 0.9rem; white-space: pre-wrap;
  }
  .explain-panel .deeper-msg.user { background: #1c1c1c; color: #cfc9be; align-self: flex-end; max-width: 85%; }
  .explain-panel .deeper-msg.assistant { background: #161616; color: #c9c2b4; border-left: 2px solid #6a6456; }
  .explain-panel .deeper-compose { display: flex; gap: 0.5rem; align-items: flex-end; }
  .explain-panel .deeper-compose textarea {
    flex: 1; resize: vertical; background: #0d0d0d; color: #cfc9be;
    border: 1px solid #2a2a2a; border-radius: 4px; padding: 0.5rem; font: inherit; font-size: 0.85rem;
  }
  .explain-panel .deeper-compose button {
    background: #2e2a22; color: #e6ddca; border: 1px solid #6a6456;
    padding: 0.45rem 0.9rem; border-radius: 4px; cursor: pointer; font-size: 0.85rem;
  }
  .explain-panel .deeper-capped { color: #8a8478; font-size: 0.85rem; font-style: italic; }
  .selection-fab {
    position: fixed; z-index: 40; transform: translate(-50%, -120%);
    background: #2e2a22; color: #e6ddca; border: 1px solid #6a6456;
    padding: 0.4rem 0.9rem; border-radius: 18px; cursor: pointer; font-size: 0.85rem;
    box-shadow: 0 2px 10px rgba(0,0,0,0.6);
  }
  @media (orientation: portrait), (max-width: 820px) {
    .reading { flex-basis: 100%; }
    .explain-panel {
      position: fixed; left: 0; right: 0; bottom: 0; top: auto; z-index: 35;
      flex-basis: auto; max-height: 70vh; border-left: none; border-top: 1px solid #1c1c1c;
    }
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

    <aside class="explain-panel" x-show="panelOpen" x-cloak>
      <div class="panel-head">
        <h2 x-text="selectionLabel + ' &amp; more'">Explain</h2>
        <button class="panel-close" @click="closePanel()" aria-label="Close">&times;</button>
      </div>
      <div class="selection-echo" x-text="selectionText"></div>
      <div class="tiers">
        <template x-for="t in tiers" :key="t.id">
          <button :class="{ active: currentTier === t.id }" @click="runTier(t.id)" x-text="t.label"></button>
        </template>
      </div>
      <div class="panel-body">
        <template x-if="currentTier !== 'deeper'">
          <div>
            <p x-show="loading">&hellip;</p>
            <p x-show="errorText" x-text="errorText" style="color:#c98a8a"></p>
            <div x-show="!loading &amp;&amp; responseText" x-html="responseText"></div>
            <p class="synthesis-note" x-show="!loading &amp;&amp; responseText &amp;&amp; currentTier === 'analysis'">The model&rsquo;s own reading &mdash; not cited scholarship.</p>
          </div>
        </template>
        <template x-if="currentTier === 'deeper'">
          <div class="deeper">
            <div class="deeper-thread">
              <template x-for="(m, i) in deeperHistory" :key="i">
                <div class="deeper-msg" :class="m.role" x-text="m.content"></div>
              </template>
              <p x-show="deeperBusy">&hellip;</p>
              <p x-show="!deeperHistory.length &amp;&amp; !deeperBusy" class="deeper-hint">Ask a follow-up to go deeper on this passage.</p>
            </div>
            <p x-show="errorText" x-text="errorText" style="color:#c98a8a"></p>
            <p class="synthesis-note" x-show="deeperHistory.length">The model&rsquo;s own reading &mdash; not cited scholarship.</p>
            <div class="deeper-compose" x-show="deeperRemaining &gt; 0">
              <textarea x-model="deeperInput" rows="2" placeholder="Ask a follow-up&hellip;"
                        @keydown.enter.prevent="sendDeeper()" :disabled="deeperBusy"></textarea>
              <button @click="sendDeeper()" :disabled="deeperBusy">Send</button>
            </div>
            <p class="deeper-capped" x-show="deeperRemaining &lt;= 0">Continue this thread independently.</p>
          </div>
        </template>
      </div>
    </aside>
  </div>

  <button class="selection-fab" x-show="selectionActive" x-cloak
          :style="`left:${fabX}px; top:${fabY}px`"
          x-text="selectionLabel" @click="openPanel()"></button>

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

        // Explain panel state
        selectionText: '',
        selectionActive: false,
        fabX: 0,
        fabY: 0,
        panelOpen: false,
        currentTier: 'explain',
        tiers: [
          { id: 'define', label: 'Define' },
          { id: 'explain', label: 'Explain' },
          { id: 'analysis', label: 'Analysis' },
          { id: 'deeper', label: 'Go Deeper' },
        ],
        loading: false,
        responseText: '',
        errorText: '',

        // Go Deeper conversation state
        deeperHistory: [],
        deeperInput: '',
        deeperThreadId: null,
        deeperRemaining: 5,
        deeperBusy: false,

        get selectionLabel() {
          const words = this.selectionText.trim().split(/\\s+/).filter(Boolean);
          return words.length === 1 ? 'Define' : 'Explain';
        },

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
          document.addEventListener('selectionchange', () => this.onSelection());
        },

        onSelection() {
          const sel = window.getSelection();
          const text = sel ? sel.toString().trim() : '';
          // Only offer the action for selections inside the reading column.
          const inReading = sel && sel.rangeCount > 0 &&
            document.querySelector('.reading').contains(sel.anchorNode);
          if (!text || !inReading) {
            this.selectionActive = false;
            return;
          }
          const rect = sel.getRangeAt(0).getBoundingClientRect();
          this.fabX = rect.left + rect.width / 2;
          this.fabY = rect.top;
          this.selectionText = text;
          this.selectionActive = true;
        },

        openPanel() {
          this.panelOpen = true;
          this.selectionActive = false;
          // Smart default: a single word defaults to Define, a passage to Explain.
          this.runTier(this.selectionLabel === 'Define' ? 'define' : 'explain');
        },

        closePanel() {
          this.panelOpen = false;
        },

        async runTier(tier) {
          this.currentTier = tier;
          this.errorText = '';
          if (tier === 'deeper') {
            this.startDeeper();
            return;
          }
          this.responseText = '';
          const endpoints = {
            define: '/explain/define',
            explain: '/explain/explain',
            analysis: '/explain/analysis',
          };
          const endpoint = endpoints[tier];
          if (!endpoint) {
            this.errorText = 'This tier is coming soon.';
            return;
          }
          this.loading = true;
          try {
            const resp = await fetch(endpoint, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                book_id: BOOK_ID,
                chapter_id: CHAPTER_ID,
                selected_text: this.selectionText,
                char_offset: 0,
              }),
            });
            if (resp.status === 429) {
              const body = await resp.json();
              this.errorText = body.detail || 'Monthly budget reached.';
              return;
            }
            if (!resp.ok) {
              this.errorText = 'Could not load an explanation.';
              return;
            }
            const data = await resp.json();
            if (tier === 'define') {
              this.responseText = this.renderDefinition(data);
            } else {
              this.responseText = data.response
                .split(/\\n\\n+/)
                .map(p => '<p>' + p.replace(/</g, '&lt;') + '</p>')
                .join('');
            }
          } catch (e) {
            this.errorText = 'Could not load an explanation.';
          } finally {
            this.loading = false;
          }
        },

        renderDefinition(data) {
          const esc = s => String(s).replace(/</g, '&lt;');
          let h = '<p class="define-head"><strong>' + esc(data.word) + '</strong>';
          if (data.part_of_speech) h += ' <em>' + esc(data.part_of_speech) + '</em>';
          if (data.pronunciation) h += ' <span class="define-pron">\\\\' + esc(data.pronunciation) + '\\\\</span>';
          h += '</p>';
          if (data.definitions && data.definitions.length) {
            h += '<ol class="define-list">' +
              data.definitions.map(d => '<li>' + esc(d) + '</li>').join('') + '</ol>';
          } else {
            h += '<p>No definition found.</p>';
          }
          return h;
        },

        startDeeper() {
          // A fresh rabbit hole each time Go Deeper opens for this selection.
          this.deeperHistory = [];
          this.deeperThreadId = null;
          this.deeperRemaining = 5;
          this.deeperInput = '';
          this.errorText = '';
        },

        async sendDeeper() {
          const q = this.deeperInput.trim();
          if (!q || this.deeperBusy || this.deeperRemaining <= 0) return;
          // Optimistically show the reader's question while the reply loads.
          const history = this.deeperHistory.concat([{ role: 'user', content: q }]);
          this.deeperHistory = history;
          this.deeperInput = '';
          this.deeperBusy = true;
          this.errorText = '';
          try {
            const resp = await fetch('/explain/deeper', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                book_id: BOOK_ID,
                chapter_id: CHAPTER_ID,
                selected_text: this.selectionText,
                char_offset: 0,
                conversation_history: history,
                thread_id: this.deeperThreadId,
              }),
            });
            if (resp.status === 429) {
              const body = await resp.json();
              this.errorText = body.detail || 'Monthly budget reached.';
              return;
            }
            if (!resp.ok) {
              this.errorText = 'Could not continue the conversation.';
              return;
            }
            const data = await resp.json();
            this.deeperHistory = data.conversation_history;
            this.deeperThreadId = data.thread_id;
            this.deeperRemaining = data.exchanges_remaining;
          } catch (e) {
            this.errorText = 'Could not continue the conversation.';
          } finally {
            this.deeperBusy = false;
          }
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
