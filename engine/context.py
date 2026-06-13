"""Context window assembly for the explain engine.

The amount of surrounding text handed to the model scales by tier (see PRD).
This module is pure text processing over already-extracted chapter HTML — it
never touches the EPUB (ingestion owns that) and never calls the model
(explainer owns that).
"""

from dataclasses import dataclass
from typing import Optional

from bs4 import BeautifulSoup

# Explain tier: containing paragraph + this many paragraphs on each side.
PARAGRAPHS_EACH_SIDE = 3


@dataclass
class ContextWindow:
    selection: str
    context_text: str
    title: str
    author: Optional[str] = None
    year: Optional[str] = None
    chapter_summary: Optional[str] = None


def extract_paragraphs(chapter_html: str) -> list[str]:
    """Return the non-empty paragraph texts of a chapter, in reading order."""
    soup = BeautifulSoup(chapter_html, "html.parser")
    paragraphs = []
    for p in soup.find_all("p"):
        text = p.get_text(" ", strip=True)
        if text:
            paragraphs.append(text)
    return paragraphs


def locate_paragraph_index(paragraphs: list[str], selected_text: str) -> int:
    """Index of the first paragraph containing the selection (0 if not found)."""
    needle = " ".join(selected_text.split())
    if needle:
        for i, para in enumerate(paragraphs):
            if needle in para:
                return i
    return 0


def _window(paragraphs: list[str], index: int, each_side: int) -> str:
    start = max(0, index - each_side)
    end = min(len(paragraphs), index + each_side + 1)
    return "\n\n".join(paragraphs[start:end])


def build_explain_context(
    chapter_html: str,
    selected_text: str,
    book,
    summary: Optional[str] = None,
) -> ContextWindow:
    """Assemble the Explain-tier context window for a highlighted selection."""
    paragraphs = extract_paragraphs(chapter_html)
    index = locate_paragraph_index(paragraphs, selected_text)
    return ContextWindow(
        selection=selected_text,
        context_text=_window(paragraphs, index, PARAGRAPHS_EACH_SIDE),
        title=book["title"],
        author=book["author"],
        year=book["year"],
        chapter_summary=summary,
    )


def build_analysis_context(
    chapter_html: str,
    selected_text: str,
    book,
    summary: str,
) -> ContextWindow:
    """Assemble the Analysis-tier context window.

    Per the PRD this is the Explain window (containing paragraph plus a few on
    each side) enriched with book metadata and the lazily-cached chapter summary.
    """
    return build_explain_context(chapter_html, selected_text, book, summary=summary)
