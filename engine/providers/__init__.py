"""Pluggable LLM providers behind one neutral seam.

``get_provider`` maps the configured name to a concrete backend. Providers are
imported lazily so neither SDK (anthropic / google-genai) is loaded unless its
provider is actually selected.
"""

from typing import Optional

from engine.providers.base import LLMProvider

_DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-4-6",
    # Google moved free-tier capacity off 2.0-flash (new keys 429 on it), so 2.5
    # is the safer default. Override per-key with LLM_MODEL if needed.
    "gemini": "gemini-2.5-flash",
}


def get_provider(name: str, model: Optional[str] = None) -> LLMProvider:
    """Build the named provider, defaulting its model when one isn't given."""
    name = (name or "anthropic").strip().lower()
    chosen_model = model or _DEFAULT_MODELS.get(name)
    if name == "anthropic":
        from engine.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(chosen_model)
    if name == "gemini":
        from engine.providers.gemini_provider import GeminiProvider

        return GeminiProvider(chosen_model)
    raise ValueError(
        f"Unknown LLM_PROVIDER {name!r} (expected 'anthropic' or 'gemini')"
    )


__all__ = ["LLMProvider", "get_provider"]
