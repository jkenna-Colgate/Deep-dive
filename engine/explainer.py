"""The single seam to the Anthropic API.

Every model call in the app lives here. Swapping models, prompts, or providers
is a change to this file only — nothing upstream knows the engine talks to
Anthropic. ``explain`` returns ``(response_text, tokens_used)`` so the caller can
both log the answer and charge the monthly budget.

The Define tier does NOT pass through here — it's a Merriam-Webster lookup
(``engine.dictionary``) and is exempt from the token budget.
"""

from typing import Literal, Optional

import anthropic

from engine.context import ContextWindow

# PRD pins the model family to Sonnet; the budget math (~$3/mo worst case) is
# calibrated to Sonnet pricing. Change this string to swap models.
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 2048

Tier = Literal["explain", "analysis", "deeper"]


def _client() -> anthropic.AsyncAnthropic:
    """Construct the async client (reads ANTHROPIC_API_KEY from the env).

    Indirection kept deliberately small so tests can patch it without touching
    the SDK or the environment.
    """
    return anthropic.AsyncAnthropic()


def _total_tokens(usage) -> int:
    """Sum every token the response was billed for.

    The SDK ``usage`` object has no ``total_tokens`` field (despite the PRD's
    shorthand) — it reports input/output and cache reads/writes separately.
    """
    return (
        getattr(usage, "input_tokens", 0)
        + getattr(usage, "output_tokens", 0)
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    )


_SYNTHESIS_LABEL = (
    "This is your own synthesis as a reading companion, not cited scholarship."
)

_TIER_INSTRUCTIONS = {
    "explain": (
        "Explain the reader's highlighted selection in the context of its "
        "surrounding paragraphs. Clarify the local meaning. Be concise and clear."
    ),
    "analysis": (
        "Provide thematic interpretation and significance for the highlighted "
        "selection, drawing on the chapter and the book as a whole. "
        + _SYNTHESIS_LABEL
    ),
    "deeper": (
        "Continue the reader's line of inquiry about the highlighted selection "
        "as a multi-turn conversation. " + _SYNTHESIS_LABEL
    ),
}


def _attribution(title: str, author: Optional[str], year: Optional[str]) -> str:
    attribution = title
    if author:
        attribution += f" by {author}"
    if year:
        attribution += f" ({year})"
    return attribution


def _system_prompt(tier: Tier, cw: ContextWindow) -> str:
    lines = [
        "You are a reading companion helping a reader understand a passage from "
        f"{_attribution(cw.title, cw.author, cw.year)}.",
        _TIER_INSTRUCTIONS[tier],
    ]
    if cw.chapter_summary:
        lines.append(f"Chapter summary for reference:\n{cw.chapter_summary}")
    if tier == "deeper":
        # The deeper dialogue carries pure user/assistant turns, so the anchoring
        # passage rides in the system prompt instead of the message list.
        lines.append(f"The reader highlighted this passage:\n{cw.selection}")
        if cw.context_text:
            lines.append(f"Its surrounding text:\n{cw.context_text}")
    return "\n\n".join(lines)


def _user_message(selection: str, cw: ContextWindow) -> str:
    return (
        f"Surrounding text:\n{cw.context_text}\n\n"
        f"Highlighted selection:\n{selection}"
    )


async def explain(
    tier: Tier,
    selection: str,
    context_window: ContextWindow,
    conversation_history: Optional[list[dict]] = None,
) -> tuple[str, int]:
    """Run one model call for a tier; return ``(response_text, tokens_used)``."""
    messages: list[dict] = list(conversation_history or [])
    # Deeper is a multi-turn dialogue whose history already ends with the reader's
    # latest question; every other tier is single-shot and anchors on a freshly
    # built selection message. (An empty deeper history falls back to anchoring.)
    if tier != "deeper" or not messages:
        messages.append(
            {"role": "user", "content": _user_message(selection, context_window)}
        )

    response = await _client().messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=_system_prompt(tier, context_window),
        messages=messages,
    )

    text = next(
        (block.text for block in response.content if block.type == "text"), ""
    )
    return text, _total_tokens(response.usage)


async def summarize_chapter(
    chapter_text: str,
    title: str,
    author: Optional[str] = None,
    year: Optional[str] = None,
) -> tuple[str, int]:
    """Summarise a whole chapter; return ``(summary_text, tokens_used)``.

    The Analysis tier feeds this cached summary back as context. Generating it is
    a model call, so it lives behind this seam and its tokens are charged to the
    monthly budget by the caller.
    """
    system = (
        "You are summarising a chapter from "
        f"{_attribution(title, author, year)} to serve as reference context for "
        "analysing passages within it. Write a concise summary (a few sentences) "
        "capturing the chapter's main ideas, arguments, and movement."
    )

    response = await _client().messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": chapter_text}],
    )

    text = next(
        (block.text for block in response.content if block.type == "text"), ""
    )
    return text, _total_tokens(response.usage)
