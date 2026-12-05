"""The data contract every workstream codes against. All models are JSON-serializable."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

Label = Literal["PUBLIC", "DERIVED", "SIMULATED"]
Severity = Literal["Minor", "Moderate", "Severe", "Critical"]
Urgency = Literal["Immediate", "ASAP", "Prioritize", "Schedule"]


class Citation(BaseModel):
    file: str  # path relative to data/, e.g. "bridges/docs/SIMULATED_inspection_reports/B-16-117_..."
    label: Label
    page: int | None = None  # 1-based, for PDFs
    row: str | None = None  # for CSVs, e.g. "WORK_ORDER_ID=WO-B-002041" or "NBI_YEAR=2023"
    quote: str = ""
    verified: bool | None = None  # None = not checkable (CSV rows)


class Finding(BaseModel):
    finding_id: str  # f"{report_id}#{n}", n from 1
    report_id: str
    component: str  # "DECK" | "SUPER" | "SUB" | "CULVERT" | "CHANNEL" | "OTHER"
    element: str  # e.g. "Piers"
    description: str
    quantity: float | None = None
    unit: str | None = None  # "SF" | "LF" | "EA" | "CY" | ...
    severity: Severity | None = None
    urgency: Urgency | None = None
    citation: Citation


class Report(BaseModel):
    report_id: str  # PDF file stem
    file: str  # relative to data/
    label: Label
    kind: str  # from filename: "routine" | "special" | ... ; "public" for PUBLIC files
    source: Literal["text", "ocr", "simparse"]
    br_dept_no: str | None  # "B-16-117"
    bin: str | None  # "3HF"
    structure_number_printed: str | None  # "B161173HFDOT634"
    town: str | None
    inspection_date: date | None
    structure_type: str | None
    ratings: dict[str, int | None]  # keys "58","59","60","61","62"
    recommended_freq_months: int | None
    findings: list[Finding]
    header_citation: Citation
    extraction_status: Literal["ok", "fallback", "failed"] = "ok"


class Flag(BaseModel):
    check: Literal[
        "identity", "inventory", "prior", "self", "rules", "work_orders",
        "quote", "capacity", "winter", "cold_weather", "code", "flood",
    ]
    level: Literal["conflict", "warning", "info"]
    message: str  # plain English, one sentence
    report_id: str
    finding_id: str | None = None
    sources: list[Citation]  # conflicts cite both sides


class CostBasis(BaseModel):
    pay_item: str
    description: str
    unit: str
    unit_low: float
    unit_high: float
    quantity_converted: float
    assumption: str  # e.g. "45 SF at 3 in average depth = 0.42 CY"
    citation: Citation  # DERIVED_unit_costs.csv row


class DraftWorkOrder(BaseModel):
    item_id: str  # = finding_id
    finding: Finding
    structure_number: str | None
    bdept: str | None
    town: str | None
    owner: Literal["MassDOT", "Town", "Other"]
    district: str | None  # "01" | "04" | "06"
    work_type: str
    category: Literal["Emergency", "Repair", "Preventive", "Routine"]
    needs_contractor: bool
    crew: str | None
    earliest_start: date | None
    est_hours: tuple[float, float] | None  # p25, p75 of past closed jobs
    hours_citation: Citation | None
    cost_low: float | None
    cost_high: float | None
    cost_basis: CostBasis | None
    flags: list[Flag]
    covered_by: list[str] = []  # existing WORK_ORDER_IDs
    notify_town: bool = False
    explanation: str = ""
    rank_reasons: list[str] = []


class Decision(BaseModel):
    item_id: str
    action: Literal["approve", "edit", "reject"]
    engineer: str
    reason: str = ""
    edits: dict[str, str] = {}
    at: datetime


class RunResult(BaseModel):
    as_of: date
    reports: list[Report]
    flags: list[Flag]
    drafts: list[DraftWorkOrder]
