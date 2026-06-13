import io
import zipfile

from ingestion.epub import extract_chapter_html, parse_epub


# ---------------------------------------------------------------------------
# Minimal EPUB fixture builder (mirrors the ingestion tests)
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


# ---------------------------------------------------------------------------
# extract_chapter_html — tracer bullet
# ---------------------------------------------------------------------------

def test_extract_chapter_html_returns_body_content(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(chapters=[("Book I", "<p>The text of the first book.</p>")])
    )
    info = parse_epub(str(epub_path))
    spine_id = info.chapters[0].spine_id

    html = extract_chapter_html(str(epub_path), spine_id)

    assert "The text of the first book." in html


def test_extract_chapter_html_strips_scripts(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(
            chapters=[("Book I", "<p>Clean.</p><script>alert('x')</script>")]
        )
    )
    info = parse_epub(str(epub_path))

    html = extract_chapter_html(str(epub_path), info.chapters[0].spine_id)

    assert "Clean." in html
    assert "<script" not in html
    assert "alert" not in html


def test_extract_chapter_html_unknown_spine_id_raises(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(make_epub_bytes())

    import pytest

    with pytest.raises(KeyError):
        extract_chapter_html(str(epub_path), "does-not-exist")
