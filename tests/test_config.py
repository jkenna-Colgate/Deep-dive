import bcrypt
import pytest
from config import Settings

_HASH = bcrypt.hashpw(b"hunter2", bcrypt.gensalt(rounds=4)).decode()


def test_raises_when_passphrase_missing(monkeypatch):
    monkeypatch.delenv("APP_PASSPHRASE_HASH", raising=False)
    with pytest.raises(ValueError, match="APP_PASSPHRASE_HASH"):
        Settings.from_env()


def test_loads_passphrase_hash_from_env(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    assert Settings.from_env().passphrase_hash == _HASH


def test_default_db_path(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.delenv("DB_PATH", raising=False)
    assert Settings.from_env().db_path == "data/reading_companion.db"


def test_overrides_db_path(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "custom.db"))
    assert Settings.from_env().db_path == str(tmp_path / "custom.db")


def test_cookie_secure_defaults_false(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    assert Settings.from_env().cookie_secure is False


def test_cookie_secure_true_from_env(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    assert Settings.from_env().cookie_secure is True


def test_startup_fails_when_passphrase_missing(monkeypatch):
    monkeypatch.delenv("APP_PASSPHRASE_HASH", raising=False)
    from fastapi.testclient import TestClient
    from main import app
    with pytest.raises(ValueError, match="APP_PASSPHRASE_HASH"):
        with TestClient(app):
            pass
