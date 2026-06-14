import asyncio
import types
from unittest.mock import AsyncMock

from engine.providers.gemini_provider import (
    GeminiProvider,
    _to_gemini_contents,
    _gemini_total_tokens,
)


def _fake_usage(prompt=100, candidates=50, total=None):
    return types.SimpleNamespace(
        prompt_token_count=prompt,
        candidates_token_count=candidates,
        total_token_count=total,
    )


def _provider_with(generate: AsyncMock) -> GeminiProvider:
    provider = GeminiProvider("gemini-2.0-flash", api_key="fake")
    fake_client = types.SimpleNamespace(
        aio=types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=generate)
        )
    )
    provider._make_client = lambda: fake_client
    return provider


def test_to_gemini_contents_translates_roles():
    out = _to_gemini_contents([
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ])
    assert out == [
        {"role": "user", "parts": [{"text": "hi"}]},
        {"role": "model", "parts": [{"text": "hello"}]},  # assistant -> model
    ]


def test_total_tokens_prefers_total_then_falls_back_to_sum():
    assert _gemini_total_tokens(_fake_usage(total=200)) == 200
    assert _gemini_total_tokens(_fake_usage(prompt=100, candidates=50)) == 150
    assert _gemini_total_tokens(None) == 0


def test_complete_returns_text_and_tokens():
    response = types.SimpleNamespace(
        text="An explanation.", usage_metadata=_fake_usage(total=150)
    )
    generate = AsyncMock(return_value=response)
    provider = _provider_with(generate)

    text, tokens = asyncio.run(
        provider.complete(system="s", messages=[{"role": "user", "content": "hi"}],
                          max_tokens=2048)
    )

    assert text == "An explanation."
    assert tokens == 150


def test_complete_passes_system_instruction_model_and_max_tokens():
    response = types.SimpleNamespace(text="ok", usage_metadata=_fake_usage(total=10))
    generate = AsyncMock(return_value=response)
    provider = _provider_with(generate)

    asyncio.run(
        provider.complete(
            system="about Apology",
            messages=[{"role": "user", "content": "the unexamined life"}],
            max_tokens=2048,
        )
    )

    kwargs = generate.call_args.kwargs
    assert kwargs["model"] == "gemini-2.0-flash"
    # system rides in config.system_instruction, never as a message
    assert kwargs["config"]["system_instruction"] == "about Apology"
    assert kwargs["config"]["max_output_tokens"] == 2048
    assert kwargs["contents"] == [
        {"role": "user", "parts": [{"text": "the unexamined life"}]}
    ]
