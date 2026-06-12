import pytest
from config import Settings


def test_raises_when_passphrase_missing(monkeypatch):
    monkeypatch.delenv("APP_PASSPHRASE", raising=False)
    with pytest.raises(ValueError, match="APP_PASSPHRASE"):
        Settings.from_env()


def test_loads_passphrase_from_env(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE", "hunter2")
    assert Settings.from_env().app_passphrase == "hunter2"


def test_default_db_path(monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE", "x")
    monkeypatch.delenv("DB_PATH", raising=False)
    assert Settings.from_env().db_path == "data/reading_companion.db"


def test_overrides_db_path(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_PASSPHRASE", "x")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "custom.db"))
    assert Settings.from_env().db_path == str(tmp_path / "custom.db")


def test_startup_fails_when_passphrase_missing(monkeypatch):
    monkeypatch.delenv("APP_PASSPHRASE", raising=False)
    from fastapi.testclient import TestClient
    from main import app
    with pytest.raises(ValueError, match="APP_PASSPHRASE"):
        with TestClient(app):
            pass
