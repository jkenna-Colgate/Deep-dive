import bcrypt
import pytest
from fastapi.testclient import TestClient

VALID_PASSPHRASE = "test-passphrase"
_HASH = bcrypt.hashpw(VALID_PASSPHRASE.encode(), bcrypt.gensalt(rounds=4)).decode()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def settings_env(db_path, monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("BOOKS_DIR", str(db_path.parent / "books"))


@pytest.fixture
def client(settings_env):
    from main import app
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture
def secure_client(db_path, monkeypatch):
    monkeypatch.setenv("APP_PASSPHRASE_HASH", _HASH)
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("BOOKS_DIR", str(db_path.parent / "books"))
    monkeypatch.setenv("COOKIE_SECURE", "true")
    from main import app
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture
def authed_client(client):
    client.post("/auth/login", data={"passphrase": VALID_PASSPHRASE})
    return client
