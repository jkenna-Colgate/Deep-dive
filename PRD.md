# PRD — Reading Companion (v1)

## Problem Statement

When reading dense texts (philosophy, classics, academic papers), the reader frequently encounters words, phrases, or passages that require extra context to understand — or that invite deeper analysis and exploration. The current workaround (photographing the page, switching to a chatbot, or looking up a word) is high-friction enough that in practice the reader skips the hard part entirely, losing both the understanding and the rabbit-hole enjoyment they actually value.

The bar everything is measured against: **interruption cost must be ≤ ~5 seconds and ≤ ~3 deliberate actions, with the reader's eyes and hands staying on the text.** Any design choice that pushes past this bar reproduces the exact failure mode of the photo workflow.

---

## Solution

A web app — installed as a PWA on iPad — that lets the reader highlight any word or passage and immediately receive a tiered explanation without leaving the reading surface. The reader imports public-domain EPUBs, reads them in a clean dark-themed browser reader, and on highlight gets a smart-defaulted response (dictionary definition for a word, contextual explanation for a sentence or more), with deeper analysis and multi-turn rabbit-hole conversation always one tap further.

---

## User Stories

1. As a reader, I want to install the app as a PWA on my iPad so that it opens full-screen without browser chrome.
2. As a reader, I want to import a public-domain EPUB by uploading a file so that I can read it in the app.
3. As a reader, I want to import a public-domain EPUB by pasting a direct `.epub` URL so that I can add books without leaving the app.
4. As a reader, I want imported books to appear in a library view so that I can choose what to read.
5. As a reader, I want to open a book and read its text in a clean, dark-themed layout so that reading is comfortable at night.
6. As a reader, I want to adjust font size with a slider so that I can tune readability to my preference.
7. As a reader, I want to dim the entire app with a brightness slider so that I can reduce eye strain without leaving the app.
8. As a reader, I want my brightness and font-size preferences to persist across sessions so that I don't re-configure every time.
9. As a reader, I want my reading position to persist across app restarts so that I return to exactly where I left off.
10. As a reader, I want to navigate between chapters using Prev/Next buttons so that moving through the book is effortless.
11. As a reader, I want a collapsible table of contents so that I can jump to any chapter directly.
12. As a reader, I want to highlight a single word and see a floating button labelled "Define" so that I know exactly what action will happen.
13. As a reader, I want to highlight a sentence or more and see a floating button labelled "Explain" so that the smart default is clear at a glance.
14. As a reader, I want tapping the floating button to open a side panel (landscape) or bottom sheet (portrait) so that the highlighted text remains visible.
15. As a reader, I want the panel to immediately begin loading the smart-defaulted tier so that I don't wait for a manual selection.
16. As a reader, I want the panel to show all four tiers (Define, Explain, Analysis, Go Deeper) so that I can escalate with one tap.
17. As a reader, I want "Define" to return a Merriam-Webster dictionary definition so that I get an authoritative, instant answer for single words.
18. As a reader, I want "Explain in context" to explain the passage in relation to its surrounding paragraphs so that I understand the local meaning.
19. As a reader, I want "Analysis & significance" to provide thematic interpretation and significance so that I can engage more deeply with the text.
20. As a reader, I want Analysis responses to be clearly labelled as the model's own synthesis (not cited scholarship) so that I understand the epistemic status of what I'm reading.
21. As a reader, I want "Go Deeper" to open a multi-turn conversation thread so that I can follow a rabbit hole without leaving the app.
22. As a reader, I want the Go Deeper conversation to support up to 5 exchanges so that I have enough depth for a genuine rabbit hole.
23. As a reader, I want every explanation (except Define) to be logged automatically so that I build a personal record of everything I was curious about.
24. As a reader, I want to authenticate once per device with a passphrase so that subsequent sessions open instantly without re-prompting.
25. As a reader, I want my session to remain authenticated for one year so that the app is always ready when I reach for it.
26. As a reader, I want the app to enforce a monthly token spend cap so that a leaked passphrase cannot generate unexpected API costs.
27. As a reader, I want to receive a clear error message when the monthly spend cap is reached so that I understand why explanations are unavailable.
28. As a reader, I want chapter summaries to be generated lazily and cached so that my first Analysis request in a chapter is slightly slower but all subsequent ones are instant.
29. As a reader, I want the app to be deployed to a cloud host with persistent storage so that my library and history survive redeploys.

---

## Implementation Decisions

### Architecture
The system is divided into three decoupled layers: **ingestion**, **engine**, and **reader**. Adding a new text source (PDF, paste-text, file upload) requires only a new ingestion adapter and must never require changes to the engine or reader layers.

### Backend
- **Framework:** FastAPI with async endpoints.
- **EPUB parsing:** Python `ebooklib` + BeautifulSoup on the server. Chapters are extracted to clean HTML and served as plain `<div>` content — no frontend EPUB rendering library.
- **Database:** SQLite via a single file on a persistent volume. Schema:
  - `books` — id, title, author, year, file_path, added_at
  - `chapters` — id, book_id, index, spine_id, title
  - `reading_positions` — id, book_id, chapter_id, scroll_pct, updated_at (upserted per book)
  - `chapter_summaries` — id, chapter_id (unique), summary, generated_at (lazily populated)
  - `explanations` — id, book_id, chapter_id, selected_text, tier, response, created_at
  - `sessions` — token, created_at
  - `token_usage` — month (YYYY-MM), tokens_used
- **Book file storage:** EPUB files stored on a persistent volume; file paths stored in `books.file_path`. Book blobs are kept out of SQLite to keep it small.

### Engine
- **`engine/explainer.py`** — single async `explain(tier, selection, context_window, conversation_history)` function. All Anthropic SDK calls are contained here; swapping to a local model is a change to this file only.
- **`engine/dictionary.py`** — Merriam-Webster API lookup for the Define tier. Completely separate from `explain()`; no Anthropic call, not counted against the token budget.
- **Context window assembly** — scaled by tier:
  - Define: selection + minimal surrounding text.
  - Explain: selection + containing paragraph + a few paragraphs each side.
  - Analysis: the above + book metadata (title/author/year) + lazily-cached chapter summary.
  - Go Deeper: Analysis context + full conversation history.
- **Chapter summaries:** Generated on first Analysis request for a chapter, stored in `chapter_summaries`, reused on all subsequent Analysis requests for that chapter.
- **Model:** Claude via Anthropic API (claude-sonnet-4-6 or later). API key is backend-only, never exposed to the frontend.

### Spend cap
- Monthly token budget: **1,000,000 tokens/month** (~$3 worst-case at current Sonnet pricing).
- Tracked by reading `usage.total_tokens` from each Anthropic API response and accumulating in `token_usage`.
- Hard block (HTTP 429) when the budget is exceeded; resets on the 1st of each month.
- Define tier (Merriam-Webster) is exempt from the token budget.

### Auth
- Single passphrase, validated on the backend.
- On successful login: generate a cryptographically random token, store in `sessions`, set as an `httpOnly` cookie with a 1-year `Max-Age`.
- Every protected endpoint validates the cookie against the `sessions` table.

### Frontend
- **Framework:** Alpine.js (declarative component state, no build step).
- **Rendering:** Server renders chapter HTML; Alpine manages panel open/close state, tier selection, chat thread state, and brightness/font-size controls.
- **Brightness control:** CSS `filter: brightness()` on the root element, range 40–100%, persisted in `localStorage`.
- **Font size:** Slider persisted in `localStorage`.
- **Panel layout:** Side panel (~40% right column) in landscape (primary use case); bottom sheet in portrait. Same component, orientation-driven CSS via a media query.
- **Floating button:** Appears on text selection. Label is dynamically set to "Define" (single word) or "Explain" (sentence or more). Tapping opens the panel with the defaulted tier already loading.
- **PWA:** Standard web app manifest + service worker for installability. No offline explanation support (requires the Anthropic API).

### Deployment
- **Production:** Fly.io with a persistent volume for SQLite + book files.
- **Fallback:** Render deployment config committed to the repo but not actively running. Serves as a pre-configured escape hatch if Fly.io becomes problematic.

---

## Testing Decisions

Good tests for this project verify **external behavior at the highest meaningful seam** — not implementation details like internal function signatures or SQL queries. Each test should be readable as a specification of what the system does.

### What makes a good test here
- Test the ingestion pipeline by asserting that a known EPUB produces the expected chapter count, titles, and clean HTML output.
- Test the context window assembler by asserting that a given tier + position produces the correct text boundaries.
- Test the token budget by asserting that a tracked response increments `token_usage` correctly and that a budget-exceeded state returns HTTP 429.
- Test the auth flow by asserting that an unauthenticated request is rejected and that a valid cookie passes through.
- Do not test Alpine.js component internals; test observable DOM behavior (button appears on selection, panel opens, label matches tier).

### Modules to test
- `ingestion/epub.py` — EPUB parsing and chapter extraction
- `engine/context.py` — context window assembly per tier
- `engine/dictionary.py` — Merriam-Webster lookup (mock the HTTP call)
- `engine/explainer.py` — `explain()` interface (mock the Anthropic SDK)
- Spend cap middleware — budget tracking and hard-block behavior
- Auth endpoints — login, cookie setting, protected route enforcement

---

## Out of Scope (v1)

- **PDF ingestion** — deferred to Phase 2; EPUB provides clean structure for free.
- **Paste-text adapter** — the pragmatic bridge to physical books; Phase 2.
- **DRM-free file upload adapter** — for legally-owned in-copyright books; Phase 2.
- **Whole-book semantic retrieval** — embedding the book and pulling relevant passages for Analysis/Go Deeper; Phase 2.
- **Grounded / cited analysis** — retrieval over actual literary criticism instead of labeled synthesis; Phase 2.
- **History-review / commonplace-book view** — browsing and revisiting past rabbit holes; Phase 2.
- **Export to Claude app** — continuing a Go Deeper thread in the Claude app after hitting the exchange cap; Phase 2.
- **Local model swap** — only relevant if offline/privacy becomes a hard requirement; Phase 2.
- **Multi-book library niceties** — beyond the minimal library list needed for v1.
- **DRM circumvention** — permanently out of scope on all phases.

---

## Further Notes

- The v1 "done" bar is the seven-point vertical slice in the original plan: import one EPUB, read it, position persists, highlight → explain works end-to-end, explanations logged, deployed with persistent storage and passphrase auth.
- Analysis responses must be visibly labelled as the model's own synthesis to avoid presenting confabulation as cited scholarship. This label is a product requirement, not a disclaimer.
- The three-layer architecture (ingestion / engine / reader) is an inviolable constraint: every Phase-2 addition must be a drop-in adapter or extension, never a rework of existing layers.
- The Merriam-Webster developer API is free for non-commercial use up to 1,000 requests/day — sufficient for personal use. An API key will need to be registered at dictionaryapi.com before the Define tier can be wired up.
