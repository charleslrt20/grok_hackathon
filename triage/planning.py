"""Task C1: turn a finding into a draft work order: work type, crew, earliest start.

All rules here are plain Python over the crews calendar and the bridge inventory.
Hours and cost come from triage.costs (C2); explanation and rank reasons are filled in C3.
"""

import re
from datetime import date

from triage.config import AS_OF, SEVERITY_RANK, URGENCY_RANK
from triage.data import bdept_bin_to_prefix, bridge_by_prefix, load_bridges, load_crews, owner_kind
from triage.costs import cost_for, cost_range, hours_for, missing_cost_reason
from triage.models import Citation, DraftWorkOrder, Finding, Flag, Report

CREWS_FILE = "bridges/SIMULATED_crews_calendar.csv"
BRIDGES_FILE = "bridges/DERIVED_bridges.csv"

# (work type, keywords, needs_contractor). First match wins. Keywords match at the start of a
# word in element + description (lowercase). A few entries carry extra conditions, see _matches.
# The four "(contract)" types are new; the rest reuse WORK_TYPE names from the work orders.
WORK_TYPES: list[tuple[str, list[str], bool]] = [
    ("Scour countermeasures (contract)", ["scour", "undermin", "erosion"], True),
    ("Bearing replacement (contract)", ["replace", "failed", "frozen"], True),  # + "bearing"
    # SUB/SUPER only; also any SUB/SUPER finding >= Severe that mentions paint, corrosion or rust.
    ("Structural steel repair (contract)", ["section loss", "crack in weld", "fracture", "rusted"], True),
    ("Structural concrete repair (contract)", ["exposed rebar"], True),  # or SUB/SUPER >= Severe
    ("Emergency shoring / temporary repair", [], True),  # urgency Immediate on SUB/SUPER
    ("Reseal deck joint", ["joint"], False),  # DECK only, not deck repairs near joints
    ("Patch potholes on bridge deck", ["pothole", "wearing surface"], False),
    ("Seal deck cracks", ["crack"], False),  # + component DECK
    ("Spot-paint corroded steel", ["paint", "corro"], False),
    ("Clean and lubricate bearings", ["bearing"], False),  # not when the bearing seat is spalled
    ("Clean deck drains and scuppers", ["drain", "scupper"], False),
    ("Remove debris at piers / upstream face", ["debris"], False),
    ("Clear vegetation from abutments and wingwalls", ["vegetation"], False),
    ("Repair guardrail / bridge railing after collision", ["rail", "guardrail"], False),
    ("Install / replace signs (clearance, posting, object markers)", ["sign", "posting"], False),
    ("Deck concrete patching", [], False),  # any other DECK finding
]
FALLBACK_WORK_TYPE = "Engineer review needed"
STEEL_WORDS = ["paint", "corro", "rust", "steel"]
DECK_REPAIR_WORDS = ["partial-depth", "full-depth", "delamin"]

WINTER_BANNED = {"Reseal deck joint", "Seal deck cracks", "Deck concrete patching"}
CONCRETE_WORK_TYPES = {"Structural concrete repair (contract)", "Deck concrete patching"}
CAPACITY_DAYS = 14


def _has(text: str, keywords: list[str]) -> bool:
    return any(re.search(r"\b" + re.escape(k), text) for k in keywords)


def _matches(name: str, keywords: list[str], f: Finding, text: str) -> bool:
    structural = f.component in ("SUB", "SUPER")
    severe = SEVERITY_RANK.get(f.severity or "", 0) >= SEVERITY_RANK["Severe"]
    if name == "Structural steel repair (contract)":
        return structural and (_has(text, keywords) or (severe and _has(text, STEEL_WORDS)))
    if name == "Structural concrete repair (contract)":
        return structural and (_has(text, keywords) or severe)
    if name == "Clean and lubricate bearings":
        return _has(text, keywords) and not _has(text, ["spall"])
    if name == "Bearing replacement (contract)":
        return _has(text, ["bearing"]) and _has(text, keywords)
    if name == "Emergency shoring / temporary repair":
        return structural and f.urgency == "Immediate"
    if name == "Reseal deck joint":
        return f.component == "DECK" and _has(text, keywords) and not _has(text, DECK_REPAIR_WORDS)
    if name == "Seal deck cracks":
        return f.component == "DECK" and _has(text, keywords)
    if name == "Deck concrete patching":
        return f.component == "DECK"
    return _has(text, keywords)


def work_type_for(f: Finding) -> tuple[str, bool]:
    """(work type, needs_contractor) from the first matching row of WORK_TYPES."""
    text = f"{f.element} {f.description}".lower()
    for name, keywords, contractor in WORK_TYPES:
        if _matches(name, keywords, f, text):
            return name, contractor
    return FALLBACK_WORK_TYPE, False


def _district_crews(district: str | None):
    if district not in ("01", "06"):
        return None
    crews = load_crews()
    return crews[crews["CREW"].str.startswith(f"D{int(district)}-")]


def pick_crew(district: str | None, needs_contractor: bool) -> str | None:
    """Contractor work -> the district contractor; else the district BRG crew free soonest
    (tie -> most hours per week). None outside Districts 01 and 06."""
    crews = _district_crews(district)
    if crews is None:
        return None
    if needs_contractor:
        name = f"D{int(district)}-CONTRACTOR"
        return name if (crews["CREW"] == name).any() else None
    brg = crews[crews["CREW"].str.contains("-BRG")]
    if brg.empty:
        return None
    best = brg.sort_values(
        ["BOOKED_THROUGH", "HOURS_PER_WEEK_AVAILABLE"], ascending=[True, False], kind="stable"
    )
    return str(best.iloc[0]["CREW"])


def _crew_row(crew: str):
    crews = load_crews()
    rows = crews[crews["CREW"] == crew]
    return None if rows.empty else rows.iloc[0]


def _crew_citation(crew: str) -> Citation:
    return Citation(file=CREWS_FILE, label="SIMULATED", row=f"CREW={crew}")


def _in_winter(d: date) -> bool:
    return d.month == 12 or d.month <= 3


def _next_april_1(d: date) -> date:
    return date(d.year + 1 if d.month == 12 else d.year, 4, 1)


def earliest_start(crew: str | None, work_type: str, as_of: date = AS_OF) -> tuple[date | None, list[Flag]]:
    """max(as_of, BOOKED_THROUGH + 1 day), moved past the Dec 1 - Mar 31 ban when it applies.

    Returned flags carry an empty report_id; draft_for fills it in."""
    if crew is None:
        return None, []
    row = _crew_row(crew)
    if row is None:
        return None, []
    start = max(as_of, date.fromordinal(row["BOOKED_THROUGH"].toordinal() + 1))
    restriction = str(row["WINTER_RESTRICTION"])
    flags: list[Flag] = []
    if (
        restriction.startswith("No deck concrete or joint work")
        and work_type in WINTER_BANNED
        and _in_winter(start)
    ):
        start = _next_april_1(start)
        flags.append(Flag(
            check="winter", level="warning", report_id="",
            message=f"Blocked by winter ban until {start:%b} {start.day}, {start.year}.",
            sources=[_crew_citation(crew)],
        ))
    elif crew.endswith("-CONTRACTOR") and work_type in CONCRETE_WORK_TYPES and _in_winter(start):
        flags.append(Flag(
            check="cold_weather", level="info", report_id="",
            message="Concrete placement only with cold-weather protection.",
            sources=[_crew_citation(crew)],
        ))
    return start, flags


def _category(f: Finding, needs_contractor: bool):
    if f.urgency == "Immediate":
        return "Emergency"
    if needs_contractor or f.urgency == "ASAP":
        return "Repair"
    if f.urgency == "Prioritize":
        return "Preventive"
    return "Routine"


def _find_bridge(r: Report):
    if r.br_dept_no and r.bin:
        b = bridge_by_prefix(bdept_bin_to_prefix(r.br_dept_no, r.bin))
        if b is not None:
            return b
    if r.structure_number_printed:
        bridges = load_bridges()
        hits = bridges[bridges["STRUCTURE_NUMBER_008"] == r.structure_number_printed.strip().upper()]
        if not hits.empty:
            return hits.iloc[0]
    return None


def draft_for(f: Finding, r: Report) -> DraftWorkOrder:
    """A draft work order with everything except explanation and rank reasons."""
    work_type, needs_contractor = work_type_for(f)
    bridge = _find_bridge(r)
    sn = bridge["STRUCTURE_NUMBER_008"] if bridge is not None else None
    owner = owner_kind(bridge["OWNER_022"]) if bridge is not None else "Other"
    district = str(bridge["HIGHWAY_DISTRICT_002"]).zfill(2) if bridge is not None else None
    town = (bridge["TOWN"] if bridge is not None else None) or r.town
    bridge_cite = Citation(file=BRIDGES_FILE, label="DERIVED", row=f"STRUCTURE_NUMBER_008={sn}")

    flags: list[Flag] = []
    crew = None
    notify_town = False
    if bridge is None:
        flags.append(Flag(
            check="capacity", level="info", report_id=r.report_id,
            message="Bridge not found in the inventory, so no crew could be assigned.",
            sources=[r.header_citation],
        ))
    elif owner == "Town":
        notify_town = True
    elif owner == "Other":
        flags.append(Flag(
            check="capacity", level="info", report_id=r.report_id,
            message="Bridge is owned by another agency, not MassDOT or a town; refer to the owner.",
            sources=[bridge_cite],
        ))
    else:
        crew = pick_crew(district, needs_contractor)
        if crew is None:
            flags.append(Flag(
                check="capacity", level="info", report_id=r.report_id,
                message=f"No district crew in the data for District {district}.",
                sources=[bridge_cite],
            ))

    start, start_flags = earliest_start(crew, work_type)
    flags.extend(start_flags)
    if (
        crew is not None and start is not None
        and URGENCY_RANK.get(f.urgency or "", 0) >= URGENCY_RANK["ASAP"]
        and (start - AS_OF).days > CAPACITY_DAYS
    ):
        days = (start - AS_OF).days
        flags.append(Flag(
            check="capacity", level="warning", report_id=r.report_id,
            message=f"{f.urgency} but no capacity for {days // 7} weeks.",
            sources=[f.citation, _crew_citation(crew)],
        ))

    hours, hours_cite = hours_for(work_type)
    basis = cost_for(work_type, f.quantity, f.unit)
    cost_low, cost_high = cost_range(basis)
    reason = missing_cost_reason(work_type, f.quantity, f.unit)
    if reason:
        flags.append(Flag(check="rules", level="info", report_id=r.report_id, message=reason,
                          sources=[f.citation]))

    flags = [fl.model_copy(update={"report_id": r.report_id, "finding_id": f.finding_id}) for fl in flags]
    return DraftWorkOrder(
        item_id=f.finding_id,
        finding=f,
        structure_number=sn,
        bdept=r.br_dept_no,
        town=town,
        owner=owner,
        district=district,
        work_type=work_type,
        category=_category(f, needs_contractor),
        needs_contractor=needs_contractor,
        crew=crew,
        earliest_start=start,
        est_hours=hours,
        hours_citation=hours_cite,
        cost_low=cost_low,
        cost_high=cost_high,
        cost_basis=basis,
        flags=flags,
        notify_town=notify_town,
    )
