from reader.pwa import png_bytes

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Icon generation (pure stdlib PNG encoder)
# ---------------------------------------------------------------------------

def test_png_bytes_has_png_signature():
    data = png_bytes(192)
    assert data[:8] == _PNG_SIGNATURE


def test_png_bytes_encodes_requested_dimensions():
    import struct

    data = png_bytes(512)
    # IHDR data starts after signature(8) + length(4) + "IHDR"(4) = byte 16.
    width, height = struct.unpack(">II", data[16:24])
    assert width == 512
    assert height == 512


# ---------------------------------------------------------------------------
# Manifest — public, standalone, dark theme, icons
# ---------------------------------------------------------------------------

def test_manifest_is_public_and_standalone(client):
    # No login: the manifest must be reachable so Safari can install the app.
    resp = client.get("/manifest.json")
    assert resp.status_code == 200
    assert "application/manifest+json" in resp.headers["content-type"]
    data = resp.json()
    assert data["display"] == "standalone"
    assert data["name"]
    assert data["short_name"]


def test_manifest_theme_matches_dark_reader(client):
    data = client.get("/manifest.json").json()
    assert data["background_color"] == "#0d0d0d"
    assert data["theme_color"] == "#0d0d0d"


def test_manifest_declares_required_icon_sizes(client):
    icons = client.get("/manifest.json").json()["icons"]
    sizes = {i["sizes"] for i in icons}
    assert "192x192" in sizes
    assert "512x512" in sizes
    for icon in icons:
        assert icon["type"] == "image/png"
        assert icon["src"].startswith("/")


# ---------------------------------------------------------------------------
# Icon route — public PNG matching the manifest
# ---------------------------------------------------------------------------

def test_icon_route_serves_png(client):
    resp = client.get("/icons/icon-192.png")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content[:8] == _PNG_SIGNATURE


def test_icon_route_rejects_unlisted_size(client):
    resp = client.get("/icons/icon-77.png")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Service worker — public, install-only, no API caching
# ---------------------------------------------------------------------------

def test_service_worker_served_as_javascript(client):
    resp = client.get("/sw.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]


def test_service_worker_handles_install_without_caching_api(client):
    body = client.get("/sw.js").text
    assert "install" in body
    # No offline caching of Anthropic-backed explanations (they need the API).
    assert "caches.open" not in body
    assert "/explain" not in body


# ---------------------------------------------------------------------------
# Reader page wiring — manifest link, Apple meta tags, SW registration
# ---------------------------------------------------------------------------

def _read_first_chapter(authed_client):
    from tests.test_reader_routes import _import_book

    book_id = _import_book(authed_client, chapters=[("I", "<p>x</p>")])
    return authed_client.get(f"/read/{book_id}/0").text


def test_reader_page_links_manifest_and_apple_meta(authed_client):
    html = _read_first_chapter(authed_client)
    assert '<link rel="manifest" href="/manifest.json">' in html
    assert '<meta name="apple-mobile-web-app-capable" content="yes">' in html
    assert 'apple-mobile-web-app-status-bar-style' in html
    assert '<link rel="apple-touch-icon" href="/icons/icon-192.png">' in html
    assert '<meta name="theme-color" content="#0d0d0d">' in html


def test_reader_page_registers_service_worker(authed_client):
    html = _read_first_chapter(authed_client)
    assert "navigator.serviceWorker.register('/sw.js')" in html
