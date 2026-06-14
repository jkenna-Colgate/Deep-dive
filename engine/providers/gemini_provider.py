"""Google Gemini implementation of the provider seam.

Used for local testing on Gemini's free tier before committing to paid Anthropic
usage. Two translations are all Gemini needs from the neutral format:

* roles ``user``/``assistant`` -> Gemini's ``user``/``model``
* the system prompt rides in ``system_instruction`` (a separate config field),
  never as a message

The ``google-genai`` SDK is imported lazily inside ``_make_client`` so this module
loads even where the package isn't installed, and so tests can patch the client
without the SDK or a key.
"""

import os
from typing import Optional


def _gemini_total_tokens(usage) -> int:
    """Sum the tokens Gemini billed, preferring its own ``total`` when present."""
    if usage is None:
        return 0
    total = getattr(usage, "total_token_count", None)
    if total:
        return total
    prompt = getattr(usage, "prompt_token_count", 0) or 0
    candidates = getattr(usage, "candidates_token_count", 0) or 0
    return prompt + candidates


def _to_gemini_contents(messages: list[dict]) -> list[dict]:
    """Translate neutral ``{role, content}`` messages into Gemini ``contents``."""
    role_map = {"user": "user", "assistant": "model"}
    return [
        {"role": role_map.get(m["role"], "user"), "parts": [{"text": m["content"]}]}
        for m in messages
    ]


class GeminiProvider:
    def __init__(self, model: str, api_key: Optional[str] = None):
        self.model = model
        self._api_key = (
            api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )

    def _make_client(self):
        from google import genai  # lazy: only needed when Gemini is actually used

        return genai.Client(api_key=self._api_key)

    async def complete(
        self, *, system: str, messages: list[dict], max_tokens: int
    ) -> tuple[str, int]:
        client = self._make_client()
        response = await client.aio.models.generate_content(
            model=self.model,
            contents=_to_gemini_contents(messages),
            config={
                "system_instruction": system,
                "max_output_tokens": max_tokens,
            },
        )
        text = getattr(response, "text", None) or ""
        return text, _gemini_total_tokens(getattr(response, "usage_metadata", None))
