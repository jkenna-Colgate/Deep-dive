"""The Define tier's seam to the Merriam-Webster Dictionary API.

This is deliberately separate from ``engine.explainer``: Define makes no Anthropic
call and is exempt from the monthly token budget. It looks a word up against the
free Collegiate Dictionary API (dictionaryapi.com) and returns a small structured
entry. Swapping dictionaries is a change to this file only.

The API key is read by the caller from settings and passed in — it never reaches
the frontend.
"""

from dataclasses import dataclass
from typing import Optional

import httpx

# Collegiate dictionary, JSON format. Word goes in the path, key in the query.
_API_URL = "https://www.dictionaryapi.com/api/v3/references/collegiate/json/{word}"
_TIMEOUT = 5.0


@dataclass
class DictionaryEntry:
    word: str
    part_of_speech: Optional[str]
    pronunciation: Optional[str]
    definitions: list[str]


def parse_entries(word: str, data: list) -> DictionaryEntry:
    """Turn a raw MW response into a ``DictionaryEntry``.

    A successful lookup is a list of entry objects; an unknown word comes back as
    a list of suggestion *strings*. Either way we never raise — a miss is just an
    entry with no definitions.
    """
    entry = next((item for item in data if isinstance(item, dict)), None)
    if entry is None:
        return DictionaryEntry(word=word, part_of_speech=None, pronunciation=None, definitions=[])

    headword = entry.get("meta", {}).get("id", word).split(":")[0] or word
    prs = entry.get("hwi", {}).get("prs") or []
    pronunciation = prs[0].get("mw") if prs and isinstance(prs[0], dict) else None

    return DictionaryEntry(
        word=headword,
        part_of_speech=entry.get("fl"),
        pronunciation=pronunciation,
        definitions=list(entry.get("shortdef", [])),
    )


async def _fetch(word: str, api_key: str) -> list:
    """Fetch the raw MW JSON for a word. The sole HTTP boundary (mocked in tests)."""
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.get(_API_URL.format(word=word), params={"key": api_key})
        resp.raise_for_status()
        return resp.json()


async def define(word: str, api_key: str) -> DictionaryEntry:
    """Look ``word`` up in Merriam-Webster and return a structured entry."""
    data = await _fetch(word, api_key)
    return parse_entries(word, data)
