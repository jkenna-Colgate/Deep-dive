from tests.test_reader_routes import _import_book


def _page(authed_client):
    book_id = _import_book(
        authed_client,
        chapters=[("Book I", "<p>The unexamined life is not worth living.</p>")],
    )
    return authed_client.get(f"/read/{book_id}/0").text


def test_reader_page_has_floating_selection_button(authed_client):
    html = _page(authed_client)
    # Floating action button, shown on selection, with a dynamic label.
    assert 'class="selection-fab"' in html
    assert "selectionLabel" in html


def test_floating_button_label_distinguishes_word_from_passage(authed_client):
    html = _page(authed_client)
    # Single word -> "Define"; sentence or more -> "Explain".
    assert "'Define'" in html
    assert "'Explain'" in html


def test_reader_page_has_explain_panel_with_all_tiers(authed_client):
    html = _page(authed_client)
    assert 'class="explain-panel"' in html
    for label in ("Define", "Explain", "Analysis", "Go Deeper"):
        assert label in html


def test_reader_page_posts_to_explain_endpoint(authed_client):
    html = _page(authed_client)
    assert "/explain/explain" in html


def test_reader_page_wires_analysis_endpoint(authed_client):
    html = _page(authed_client)
    assert "/explain/analysis" in html


def test_reader_page_wires_define_endpoint(authed_client):
    html = _page(authed_client)
    assert "/explain/define" in html


def test_reader_page_shows_synthesis_label(authed_client):
    html = _page(authed_client)
    # Analysis responses must be visibly labelled as the model's own synthesis.
    assert "not cited scholarship" in html.lower()


def test_reader_page_wires_deeper_endpoint(authed_client):
    html = _page(authed_client)
    assert "/explain/deeper" in html


def test_reader_page_has_conversation_input(authed_client):
    html = _page(authed_client)
    # Go Deeper turns a tier into a chat thread with a follow-up text input.
    assert "deeperInput" in html
    assert "sendDeeper" in html


def test_reader_page_has_continue_independently_message(authed_client):
    html = _page(authed_client)
    # After the 5-exchange cap, the input is replaced with this guidance.
    assert "Continue this thread independently" in html
