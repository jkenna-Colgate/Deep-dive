import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    passphrase_hash: str
    db_path: str = "data/reading_companion.db"
    books_dir: str = "data/books"
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    llm_provider: str = "anthropic"
    llm_model: str = ""
    mw_api_key: str = ""
    monthly_token_cap: int = 1_000_000
    cookie_secure: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        passphrase_hash = os.environ.get("APP_PASSPHRASE_HASH", "").strip()
        if not passphrase_hash:
            raise ValueError("APP_PASSPHRASE_HASH environment variable is required")
        return cls(
            passphrase_hash=passphrase_hash,
            db_path=os.environ.get("DB_PATH", "data/reading_companion.db"),
            books_dir=os.environ.get("BOOKS_DIR", "data/books"),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
            llm_provider=os.environ.get("LLM_PROVIDER", "anthropic"),
            llm_model=os.environ.get("LLM_MODEL", ""),
            mw_api_key=os.environ.get("MW_DICTIONARY_KEY", ""),
            monthly_token_cap=int(os.environ.get("MONTHLY_TOKEN_CAP", "1000000")),
            cookie_secure=os.environ.get("COOKIE_SECURE", "").strip().lower()
            in ("1", "true", "yes", "on"),
        )
