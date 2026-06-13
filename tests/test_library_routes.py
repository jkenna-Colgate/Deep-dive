import io
import zipfile


# ---------------------------------------------------------------------------
# Shared EPUB fixture (minimal, no external files needed)
# ---------------------------------------------------------------------------

def make_epub_bytes(
    title="Test Book",
    author="Test Author",
    year="1900",
    chapters=None,
):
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
            "  <manifest>"
            + "".join(manifest_items)
            + "  </manifest>"
            "  <spine>"
            + "".join(spine_items)
            + "  </spine>"
            "</package>"
        )
        zf.writestr("OEBPS/content.opf", opf)

    buf.seek(0)
    return buf.read()


# ---------------------------------------------------------------------------
# POST /library/import
# ---------------------------------------------------------------------------

def test_import_epub_returns_201_with_book_id(authed_client):
    epub_bytes = make_epub_bytes(title="Meditations")
    response = authed_client.post(
        "/library/import",
        files={"file": ("meditations.epub", epub_bytes, "application/epub+zip")},
    )
    assert response.status_code == 201
    data = response.json()
    assert "book_id" in data
    assert data["title"] == "Meditations"


def test_import_epub_creates_db_rows(authed_client, db_path):
    import sqlite3
    epub_bytes = make_epub_bytes(
        title="The Republic",
        author="Plato",
        year="380",
        chapters=[("Book I", "<p>A.</p>"), ("Book II", "<p>B.</p>")],
    )
    authed_client.post(
        "/library/import",
        files={"file": ("republic.epub", epub_bytes, "application/epub+zip")},
    )

    conn = sqlite3.connect(str(db_path))
    books = conn.execute("SELECT title, author, year FROM books").fetchall()
    chapters = conn.execute("SELECT idx FROM chapters ORDER BY idx").fetchall()
    conn.close()

    assert len(books) == 1
    assert books[0] == ("The Republic", "Plato", "380")
    assert len(chapters) == 2
    assert chapters[0][0] == 0
    assert chapters[1][0] == 1


def test_import_saves_file_to_books_dir(authed_client, db_path, tmp_path):
    import sqlite3, os
    epub_bytes = make_epub_bytes()
    authed_client.post(
        "/library/import",
        files={"file": ("test.epub", epub_bytes, "application/epub+zip")},
    )

    conn = sqlite3.connect(str(db_path))
    (file_path,) = conn.execute("SELECT file_path FROM books").fetchone()
    conn.close()

    assert os.path.isfile(file_path), "EPUB must be saved to books_dir, not a temp path"
    # books_dir is tmp_path/books per conftest settings_env
    assert "books" in file_path


def test_import_non_epub_returns_400(authed_client):
    response = authed_client.post(
        "/library/import",
        files={"file": ("document.pdf", b"%PDF-1.4 ...", "application/pdf")},
    )
    assert response.status_code == 400


def test_import_requires_auth(client):
    epub_bytes = make_epub_bytes()
    response = client.post(
        "/library/import",
        files={"file": ("book.epub", epub_bytes, "application/epub+zip")},
    )
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# POST /library/import-url
# ---------------------------------------------------------------------------

def test_import_url_imports_book(authed_client, monkeypatch):
    epub_bytes = make_epub_bytes(title="Pride and Prejudice", author="Austen")

    async def fake_download(url, dest, timeout=30.0):
        with open(dest, "wb") as fh:
            fh.write(epub_bytes)

    monkeypatch.setattr("reader.library.download_epub", fake_download)

    response = authed_client.post(
        "/library/import-url",
        json={"url": "https://example.com/pride.epub"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Pride and Prejudice"
    # Imported book must appear in the library and be readable.
    book_id = data["book_id"]
    book = authed_client.get(f"/library/{book_id}").json()
    assert book["title"] == "Pride and Prejudice"
    assert len(book["chapters"]) >= 1


def test_import_url_non_epub_returns_400(authed_client):
    response = authed_client.post(
        "/library/import-url",
        json={"url": "https://example.com/document.pdf"},
    )
    assert response.status_code == 400


def test_import_url_http_rejected(authed_client):
    response = authed_client.post(
        "/library/import-url",
        json={"url": "http://example.com/book.epub"},
    )
    assert response.status_code == 400


def test_import_url_timeout_returns_error(authed_client, monkeypatch):
    import httpx
    from ingestion.fetch import FetchError

    async def fake_download(url, dest, timeout=30.0):
        raise FetchError("download timed out after 30s")

    monkeypatch.setattr("reader.library.download_epub", fake_download)

    response = authed_client.post(
        "/library/import-url",
        json={"url": "https://slow.example.com/book.epub"},
    )
    assert response.status_code == 400
    assert "tim" in response.json()["detail"].lower()


def test_import_url_requires_auth(client):
    response = client.post(
        "/library/import-url",
        json={"url": "https://example.com/book.epub"},
    )
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# GET /library
# ---------------------------------------------------------------------------

def test_list_books_empty_returns_empty_list(authed_client):
    response = authed_client.get("/library")
    assert response.status_code == 200
    assert response.json() == []


def test_list_books_returns_imported_book(authed_client):
    epub_bytes = make_epub_bytes(title="Nicomachean Ethics", author="Aristotle")
    authed_client.post(
        "/library/import",
        files={"file": ("ethics.epub", epub_bytes, "application/epub+zip")},
    )

    response = authed_client.get("/library")
    books = response.json()

    assert len(books) == 1
    assert books[0]["title"] == "Nicomachean Ethics"
    assert books[0]["author"] == "Aristotle"


def test_list_books_requires_auth(client):
    response = client.get("/library")
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# GET /library/{book_id}
# ---------------------------------------------------------------------------

def test_get_book_returns_metadata_and_chapters(authed_client):
    epub_bytes = make_epub_bytes(
        title="Iliad",
        author="Homer",
        year="800",
        chapters=[("Book I", "<p>A.</p>"), ("Book II", "<p>B.</p>")],
    )
    import_resp = authed_client.post(
        "/library/import",
        files={"file": ("iliad.epub", epub_bytes, "application/epub+zip")},
    )
    book_id = import_resp.json()["book_id"]

    response = authed_client.get(f"/library/{book_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Iliad"
    assert data["author"] == "Homer"
    assert len(data["chapters"]) == 2
    assert data["chapters"][0]["idx"] == 0
    assert data["chapters"][1]["idx"] == 1


def test_get_book_not_found_returns_404(authed_client):
    response = authed_client.get("/library/9999")
    assert response.status_code == 404


def test_get_book_requires_auth(client):
    response = client.get("/library/1")
    assert response.status_code == 401
