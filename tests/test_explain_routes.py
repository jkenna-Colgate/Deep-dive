import sqlite3
from unittest.mock import AsyncMock

import pytest

from tests.test_library_routes import make_epub_bytes


def _import_book(client):
    epub = make_epub_bytes(
        title="Apology",
        author="Plato",
        year="399",
        chapters=[
            ("Chapter One", "<p>Socrates argued that the unexamined life is not worth living.</p>"),
        ],
    )
    resp = client.post(
        "/library/import",
        files={"file": ("apology.epub", epub, "application/epub+zip")},
    )
    return resp.json()["book_id"]


def _first_chapter_id(db_path, book_id):
    conn = sqlite3.connect(str(db_path))
    (chapter_id,) = conn.execute(
        "SELECT id FROM chapters WHERE book_id = ? ORDER BY idx LIMIT 1", (book_id,)
    ).fetchone()
    conn.close()
    return chapter_id


@pytest.fixture
def patched_explain(monkeypatch):
    mock = AsyncMock(return_value=("The unexamined life means living without reflection.", 1500))
    monkeypatch.setattr("reader.explain.explain", mock)
    return mock


def test_explain_requires_auth(client):
    resp = client.post(
        "/explain/explain",
        json={"book_id": 1, "chapter_id": 1, "selected_text": "x", "char_offset": 0},
    )
    assert resp.status_code == 401


def test_explain_returns_response_text(authed_client, db_path, patched_explain):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    resp = authed_client.post(
        "/explain/explain",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "explain"
    assert body["response"] == "The unexamined life means living without reflection."


def test_explain_logs_to_explanations(authed_client, db_path, patched_explain):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    authed_client.post(
        "/explain/explain",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT tier, selected_text, response FROM explanations"
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0][0] == "explain"
    assert rows[0][1] == "the unexamined life"


def test_explain_increments_token_usage(authed_client, db_path, patched_explain):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    authed_client.post(
        "/explain/explain",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )

    conn = sqlite3.connect(str(db_path))
    total = conn.execute("SELECT SUM(tokens_used) FROM token_usage").fetchone()[0]
    conn.close()
    assert total == 1500


def test_explain_passes_assembled_context_to_engine(authed_client, db_path, patched_explain):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    authed_client.post(
        "/explain/explain",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )

    tier, selection, context_window = patched_explain.call_args.args
    assert tier == "explain"
    assert selection == "the unexamined life"
    assert context_window.title == "Apology"
    assert "unexamined life is not worth living" in context_window.context_text


def test_explain_blocks_when_over_budget(authed_client, db_path, patched_explain):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    # Drive the current month to the cap (default 1,000,000).
    from engine.budget import current_month
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO token_usage (month, tokens_used) VALUES (?, ?)",
        (current_month(), 1_000_000),
    )
    conn.commit()
    conn.close()

    resp = authed_client.post(
        "/explain/explain",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )

    assert resp.status_code == 429
    patched_explain.assert_not_called()


def test_explain_unknown_book_returns_404(authed_client, patched_explain):
    resp = authed_client.post(
        "/explain/explain",
        json={"book_id": 9999, "chapter_id": 1, "selected_text": "x", "char_offset": 0},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# POST /explain/analysis — Analysis tier + lazy chapter summaries
# ---------------------------------------------------------------------------

@pytest.fixture
def patched_analysis(monkeypatch):
    explain_mock = AsyncMock(
        return_value=("The passage dramatises the philosopher's defiance.", 2000)
    )
    summarize_mock = AsyncMock(return_value=("A summary of the chapter.", 800))
    monkeypatch.setattr("reader.explain.explain", explain_mock)
    monkeypatch.setattr("reader.explain.summarize_chapter", summarize_mock)
    return explain_mock, summarize_mock


def _analysis(client, book_id, chapter_id):
    return client.post(
        "/explain/analysis",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
        },
    )


def test_analysis_returns_response_and_synthesis_label(authed_client, db_path, patched_analysis):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    resp = _analysis(authed_client, book_id, chapter_id)

    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "analysis"
    assert body["response"] == "The passage dramatises the philosopher's defiance."
    # Synthesis label is a product requirement, not optional copy.
    assert "not cited scholarship" in body["synthesis_label"].lower()


def test_analysis_requires_auth(client):
    resp = client.post(
        "/explain/analysis",
        json={"book_id": 1, "chapter_id": 1, "selected_text": "x", "char_offset": 0},
    )
    assert resp.status_code == 401


def test_first_analysis_generates_and_stores_summary(authed_client, db_path, patched_analysis):
    _explain_mock, summarize_mock = patched_analysis
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _analysis(authed_client, book_id, chapter_id)

    summarize_mock.assert_called_once()
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT summary FROM chapter_summaries WHERE chapter_id = ?", (chapter_id,)
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0][0] == "A summary of the chapter."


def test_subsequent_analysis_reuses_cached_summary(authed_client, db_path, patched_analysis):
    _explain_mock, summarize_mock = patched_analysis
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _analysis(authed_client, book_id, chapter_id)
    _analysis(authed_client, book_id, chapter_id)

    # Second request must not regenerate the summary.
    summarize_mock.assert_called_once()


def test_analysis_counts_summary_and_analysis_tokens(authed_client, db_path, patched_analysis):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _analysis(authed_client, book_id, chapter_id)  # 800 (summary) + 2000 (analysis)
    _analysis(authed_client, book_id, chapter_id)  # 2000 (analysis only)

    conn = sqlite3.connect(str(db_path))
    total = conn.execute("SELECT SUM(tokens_used) FROM token_usage").fetchone()[0]
    conn.close()
    assert total == 800 + 2000 + 2000


def test_analysis_logs_to_explanations_with_analysis_tier(authed_client, db_path, patched_analysis):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _analysis(authed_client, book_id, chapter_id)

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT tier FROM explanations").fetchall()
    conn.close()
    assert rows == [("analysis",)]


def test_analysis_blocks_when_over_budget(authed_client, db_path, patched_analysis):
    _explain_mock, summarize_mock = patched_analysis
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    from engine.budget import current_month
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO token_usage (month, tokens_used) VALUES (?, ?)",
        (current_month(), 1_000_000),
    )
    conn.commit()
    conn.close()

    resp = _analysis(authed_client, book_id, chapter_id)

    assert resp.status_code == 429
    summarize_mock.assert_not_called()
    _explain_mock.assert_not_called()


def test_analysis_context_includes_summary_and_metadata(authed_client, db_path, patched_analysis):
    explain_mock, _summarize_mock = patched_analysis
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _analysis(authed_client, book_id, chapter_id)

    tier, _selection, context_window = explain_mock.call_args.args
    assert tier == "analysis"
    assert context_window.title == "Apology"
    assert context_window.chapter_summary == "A summary of the chapter."


# ---------------------------------------------------------------------------
# POST /explain/deeper — Go Deeper multi-turn conversation (5-exchange cap)
# ---------------------------------------------------------------------------

@pytest.fixture
def patched_deeper(monkeypatch):
    explain_mock = AsyncMock(
        return_value=("Socrates ranks the soul's integrity above survival.", 1200)
    )
    summarize_mock = AsyncMock(return_value=("A summary of the chapter.", 800))
    monkeypatch.setattr("reader.explain.explain", explain_mock)
    monkeypatch.setattr("reader.explain.summarize_chapter", summarize_mock)
    return explain_mock, summarize_mock


def _deeper(client, book_id, chapter_id, history, thread_id=None):
    return client.post(
        "/explain/deeper",
        json={
            "book_id": book_id,
            "chapter_id": chapter_id,
            "selected_text": "the unexamined life",
            "char_offset": 0,
            "conversation_history": history,
            "thread_id": thread_id,
        },
    )


def test_deeper_returns_response_and_updated_history(authed_client, db_path, patched_deeper):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    resp = _deeper(
        authed_client,
        book_id,
        chapter_id,
        history=[{"role": "user", "content": "Why does Socrates accept death?"}],
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "deeper"
    assert body["response"] == "Socrates ranks the soul's integrity above survival."
    # The reply is appended to the thread so the client can send it back next turn.
    assert body["conversation_history"][-1] == {
        "role": "assistant",
        "content": "Socrates ranks the soul's integrity above survival.",
    }


def test_deeper_requires_auth(client):
    resp = client.post(
        "/explain/deeper",
        json={"book_id": 1, "chapter_id": 1, "selected_text": "x", "conversation_history": []},
    )
    assert resp.status_code == 401


def test_deeper_passes_full_history_to_engine(authed_client, db_path, patched_deeper):
    explain_mock, _summarize_mock = patched_deeper
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    history = [
        {"role": "user", "content": "Why accept death?"},
        {"role": "assistant", "content": "Principle over survival."},
        {"role": "user", "content": "Is that consistent?"},
    ]
    _deeper(authed_client, book_id, chapter_id, history)

    tier, _selection, _cw, sent_history = explain_mock.call_args.args
    assert tier == "deeper"
    assert sent_history == history


def test_deeper_increments_token_usage(authed_client, db_path, patched_deeper):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    # First exchange: 800 (summary) + 1200 (deeper).
    _deeper(authed_client, book_id, chapter_id,
            history=[{"role": "user", "content": "Why?"}])

    conn = sqlite3.connect(str(db_path))
    total = conn.execute("SELECT SUM(tokens_used) FROM token_usage").fetchone()[0]
    conn.close()
    assert total == 800 + 1200


def test_deeper_logs_thread_as_json(authed_client, db_path, patched_deeper):
    import json

    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _deeper(authed_client, book_id, chapter_id,
            history=[{"role": "user", "content": "Why accept death?"}])

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT tier, response FROM explanations").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0][0] == "deeper"
    thread = json.loads(rows[0][1])
    assert thread[0] == {"role": "user", "content": "Why accept death?"}
    assert thread[-1]["role"] == "assistant"


def test_deeper_appends_to_same_thread_row(authed_client, db_path, patched_deeper):
    import json

    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    r1 = _deeper(authed_client, book_id, chapter_id,
                 history=[{"role": "user", "content": "Why accept death?"}])
    thread_id = r1.json()["thread_id"]
    next_history = r1.json()["conversation_history"] + [
        {"role": "user", "content": "And the soul?"}
    ]
    _deeper(authed_client, book_id, chapter_id, next_history, thread_id=thread_id)

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT id, response FROM explanations WHERE tier = 'deeper'").fetchall()
    conn.close()
    # One thread, one row — the second exchange updates it in place.
    assert len(rows) == 1
    assert rows[0][0] == thread_id
    assert len(json.loads(rows[0][1])) == 4  # user, assistant, user, assistant


def test_deeper_blocks_when_over_budget(authed_client, db_path, patched_deeper):
    explain_mock, summarize_mock = patched_deeper
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    from engine.budget import current_month
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO token_usage (month, tokens_used) VALUES (?, ?)",
        (current_month(), 1_000_000),
    )
    conn.commit()
    conn.close()

    resp = _deeper(authed_client, book_id, chapter_id,
                   history=[{"role": "user", "content": "Why?"}])

    assert resp.status_code == 429
    explain_mock.assert_not_called()
    summarize_mock.assert_not_called()


def test_deeper_enforces_five_exchange_cap(authed_client, db_path, patched_deeper):
    explain_mock, _summarize_mock = patched_deeper
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    # Six reader turns in the history => the sixth exchange is over the cap.
    history = []
    for i in range(6):
        history.append({"role": "user", "content": f"Question {i}"})
        history.append({"role": "assistant", "content": f"Answer {i}"})

    resp = _deeper(authed_client, book_id, chapter_id, history)

    assert resp.status_code == 409
    explain_mock.assert_not_called()


def test_deeper_allows_fifth_exchange(authed_client, db_path, patched_deeper):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    # Five reader turns (the fifth being the newest) is exactly at the cap.
    history = []
    for i in range(4):
        history.append({"role": "user", "content": f"Question {i}"})
        history.append({"role": "assistant", "content": f"Answer {i}"})
    history.append({"role": "user", "content": "Fifth question"})

    resp = _deeper(authed_client, book_id, chapter_id, history)

    assert resp.status_code == 200
    assert resp.json()["exchanges_remaining"] == 0


def test_deeper_unknown_book_returns_404(authed_client, patched_deeper):
    resp = _deeper(authed_client, 9999, 1, history=[{"role": "user", "content": "x"}])
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# POST /explain/define — Merriam-Webster dictionary lookup (budget-exempt)
# ---------------------------------------------------------------------------

from engine.dictionary import DictionaryEntry


@pytest.fixture
def patched_define(monkeypatch):
    entry = DictionaryEntry(
        word="examined",
        part_of_speech="verb",
        pronunciation="ig-ˈza-mənd",
        definitions=["to inspect closely", "to test by an appropriate method"],
    )
    mock = AsyncMock(return_value=entry)
    monkeypatch.setattr("reader.explain.define", mock)
    return mock


def _define(client, book_id, chapter_id, word="examined"):
    return client.post(
        "/explain/define",
        json={"book_id": book_id, "chapter_id": chapter_id, "selected_text": word},
    )


def test_define_requires_auth(client):
    resp = client.post(
        "/explain/define",
        json={"book_id": 1, "chapter_id": 1, "selected_text": "x"},
    )
    assert resp.status_code == 401


def test_define_returns_definition_fields(authed_client, db_path, patched_define):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    resp = _define(authed_client, book_id, chapter_id)

    assert resp.status_code == 200
    body = resp.json()
    assert body["tier"] == "define"
    assert body["word"] == "examined"
    assert body["part_of_speech"] == "verb"
    assert body["pronunciation"] == "ig-ˈza-mənd"
    assert body["definitions"][0] == "to inspect closely"
    assert body["source"] == "merriam-webster"


def test_define_logs_to_explanations_with_define_tier_and_source(authed_client, db_path, patched_define):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _define(authed_client, book_id, chapter_id)

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT book_id, chapter_id, selected_text, tier, source FROM explanations"
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0] == (book_id, chapter_id, "examined", "define", "merriam-webster")


def test_define_does_not_charge_token_budget(authed_client, db_path, patched_define):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _define(authed_client, book_id, chapter_id)

    conn = sqlite3.connect(str(db_path))
    total = conn.execute("SELECT COALESCE(SUM(tokens_used), 0) FROM token_usage").fetchone()[0]
    conn.close()
    assert total == 0


def test_define_works_even_when_over_budget(authed_client, db_path, patched_define):
    # Define is budget-exempt: a maxed-out month must not block a dictionary lookup.
    from engine.budget import current_month
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO token_usage (month, tokens_used) VALUES (?, ?)",
        (current_month(), 1_000_000),
    )
    conn.commit()
    conn.close()

    resp = _define(authed_client, book_id, chapter_id)

    assert resp.status_code == 200


def test_define_passes_word_and_api_key_to_lookup(authed_client, db_path, patched_define):
    book_id = _import_book(authed_client)
    chapter_id = _first_chapter_id(db_path, book_id)

    _define(authed_client, book_id, chapter_id, word="virtue")

    word, _api_key = patched_define.call_args.args
    assert word == "virtue"


def test_define_unknown_book_returns_404(authed_client, patched_define):
    resp = _define(authed_client, 9999, 1)
    assert resp.status_code == 404
    patched_define.assert_not_called()
