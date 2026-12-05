from tests.conftest import needs_data
from tests.fixtures import DRAFT, FINDING, FLAG, REPORT
from triage.ranking import rank

SIGN = dict(component="OTHER", element="Signs", description="Graffiti on east parapet; object marker sign faded.")


def _draft(item_id: str, urgency, severity="Moderate", flags=None, sn=None, **finding):
    f = FINDING.model_copy(update={"finding_id": item_id, "urgency": urgency, "severity": severity, **finding})
    return DRAFT.model_copy(update={"item_id": item_id, "finding": f, "flags": flags or [], "structure_number": sn})


def test_minor_marked_immediate_ranks_below_severe_pier():
    sign = _draft("sign", "Immediate", "Minor", **SIGN)
    pier = _draft("pier", "ASAP", "Severe")
    out = rank([sign, pier])
    assert [d.item_id for d in out] == ["pier", "sign"]
    assert any("reserves Immediate for critical" in r for r in out[1].rank_reasons)


def test_critical_always_on_top():
    critical = _draft("crit", None, "Critical", component="OTHER", element="Railing", description="Missing railing")
    loaded = _draft("sev", "ASAP", "Severe", flags=[FLAG, FLAG.model_copy(update={"check": "prior"})])
    assert rank([loaded, critical])[0].item_id == "crit"


def test_poor_part_rating_from_report_adds_points():
    a = _draft("a", None, "Moderate")
    b = _draft("b", None, "Moderate").model_copy(update={"finding": FINDING.model_copy(
        update={"finding_id": "b", "report_id": "other", "severity": "Moderate", "urgency": None})})
    out = rank([b, a], reports=[REPORT])  # REPORT rates the substructure 4
    assert out[0].item_id == "a"
    assert "substructure rated 4 (Poor) +25" in out[0].rank_reasons


def test_condition_conflicts_add_points_records_conflicts_do_not():
    worse = _draft("worse", "ASAP", "Severe", flags=[FLAG])  # rated 4 in the report, 6 in the inventory
    identity = FLAG.model_copy(update={"check": "identity", "message": "Structure number differs."})
    paper = _draft("paper", "ASAP", "Severe", flags=[identity])
    out = rank([paper, worse])
    assert [d.item_id for d in out] == ["worse", "paper"]
    assert "worse than the inventory +10" in out[0].rank_reasons
    assert "records to check: bridge identity" in out[1].rank_reasons


def test_load_carrying_beats_railing_at_same_severity():
    rail = _draft("rail", "ASAP", "Severe", component="OTHER", element="Railing", description="Posts loose")
    pier = _draft("pier", "ASAP", "Severe")
    assert [d.item_id for d in rank([rail, pier])] == ["pier", "rail"]


def test_report_level_conflict_counts():
    other = _draft("other", "ASAP", "Severe")
    other = other.model_copy(update={"finding": other.finding.model_copy(update={"report_id": "R2"})})
    plain = _draft("plain", "ASAP", "Severe")
    flag = FLAG.model_copy(update={"report_id": "R2"})
    assert [d.item_id for d in rank([plain, other], report_flags=[flag])] == ["other", "plain"]


def test_reasons_start_with_score():
    out = rank([_draft("a", "ASAP", "Severe")])
    assert out[0].rank_reasons[0].startswith("score ")
    assert "Severe +30" in out[0].rank_reasons and "ASAP +10" in out[0].rank_reasons


@needs_data
def test_inventory_traffic_points_when_data_present():
    reasons = rank([_draft("a", "ASAP", sn=DRAFT.structure_number)])[0].rank_reasons
    assert any(r.startswith("ADT ") for r in reasons)


@needs_data
def test_printed_codes_fill_public_findings():
    from triage.extract.codes import apply_codes, table_codes
    from triage.models import Citation, Finding, Report
    from triage.paths import BRIDGES_DIR, rel_to_data

    path = BRIDGES_DIR / "docs" / "PUBLIC_inspection_reports" / "ashfield_A-13-023_bullitt_rd_2025.pdf"
    codes = table_codes(path)
    assert codes["Girders or Beams"]["code"] == "M" and codes["Bearing Devices"]["code"] == "S"
    assert codes["Bearing Devices"]["urgency"] == "A"

    file = rel_to_data(path)
    beam = Finding(finding_id="x#1", report_id="x", component="SUPER", element="Bearings", description="Anchor bolts sheared",
                   citation=Citation(file=file, label="PUBLIC", page=5, quote="q"))
    rail = beam.model_copy(update={"finding_id": "x#2", "component": "OTHER", "element": "Utilities"})
    r = REPORT.model_copy(update={"report_id": "x", "file": file, "label": "PUBLIC", "findings": [beam, rail]})
    r2, flags = apply_codes(r)
    assert (r2.findings[0].severity, r2.findings[0].urgency) == ("Severe", "ASAP")
    assert r2.findings[1].severity is None  # no table row for utilities: left blank, not guessed
    assert flags[0].check == "code" and flags[0].sources[0].page == 1
    assert apply_codes(REPORT) == (REPORT, [])  # SIMULATED reports are untouched


def test_identity_ignores_dashes_in_printed_structure_number():
    from tests.conftest import _BRIDGES_CSV

    if not _BRIDGES_CSV.exists():
        return
    from triage.checks import check_identity

    dashed = REPORT.model_copy(update={"structure_number_printed": "B16117-3HF-DOT-634"})
    assert [f for f in check_identity(dashed) if f.level == "conflict"] == []
