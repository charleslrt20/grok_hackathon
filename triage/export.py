"""Task C4: approved drafts as CSV in the district's own work-order format, plus citations.

Only items the engineer approved or edited are exported. The work-order CSV has exactly the
columns of SIMULATED_work_orders.csv so it can be loaded wherever those orders already go.
"""

import csv
import io
from datetime import date

from triage.costs import hours_for
from triage.models import Citation, Decision, DraftWorkOrder
from triage.planning import WINTER_BANNED, _in_winter

WORK_ORDER_COLUMNS = [
    "WORK_ORDER_ID", "STRUCTURE_NUMBER_008", "BDEPT", "TOWN", "DATE_OPENED", "WORK_TYPE",
    "CATEGORY", "CREW", "EST_HOURS", "STATUS", "DATE_CLOSED", "ACTUAL_HOURS", "SOURCE",
]
CITATION_COLUMNS = ["item_id", "used_for", "file", "label", "page", "row", "quote", "verified"]


def _signed(drafts: list[DraftWorkOrder], decisions: dict[str, Decision]):
    """(draft, decision) for approved and edited items, in queue order."""
    for d in drafts:
        dec = decisions.get(d.item_id)
        if dec and dec.action in ("approve", "edit"):
            yield d, dec


def _edited(d: DraftWorkOrder, dec: Decision) -> tuple[str, str | None, date | None]:
    """(work_type, crew, earliest_start) after the engineer's edits."""
    e = dec.edits if dec.action == "edit" else {}
    work_type = e.get("work_type") or d.work_type
    crew = e.get("crew", d.crew) or None
    start = d.earliest_start
    if e.get("earliest_start"):
        start = date.fromisoformat(e["earliest_start"])
    return work_type, crew, start


def _status(d: DraftWorkOrder, dec: Decision, work_type: str, start: date | None) -> str:
    e = dec.edits if dec.action == "edit" else {}
    if "earliest_start" in e or "work_type" in e:
        winter = work_type in WINTER_BANNED and start is not None and _in_winter(start)
    else:
        winter = any(fl.check == "winter" for fl in d.flags)
    return "Deferred - winter" if winter else "Scheduled"


def _csv(columns: list[str], rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def export_csv(drafts: list[DraftWorkOrder], decisions: dict[str, Decision]) -> str:
    """Approved and edited items as work orders (same header as SIMULATED_work_orders.csv)."""
    rows = []
    for n, (d, dec) in enumerate(_signed(drafts, decisions), start=1):
        work_type, crew, start = _edited(d, dec)
        hours = d.est_hours if work_type == d.work_type else hours_for(work_type)[0]
        rows.append({
            "WORK_ORDER_ID": f"DRAFT-{n}",
            "STRUCTURE_NUMBER_008": d.structure_number or "",
            "BDEPT": d.bdept or "",
            "TOWN": d.town or "",
            "DATE_OPENED": dec.at.date().isoformat(),
            "WORK_TYPE": work_type,
            "CATEGORY": d.category,
            "CREW": crew or "",
            "EST_HOURS": f"{hours[1]:g}" if hours else "",
            "STATUS": _status(d, dec, work_type, start),
            "DATE_CLOSED": "",
            "ACTUAL_HOURS": "",
            "SOURCE": f"AGENT DRAFT approved by {dec.engineer}",
        })
    return _csv(WORK_ORDER_COLUMNS, rows)


def _cite_row(item_id: str, used_for: str, c: Citation) -> dict:
    return {
        "item_id": item_id,
        "used_for": used_for,
        "file": c.file,
        "label": c.label,
        "page": c.page if c.page is not None else "",
        "row": c.row or "",
        "quote": c.quote,
        "verified": "" if c.verified is None else str(c.verified).lower(),
    }


def export_citations_csv(drafts: list[DraftWorkOrder], decisions: dict[str, Decision]) -> str:
    """Every source behind each exported item: the finding, hours, cost and each flag.
    A source used more than once for an item is one row, with its uses joined by "; "."""
    rows: dict[tuple, dict] = {}
    for d, _ in _signed(drafts, decisions):
        uses = [("finding", d.finding.citation)]
        if d.hours_citation:
            uses.append(("hours", d.hours_citation))
        if d.cost_basis:
            uses.append(("cost", d.cost_basis.citation))
        uses += [(f"flag:{fl.check}", c) for fl in d.flags for c in fl.sources]
        for used_for, c in uses:
            key = (d.item_id, c.file, c.page, c.row, c.quote)
            if key in rows:
                if used_for not in rows[key]["used_for"].split("; "):
                    rows[key]["used_for"] += f"; {used_for}"
            else:
                rows[key] = _cite_row(d.item_id, used_for, c)
    return _csv(CITATION_COLUMNS, list(rows.values()))
