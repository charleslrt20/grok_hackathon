"""Task C3: priority order for the engineer's queue, with the reasons shown next to each item.

Sort keys, in order: urgency (Immediate first, none stated last), conflicts (more distinct
kinds of conflict first, none last), severity (Critical first), NBI lowest rating (lowest
first), ADT (busiest first). Counting conflict kinds, not just "any", lifts a bridge whose
report disagrees with several records (e.g. B-16-117) above one with a single mismatch.
"""

from triage.config import SEVERITY_RANK, URGENCY_RANK
from triage.data import load_bridges, rating_int
from triage.models import DraftWorkOrder, Flag

CONFLICT_WORDS = {
    "identity": "conflicts with bridge identity",
    "inventory": "conflicts with inventory",
    "prior": "conflicts with previous report",
    "self": "conflicts within report",
    "rules": "conflicts with inspection rules",
    "work_orders": "conflicts with work orders",
    "quote": "quote not verified",
}


def _bridge_numbers(structure_number: str | None) -> tuple[int | None, int | None]:
    """(LOWEST_RATING, ADT_029) from the inventory, None when unknown."""
    if not structure_number:
        return None, None
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"] == structure_number]
    if rows.empty:
        return None, None
    row = rows.iloc[0]
    adt = str(row["ADT_029"]).strip()
    return rating_int(row["LOWEST_RATING"]), int(adt) if adt.isdigit() else None


def _conflicts(d: DraftWorkOrder, report_flags: list[Flag]) -> list[Flag]:
    """Conflict flags on the draft, plus report-level ones for the same report or finding."""
    out = [fl for fl in d.flags if fl.level == "conflict"]
    for fl in report_flags:
        if (
            fl.level == "conflict"
            and fl.report_id == d.finding.report_id
            and fl.finding_id in (None, d.item_id)
            and fl not in out
        ):
            out.append(fl)
    return out


def rank(drafts: list[DraftWorkOrder], report_flags: list[Flag] | None = None) -> list[DraftWorkOrder]:
    """Drafts sorted for the queue, each with rank_reasons filled.

    report_flags (optional): flags from the report checks that are not attached to a draft;
    a conflict there counts for every draft from that report."""
    report_flags = report_flags or []
    keyed = []
    for d in drafts:
        f = d.finding
        urgency = URGENCY_RANK.get(f.urgency or "", 0)
        severity = SEVERITY_RANK.get(f.severity or "", 0)
        conflicts = _conflicts(d, report_flags)
        lowest, adt = _bridge_numbers(d.structure_number)

        reasons = [f.urgency or "no urgency stated"]
        kinds = list(dict.fromkeys(fl.check for fl in conflicts))
        reasons.extend(CONFLICT_WORDS.get(k, f"conflict ({k})") for k in kinds)
        if f.severity:
            reasons.append(f.severity)
        if lowest is not None:
            reasons.append(f"lowest rating {lowest}")
        if adt is not None:
            reasons.append(f"ADT {adt:,}")

        key = (
            -urgency,                      # 0 (none stated) sorts after every stated urgency
            -len(kinds),
            -severity,
            lowest if lowest is not None else 99,
            -(adt if adt is not None else -1),
            d.item_id,                     # stable, deterministic tie-break
        )
        keyed.append((key, d.model_copy(update={"rank_reasons": reasons})))
    return [d for _, d in sorted(keyed, key=lambda kd: kd[0])]
