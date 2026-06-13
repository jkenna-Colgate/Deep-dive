"""Unit tests for the URL-fetch ingestion adapter.

The adapter downloads an EPUB from an https URL and writes it to a destination
path, feeding the same parse pipeline as the file-upload adapter. The sole HTTP
boundary (``_get``) is mocked here — no real network access.
"""

import httpx
import pytest

from ingestion.fetch import (
    FetchError,
    download_epub,
    validate_epub_url,
)


# ---------------------------------------------------------------------------
# validate_epub_url — pure, no network
# ---------------------------------------------------------------------------

def test_validate_accepts_https_epub_url():
    # Should not raise.
    validate_epub_url("https://example.com/books/pg1342.epub")


def test_validate_rejects_http_url():
    with pytest.raises(FetchError):
        validate_epub_url("http://example.com/book.epub")


def test_validate_rejects_non_epub_url():
    with pytest.raises(FetchError):
        validate_epub_url("https://example.com/book.pdf")


def test_validate_rejects_non_http_scheme():
    with pytest.raises(FetchError):
        validate_epub_url("ftp://example.com/book.epub")


# ---------------------------------------------------------------------------
# download_epub — HTTP boundary mocked
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, content=b"epub-bytes", content_type="application/epub+zip"):
        self.content = content
        self.headers = {"content-type": content_type}

    def raise_for_status(self):
        pass


def test_download_writes_file(monkeypatch, tmp_path):
    async def fake_get(url, timeout):
        return _FakeResponse(content=b"the-epub-bytes")

    monkeypatch.setattr("ingestion.fetch._get", fake_get)
    dest = tmp_path / "out.epub"

    import asyncio
    asyncio.run(download_epub("https://example.com/book.epub", str(dest)))

    assert dest.read_bytes() == b"the-epub-bytes"


def test_download_rejects_http(monkeypatch, tmp_path):
    import asyncio
    with pytest.raises(FetchError):
        asyncio.run(download_epub("http://example.com/book.epub", str(tmp_path / "x.epub")))


def test_download_rejects_non_epub_content_type(monkeypatch, tmp_path):
    async def fake_get(url, timeout):
        return _FakeResponse(content=b"<html>nope</html>", content_type="text/html")

    monkeypatch.setattr("ingestion.fetch._get", fake_get)
    dest = tmp_path / "out.epub"

    import asyncio
    with pytest.raises(FetchError):
        asyncio.run(download_epub("https://example.com/book.epub", str(dest)))
    assert not dest.exists(), "must not write a corrupt/non-epub file"


def test_download_timeout_raises_fetcherror(monkeypatch, tmp_path):
    async def fake_get(url, timeout):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr("ingestion.fetch._get", fake_get)
    dest = tmp_path / "out.epub"

    import asyncio
    with pytest.raises(FetchError):
        asyncio.run(download_epub("https://example.com/book.epub", str(dest)))
    assert not dest.exists()
