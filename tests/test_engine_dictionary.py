import asyncio
from unittest.mock import AsyncMock

import pytest

from engine import dictionary

# A trimmed Merriam-Webster Collegiate response for "test" (two entries).
MW_TEST = [
    {
        "meta": {"id": "test:1"},
        "hwi": {"hw": "test", "prs": [{"mw": "ˈtest"}]},
        "fl": "noun",
        "shortdef": [
            "a means of testing",
            "a procedure, reaction, or reagent used to identify or characterize a substance",
        ],
    },
    {
        "meta": {"id": "test:2"},
        "fl": "verb",
        "shortdef": ["to put to test"],
    },
]

# When the word is unknown, MW returns a list of suggestion strings, not objects.
MW_SUGGESTIONS = ["testy", "testa", "tests", "teste"]


def test_parse_returns_word_pos_pronunciation_and_definitions():
    entry = dictionary.parse_entries("test", MW_TEST)

    assert entry.word == "test"
    assert entry.part_of_speech == "noun"
    assert entry.pronunciation == "ˈtest"
    assert entry.definitions == [
        "a means of testing",
        "a procedure, reaction, or reagent used to identify or characterize a substance",
    ]


def test_parse_unknown_word_yields_no_definitions():
    entry = dictionary.parse_entries("xyzzy", MW_SUGGESTIONS)

    assert entry.word == "xyzzy"
    assert entry.definitions == []
    assert entry.part_of_speech is None
    assert entry.pronunciation is None


def test_parse_empty_response_yields_no_definitions():
    entry = dictionary.parse_entries("xyzzy", [])

    assert entry.word == "xyzzy"
    assert entry.definitions == []


def test_parse_tolerates_missing_pronunciation():
    data = [{"meta": {"id": "word:1"}, "fl": "noun", "shortdef": ["a thing"]}]

    entry = dictionary.parse_entries("word", data)

    assert entry.pronunciation is None
    assert entry.definitions == ["a thing"]


def test_define_fetches_then_parses(monkeypatch):
    fetch = AsyncMock(return_value=MW_TEST)
    monkeypatch.setattr(dictionary, "_fetch", fetch)

    entry = asyncio.run(dictionary.define("test", "fake-key"))

    fetch.assert_awaited_once_with("test", "fake-key")
    assert entry.word == "test"
    assert entry.part_of_speech == "noun"
    assert entry.definitions[0] == "a means of testing"
