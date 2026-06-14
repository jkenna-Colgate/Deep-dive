import asyncio

import pytest

from engine import explainer
from engine.context import ContextWindow


class FakeProvider:
    """Records the neutral call and returns a canned ``(text, tokens)``.

    Lets us test prompt-building independent of any SDK — the explainer is now
    provider-agnostic, so these tests assert on what it hands the provider.
    """

    def __init__(self, text="An explanation of the passage.", tokens=200):
        self.text = text
        self.tokens = tokens
        self.calls: list[dict] = []

    async def complete(self, *, system, messages, max_tokens):
        self.calls.append(
            {"system": system, "messages": messages, "max_tokens": max_tokens}
        )
        return self.text, self.tokens

    @property
    def last(self) -> dict:
        return self.calls[-1]


@pytest.fixture
def provider(monkeypatch):
    fake = FakeProvider()
    monkeypatch.setattr(explainer, "_provider", lambda: fake)
    return fake


CW = ContextWindow(
    selection="the unexamined life",
    context_text="Socrates argued that the unexamined life is not worth living.",
    title="Apology",
    author="Plato",
    year="399",
)


def test_explain_returns_provider_text_and_token_count(provider):
    text, tokens = asyncio.run(explainer.explain("explain", CW.selection, CW))

    assert text == "An explanation of the passage."
    assert tokens == 200


def test_explain_sends_selection_and_context_to_provider(provider):
    asyncio.run(explainer.explain("explain", CW.selection, CW))

    sent = " ".join(m["content"] for m in provider.last["messages"])
    assert "the unexamined life" in sent
    assert "unexamined life is not worth living" in sent
    # book metadata travels in the system prompt
    assert "Apology" in provider.last["system"]


def test_explain_passes_configured_max_tokens(provider):
    asyncio.run(explainer.explain("explain", CW.selection, CW))

    assert provider.last["max_tokens"] == explainer.MAX_TOKENS


def test_deeper_sends_conversation_history_verbatim(provider):
    history = [
        {"role": "user", "content": "Why does Socrates accept the verdict?"},
        {"role": "assistant", "content": "Because he holds principle above life."},
        {"role": "user", "content": "Is that consistent with his earlier defence?"},
    ]

    asyncio.run(explainer.explain("deeper", CW.selection, CW, history))

    # Deeper is a real dialogue: the history (ending in the reader's question) is
    # the message list as-is — no selection-anchored user turn is appended.
    assert provider.last["messages"] == history


def test_deeper_anchors_selection_in_system_prompt(provider):
    history = [{"role": "user", "content": "Tell me more."}]

    asyncio.run(explainer.explain("deeper", CW.selection, CW, history))

    # With pure-dialogue messages, the highlighted passage rides in the system
    # prompt so the model stays anchored to what the reader selected.
    assert "the unexamined life" in provider.last["system"]


def test_summarize_chapter_returns_provider_summary_and_token_count(provider):
    provider.text = "The chapter recounts Socrates' defence."
    provider.tokens = 360

    summary, tokens = asyncio.run(
        explainer.summarize_chapter(
            "Socrates argued that the unexamined life is not worth living.",
            "Apology",
            "Plato",
            "399",
        )
    )

    assert summary == "The chapter recounts Socrates' defence."
    assert tokens == 360


def test_summarize_chapter_sends_full_chapter_text_to_provider(provider):
    asyncio.run(
        explainer.summarize_chapter(
            "The full chapter text goes here.", "Apology", "Plato", "399"
        )
    )

    sent = " ".join(m["content"] for m in provider.last["messages"])
    assert "The full chapter text goes here." in sent
    # book metadata travels in the system prompt
    assert "Apology" in provider.last["system"]
