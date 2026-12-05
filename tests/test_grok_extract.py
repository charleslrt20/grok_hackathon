import json
from datetime import date

from tests.conftest import needs_data
from tests.fakes import FakeGrok
from triage.paths import BRIDGES_DIR
from triage.store import get_store

SPECIAL = BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
PUBLIC = BRIDGES_DIR / "docs" / "PUBLIC_inspection_reports" / "ashfield_A-13-025_burton_hill_rd_2025.pdf"

PAGES = [
    "BR. DEPT. NO. B-16-117 ... Pier 1 cap: large spall with exposed and section-lost rebar; bearing seat\ncracked.",
    "REMARKS: the bituminous wearing surface shows minor map cracking.",
]


def _finding(**kw):
    base = {
        "component": "SUB", "element": "Piers", "description": "Pier 1 cap spall with exposed rebar.",
        "quantity": 45, "unit": "SF", "severity": "Severe", "urgency": "ASAP",
        "page": 1, "quote": "Pier 1 cap: large spall with exposed and section-lost rebar",
    }
    return {**base, **kw}


def _extraction(findings, **header):
    base = {
        "br_dept_no": "B-16-117", "bin": "3HF", "structure_number_printed": "B161173HFDOT634",
        "town": "BOSTON", "inspection_date": "2023-12-03", "structure_type": "Prestressed concrete Slab",
        "rating_deck": "5", "rating_superstructure": "5", "rating_substructure": "4",
        "rating_channel": "N", "rating_culvert": "N", "recommended_freq_months": 24,
        "findings": findings,
    }
    return json.dumps({**base, **header})


@needs_data
def test_extract_report_maps_fields_and_verifies():
    from triage.extract.grok_extract import extract_report

    fake = FakeGrok([_extraction([_finding()])])
    r = extract_report(fake, SPECIAL, pages=PAGES)
    assert (r.label, r.kind, r.source, r.extraction_status) == ("SIMULATED", "special", "text", "ok")
    assert r.inspection_date == date(2023, 12, 3)
    assert r.ratings == {"58": 5, "59": 5, "60": 4, "61": None, "62": None}
    f = r.findings[0]
    assert f.finding_id == "B-16-117_3HF_Boston_special_2023-12-03#1"
    assert f.citation.verified is True and f.citation.page == 1
    assert f.citation.file.endswith("B-16-117_3HF_Boston_special_2023-12-03.pdf")
    # pages are sent with page markers, and the model call is audited with the file
    sent = fake.calls[0]["messages"][-1]["content"]
    assert "=== PAGE 1 ===" in sent and "=== PAGE 2 ===" in sent
    assert get_store().events("model_call")[0]["payload"]["file"] == r.file


@needs_data
def test_unverified_quote_flagged():
    from triage.extract.grok_extract import extract_report

    fake = FakeGrok([_extraction([_finding(quote="deck has a full-depth hole near joint 3")])])
    f = extract_report(fake, SPECIAL, pages=PAGES).findings[0]
    assert f.citation.verified is False
    assert f.citation.page == 1  # kept as cited


@needs_data
def test_wrong_page_is_corrected():
    from triage.extract.grok_extract import extract_report

    fake = FakeGrok([_extraction([_finding(page=1, quote="bituminous wearing surface shows minor map cracking")])])
    f = extract_report(fake, SPECIAL, pages=PAGES).findings[0]
    assert (f.citation.verified, f.citation.page) == (True, 2)


@needs_data
def test_chunks_of_six_pages_merge_and_renumber():
    from triage.extract.grok_extract import extract_report

    pages = [f"page {n} text, finding number {n}" for n in range(1, 9)]  # 8 pages -> 2 chunks
    first = _extraction([_finding(page=2, quote="finding number 2")])
    second = _extraction([_finding(page=8, quote="finding number 8")], br_dept_no=None, town=None)
    fake = FakeGrok([first, second])
    r = extract_report(fake, SPECIAL, pages=pages)
    assert len(fake.calls) == 2
    assert "=== PAGE 7 ===" in fake.calls[1]["messages"][-1]["content"]
    assert [f.finding_id.split("#")[1] for f in r.findings] == ["1", "2"]
    assert [f.citation.page for f in r.findings] == [2, 8]
    assert r.br_dept_no == "B-16-117"  # header kept from the chunk that stated it


@needs_data
def test_extract_falls_back_on_grok_error():
    from triage.extract.grok_extract import extract_report
    from triage.extract.simparse import parse_simulated

    fake = FakeGrok([RuntimeError("503"), RuntimeError("503")])
    r = extract_report(fake, SPECIAL)
    assert r.extraction_status == "fallback"
    assert r.findings == parse_simulated(SPECIAL).findings


@needs_data
def test_public_report_failure_is_marked_not_raised():
    from triage.extract.grok_extract import extract_report

    fake = FakeGrok([RuntimeError("timeout"), RuntimeError("timeout")])
    r = extract_report(fake, PUBLIC, pages=["some text"])
    assert (r.extraction_status, r.findings, r.label, r.kind) == ("failed", [], "PUBLIC", "public")


@needs_data
def test_null_urgency_and_bad_date_are_tolerated():
    from triage.extract.grok_extract import extract_report

    fake = FakeGrok([_extraction([_finding(urgency=None, severity=None)], inspection_date="June 2025")])
    r = extract_report(fake, PUBLIC, pages=PAGES)
    assert r.inspection_date is None
    assert r.findings[0].urgency is None and r.findings[0].severity is None


SCANNED = BRIDGES_DIR / "docs" / "SIMULATED_scanned" / "A-13-014_0FN_Ashfield_routine_2023-07-25_SCANNED.pdf"


@needs_data
def test_transcribe_scanned_then_extract_as_ocr(monkeypatch):
    from triage.extract.grok_extract import extract_scanned, transcribe_scanned
    from triage.extract.pages import page_texts

    monkeypatch.setenv("GROK_VISION_MODEL", "vision-test-model")
    n_pages = len(page_texts(SCANNED))
    transcripts = [json.dumps({"text": f"PAGE {n} Pier 1 cap: large spall with exposed rebar"}) for n in range(1, n_pages + 1)]
    fake = FakeGrok(transcripts + [_extraction([_finding(page=1, quote="Pier 1 cap: large spall with exposed rebar")])])

    r = extract_scanned(fake, SCANNED)
    assert (r.source, r.label, r.kind) == ("ocr", "SIMULATED", "routine")
    assert r.findings[0].citation.verified is True  # checked against the transcript

    first = fake.calls[0]
    assert first["model"] == "vision-test-model"
    parts = first["messages"][-1]["content"]
    image = next(p for p in parts if p["type"] == "image_url")
    assert image["image_url"]["url"].startswith("data:image/png;base64,iVBOR")
    assert len(fake.calls) == n_pages + 1

    assert transcribe_scanned(FakeGrok([json.dumps({"text": "x"})] * n_pages), SCANNED) == ["x"] * n_pages


@needs_data
def test_scanned_failure_is_marked_failed():
    from triage.extract.grok_extract import extract_scanned

    r = extract_scanned(FakeGrok([RuntimeError("down"), RuntimeError("down")]), SCANNED)
    assert (r.extraction_status, r.source, r.findings) == ("failed", "ocr", [])
