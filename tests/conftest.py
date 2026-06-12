import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def settings_env(db_path, monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE", "test-passphrase")
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("BOOKS_DIR", str(db_path.parent / "books"))


@pytest.fixture
def client(settings_env):
    from main import app
    with TestClient(app) as c:
        yield c
