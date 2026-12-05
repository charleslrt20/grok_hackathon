import json

from tests.conftest import needs_data
from tests.fakes import FakeGrok
from triage.paths import BRIDGES_DIR

DOCS = BRIDGES_DIR / "docs"
SPECIAL = DOCS / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
ROUTINE = DOCS / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_routine_2023-10-15.pdf"
SCAN = DOCS / "SIMULATED_scanned" / "B-16-061_4RM_Boston_routine_2024-03-20_SCANNED.pdf"


def _as_extraction(report) -> str:
    """Turn a parsed report into the JSON Grok would return for it."""
    r = report
    return json.dumps({
        "br_dept_no": r.br_dept_no, "bin": r.bin, "structure_number_printed": r.structure_number_printed,
        "town": r.town, "inspection_date": str(r.inspection_date), "structure_type": r.structure_type,
        "rating_deck": str(r.ratings["58"]), "rating_superstructure": str(r.ratings["59"]),
        "rating_substructure": str(r.ratings["60"]), "rating_channel": "N", "rating_culvert": "N",
        "recommended_freq_months": r.recommended_freq_months,
        "findings": [{
            "component": f.component, "element": f.element, "description": f.description,
            "quantity": f.quantity, "unit": f.unit, "severity": f.severity, "urgency": f.urgency,
            "page": f.citation.page or 1, "quote": f.citation.quote,
        } for f in r.findings],
    })


@needs_data
def test_live_run_text_report_drafts_only_that_report(monkeypatch):
    from triage.extract.simparse import parse_simulated
    from triage.live import live_run
    from triage.store import get_store

    monkeypatch.setenv("GROK_LIVE_MODEL", "fast-model")
    special, routine = parse_simulated(SPECIAL), parse_simulated(ROUTINE)
    fake = FakeGrok([_as_extraction(special)])
    steps = []
    res = live_run(fake, SPECIAL, [routine, special], step=steps.append)

    assert fake.calls[0]["model"] == "fast-model"
    assert res.report.extraction_status == "ok" and not res.scanned
    assert res.drafts and {d.finding.report_id for d in res.drafts} == {SPECIAL.stem}
    assert any(fl.check == "prior" for fl in res.flags)  # compared with the routine report
    assert steps and steps[-1].startswith("Done in")
    assert get_store().events("live_run")[0]["payload"]["model"] == "fast-model"
    assert get_store().get_extraction(SPECIAL.stem, "x", "v1") is None  # live runs are not cached


@needs_data
def test_live_run_scan_compares_with_text_twin():
    from triage.extract.pages import page_texts
    from triage.extract.simparse import parse_simulated
    from triage.live import live_run, text_twin

    twin = text_twin(SCAN)
    assert twin is not None
    truth = parse_simulated(twin)
    pages = len(page_texts(SCAN))
    transcripts = [json.dumps({"text": t}) for t in page_texts(twin)][:pages]
    transcripts += [json.dumps({"text": ""})] * (pages - len(transcripts))
    fake = FakeGrok(transcripts + [_as_extraction(truth)])

    res = live_run(fake, SCAN, [])
    assert res.scanned and res.report.source == "ocr"
    assert res.twin_match == (len(truth.findings), len(truth.findings))


@needs_data
def test_live_run_grok_failure_does_not_raise():
    from triage.grok import GrokError
    from triage.live import live_run

    err = GrokError("down")
    res = live_run(FakeGrok([err, err]), SCAN, [])
    assert res.report.extraction_status == "failed" and res.drafts == []


def test_save_upload_stays_inside_data(tmp_path, monkeypatch):
    import triage.live as live
    from triage.paths import DATA_DIR

    p = live.save_upload("../../etc/evil name.pdf", b"%PDF-1.4")
    assert p.is_relative_to(DATA_DIR.resolve()) and p.name == "evil_name.pdf"
    assert p.parent.name == "PUBLIC_uploads"
    p.unlink()
