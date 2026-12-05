import pytest

from tests.conftest import needs_data
from triage.paths import BRIDGES_DIR

DOCS = BRIDGES_DIR / "docs"
SPECIAL = DOCS / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
SCANNED = sorted((DOCS / "SIMULATED_scanned").glob("*.pdf"))


@needs_data
def test_special_report_pages():
    from triage.extract.pages import page_texts

    texts = page_texts(SPECIAL)
    assert len(texts) == 4
    assert "not consistent with routine report" in texts[0].lower()


@needs_data
def test_text_report_is_not_scanned():
    from triage.extract.pages import is_scanned

    assert not is_scanned(SPECIAL)


@needs_data
@pytest.mark.parametrize("path", SCANNED, ids=lambda p: p.name)
def test_scanned_files_are_scanned(path):
    from triage.extract.pages import is_scanned

    assert is_scanned(path)


@needs_data
def test_scanned_folder_has_ten_files():
    assert len(SCANNED) == 10


@needs_data
def test_page_png():
    from triage.extract.pages import page_png

    png = page_png(SPECIAL, 1)
    assert png.startswith(b"\x89PNG")
    assert len(png) > 10_000


@needs_data
def test_page_png_rejects_bad_page():
    from triage.extract.pages import page_png

    with pytest.raises(ValueError):
        page_png(SPECIAL, 0)
    with pytest.raises(ValueError):
        page_png(SPECIAL, 99)


def test_pages_refuse_paths_outside_data(tmp_path):
    from triage.extract.pages import page_texts

    outside = tmp_path / "x.pdf"
    outside.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError):
        page_texts(outside)
