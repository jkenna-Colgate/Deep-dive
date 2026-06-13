import io
import zipfile


# ---------------------------------------------------------------------------
# Minimal EPUB fixture builder (mirrors the other route/ingestion tests)
# ---------------------------------------------------------------------------

def make_epub_bytes(title="Test Book", author="Test Author", year="1900", chapters=None):
    if chapters is None:
        chapters = [("Chapter One", "<p>First chapter content.</p>")]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        mi = zipfile.ZipInfo("mimetype")
        mi.compress_type = zipfile.ZIP_STORED
        zf.writestr(mi, "application/epub+zip")

        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            "  <rootfiles>"
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "  </rootfiles>"
            "</container>",
        )

        manifest_items = []
        spine_items = []
        for i, (ch_title, ch_body) in enumerate(chapters):
            item_id = f"ch{i + 1}"
            filename = f"chapter{i + 1}.xhtml"
            zf.writestr(
                f"OEBPS/{filename}",
                f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<html xmlns="http://www.w3.org/1999/xhtml">'
                f"<head><title>{ch_title}</title></head>"
                f"<body><h1>{ch_title}</h1>{ch_body}</body>"
                f"</html>",
            )
            manifest_items.append(
                f'<item id="{item_id}" href="{filename}" media-type="application/xhtml+xml"/>'
            )
            spine_items.append(f'<itemref idref="{item_id}"/>')

        opf = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="uid">'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"'
            '             xmlns:opf="http://www.idpf.org/2007/opf">'
            f"    <dc:title>{title}</dc:title>"
            f'    <dc:creator opf:role="aut">{author}</dc:creator>'
            f"    <dc:date>{year}-01-01</dc:date>"
            '    <dc:identifier id="uid">test-epub-001</dc:identifier>'
            "    <dc:language>en</dc:language>"
            "  </metadata>"
            "  <manifest>" + "".join(manifest_items) + "  </manifest>"
            "  <spine>" + "".join(spine_items) + "  </spine>"
            "</package>"
        )
        zf.writestr("OEBPS/content.opf", opf)

    buf.seek(0)
    return buf.read()


def _import_book(authed_client, **kwargs):
    epub_bytes = make_epub_bytes(**kwargs)
    resp = authed_client.post(
        "/library/import",
        files={"file": ("book.epub", epub_bytes, "application/epub+zip")},
    )
    return resp.json()["book_id"]


# ---------------------------------------------------------------------------
# GET /read/{book_id}/{chapter_index} — chapter rendering
# ---------------------------------------------------------------------------

def test_read_chapter_renders_content(authed_client):
    book_id = _import_book(
        authed_client,
        chapters=[("Book I", "<p>The unmistakable opening line.</p>")],
    )

    resp = authed_client.get(f"/read/{book_id}/0")

    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "The unmistakable opening line." in resp.text


def test_read_chapter_requires_auth(client):
    resp = client.get("/read/1/0")
    assert resp.status_code == 401


def test_read_chapter_out_of_range_returns_404(authed_client):
    book_id = _import_book(authed_client, chapters=[("Only", "<p>One.</p>")])
    resp = authed_client.get(f"/read/{book_id}/5")
    assert resp.status_code == 404


def test_read_missing_book_returns_404(authed_client):
    resp = authed_client.get("/read/9999/0")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Chapter navigation (prev/next)
# ---------------------------------------------------------------------------

def test_first_chapter_has_next_but_no_prev(authed_client):
    book_id = _import_book(
        authed_client,
        chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>"), ("III", "<p>c</p>")],
    )
    html = authed_client.get(f"/read/{book_id}/0").text

    assert f'rel="next" href="/read/{book_id}/1"' in html
    assert 'rel="prev"' not in html


def test_last_chapter_has_prev_but_no_next(authed_client):
    book_id = _import_book(
        authed_client,
        chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>"), ("III", "<p>c</p>")],
    )
    html = authed_client.get(f"/read/{book_id}/2").text

    assert f'rel="prev" href="/read/{book_id}/1"' in html
    assert 'rel="next"' not in html


# ---------------------------------------------------------------------------
# Table of contents
# ---------------------------------------------------------------------------

def test_toc_lists_all_chapters_as_links(authed_client):
    book_id = _import_book(
        authed_client,
        chapters=[("Alpha", "<p>a</p>"), ("Beta", "<p>b</p>")],
    )
    html = authed_client.get(f"/read/{book_id}/0").text

    assert f'href="/read/{book_id}/0"' in html
    assert f'href="/read/{book_id}/1"' in html
    assert "Alpha" in html
    assert "Beta" in html


# ---------------------------------------------------------------------------
# Position persistence
# ---------------------------------------------------------------------------

def _chapter_ids(authed_client, book_id):
    return [c["id"] for c in authed_client.get(f"/library/{book_id}").json()["chapters"]]


def test_save_position_upserts(authed_client, db_path):
    import sqlite3

    book_id = _import_book(
        authed_client, chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>")]
    )
    ch_ids = _chapter_ids(authed_client, book_id)

    r1 = authed_client.patch(
        f"/read/{book_id}/position",
        json={"chapter_id": ch_ids[1], "scroll_pct": 0.42},
    )
    assert r1.status_code == 204

    # Upsert: a second save overwrites rather than inserting a new row.
    authed_client.patch(
        f"/read/{book_id}/position",
        json={"chapter_id": ch_ids[1], "scroll_pct": 0.75},
    )

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT chapter_id, scroll_pct FROM reading_positions WHERE book_id = ?",
        (book_id,),
    ).fetchall()
    conn.close()

    assert len(rows) == 1
    assert rows[0][0] == ch_ids[1]
    assert abs(rows[0][1] - 0.75) < 1e-6


def test_save_position_requires_auth(client):
    resp = client.patch("/read/1/position", json={"chapter_id": 1, "scroll_pct": 0.1})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Resume — GET /read/{book_id}
# ---------------------------------------------------------------------------

def test_open_book_with_no_position_redirects_to_first_chapter(authed_client):
    book_id = _import_book(
        authed_client, chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>")]
    )
    resp = authed_client.get(f"/read/{book_id}", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/read/{book_id}/0"


def test_open_book_resumes_saved_chapter(authed_client):
    book_id = _import_book(
        authed_client, chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>")]
    )
    ch_ids = _chapter_ids(authed_client, book_id)
    authed_client.patch(
        f"/read/{book_id}/position",
        json={"chapter_id": ch_ids[1], "scroll_pct": 0.3},
    )

    resp = authed_client.get(f"/read/{book_id}", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/read/{book_id}/1"


def test_saved_scroll_embedded_only_on_saved_chapter(authed_client):
    book_id = _import_book(
        authed_client, chapters=[("I", "<p>a</p>"), ("II", "<p>b</p>")]
    )
    ch_ids = _chapter_ids(authed_client, book_id)
    authed_client.patch(
        f"/read/{book_id}/position",
        json={"chapter_id": ch_ids[1], "scroll_pct": 0.66},
    )

    on_saved = authed_client.get(f"/read/{book_id}/1").text
    on_other = authed_client.get(f"/read/{book_id}/0").text

    assert "0.66" in on_saved
    assert "SAVED_SCROLL_PCT = 0.0" in on_other
