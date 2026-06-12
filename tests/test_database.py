import sqlite3
import pytest
from database import init_db

REQUIRED_TABLES = {
    "books", "chapters", "reading_positions", "chapter_summaries",
    "explanations", "sessions", "token_usage",
}


def tables_in(db_path: str) -> set:
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    conn.close()
    return {row[0] for row in rows}


def test_init_db_creates_all_seven_tables(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(str(db_path))
    assert tables_in(str(db_path)) == REQUIRED_TABLES


def test_init_db_is_idempotent(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(str(db_path))
    init_db(str(db_path))
    assert tables_in(str(db_path)) == REQUIRED_TABLES


def test_init_db_creates_parent_directory(tmp_path):
    db_path = tmp_path / "nested" / "dir" / "test.db"
    init_db(str(db_path))
    assert db_path.exists()
