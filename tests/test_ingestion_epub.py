import io
import zipfile
import pytest
from ingestion.epub import parse_epub


# ---------------------------------------------------------------------------
# Fixture helper — builds a valid minimal EPUB as bytes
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
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        zf.writestr(info, "application/epub+zip")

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
                f"<html xmlns=\"http://www.w3.org/1999/xhtml\">"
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
# Tests — tracer bullet: title
# ---------------------------------------------------------------------------

def test_parse_epub_extracts_title(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(make_epub_bytes(title="Meditations"))

    info = parse_epub(str(epub_path))

    assert info.title == "Meditations"


# ---------------------------------------------------------------------------
# Tests — metadata
# ---------------------------------------------------------------------------

def test_parse_epub_extracts_author(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(make_epub_bytes(author="Marcus Aurelius"))

    info = parse_epub(str(epub_path))

    assert info.author == "Marcus Aurelius"


def test_parse_epub_extracts_year(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(make_epub_bytes(year="180"))

    info = parse_epub(str(epub_path))

    assert info.year == "180"


# ---------------------------------------------------------------------------
# Tests — chapters
# ---------------------------------------------------------------------------

def test_parse_epub_chapter_count_matches_spine(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(
            chapters=[
                ("Book I", "<p>Content I.</p>"),
                ("Book II", "<p>Content II.</p>"),
                ("Book III", "<p>Content III.</p>"),
            ]
        )
    )

    info = parse_epub(str(epub_path))

    assert len(info.chapters) == 3


def test_parse_epub_chapters_have_sequential_idx(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(
            chapters=[
                ("Book I", "<p>Content I.</p>"),
                ("Book II", "<p>Content II.</p>"),
            ]
        )
    )

    info = parse_epub(str(epub_path))

    assert info.chapters[0].idx == 0
    assert info.chapters[1].idx == 1


def test_parse_epub_chapters_spine_order_preserved(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(
            chapters=[
                ("Alpha", "<p>A.</p>"),
                ("Beta", "<p>B.</p>"),
                ("Gamma", "<p>G.</p>"),
            ]
        )
    )

    info = parse_epub(str(epub_path))

    # spine_ids from our fixture are ch1, ch2, ch3
    assert info.chapters[0].spine_id == "ch1"
    assert info.chapters[1].spine_id == "ch2"
    assert info.chapters[2].spine_id == "ch3"


def test_parse_epub_chapter_title_extracted_from_html(tmp_path):
    epub_path = tmp_path / "book.epub"
    epub_path.write_bytes(
        make_epub_bytes(chapters=[("The Awakening", "<p>Content.</p>")])
    )

    info = parse_epub(str(epub_path))

    assert info.chapters[0].title == "The Awakening"
