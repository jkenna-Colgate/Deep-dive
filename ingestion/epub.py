from dataclasses import dataclass, field
from typing import Optional

import ebooklib
from ebooklib import epub
from bs4 import BeautifulSoup


@dataclass
class ChapterInfo:
    idx: int
    spine_id: str
    title: Optional[str]


@dataclass
class BookInfo:
    title: str
    author: Optional[str]
    year: Optional[str]
    chapters: list[ChapterInfo] = field(default_factory=list)


def parse_epub(epub_path: str) -> BookInfo:
    book = epub.read_epub(epub_path, options={"ignore_ncx": True})

    raw_title = book.get_metadata("DC", "title")
    title = raw_title[0][0] if raw_title else "Unknown"

    raw_author = book.get_metadata("DC", "creator")
    author = raw_author[0][0] if raw_author else None

    raw_date = book.get_metadata("DC", "date")
    year = None
    if raw_date:
        date_str = (raw_date[0][0] or "").strip()
        year = date_str.split("-")[0] or None

    chapters: list[ChapterInfo] = []
    for idx, (spine_id, _linear) in enumerate(book.spine):
        item = book.get_item_with_id(spine_id)
        chapter_title: Optional[str] = None
        if item is not None:
            soup = BeautifulSoup(item.get_content(), "html.parser")
            heading = soup.find(["h1", "h2", "h3", "title"])
            if heading:
                chapter_title = heading.get_text(strip=True)
        chapters.append(ChapterInfo(idx=idx, spine_id=spine_id, title=chapter_title))

    return BookInfo(title=title, author=author, year=year, chapters=chapters)


def extract_chapter_html(epub_path: str, spine_id: str) -> str:
    """Return the cleaned inner-body HTML for a single chapter.

    The chapter is located by its spine id (as stored at ingestion time).
    Scripts and styles are stripped; the remaining body markup is returned
    as a plain HTML fragment suitable for embedding in the reader layout.
    """
    book = epub.read_epub(epub_path, options={"ignore_ncx": True})
    item = book.get_item_with_id(spine_id)
    if item is None:
        raise KeyError(f"No chapter with spine id {spine_id!r}")

    soup = BeautifulSoup(item.get_content(), "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()

    body = soup.body
    if body is None:
        return soup.decode_contents().strip()
    return body.decode_contents().strip()
