import asyncio
import types
from unittest.mock import AsyncMock

import pytest

from engine import explainer
from engine.context import ContextWindow


def _fake_usage(input_tokens=120, output_tokens=80,
                cache_creation_input_tokens=0, cache_read_input_tokens=0):
    return types.SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_creation_input_tokens,
        cache_read_input_tokens=cache_read_input_tokens,
    )


def _fake_response(text="An explanation of the passage.", usage=None):
    block = types.SimpleNamespace(type="text", text=text)
    return types.SimpleNamespace(content=[block], usage=usage or _fake_usage())


@pytest.fixture
def captured_create(monkeypatch):
    """Patch the Anthropic client; capture the kwargs of messages.create."""
    create = AsyncMock(return_value=_fake_response())
    fake_client = types.SimpleNamespace(
        messages=types.SimpleNamespace(create=create)
    )
    monkeypatch.setattr(explainer, "_client", lambda: fake_client)
    return create


CW = ContextWindow(
    selection="the unexamined life",
    context_text="Socrates argued that the unexamined life is not worth living.",
    title="Apology",
    author="Plato",
    year="399",
)


def test_explain_returns_text_and_token_count(captured_create):
    text, tokens = asyncio.run(explainer.explain("explain", CW.selection, CW))

    assert text == "An explanation of the passage."
    assert tokens == 200  # 120 input + 80 output


def test_explain_token_count_includes_cache_tokens(captured_create):
    captured_create.return_value = _fake_response(
        usage=_fake_usage(input_tokens=100, output_tokens=50,
                          cache_creation_input_tokens=10, cache_read_input_tokens=5)
    )

    _text, tokens = asyncio.run(explainer.explain("explain", CW.selection, CW))

    assert tokens == 165


def test_explain_sends_selection_and_context_to_model(captured_create):
    asyncio.run(explainer.explain("explain", CW.selection, CW))

    kwargs = captured_create.call_args.kwargs
    sent_parts = []
    for msg in kwargs["messages"]:
        content = msg["content"]
        if isinstance(content, str):
            sent_parts.append(content)
        else:
            sent_parts.extend(
                block["text"] if isinstance(block, dict) else str(block)
                for block in content
            )
    sent = " ".join(sent_parts)
    assert "the unexamined life" in sent
    assert "unexamined life is not worth living" in sent
    # book metadata travels in the system prompt
    assert "Apology" in kwargs["system"]


def test_explain_targets_the_configured_model(captured_create):
    asyncio.run(explainer.explain("explain", CW.selection, CW))

    assert captured_create.call_args.kwargs["model"] == explainer.MODEL


def test_deeper_sends_conversation_history_verbatim(captured_create):
    history = [
        {"role": "user", "content": "Why does Socrates accept the verdict?"},
        {"role": "assistant", "content": "Because he holds principle above life."},
        {"role": "user", "content": "Is that consistent with his earlier defence?"},
    ]

    asyncio.run(explainer.explain("deeper", CW.selection, CW, history))

    # Deeper is a real dialogue: the history (ending in the reader's question) is
    # the message list as-is — no selection-anchored user turn is appended.
    assert captured_create.call_args.kwargs["messages"] == history


def test_deeper_anchors_selection_in_system_prompt(captured_create):
    history = [{"role": "user", "content": "Tell me more."}]

    asyncio.run(explainer.explain("deeper", CW.selection, CW, history))

    # With pure-dialogue messages, the highlighted passage rides in the system
    # prompt so the model stays anchored to what the reader selected.
    assert "the unexamined life" in captured_create.call_args.kwargs["system"]


def test_summarize_chapter_returns_summary_and_token_count(captured_create):
    captured_create.return_value = _fake_response(
        text="The chapter recounts Socrates' defence.",
        usage=_fake_usage(input_tokens=300, output_tokens=60),
    )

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


def test_summarize_chapter_sends_full_chapter_text_to_model(captured_create):
    asyncio.run(
        explainer.summarize_chapter(
            "The full chapter text goes here.", "Apology", "Plato", "399"
        )
    )

    kwargs = captured_create.call_args.kwargs
    sent = " ".join(
        m["content"] if isinstance(m["content"], str) else str(m["content"])
        for m in kwargs["messages"]
    )
    assert "The full chapter text goes here." in sent
    # book metadata travels in the system prompt
    assert "Apology" in kwargs["system"]
