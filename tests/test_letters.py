"""Flood/scour check, director memo and town letters. FakeGrok only: no real API calls."""

import json
from datetime import date

from tests.conftest import needs_data
from tests.fakes import FakeGrok
from tests.fixtures import DRAFT, FLAG, REPORT
from triage.checks import check_flood
from triage.data import bridge_by_prefix
from triage.letters import (
    draft_memo,
    draft_town_letter,
    eligibility,
    memo_facts,
    template_memo,
    town_facts,
)

GOOD = json.dumps({"subject": "Bridge backlog", "body": "Memo text [B-16-117_3HF_Boston_special_2023-12-03.pdf, p. 1]"})


@needs_data
def test_flood_after_inspection_on_scour_bridge():
    r = REPORT.model_copy(update={"report_id": "B-28-004_0KH_Buckland_routine_2024-08-15", "br_dept_no": "B-28-004",
                                  "bin": "0KH", "inspection_date": date(2024, 8, 15)})
    flags = check_flood(r)
    assert len(flags) == 1
    f = flags[0]
    assert f.check == "flood" and f.level == "warning"
    assert f.sources[0].label == "PUBLIC" and f.sources[0].row.startswith("EVENT_ID=")
    assert "SCOUR_CRITICAL_113" in f.sources[1].quote
    assert "Franklin County" in f.message


@needs_data
def test_no_flood_flag_without_scour_code():
    assert check_flood(REPORT) == []  # B-16-117 is over the MBTA: scour code N


@needs_data
def test_no_flood_flag_when_inspected_after_the_floods():
    r = REPORT.model_copy(update={"br_dept_no": "B-28-004", "bin": "0KH", "inspection_date": date(2026, 12, 1)})
    assert check_flood(r, as_of=date(2026, 12, 5)) == []


def test_memo_by_grok_gets_facts_not_paths():
    fake = FakeGrok([GOOD])
    fx = memo_facts([DRAFT], "MassDOT District 6 · Boston", "Pat", True, [FLAG])
    letter, by = draft_memo(fake, fx)
    assert by and letter.subject == "Bridge backlog"
    sent = json.dumps(fake.calls[0]["messages"])
    assert "bridges/docs" not in sent  # file names only, never paths
    assert "B-16-117_3HF_Boston_special_2023-12-03.pdf, p. 1" in sent


def test_memo_falls_back_to_template():
    fx = memo_facts([DRAFT], "D6", "Pat", False, [FLAG])
    letter, by = draft_memo(FakeGrok([RuntimeError("down"), RuntimeError("down")]), fx)
    assert not by
    assert "B-16-117" in letter.body and "proposed, not yet signed" in letter.body
    assert template_memo(fx).body == letter.body
    assert draft_memo(None, fx)[1] is False


@needs_data
def test_town_bridge_span_check():
    b = bridge_by_prefix("C15003042")  # Clarksburg, Cross Rd over Hudson Brook, town-owned
    e = eligibility(b["STRUCTURE_NUMBER_008"])
    assert e["town_owned"] and e["span_ft"] == 27
    assert not e["eligible"] and e["poor"]  # span above 20 ft; substructure rated 4


@needs_data
def test_town_letter_template_states_eligibility():
    b = bridge_by_prefix("C15003042")
    d = DRAFT.model_copy(update={"bdept": "C-15-003", "town": "Clarksburg", "owner": "Town", "district": "01",
                                 "structure_number": b["STRUCTURE_NUMBER_008"], "crew": None})
    fx = town_facts([d], "Pat")
    assert fx["district_office"] == "MassDOT District 1 (Lenox)"
    letter, by = draft_town_letter(None, fx)
    assert not by and "does not appear eligible" in letter.body and "synthetic" in letter.body
