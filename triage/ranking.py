"""Task C3: priority order for the engineer's queue, with the points behind each item shown.

Each draft gets a condition score from published sources, so the order can be defended item by item:

| Factor | Points | Source |
|---|---|---|
| Severity | Critical 40, Severe 30, Moderate 15, Minor 5 | inspector's code, MassDOT BIH 4.6.4 |
| Condition of the part the finding is on | rated 3 (Serious) +30, rated 4 (Poor) +25, rated 5 +10 | NBI items 58-62, FHWA coding guide |
| Load-carrying element | +15 (deck or joints +5) | girders, bearings, piers, abutments, footings, scour, culverts |
| Fracture-critical steel, scour-critical bridge | +10 each | NBI items 92A, 113 |
| Posted for load | +5 | NBI item 41 |
| Traffic | up to +10 | NBI items 29 (ADT) and 19 (detour) |
| Stated urgency | Immediate +20 (only on a Critical finding), ASAP +10 | BIH 4.6.4: Immediate is for C-S and C-H only |
| Condition conflicts | +10 each: rated worse than the inventory, or than the last report | checks.py |

Records conflicts (bridge identity, inspection interval, unverified quote, work orders) add no
points: they are shown as "records to check" and in the Reports to check tab.
A Critical finding (BIH 4.6.4), or a part rated 2 or less (FHWA: "critical condition"), always ranks above everything else.
"""

import math
import re

from triage.config import SEVERITY_RANK
from triage.data import load_bridges, rating_int
from triage.models import DraftWorkOrder, Flag, Report

SEVERITY_POINTS = {"Critical": 40, "Severe": 30, "Moderate": 15, "Minor": 5}
ITEM_FOR = {"DECK": "58", "SUPER": "59", "SUB": "60", "CHANNEL": "61", "CULVERT": "62"}
NBI_COLUMN = {"58": "DECK_COND_058", "59": "SUPERSTRUCTURE_COND_059", "60": "SUBSTRUCTURE_COND_060",
              "61": "CHANNEL_COND_061", "62": "CULVERT_COND_062"}
PART_NAME = {"58": "deck", "59": "superstructure", "60": "substructure", "61": "channel", "62": "culvert"}
LOAD_WORDS = ("girder", "beam", "stringer", "floorbeam", "bearing", "pier", "abutment", "breastwall",
              "breast wall", "footing", "pile", "cap", "scour", "undermin", "culvert", "barrel", "truss",
              "arch", "pedestal", "bridge seat", "load rating")
DECK_WORDS = ("deck", "joint", "wearing surface", "slab")
RECORD_CHECKS = {"identity": "bridge identity", "rules": "inspection rules", "self": "report consistency",
                 "work_orders": "work orders", "quote": "unverified quote", "inventory": "inventory"}
_INVENTORY_MSG = re.compile(r"rated (\d) in the (?:inspection )?report but (\d)")


def _bridge_row(structure_number: str | None):
    if not structure_number:
        return None
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"] == structure_number]
    return None if rows.empty else rows.iloc[0]


def _int(row, col) -> int | None:
    text = str(row.get(col, "")).strip() if row is not None else ""
    return int(text) if text.isdigit() else None


def _conflicts(d: DraftWorkOrder, report_flags: list[Flag]) -> list[Flag]:
    """Conflict flags on the draft, plus report-level ones for the same report or finding."""
    out = [fl for fl in d.flags if fl.level == "conflict"]
    for fl in report_flags:
        if (fl.level == "conflict" and fl.report_id == d.finding.report_id
                and fl.finding_id in (None, d.item_id) and fl not in out):
            out.append(fl)
    return out


def _worse_than_inventory(fl: Flag) -> bool:
    m = _INVENTORY_MSG.search(fl.message)
    return bool(m) and int(m.group(1)) < int(m.group(2))


def score(d: DraftWorkOrder, report_flags: list[Flag], report: Report | None) -> tuple[int, int, list[str], int | None]:
    """(tier, points, reasons, part rating). Tier 0 = always on top (Critical, or part rated 2 or less)."""
    f = d.finding
    row = _bridge_row(d.structure_number)
    pts, reasons = 0, []

    def add(n: int, why: str) -> None:
        nonlocal pts
        pts += n
        reasons.append(f"{why} +{n}" if n else why)

    if f.severity:
        add(SEVERITY_POINTS[f.severity], f.severity)
    else:
        add(0, "severity not coded by the inspector")

    item = ITEM_FOR.get(f.component)
    rating = None
    if item:
        rating = report.ratings.get(item) if report is not None else None
        if rating is None:
            rating = rating_int(row.get(NBI_COLUMN[item])) if row is not None else None
    if rating is not None and rating <= 3:
        add(30, f"{PART_NAME[item]} rated {rating} ({'Critical' if rating <= 2 else 'Serious'})")
    elif rating == 4:
        add(25, f"{PART_NAME[item]} rated 4 (Poor)")
    elif rating == 5:
        add(10, f"{PART_NAME[item]} rated 5")

    element = f.element.lower()  # the element itself, not its description ("leaking onto bearings" is a joint)
    if any(w in element for w in LOAD_WORDS) or f.component == "CULVERT":
        add(15, "load-carrying element")
    elif any(w in element for w in DECK_WORDS):
        add(5, "deck or joint")

    if row is not None:
        if f.component == "SUPER" and str(row.get("FRACTURE_092A", "")).startswith("Y"):
            add(10, "fracture-critical bridge")
        scour = _int(row, "SCOUR_CRITICAL_113")
        if f.component in ("SUB", "CHANNEL") and scour is not None and scour <= 3 and "scour" in f"{element} {f.description.lower()}":
            add(10, f"scour-critical bridge (item 113 = {scour})")
        if str(row.get("OPEN_CLOSED_POSTED_041", "")).strip() in ("P", "R"):
            add(5, "posted for load")
        adt, detour = _int(row, "ADT_029"), _int(row, "DETOUR_KILOS_019")
        traffic = min(7, round(1.75 * math.log10(adt + 1))) if adt else 0
        traffic += 3 if detour and detour >= 10 else 2 if detour and detour >= 3 else 1 if detour else 0
        if traffic:
            add(min(traffic, 10), f"ADT {adt:,}" + (f", {detour} km detour" if detour else "") if adt else f"{detour} km detour")

    if f.urgency == "Immediate":
        if f.severity == "Critical":
            add(20, "Immediate")
        else:
            add(0, "marked Immediate, but BIH 4.6.4 reserves Immediate for critical deficiencies: check the report")
    elif f.urgency == "ASAP":
        add(10, "ASAP")
    elif f.urgency:
        add(0, f.urgency)

    conflicts = _conflicts(d, report_flags)
    kinds = dict.fromkeys(fl.check for fl in conflicts)
    if "prior" in kinds:
        add(10, "worse than the previous report")
    if any(fl.check == "inventory" and _worse_than_inventory(fl) for fl in conflicts):
        add(10, "worse than the inventory")
    records = [RECORD_CHECKS[k] for k in kinds if k in RECORD_CHECKS
               and not (k == "inventory" and any(_worse_than_inventory(fl) for fl in conflicts if fl.check == k))]
    if records:
        add(0, "records to check: " + ", ".join(records))

    tier = 0 if f.severity == "Critical" or (rating is not None and rating <= 2) else 1
    return tier, pts, [f"score {pts}"] + reasons, rating


def rank(drafts: list[DraftWorkOrder], report_flags: list[Flag] | None = None,
         reports: list[Report] | None = None) -> list[DraftWorkOrder]:
    """Drafts sorted for the queue, each with rank_reasons filled.

    report_flags (optional): report-level flags not attached to a draft; a conflict there counts
    for every draft from that report. reports (optional): the reports, for the part's rating as
    printed (else the inventory's)."""
    report_flags = report_flags or []
    by_id = {r.report_id: r for r in reports or []}
    keyed = []
    for d in drafts:
        tier, pts, reasons, rating = score(d, report_flags, by_id.get(d.finding.report_id))
        key = (tier, -pts, -SEVERITY_RANK.get(d.finding.severity or "", 0),
               rating if rating is not None else 99, d.item_id)
        keyed.append((key, d.model_copy(update={"rank_reasons": reasons})))
    return [d for _, d in sorted(keyed, key=lambda kd: kd[0])]
