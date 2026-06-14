import asyncio
import types
from unittest.mock import AsyncMock

import pytest

from engine.providers.anthropic_provider import AnthropicProvider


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


def _provider_with(create: AsyncMock) -> AnthropicProvider:
    provider = AnthropicProvider("claude-sonnet-4-6")
    fake_client = types.SimpleNamespace(
        messages=types.SimpleNamespace(create=create)
    )
    provider._client = lambda: fake_client
    return provider


def test_complete_returns_text_and_summed_tokens():
    create = AsyncMock(return_value=_fake_response())
    provider = _provider_with(create)

    text, tokens = asyncio.run(
        provider.complete(system="s", messages=[{"role": "user", "content": "hi"}],
                          max_tokens=2048)
    )

    assert text == "An explanation of the passage."
    assert tokens == 200  # 120 input + 80 output


def test_complete_token_count_includes_cache_tokens():
    create = AsyncMock(return_value=_fake_response(
        usage=_fake_usage(input_tokens=100, output_tokens=50,
                          cache_creation_input_tokens=10, cache_read_input_tokens=5)
    ))
    provider = _provider_with(create)

    _text, tokens = asyncio.run(
        provider.complete(system="s", messages=[{"role": "user", "content": "hi"}],
                          max_tokens=2048)
    )

    assert tokens == 165


def test_complete_forwards_model_system_and_messages():
    create = AsyncMock(return_value=_fake_response())
    provider = _provider_with(create)
    messages = [{"role": "user", "content": "the unexamined life"}]

    asyncio.run(provider.complete(system="about Apology", messages=messages,
                                  max_tokens=2048))

    kwargs = create.call_args.kwargs
    assert kwargs["model"] == "claude-sonnet-4-6"
    assert kwargs["system"] == "about Apology"
    assert kwargs["messages"] == messages
    assert kwargs["max_tokens"] == 2048
