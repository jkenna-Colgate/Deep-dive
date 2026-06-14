"""Anthropic (Claude) implementation of the provider seam.

This is the production backend. It holds exactly the Anthropic-specific bits that
used to live in ``engine.explainer``: the ``messages.create`` call, pulling the
first text block out of the response, and summing every billed token (the SDK
reports input/output and cache reads/writes separately, with no ``total``).
"""

import anthropic


def _total_tokens(usage) -> int:
    return (
        getattr(usage, "input_tokens", 0)
        + getattr(usage, "output_tokens", 0)
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    )


class AnthropicProvider:
    def __init__(self, model: str):
        self.model = model

    def _client(self) -> anthropic.AsyncAnthropic:
        """Construct the async client (reads ANTHROPIC_API_KEY from the env).

        Kept as a small indirection so tests can patch it without touching the SDK
        or the environment.
        """
        return anthropic.AsyncAnthropic()

    async def complete(
        self, *, system: str, messages: list[dict], max_tokens: int
    ) -> tuple[str, int]:
        response = await self._client().messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
        )
        text = next(
            (block.text for block in response.content if block.type == "text"), ""
        )
        return text, _total_tokens(response.usage)
