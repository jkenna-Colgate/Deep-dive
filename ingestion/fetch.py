"""URL-fetch ingestion adapter.

A second source for the EPUB pipeline: download a book directly from an https
URL and write it to disk, where ``parse_epub`` then takes over exactly as it does
for an uploaded file. This is a drop-in adapter — the engine and reader layers
are untouched.

Security posture (per issue #9):
- https scheme only; http and other schemes are rejected before any request.
- URL must end in ``.epub``.
- Redirects are NOT followed (httpx default), so a redirect to non-EPUB content
  cannot smuggle a different payload.
- A download timeout bounds slow/malicious hosts.
- The response content-type is checked; non-EPUB bodies are rejected rather than
  silently stored as a corrupt file.

``_get`` is the sole HTTP boundary and is mocked in tests.
"""

import os
from urllib.parse import urlparse

import httpx

DOWNLOAD_TIMEOUT = 30.0

# Content-types we accept as an EPUB body. Many static hosts serve EPUBs as a
# generic octet-stream or zip, so those pass too; an obvious mismatch (e.g.
# text/html from a redirect/error page) is rejected.
_ACCEPTED_CONTENT_TYPES = (
    "application/epub+zip",
    "application/epub",
    "application/octet-stream",
    "application/zip",
)


class FetchError(Exception):
    """Raised for any URL-fetch failure: bad URL, network error, or bad content."""


def validate_epub_url(url: str) -> None:
    """Reject anything but an https URL ending in ``.epub``. Raises ``FetchError``."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise FetchError("Only https URLs are supported")
    if not parsed.path.lower().endswith(".epub"):
        raise FetchError("URL must point to a .epub file")


async def _get(url: str, timeout: float) -> httpx.Response:
    """Fetch a URL without following redirects. The sole HTTP boundary."""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        return await client.get(url)


async def download_epub(url: str, dest: str, timeout: float = DOWNLOAD_TIMEOUT) -> str:
    """Download an EPUB from ``url`` to ``dest``. Raises ``FetchError`` on any failure.

    Nothing is written to ``dest`` unless the download succeeds and the body looks
    like an EPUB — so a failure never leaves a corrupt file behind.
    """
    validate_epub_url(url)

    try:
        resp = await _get(url, timeout)
        resp.raise_for_status()
    except httpx.TimeoutException as exc:
        raise FetchError(f"Download timed out after {timeout:g}s") from exc
    except httpx.HTTPError as exc:
        raise FetchError(f"Failed to download EPUB: {exc}") from exc

    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type and content_type not in _ACCEPTED_CONTENT_TYPES:
        raise FetchError(f"URL did not return an EPUB (content-type: {content_type})")

    with open(dest, "wb") as fh:
        fh.write(resp.content)
    return dest
