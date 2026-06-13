from tests.conftest import VALID_PASSPHRASE


def test_login_page_returns_html(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_login_correct_passphrase_redirects_and_sets_cookie(client):
    response = client.post(
        "/auth/login",
        data={"passphrase": VALID_PASSPHRASE},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert "session_token" in response.cookies


def test_login_wrong_passphrase_returns_401_no_cookie(client):
    response = client.post(
        "/auth/login",
        data={"passphrase": "wrong-passphrase"},
        follow_redirects=False,
    )
    assert response.status_code == 401
    assert "session_token" not in response.cookies


def test_protected_route_without_cookie_returns_401(client):
    response = client.get("/")
    assert response.status_code == 401


def test_protected_route_with_valid_cookie_returns_200(authed_client):
    response = authed_client.get("/")
    assert response.status_code == 200


def test_logout_clears_session_and_cookie(authed_client, db_path):
    import sqlite3

    # precondition: the authed_client login created exactly one session row
    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
    conn.close()

    response = authed_client.post("/auth/logout", follow_redirects=False)

    # 303 redirect to the login page
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    # response instructs the browser to delete the cookie
    set_cookie = response.headers.get("set-cookie", "").lower()
    assert "session_token=" in set_cookie
    assert "max-age=0" in set_cookie or "expires=" in set_cookie

    # session row is physically removed from the DB
    conn = sqlite3.connect(str(db_path))
    assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    conn.close()

    # and the now-deleted session no longer authenticates
    assert authed_client.get("/").status_code == 401


def test_session_token_stored_in_db(client, db_path):
    import sqlite3
    client.post("/auth/login", data={"passphrase": VALID_PASSPHRASE})
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT token FROM sessions").fetchall()
    conn.close()
    assert len(rows) == 1
    assert len(rows[0][0]) > 0


def test_login_cookie_not_secure_in_dev(client):
    response = client.post(
        "/auth/login",
        data={"passphrase": VALID_PASSPHRASE},
        follow_redirects=False,
    )
    set_cookie = response.headers.get("set-cookie", "")
    assert "secure" not in set_cookie.lower()


def test_login_cookie_secure_in_production(secure_client):
    response = secure_client.post(
        "/auth/login",
        data={"passphrase": VALID_PASSPHRASE},
        follow_redirects=False,
    )
    set_cookie = response.headers.get("set-cookie", "")
    assert "secure" in set_cookie.lower()


def test_login_cookie_is_httponly(client):
    response = client.post(
        "/auth/login",
        data={"passphrase": VALID_PASSPHRASE},
        follow_redirects=False,
    )
    set_cookie = response.headers.get("set-cookie", "")
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()
