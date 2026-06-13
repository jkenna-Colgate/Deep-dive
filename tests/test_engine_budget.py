import pytest

from database import init_db, get_db
from engine import budget


@pytest.fixture
def conn_path(tmp_path):
    db = str(tmp_path / "budget.db")
    init_db(db)
    return db


def test_tokens_used_is_zero_for_fresh_month(conn_path):
    with get_db(conn_path) as conn:
        assert budget.tokens_used(conn, month="2026-06") == 0


def test_record_usage_accumulates_within_a_month(conn_path):
    with get_db(conn_path) as conn:
        budget.record_usage(conn, 100, month="2026-06")
        budget.record_usage(conn, 250, month="2026-06")

    with get_db(conn_path) as conn:
        assert budget.tokens_used(conn, month="2026-06") == 350


def test_usage_is_tracked_per_month(conn_path):
    with get_db(conn_path) as conn:
        budget.record_usage(conn, 100, month="2026-06")
        budget.record_usage(conn, 5, month="2026-07")

    with get_db(conn_path) as conn:
        assert budget.tokens_used(conn, month="2026-06") == 100
        assert budget.tokens_used(conn, month="2026-07") == 5


def test_is_over_budget_true_at_or_above_cap(conn_path):
    with get_db(conn_path) as conn:
        budget.record_usage(conn, 1_000_000, month="2026-06")

    with get_db(conn_path) as conn:
        assert budget.is_over_budget(conn, cap=1_000_000, month="2026-06") is True
        assert budget.is_over_budget(conn, cap=2_000_000, month="2026-06") is False
