import json

from tests.conftest import needs_data
from tests.fakes import FakeGrok
from triage.grok import GrokError
from triage.paths import BRIDGES_DIR
from triage.store import LocalStore

SPECIAL = BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
SCAN = BRIDGES_DIR / "docs" / "SIMULATED_scanned" / "B-16-061_4RM_Boston_routine_2024-03-20_SCANNED.pdf"


def _extraction():
    return json.dumps({
        "br_dept_no": "B-16-117", "bin": "3HF", "structure_number_printed": "B161173HFDOT634",
        "town": "BOSTON", "inspection_date": "2023-12-03", "structure_type": None,
        "rating_deck": "5", "rating_superstructure": "5", "rating_substructure": "4",
        "rating_channel": "N", "rating_culvert": "N", "recommended_freq_months": 24,
        "findings": [{
            "component": "SUB", "element": "Piers", "description": "Pier spall.", "quantity": 45,
            "unit": "SF", "severity": "Severe", "urgency": "ASAP", "page": 1, "quote": "Pier",
        }],
    })


@needs_data
def test_report_files_covers_the_four_report_folders():
    from triage.pipeline import report_files

    files = report_files()
    folders = {f.parent.name for f in files}
    assert folders == {
        "SIMULATED_inspection_reports", "SIMULATED_inspection_reports_prior",
        "SIMULATED_scanned", "PUBLIC_inspection_reports",
    }
    assert len(files) == 61 + 29 + 10 + 9
    assert len({f.stem for f in files}) == len(files)  # report_id = stem is unique


@needs_data
def test_second_extract_all_uses_cache(tmp_path):
    from triage.pipeline import extract_all

    store = LocalStore(tmp_path / "s")
    fake = FakeGrok([_extraction()])
    first = extract_all(fake, [SPECIAL], store=store)
    assert len(fake.calls) == 1 and first[0].extraction_status == "ok"

    again = extract_all(fake, [SPECIAL], store=store)
    assert len(fake.calls) == 1  # served from the cache
    assert again == first

    fake2 = FakeGrok([_extraction()])
    extract_all(fake2, [SPECIAL], refresh=True, store=store)
    assert len(fake2.calls) == 1


@needs_data
def test_fallback_is_not_cached(tmp_path):
    from triage.pipeline import extract_all

    store = LocalStore(tmp_path / "s")
    err = GrokError("down")
    r = extract_all(FakeGrok([err, err]), [SPECIAL], store=store)[0]
    assert r.extraction_status == "fallback" and r.findings
    fake = FakeGrok([_extraction()])
    assert extract_all(fake, [SPECIAL], store=store)[0].extraction_status == "ok"
    assert len(fake.calls) == 1


@needs_data
def test_unexpected_error_becomes_failed_report(tmp_path, monkeypatch):
    import triage.pipeline as pipeline

    def boom(*a, **kw):
        raise RuntimeError("corrupt pdf")

    monkeypatch.setattr(pipeline, "extract_report", boom)
    r = pipeline.extract_all(FakeGrok([]), [SPECIAL], store=LocalStore(tmp_path / "s"))[0]
    assert r.extraction_status == "failed" and r.report_id == SPECIAL.stem


@needs_data
def test_scanned_file_goes_through_vision(tmp_path, monkeypatch):
    import triage.pipeline as pipeline

    seen = []
    monkeypatch.setattr(pipeline, "extract_scanned", lambda client, p: seen.append(p) or pipeline.parse_simulated(SPECIAL))
    pipeline.extract_all(FakeGrok([]), [SCAN], store=LocalStore(tmp_path / "s"))
    assert seen == [SCAN]


def test_match_findings_counts_multiset_overlap():
    from triage.pipeline import match_count

    truth = [("SUB", "piers", "Severe", "ASAP"), ("DECK", "joint", "Minor", "Schedule")] * 1
    got = [("SUB", "piers", "Severe", "ASAP"), ("SUB", "piers", "Severe", "ASAP")]
    assert match_count(truth, got) == 1


def test_element_key_normalizes_plurals_and_case():
    from triage.pipeline import element_key

    assert element_key(" Piers ") == element_key("pier")
    assert element_key("Deck Joints") == element_key("deck joint")


# -- D1: full run -------------------------------------------------------------------------------

ROUTINE = BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports" / "B-16-117_3HF_Boston_routine_2023-10-15.pdf"
PRIOR_DIR = BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports_prior"


def _parsed(*paths):
    from triage.extract.simparse import parse_simulated

    return [parse_simulated(p) for p in paths]


@needs_data
def test_is_queue_report():
    from triage.pipeline import is_queue_report, parse_simulated

    prior = parse_simulated(next(PRIOR_DIR.glob("*.pdf")))
    special, = _parsed(SPECIAL)
    assert is_queue_report(special) and not is_queue_report(prior)


@needs_data
def test_run_ranks_and_cites(tmp_path):
    from triage.pipeline import run
    from triage.config import URGENCY_RANK

    reports = _parsed(SPECIAL, ROUTINE)
    result = run(None, reports)  # no client: template explanations, no Grok
    assert result.drafts, "expected draft work orders"
    ranks = [URGENCY_RANK.get(d.finding.urgency or "", 0) for d in result.drafts]
    assert ranks[0] == max(ranks)
    for d in result.drafts:
        assert d.finding.citation.file
        assert not (d.finding.severity == "Minor" and d.finding.urgency == "Schedule")
    pier = [d for d in result.drafts if d.finding.report_id == SPECIAL.stem and d.finding.element == "Piers"]
    assert pier and any(fl.level == "conflict" for fl in pier[0].flags)
    assert result.flags and all(fl.sources for fl in result.flags if fl.level == "conflict")


@needs_data
def test_run_logs_fired_checks():
    from triage.pipeline import run
    from triage.store import get_store

    run(None, _parsed(SPECIAL, ROUTINE))
    assert get_store().events("check_fired")


@needs_data
def test_offline_extract_uses_parser_without_grok(tmp_path):
    from triage.pipeline import extract_all

    r = extract_all(None, [SPECIAL, SCAN], store=LocalStore(tmp_path / "s"))
    assert r[0].extraction_status == "fallback" and r[0].findings
    assert r[1].extraction_status == "failed"
