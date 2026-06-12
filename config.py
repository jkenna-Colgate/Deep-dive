import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    app_passphrase: str
    db_path: str = "data/reading_companion.db"
    books_dir: str = "data/books"
    anthropic_api_key: str = ""
    mw_api_key: str = ""
    monthly_token_cap: int = 1_000_000

    @classmethod
    def from_env(cls) -> "Settings":
        passphrase = os.environ.get("APP_PASSPHRASE", "").strip()
        if not passphrase:
            raise ValueError("APP_PASSPHRASE environment variable is required")
        return cls(
            app_passphrase=passphrase,
            db_path=os.environ.get("DB_PATH", "data/reading_companion.db"),
            books_dir=os.environ.get("BOOKS_DIR", "data/books"),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
            mw_api_key=os.environ.get("MW_DICTIONARY_KEY", ""),
            monthly_token_cap=int(os.environ.get("MONTHLY_TOKEN_CAP", "1000000")),
        )
