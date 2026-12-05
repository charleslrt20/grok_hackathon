from datetime import date

import pytest

from tests.conftest import needs_data
from triage.paths import BRIDGES_DIR

DOCS = BRIDGES_DIR / "docs"
CURRENT = DOCS / "SIMULATED_inspection_reports"
PRIOR = DOCS / "SIMULATED_inspection_reports_prior"
SPECIAL = CURRENT / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
ROUTINE = CURRENT / "B-16-117_3HF_Boston_routine_2023-10-15.pdf"


@needs_data
def test_special_header_and_ratings():
    from triage.extract.simparse import parse_simulated

    r = parse_simulated(SPECIAL)
    assert r.report_id == "B-16-117_3HF_Boston_special_2023-12-03"
    assert r.file == "bridges/docs/SIMULATED_inspection_reports/B-16-117_3HF_Boston_special_2023-12-03.pdf"
    assert (r.label, r.kind, r.source) == ("SIMULATED", "special", "simparse")
    assert (r.br_dept_no, r.bin) == ("B-16-117", "3HF")
    assert r.structure_number_printed == "B161173HFDOT634"
    assert r.town == "BOSTON"
    assert r.inspection_date == date(2023, 12, 3)
    assert r.structure_type == "Prestressed concrete Slab"
    assert r.ratings == {"58": 5, "59": 5, "60": 4, "61": None, "62": None}
    assert r.recommended_freq_months == 24
    assert r.header_citation.page == 1 and r.header_citation.label == "SIMULATED"


@needs_data
def test_special_finding():
    from triage.extract.simparse import parse_simulated

    r = parse_simulated(SPECIAL)
    assert len(r.findings) == 1
    f = r.findings[0]
    assert f.finding_id == "B-16-117_3HF_Boston_special_2023-12-03#1"
    assert (f.component, f.element) == ("SUB", "Piers")
    assert (f.quantity, f.unit) == (45, "SF")
    assert (f.severity, f.urgency) == ("Severe", "ASAP")
    # wrapped description is joined into one line
    assert f.description == (
        "Pier 1 cap: large spall with exposed and section-lost rebar; bearing seat cracked. "
        "Not consistent with routine report rating."
    )
    assert f.citation.page == 1 and f.citation.verified is True
    assert f.citation.quote == f.description


@needs_data
def test_routine_report():
    from triage.extract.simparse import parse_simulated

    r = parse_simulated(ROUTINE)
    assert r.kind == "routine"
    assert len(r.findings) == 5
    assert r.ratings["60"] == 6
    assert [f.finding_id.split("#")[1] for f in r.findings] == ["1", "2", "3", "4", "5"]


@needs_data
def test_no_deficiencies_placeholder_gives_zero_findings():
    from triage.extract.simparse import parse_simulated

    r = parse_simulated(PRIOR / "B-16-052_4FE_Boston_routine_2022-07-27.pdf")
    assert r.findings == []
    assert r.br_dept_no == "B-16-052"


@needs_data
def test_town_with_underscore_in_filename():
    from triage.extract.simparse import parse_simulated

    path = next(CURRENT.glob("*_West_Stockbridge_*.pdf"), None) or next(PRIOR.glob("*_West_Stockbridge_*.pdf"))
    r = parse_simulated(path)
    assert r.kind == "routine"
    assert r.town == "WEST STOCKBRIDGE"


@needs_data
def test_all_simulated_reports_parse():
    from triage.extract.simparse import parse_simulated

    current = sorted(CURRENT.glob("*.pdf"))
    prior = sorted(PRIOR.glob("*.pdf"))
    assert (len(current), len(prior)) == (61, 29)
    reports = [parse_simulated(p) for p in current + prior]
    assert sum(len(r.findings) for r in reports[:61]) >= 290
    for r in reports:
        assert r.br_dept_no and r.bin and r.inspection_date, r.report_id
        assert set(r.ratings) == {"58", "59", "60", "61", "62"}
        for f in r.findings:
            assert f.severity and f.urgency and f.description, f.finding_id
            assert f.component in {"DECK", "SUPER", "SUB", "CULVERT", "CHANNEL", "OTHER"}


def test_parse_filename():
    from triage.extract.simparse import parse_filename

    assert parse_filename("W-22-007_AUH_West_Stockbridge_routine_2022-06-24") == (
        "W-22-007", "AUH", "West Stockbridge", "routine", date(2022, 6, 24)
    )
    assert parse_filename("A-13-014_0FN_Ashfield_routine_2023-07-25_SCANNED")[3] == "routine"
    with pytest.raises(ValueError):
        parse_filename("ashfield_A-13-015_beldingville_rd_2025")
