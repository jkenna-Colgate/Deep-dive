"""PWA layer: manifest, service worker, and app icons.

Icons are generated at runtime from the stdlib (zlib) so no binary blobs are
committed — a small two-tone "book" mark on the dark reading theme.
"""

import struct
import zlib

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

router = APIRouter(tags=["pwa"])

_THEME_COLOR = "#0d0d0d"
_ICON_SIZES = (192, 512)

_MANIFEST = {
    "name": "Reading Companion",
    "short_name": "Reading",
    "display": "standalone",
    "orientation": "any",
    "start_url": "/",
    "scope": "/",
    "background_color": _THEME_COLOR,
    "theme_color": _THEME_COLOR,
    "icons": [
        {
            "src": f"/icons/icon-{size}.png",
            "sizes": f"{size}x{size}",
            "type": "image/png",
            "purpose": "any maskable",
        }
        for size in _ICON_SIZES
    ],
}

# Theme colours, mirroring the dark reader surface in reader/reading.py.
_BG = (13, 13, 13)        # #0d0d0d — app background
_PAGE = (230, 221, 202)   # #e6ddca — cream "page"
_SPINE = (106, 100, 86)   # #6a6456 — accent "spine"


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def png_bytes(size: int) -> bytes:
    """A square RGB PNG of the app icon at the given pixel size."""
    lo, hi = int(size * 0.28), int(size * 0.72)
    mid = size // 2
    half_spine = max(1, size // 64)

    raw = bytearray()
    for y in range(size):
        raw.append(0)  # filter type 0 (none) per scanline
        in_page_y = lo <= y < hi
        for x in range(size):
            if in_page_y and lo <= x < hi:
                px = _SPINE if abs(x - mid) <= half_spine else _PAGE
            else:
                px = _BG
            raw += bytes(px)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB
    idat = zlib.compress(bytes(raw), 9)
    return sig + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


# These three routes are intentionally public (no require_session): Safari
# fetches the manifest, icons, and service worker before/independently of the
# session cookie, and none of them expose protected data.
@router.get("/manifest.json")
def manifest() -> JSONResponse:
    return JSONResponse(_MANIFEST, media_type="application/manifest+json")


_icon_cache: dict[int, bytes] = {}


@router.get("/icons/icon-{size}.png")
def icon(size: int) -> Response:
    from fastapi import HTTPException

    if size not in _ICON_SIZES:
        raise HTTPException(status_code=404, detail="No icon of that size")
    if size not in _icon_cache:
        _icon_cache[size] = png_bytes(size)
    return Response(_icon_cache[size], media_type="image/png")


# Minimal service worker: its sole job is to satisfy the installability
# criterion. It deliberately does NOT cache responses — explanations require a
# live Anthropic call, so there is no useful offline mode to support.
_SERVICE_WORKER = """\
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
// No fetch handler: requests go straight to the network. Offline support is
// intentionally out of scope (the reader needs the API to be useful).
"""


@router.get("/sw.js")
def service_worker() -> Response:
    return Response(_SERVICE_WORKER, media_type="text/javascript")
