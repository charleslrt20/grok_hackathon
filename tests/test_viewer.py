import pytest

from tests.conftest import needs_data
from tests.fixtures import CITATION, SPECIAL_FILE
from triage.viewer import _search_keys, highlight_page, highlighted_page_png

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def test_search_keys_shorten_long_quotes():
    quote = "Pier 1 cap: large spall with exposed and section-lost rebar; bearing seat cracked."
    keys = _search_keys(quote)
    assert keys[0] == quote[:60]
    assert all(len(k) <= 60 for k in keys)
    assert _search_keys("") == []


def test_refuses_paths_outside_data():
    with pytest.raises(ValueError):
        highlighted_page_png("../.env", 1, "x")


@needs_data
def test_b16117_quote_highlighted_on_page_1():
    png, boxes = highlight_page(SPECIAL_FILE, 1, CITATION.quote)
    assert png.startswith(PNG_MAGIC)
    assert boxes >= 1


@needs_data
def test_missing_quote_still_renders_page():
    png, boxes = highlight_page(SPECIAL_FILE, 1, "this sentence is not in the report at all")
    assert png.startswith(PNG_MAGIC) and boxes == 0


@needs_data
def test_page_out_of_range():
    with pytest.raises(ValueError):
        highlighted_page_png(SPECIAL_FILE, 99, "x")
