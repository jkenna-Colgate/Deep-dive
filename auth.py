import secrets
import bcrypt
from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from database import get_db

router = APIRouter()

_LOGIN_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reading Companion — Login</title>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0d0d0d; color: #e0e0e0; font-family: Georgia, serif;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh;
  }
  form {
    display: flex; flex-direction: column; gap: 1rem;
    width: min(320px, 90vw);
  }
  h1 { font-size: 1.25rem; font-weight: normal; text-align: center; color: #ccc; }
  input[type=password] {
    background: #1a1a1a; border: 1px solid #333; color: #e0e0e0;
    padding: 0.65rem 0.75rem; border-radius: 4px; font-size: 1rem; width: 100%;
  }
  input[type=password]:focus { outline: none; border-color: #666; }
  button {
    background: #2a2a2a; border: 1px solid #444; color: #e0e0e0;
    padding: 0.65rem; border-radius: 4px; font-size: 1rem; cursor: pointer;
  }
  button:hover { background: #333; }
</style>
</head>
<body>
<form method="post" action="/auth/login">
  <h1>Reading Companion</h1>
  <input type="password" name="passphrase" placeholder="Passphrase" autofocus autocomplete="current-password">
  <button type="submit">Enter</button>
</form>
</body>
</html>"""


@router.get("/login", response_class=HTMLResponse)
def login_page():
    return HTMLResponse(_LOGIN_HTML)


@router.post("/auth/login")
async def login(
    request: Request,
    response: Response,
    passphrase: str = Form(...),
):
    settings = request.app.state.settings
    if not bcrypt.checkpw(passphrase.encode(), settings.passphrase_hash.encode()):
        raise HTTPException(status_code=401, detail="Invalid passphrase")

    token = secrets.token_urlsafe(32)
    db_path = settings.db_path
    with get_db(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (token) VALUES (?)", (token,)
        )

    redirect = RedirectResponse(url="/", status_code=303)
    redirect.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=365 * 24 * 3600,
    )
    return redirect


@router.post("/auth/logout")
async def logout(request: Request, session_token: str = Cookie(default=None)):
    settings = request.app.state.settings
    if session_token:
        with get_db(settings.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (session_token,))

    redirect = RedirectResponse(url="/login", status_code=303)
    redirect.delete_cookie(key="session_token")
    return redirect


async def require_session(
    request: Request,
    session_token: str = Cookie(default=None),
) -> str:
    if not session_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    settings = request.app.state.settings
    with get_db(settings.db_path) as conn:
        row = conn.execute(
            "SELECT token FROM sessions WHERE token = ?", (session_token,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return session_token
