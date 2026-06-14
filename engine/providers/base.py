"""The provider seam: one method every model call passes through.

A provider translates the neutral ``(system, messages, max_tokens)`` call into
its own SDK and returns ``(response_text, total_tokens)`` — the same contract the
engine has always used, so the caller can both log the answer and charge the
monthly budget regardless of which backend produced it.

``messages`` is the neutral, Anthropic-shaped list: ``[{"role": "user" |
"assistant", "content": str}, ...]``. Providers whose API differs (e.g. Gemini's
``user``/``model`` roles and separate ``system_instruction``) translate it
internally — nothing upstream knows or cares which provider is configured.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    async def complete(
        self, *, system: str, messages: list[dict], max_tokens: int
    ) -> tuple[str, int]:
        """Run one completion; return ``(response_text, total_tokens)``."""
        ...
