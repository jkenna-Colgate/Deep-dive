from engine.context import build_analysis_context, build_explain_context


CHAPTER_HTML = "".join(f"<p>Paragraph number {i}.</p>" for i in range(10))

BOOK = {"title": "Meditations", "author": "Marcus Aurelius", "year": "180"}


def test_explain_context_includes_selection_and_metadata():
    cw = build_explain_context(CHAPTER_HTML, "Paragraph number 5.", BOOK)

    assert cw.selection == "Paragraph number 5."
    assert cw.title == "Meditations"
    assert cw.author == "Marcus Aurelius"
    assert cw.year == "180"


def test_explain_context_window_spans_three_paragraphs_each_side():
    cw = build_explain_context(CHAPTER_HTML, "Paragraph number 5.", BOOK)

    # selection is in paragraph 5; window is paragraphs 2..8 inclusive
    assert "Paragraph number 2." in cw.context_text
    assert "Paragraph number 8." in cw.context_text
    assert "Paragraph number 1." not in cw.context_text
    assert "Paragraph number 9." not in cw.context_text


def test_explain_context_clamps_window_at_chapter_start():
    cw = build_explain_context(CHAPTER_HTML, "Paragraph number 0.", BOOK)

    # no paragraphs before 0; window is 0..3
    assert "Paragraph number 0." in cw.context_text
    assert "Paragraph number 3." in cw.context_text
    assert "Paragraph number 4." not in cw.context_text


def test_analysis_context_carries_summary_and_metadata():
    cw = build_analysis_context(
        CHAPTER_HTML, "Paragraph number 5.", BOOK, "A summary of the chapter."
    )

    # Same surrounding-paragraph window as Explain...
    assert "Paragraph number 5." in cw.context_text
    assert "Paragraph number 2." in cw.context_text
    # ...plus book metadata and the (lazily cached) chapter summary.
    assert cw.title == "Meditations"
    assert cw.chapter_summary == "A summary of the chapter."
