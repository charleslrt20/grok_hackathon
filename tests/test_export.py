import csv
import io
from datetime import date

from tests.conftest import needs_data
from tests.fixtures import DRAFT, FINDING, approve, reject
from triage.export import WORK_ORDER_COLUMNS, export_citations_csv, export_csv
from triage.models import Flag

SECOND = DRAFT.model_copy(update={"item_id": "second#1"})
THIRD = DRAFT.model_copy(update={"item_id": "third#1"})


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


@needs_data
def test_header_matches_district_work_orders():
    from triage.paths import BRIDGES_DIR

    with open(BRIDGES_DIR / "SIMULATED_work_orders.csv", newline="") as fh:
        header = next(csv.reader(fh))
    assert export_csv([], {}).strip().split(",") == header == WORK_ORDER_COLUMNS


def test_only_approved_and_edited_items_exported():
    edit = approve(THIRD.item_id).model_copy(update={"action": "edit", "edits": {"crew": "D6-BRG2"}})
    decisions = {DRAFT.item_id: approve(DRAFT.item_id), SECOND.item_id: reject(SECOND.item_id, "duplicate"),
                 THIRD.item_id: edit}
    rows = _rows(export_csv([DRAFT, SECOND, THIRD], decisions))
    assert [r["WORK_ORDER_ID"] for r in rows] == ["DRAFT-1", "DRAFT-2"]
    assert rows[0]["CREW"] == "D6-CONTRACTOR"
    assert rows[1]["CREW"] == "D6-BRG2"  # the engineer's edit wins
    first = rows[0]
    assert first["STRUCTURE_NUMBER_008"] == "B161173HFDOT634" and first["BDEPT"] == "B-16-117"
    assert first["DATE_OPENED"] == "2026-12-05"
    assert first["EST_HOURS"] == "16"  # p75
    assert first["STATUS"] == "Scheduled"
    assert first["SOURCE"] == "AGENT DRAFT approved by A. Engineer"
    assert first["DATE_CLOSED"] == "" and first["ACTUAL_HOURS"] == ""


def test_undecided_items_not_exported():
    assert _rows(export_csv([DRAFT], {})) == []


def test_winter_flag_defers_and_edited_start_reschedules():
    winter = Flag(check="winter", level="warning", message="Blocked by winter ban until Apr 1, 2027.",
                  report_id=FINDING.report_id, sources=[])
    joint = DRAFT.model_copy(update={"work_type": "Reseal deck joint", "flags": [winter],
                                     "earliest_start": date(2027, 4, 1)})
    assert _rows(export_csv([joint], {joint.item_id: approve(joint.item_id)}))[0]["STATUS"] == "Deferred - winter"

    moved = approve(joint.item_id).model_copy(update={"action": "edit", "edits": {"earliest_start": "2027-01-20"}})
    assert _rows(export_csv([joint], {joint.item_id: moved}))[0]["STATUS"] == "Deferred - winter"
    later = moved.model_copy(update={"edits": {"earliest_start": "2027-05-03"}})
    assert _rows(export_csv([joint], {joint.item_id: later}))[0]["STATUS"] == "Scheduled"


def test_citations_csv_lists_finding_and_flag_sources():
    rows = _rows(export_citations_csv([DRAFT, SECOND], {DRAFT.item_id: approve(DRAFT.item_id)}))
    assert {r["item_id"] for r in rows} == {DRAFT.item_id}
    finding = rows[0]
    assert finding["used_for"] == "finding" and finding["page"] == "1" and finding["verified"] == "true"
    assert "exposed and section-lost rebar" in finding["quote"]
    assert any(r["used_for"] == "flag:inventory" and r["label"] == "DERIVED" for r in rows)


def test_repeated_source_is_one_row():
    cap = Flag(check="capacity", level="warning", message="ASAP but no capacity for 12 weeks.",
               report_id=FINDING.report_id, sources=[FINDING.citation])
    d = DRAFT.model_copy(update={"flags": [cap]})
    rows = _rows(export_citations_csv([d], {d.item_id: approve(d.item_id)}))
    assert len(rows) == 1 and rows[0]["used_for"] == "finding; flag:capacity"
