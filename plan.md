# plan.md — Reading Companion (working title)

> **Purpose of this document.** This is a design plan for an on-demand reading-comprehension
> tool, written to be handed to Claude Code. It captures *what* we're building, *why* each
> decision was made, and *what is deliberately out of scope for v1*. Claude Code should read
> this in full and **ask clarifying questions before writing code** — especially on anything
> marked `OPEN`. Decisions marked `LOCKED` were reached deliberately; challenge them only if
> you see a concrete problem, not a stylistic preference.

---

## 1. The problem (read this first — it is the spec's spine)

When reading a dense text (philosophy, classics, papers), the author often needs extra
context to understand a word, phrase, or passage, or wants to read others' analysis and
follow a rabbit hole. The current workaround — photograph the page, send to a chatbot, or
look a word up — is high-friction, so in practice the author **skips** the hard part and
loses the understanding (and the rabbit-hole enjoyment) they actually value.

### The hard constraint (the bar everything is measured against)
> **Interruption cost must be ≤ ~5 seconds and ≤ ~3 deliberate actions, with the reader's
> eyes/hands staying on the text.** If using the tool is harder than *just skipping the
> confusing part*, the tool has failed — that is the exact failure mode of the photo workflow.

Every design choice below is justified primarily by whether it protects this bar.

### North star (NOT v1)
The truest pain is dense reading of a **physical book in bed**. Solving that hands-free likely
needs hardware that doesn't exist for the author yet (e.g. smart glasses). v1 does **not**
attempt this. The architecture must simply **not preclude** it. The realistic near-term bridge
to the physical-book case is a *paste-a-passage* input (see Phase 2), **not** glasses.

---

## 2. Settled decisions (LOCKED) with rationale

| # | Decision | Rationale |
|---|----------|-----------|
| Platform | **Web app**: Python backend + JS/HTML frontend. Runs on iPad via Safari, installed as a **PWA** for full-screen night reading. | Author knows Python/Java, not Swift; this is a for-fun project, so no Swift learning tax on the part that matters least (capture UI). The web app **is the reader**, so highlight→explain is native to our own surface and meets the friction bar. (A native iPad app was considered and rejected.) |
| Device target | **iPad**, read at night. | The genuine "in-between" device: comfortable to read in bed, big enough for dense text, and night-reading comfort comes from **OS-level warm/dim settings (Night Shift)** — the app just must not fight it. |
| Night comfort | App ships a **dark, dimmable, low-contrast theme**; does NOT build its own blue-light filter. | The filter is an OS concern. The app only needs to avoid harsh white panels. |
| Corpus (v1) | **Public-domain EPUB** (Project Gutenberg, Standard Ebooks, archive.org). | Clean, structured, free, legal, machine-readable — and the public domain is rich in exactly the dense, analysis-worthy texts the author reads. Frontier models already "know" these works well, which is why labeled-synthesis analysis works without retrieval. |
| **DRM / copyright** | **No DRM circumvention, ever.** In-copyright books enter only through legal doors (see Phase 2). | This wall is legal, not architectural — it's the same height on every platform. Out of scope permanently: ripping DRM'd Kindle/Apple Books/Libby files. |
| Architecture | **Three decoupled layers: `ingestion → engine → reader`.** Adding a new text *source* must be a new ingestion adapter and must **never** require changing the engine or the UI. | This is the extensibility guarantee. It's what keeps every deferred feature (PDF, paste-text, uploads, future licensed APIs) a clean addition rather than a rewrite. |
| Engine output | **Tiered intent menu**, smart-defaulted by selection size (see §3). Labeled **synthesis** for the Analysis tier in v1 (clearly marked as the model's own reading, not cited scholarship). | A dictionary lookup and a literary-analysis essay are different outputs; forcing one blob ruins both. Grounded/cited analysis needs retrieval infrastructure → deferred. Synthesis must be **honestly labeled** to avoid passing off confabulation as scholarship. |
| Context window | **Structure-aware window**, scaled by tier (see §4). | Explanation quality is bounded by the context handed to the model. Owning EPUB structure lets us send metadata + local window cheaply. Whole-book retrieval is the Phase-2 power-up. Bias toward **generous context** — single user, negligible cost, quality is the whole point. |
| Model | **Hosted Claude (Anthropic API)** behind a thin **swappable** `explain()` interface. API key is **backend-only**, never in the frontend. | Best quality on careful textual reading; trivial from Python; one-user volume = pennies; iPad can't host a local model anyway. The swappable interface keeps a local-model swap a contained change later. Tradeoff accepted: **no offline explanations** (fine for in-bed home reading). |
| Deploy | **Localhost-first as the dev loop → deploy to one cheap always-on cloud host** for real use. | The friction bar requires the app to be *already running* when reached for. A manually-started server fails the same way the phone camera did. Cloud = frictionless **and** works beyond home wifi (couch/travel). Footprint is tiny (free or ~$5/mo tier). |
| Auth | **Single passphrase + long-lived per-device session token.** Plus server-side **rate limit / monthly spend cap** on the explain endpoint. | A public URL is reachable by bots; the Claude key sits behind it. Passphrase pays the friction cost **once per device** (PWA stays authed → "whip it out" stays instant). The spend cap bounds the worst case if the passphrase leaks. No user accounts (pointless for one user). |
| Persistence | **SQLite** for all structured state + **object storage / persistent volume** for book files. | SQLite is a single stdlib-native file, far more than enough for one user. Book blobs stay out of the DB so it stays small. **HARD DEPLOY REQUIREMENT: storage must be persistent, not container-local/ephemeral disk** — many cheap hosts wipe local disk on redeploy, which would silently eat the whole library. |
| Summaries | **Generated lazily and cached in SQLite.** First Analysis request in a chapter generates + stores its summary; later analyses reuse it instantly. | Fast imports (no upfront whole-book summarization) **and** fast repeat analysis; costs nothing for chapters never opened. |
| Explanation history | **Logged by default.** | A few extra columns turns the tool into a personal commonplace book of everything the author was ever curious about while reading. High upside, near-zero cost. A "review my rabbit holes" view is Phase 2. |

---

## 3. The engine output contract — tiered intent menu

On highlight, the side panel offers escalating tiers. **Smart default by selection size; deeper
tiers are always one tap further** (this is how the common case stays sub-5-seconds while the
rabbit hole stays one reach away).

1. **Define** — word/phrase, dictionary-style, instant.
   *Default when a single word is highlighted.* Sends minimal context.
2. **Explain in context** — what this passage means *given its surrounding paragraph(s)*.
   *Default when a sentence or more is highlighted.* Sends the local window.
3. **Analysis & significance** — themes, interpretation, why it matters.
   Sends metadata + local window + the (lazily cached) chapter summary.
   **v1 = labeled synthesis** ("the model's own reading"), explicitly marked as such.
4. **Go deeper** — follow-on threads + a freeform question box to start a rabbit hole.

---

## 4. The context window — what gets sent to the model

Always cheap, always sent: **book metadata** (title / author / year) — it massively improves
analysis because the model knows *what it is reading*.

Then, scaled by tier:
- **Define** → selection + minimal surrounding text.
- **Explain in context** → selection + containing paragraph + a few paragraphs each side,
  expanded to section boundaries when cheap.
- **Analysis** → the above + metadata + the chapter's lazily-cached running summary.

**Deferred (Phase 2): whole-book retrieval** (embed the book, pull relevant passages from
anywhere) — this is the "where else does this theme appear?" rabbit-hole upgrade.

---

## 5. v1 "Done" line — the smallest thing usable nightly

Build this thin vertical slice **end-to-end before any nice-to-have**:

1. Import **one public-domain EPUB** (EPUB only for v1 — see §6).
2. Read it in the browser reader: clean text, adjustable size, dark/dimmable theme.
3. **Reading position persists** across restarts.
4. Highlight → side panel with the tiered menu (§3), smart-defaulted by selection size.
5. Explanations come from **Claude via the swappable `explain()` interface**, using the
   structure-aware context window (§4).
6. **Lazy-cached chapter summaries** feed the Analysis tier; **every explanation is logged**
   to history.
7. **Deployed to the cloud**, passphrase-gated, spend-capped, on **persistent** storage.

If all seven work end-to-end, v1 is done. Resist adding anything below before this slice runs.

---

## 6. Consciously deferred (Phase 2+) — NOT v1

Each is a clean addition thanks to the three-layer rule (§2); none requires reworking v1.

- **PDF ingestion** — the *first* Phase-2 task. Cut from v1 because EPUB gives clean structure
  for free, and PDF extraction (columns, hyphenation, scans/OCR) is the plumbing rabbit hole
  that stalls hobby projects before the fun part. *Architecture still assumes both formats;
  this is sequencing, not exclusion.*
- **Paste-text adapter** — paste a confusing passage from a physical/Kindle book. Cheap, high
  value; the pragmatic bridge to the physical-book case.
- **DRM-free file upload adapter** — for books the author legally owns as plain EPUB/PDF
  (e.g. O'Reilly, indie presses).
- **Whole-book retrieval** — semantic search across the book for the Analysis/Go-deeper tiers.
- **Grounded / cited analysis** — retrieval over actual criticism instead of labeled synthesis.
- **History-review / commonplace-book view** — browse and revisit past rabbit holes.
- **Local-model swap** — only if offline/privacy ever becomes a hard requirement.
- **Multi-book library niceties** — beyond the minimal library needed for v1.

---

## 7. OPEN questions for the implementer (please raise before/while building)

These were intentionally left to implementation; Claude Code should ask or propose specifics:

- **Backend framework**: FastAPI vs Flask (lean FastAPI for the async API + typed models?).
- **Frontend approach**: plain JS vs a light framework; which **EPUB rendering library**
  (e.g. epub.js) for in-browser reading + reliable text selection across reflowed content.
- **Cloud host**: which specific host, and confirm it offers a **persistent volume / bucket**
  (the §2 hard requirement) on its cheap tier.
- **DB schema**: entities are **books, reading positions, chapter summaries, explanations** —
  exact columns left to implementation.
- **Spend cap mechanics**: per-period request cap vs token-budget cap; behavior on hitting it.
- **PWA/session details**: how the long-lived token is stored on-device so the PWA stays
  authenticated without re-prompting.

---

## 8. How to use this document (note to Claude Code)

Interview the author about anything ambiguous **before** scaffolding. Treat §1 (the problem
and the friction bar) as inviolable — if any implementation choice would push interruption
cost up, flag it. Build the §5 vertical slice end-to-end first. Keep `ingestion`, `engine`,
and `reader` in separate modules from commit one, so every Phase-2 item stays a drop-in.
