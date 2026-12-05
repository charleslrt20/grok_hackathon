"""Small hand-built model instances for tests that should not depend on the dataset."""

from datetime import date, datetime, timezone

from triage.models import (
    Citation,
    Decision,
    DraftWorkOrder,
    Finding,
    Flag,
    Report,
    RunResult,
)

SPECIAL_FILE = "bridges/docs/SIMULATED_inspection_reports/B-16-117_3HF_Boston_special_2023-12-03.pdf"

CITATION = Citation(
    file=SPECIAL_FILE,
    label="SIMULATED",
    page=1,
    quote="Pier 1 cap: large spall with exposed and section-lost rebar",
    verified=True,
)

FINDING = Finding(
    finding_id="B-16-117_3HF_Boston_special_2023-12-03#1",
    report_id="B-16-117_3HF_Boston_special_2023-12-03",
    component="SUB",
    element="Piers",
    description="Pier 1 cap: large spall with exposed and section-lost rebar; bearing seat cracked.",
    quantity=45,
    unit="SF",
    severity="Severe",
    urgency="ASAP",
    citation=CITATION,
)

REPORT = Report(
    report_id="B-16-117_3HF_Boston_special_2023-12-03",
    file=SPECIAL_FILE,
    label="SIMULATED",
    kind="special",
    source="simparse",
    br_dept_no="B-16-117",
    bin="3HF",
    structure_number_printed="B161173HFDOT634",
    town="BOSTON",
    inspection_date=date(2023, 12, 3),
    structure_type="Prestressed concrete Slab",
    ratings={"58": 5, "59": 5, "60": 4, "61": None, "62": None},
    recommended_freq_months=24,
    findings=[FINDING],
    header_citation=Citation(file=SPECIAL_FILE, label="SIMULATED", page=1),
)

FLAG = Flag(
    check="inventory",
    level="conflict",
    message="Substructure rated 4 in the report but 6 in the inventory.",
    report_id=REPORT.report_id,
    sources=[
        Citation(file=SPECIAL_FILE, label="SIMULATED", page=1, quote="SUBSTRUCTURE 4"),
        Citation(file="bridges/DERIVED_rating_history.csv", label="DERIVED", row="NBI_YEAR=2023"),
    ],
)

DRAFT = DraftWorkOrder(
    item_id=FINDING.finding_id,
    finding=FINDING,
    structure_number="B161173HFDOT634",
    bdept="B-16-117",
    town="Boston",
    owner="MassDOT",
    district="06",
    work_type="Structural concrete repair (contract)",
    category="Repair",
    needs_contractor=True,
    crew="D6-CONTRACTOR",
    earliest_start=date(2027, 3, 1),
    est_hours=(8.0, 16.0),
    hours_citation=None,
    cost_low=1156.0,
    cost_high=2083.0,
    cost_basis=None,
    flags=[FLAG],
)

RUN = RunResult(as_of=date(2026, 12, 5), reports=[REPORT], flags=[FLAG], drafts=[DRAFT])


def approve(item_id: str) -> Decision:
    return Decision(
        item_id=item_id,
        action="approve",
        engineer="A. Engineer",
        at=datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc),
    )


def reject(item_id: str, reason: str) -> Decision:
    return Decision(
        item_id=item_id,
        action="reject",
        engineer="A. Engineer",
        reason=reason,
        at=datetime(2026, 12, 5, 12, 5, tzinfo=timezone.utc),
    )
