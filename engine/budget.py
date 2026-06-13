"""Monthly token budget tracking.

The cap guards against a leaked passphrase running up Anthropic costs. Usage is
accumulated per calendar month (YYYY-MM) in the ``token_usage`` table and resets
naturally when the month rolls over (a new row). The Define tier (Merriam-Webster)
is exempt and never calls ``record_usage``.
"""

from datetime import datetime, timezone
from typing import Optional


def current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def tokens_used(conn, month: Optional[str] = None) -> int:
    month = month or current_month()
    row = conn.execute(
        "SELECT tokens_used FROM token_usage WHERE month = ?", (month,)
    ).fetchone()
    return row[0] if row else 0


def is_over_budget(conn, cap: int, month: Optional[str] = None) -> bool:
    """True once the month's accumulated usage has reached or exceeded the cap.

    Checked before each Anthropic call: a new request's token cost can't be known
    in advance, so the budget is enforced as a hard gate on prior usage.
    """
    return tokens_used(conn, month) >= cap


def record_usage(conn, tokens: int, month: Optional[str] = None) -> None:
    month = month or current_month()
    conn.execute(
        "INSERT INTO token_usage (month, tokens_used) VALUES (?, ?) "
        "ON CONFLICT(month) DO UPDATE SET "
        "tokens_used = tokens_used + excluded.tokens_used",
        (month, tokens),
    )
