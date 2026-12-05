"""The in-app assistant: Grok answers questions about the run and guides the engineer through the app.

Grok gets read-only tools over the saved run (drafts, flags, citations, decisions) and the
bridge CSVs. It never sees file paths it could open: tools take bridge numbers and item ids,
not paths. Navigation is offered as buttons (actions) the user clicks; Grok cannot sign off.

Tests use a fake client (see tests/test_assistant.py); no real API calls.
"""

import hashlib
import json
import os
import re
from dataclasses import dataclass, field

import pandas as pd

from triage.audit import log_event
from triage.guardrails import (
    ASSISTANT_GUARDRAILS,
    BLOCKED_REPLY,
    check_question,
    check_reply,
    clamp_tool_args,
    clean_reply,
    log_blocked,
)
from triage.config import AS_OF, URGENCY_RANK
from triage.data import load_bridges, load_crews, load_work_orders, rating_int
from triage.models import Decision, DraftWorkOrder, Flag, Report, RunResult

DEFAULT_MODEL = "grok-4.6"
MAX_TOOL_ROUNDS = 5
MAX_HISTORY = 12  # past chat messages sent back to Grok
MAX_HISTORY_CHARS = 2000  # per past message
FOLLOWUP_MARK = "FOLLOWUPS:"

DISTRICT_FILTERS = {
    "D6 Boston": lambda d: d.owner == "MassDOT" and d.district == "06",
    "D1 Western MA": lambda d: d.owner == "MassDOT" and d.district == "01",
    "Towns": lambda d: d.owner == "Town",
    "All": lambda d: True,
}
PAGES = ["Most urgent", "Map", "All reports", "Work orders", "Conflicts", "Do these together", "Read a new report", "Memo to the Director", "Letters to towns", "Impact"]

SITE_GUIDE = """\
THE APP (Bridge Inspection Triage, a prototype for MassDOT District Bridge Engineers):
- Top bar: District picker (D6 Boston, D1 Western MA, Towns, All) filters everything. "Your name" field: \
the engineer must type a name before any sign-off.
- Tabs: "Most urgent" (cards of the reports that need action first; "Review this report" opens one), \
"Map" (bridges by urgency), "All reports" (searchable table of every report).
- "More" menu: "Work orders" (approved drafts, cost by crew, CSV download in the district's format), \
"Conflicts" (reports whose numbers disagree with other records), "Do these together" (jobs for the \
same crew at nearby bridges that might share one visit; straight-line distance, suggestions only), "Read a new report" (Grok reads a scanned \
PDF live and drafts work orders), "Memo to the Director" (Grok drafts a cited one-page memo to the District \
Highway Director from the approved or most urgent work orders), "Letters to towns" (Grok drafts a notice to the \
town that owns a bridge, with a Municipal Small Bridge Program eligibility check: town-owned, span 10-20 ft), "Impact" (time and cost savings for the pitch).
- Opening a report shows a step-by-step review: 1) the finding and the cited page of the PDF with the quote \
highlighted, 2) checks that fired (conflicts, warnings), 3) the proposed work (work type, crew, earliest \
start, editable), 4) cost range from real MassDOT bid prices, 5) sign-off: Approve, Edit or Reject (reject \
needs a reason). At the top of every report page, a foldable "story" shows the bridge's timeline \
(inspections, recorded rating changes, work orders), each step with its source. Beside the report, a "Next steps" \
panel offers: Find a way forward (blocked urgent work), Ask the inspector (draft email about a conflict), \
What am I missing? (hand-over readiness), Prepare my call (one-minute briefing). For these, call the next_step \
tool and answer from its facts. "Next urgent report" moves on. Nothing is final until an engineer signs.

HOW THE PIPELINE WORKS: Read (Grok extracts findings with a quote and page; code verifies the quote) -> \
Check (deterministic cross-checks: identity, report vs NBI inventory, report vs itself, FHWA inspection \
interval rule, previous report, existing work orders, NOAA floods in the county since the inspection on a bridge \
whose NBI scour code needs action) -> Plan (work type, crew, earliest start incl. the \
Dec 1-Mar 31 winter ban on deck and joint work, hours, cost) -> Explain -> Sign off.
Severity: Minor < Moderate < Severe < Critical. Urgency: Schedule < Prioritize < ASAP < Immediate. \
NBI condition ratings 0-9, 4 or lower is Poor. "N" = not applicable.
DATA LABELS: PUBLIC = real public data; DERIVED = built by the organizers from public sources; \
SIMULATED = synthetic hackathon data, NOT real bridge conditions.
"""

RULES = """\
You are the assistant inside this app. Users are bridge engineers and municipal staff, not programmers.
- Use the tools to look things up. Never invent bridge numbers, ratings, dates, costs or findings. If the \
tools do not have it, say so plainly.
- Cite sources for facts from reports or data, like "(B-16-117 special report, p. 1)" or \
"(DERIVED_rating_history.csv, NBI_YEAR=2023)". Say "SIMULATED" when a finding comes from simulated data.
- Be short and concrete: lead with the answer, then at most a few bullets. Plain English, explain jargon once.
- To guide the user, call show_in_app so a button appears that takes them there; describe the click path \
in words too. You cannot approve, edit or reject anything: tell them how to do it.
- Decisions belong to the engineer: recommend, never claim something is approved unless the data says so.
- End every reply with one line: "FOLLOWUPS: <question 1> | <question 2> | <question 3>" with three short \
follow-ups the user is likely to want next, written as the user would type them (max 8 words each). Nothing after that line.
"""


# ---------- knowledge over one run ----------


def _norm_bdept(s: str | None) -> str:
    """'b16117', 'B-16-117 ', 'B 16 117' -> 'B16117'."""
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _date(d) -> str | None:
    return d.isoformat() if d else None


def _where(c) -> str:
    name = c.file.rsplit("/", 1)[-1]
    if c.page:
        return f"{name}, p. {c.page}"
    return f"{name}, {c.row}" if c.row else name


@dataclass
class Knowledge:
    """Everything the tools can read: one saved run plus the engineer's decisions."""

    run: RunResult
    decisions: dict[str, Decision] = field(default_factory=dict)
    district: str = "All"
    page: str | None = None
    open_report: str | None = None
    actions: list[dict] = field(default_factory=list)  # filled by show_in_app during one answer

    @property
    def reports(self) -> dict[str, Report]:
        return {r.report_id: r for r in self.run.reports}

    def drafts(self, district: str | None = None) -> list[DraftWorkOrder]:
        keep = DISTRICT_FILTERS.get(district or self.district, DISTRICT_FILTERS["All"])
        return [d for d in self.run.drafts if keep(d)]

    def rank_of(self, item_id: str) -> int | None:
        for i, d in enumerate(self.run.drafts, start=1):
            if d.item_id == item_id:
                return i
        return None

    def status(self, item_id: str) -> str:
        dec = self.decisions.get(item_id)
        return {"approve": "approved", "edit": "approved with edits", "reject": "rejected"}[dec.action] if dec else "waiting for sign-off"


def _place(structure_number: str | None) -> str | None:
    if not structure_number:
        return None
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"] == structure_number]
    if rows.empty:
        return None
    r = rows.iloc[0]
    carried, crossed = str(r["FACILITY_CARRIED_007"]).strip().title(), str(r["FEATURES_DESC_006A"]).strip().title()
    return f"{carried} over {crossed}"


def _item_short(k: Knowledge, d: DraftWorkOrder) -> dict:
    f = d.finding
    return {
        "item_id": d.item_id,
        "queue_rank": k.rank_of(d.item_id),
        "bridge": d.bdept,
        "town": d.town,
        "element": f.element,
        "severity": f.severity,
        "urgency": f.urgency,
        "work": d.work_type,
        "crew": d.crew,
        "earliest_start": _date(d.earliest_start),
        "cost_usd": [d.cost_low, d.cost_high] if d.cost_low is not None else None,
        "conflicts": sum(fl.level == "conflict" for fl in d.flags),
        "label": f.citation.label,
        "status": k.status(d.item_id),
    }


def _flag_dict(fl: Flag) -> dict:
    return {"check": fl.check, "level": fl.level, "message": fl.message, "sources": [_where(s) for s in fl.sources]}


# ---------- tools ----------


def tool_overview(k: Knowledge, district: str | None = None) -> dict:
    ds = k.drafts(district)
    reports = {d.finding.report_id for d in ds}
    by_urg = {u: sum(d.finding.urgency == u for d in ds) for u in URGENCY_RANK}
    costed = [d for d in ds if d.cost_low is not None and d.cost_high is not None]
    conflict_reports = {d.finding.report_id for d in ds if any(f.level == "conflict" for f in d.flags)}
    signed = [d for d in ds if d.item_id in k.decisions]
    return {
        "district": district or k.district,
        "as_of": AS_OF.isoformat(),
        "reports": len(reports),
        "draft_work_orders": len(ds),
        "by_urgency": by_urg | {"none stated": sum(d.finding.urgency is None for d in ds)},
        "reports_with_conflicts": len(conflict_reports),
        "signed_off": len(signed),
        "waiting_for_sign_off": len(ds) - len(signed),
        "cost_range_usd_material_only": [sum(d.cost_low for d in costed), sum(d.cost_high for d in costed)],
        "not_costed": len(ds) - len(costed),
        "top_5_in_queue": [_item_short(k, d) for d in ds[:5]],
    }


def tool_search_items(
    k: Knowledge,
    district: str | None = None,
    urgency: str | None = None,
    bridge: str | None = None,
    town: str | None = None,
    has_conflict: bool | None = None,
    status: str | None = None,
    text: str | None = None,
    limit: int = 10,
) -> dict:
    ds = k.drafts(district)
    if urgency:
        ds = [d for d in ds if (d.finding.urgency or "").lower() == urgency.lower()]
    if bridge:
        ds = [d for d in ds if _norm_bdept(d.bdept) == _norm_bdept(bridge)]
    if town:
        ds = [d for d in ds if (d.town or "").lower() == town.lower()]
    if has_conflict is not None:
        ds = [d for d in ds if any(f.level == "conflict" for f in d.flags) == has_conflict]
    if status:
        want = status.lower()
        ds = [d for d in ds if k.status(d.item_id).startswith(want) or (want == "pending" and d.item_id not in k.decisions)]
    if text:
        t = text.lower()
        ds = [d for d in ds if t in f"{d.finding.element} {d.finding.description} {d.work_type}".lower()]
    limit = max(1, min(int(limit or 10), 25))
    return {"matches": len(ds), "items": [_item_short(k, d) for d in ds[:limit]]}


def tool_get_item(k: Knowledge, item_id: str) -> dict:
    d = next((x for x in k.run.drafts if x.item_id == item_id), None)
    if d is None:
        return {"error": f"No draft work order with id {item_id}."}
    f = d.finding
    out = _item_short(k, d) | {
        "location": _place(d.structure_number),
        "owner": d.owner,
        "district": d.district,
        "description": f.description,
        "quantity": f"{f.quantity:g} {f.unit}" if f.quantity is not None and f.unit else None,
        "source": _where(f.citation),
        "quote_verified": f.citation.verified,
        "category": d.category,
        "needs_contractor": d.needs_contractor,
        "est_hours": list(d.est_hours) if d.est_hours else None,
        "cost_basis": d.cost_basis.assumption if d.cost_basis else None,
        "cost_source": _where(d.cost_basis.citation) if d.cost_basis else None,
        "already_covered_by_work_orders": d.covered_by,
        "notify_town": d.notify_town,
        "explanation": d.explanation,
        "why_ranked_here": d.rank_reasons,
        "flags": [_flag_dict(fl) for fl in d.flags],
    }
    dec = k.decisions.get(item_id)
    if dec:
        out["decision"] = {"action": dec.action, "by": dec.engineer, "reason": dec.reason, "at": dec.at.isoformat()}
    return out


def tool_get_bridge(k: Knowledge, bridge: str) -> dict:
    key = _norm_bdept(bridge)
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"].str[:6].str.upper() == key[:6]] if len(key) >= 6 else b.iloc[0:0]
    if len(key) > 6:
        exact = rows[rows["STRUCTURE_NUMBER_008"].str[:9].str.upper() == key[:9]]
        rows = exact if not exact.empty else rows
    info: dict = {"bridge": bridge}
    if rows.empty:
        info["inventory"] = "Not in the NBI inventory file (DERIVED_bridges.csv)."
    else:
        r = rows.iloc[0]
        sn = str(r["STRUCTURE_NUMBER_008"])
        info["inventory"] = {
            "source": f"DERIVED_bridges.csv, STRUCTURE_NUMBER_008={sn}",
            "structure_number": sn,
            "location": _place(sn),
            "town": r["TOWN"],
            "district": r["HIGHWAY_DISTRICT_002"],
            "owner_code": r["OWNER_022"],
            "year_built": r["YEAR_BUILT_027"],
            "year_reconstructed": r["YEAR_RECONSTRUCTED_106"],
            "daily_traffic_adt": r["ADT_029"],
            "ratings_nbi": {
                "deck_58": rating_int(r["DECK_COND_058"]),
                "superstructure_59": rating_int(r["SUPERSTRUCTURE_COND_059"]),
                "substructure_60": rating_int(r["SUBSTRUCTURE_COND_060"]),
                "channel_61": rating_int(r["CHANNEL_COND_061"]),
                "culvert_62": rating_int(r["CULVERT_COND_062"]),
            },
            "bridge_condition": r["BRIDGE_CONDITION"],
            "open_closed_posted_041": r["OPEN_CLOSED_POSTED_041"],
            "scour_critical_113": r["SCOUR_CRITICAL_113"],
            "inspection_frequency_months": r["INSPECT_FREQ_MONTHS_091"],
            "last_inspection_090": r["DATE_OF_INSPECT_090"],
        }
        wo = load_work_orders()
        active = wo[(wo["STRUCTURE_NUMBER_008"] == sn) & (wo["STATUS"] != "Closed")]
        closed = wo[(wo["STRUCTURE_NUMBER_008"] == sn) & (wo["STATUS"] == "Closed")]
        info["work_orders"] = {
            "source": "SIMULATED_work_orders.csv",
            "active": [
                {"id": w.WORK_ORDER_ID, "type": w.WORK_TYPE, "status": w.STATUS, "crew": w.CREW,
                 "opened": w.DATE_OPENED.date().isoformat() if pd.notna(w.DATE_OPENED) else None}
                for w in active.itertuples()
            ][:10],
            "closed_count": len(closed),
        }
    def same_bridge(r: Report) -> bool:
        if _norm_bdept(r.br_dept_no) != key[:6]:
            return False
        return len(key) <= 6 or (r.bin or "").upper() == key[6:9]

    reps = [r for r in k.run.reports if same_bridge(r)]
    info["reports_in_this_run"] = [
        {"report_id": r.report_id, "kind": r.kind, "date": _date(r.inspection_date), "label": r.label,
         "ratings_in_report": r.ratings, "recommended_frequency_months": r.recommended_freq_months,
         "findings": len(r.findings)}
        for r in sorted(reps, key=lambda r: (r.inspection_date is None, r.inspection_date))
    ]
    ids = {r.report_id for r in reps}
    info["report_flags"] = [_flag_dict(f) for f in k.run.flags if f.report_id in ids and f.finding_id is None]
    info["draft_work_orders"] = [_item_short(k, d) for d in k.run.drafts if d.finding.report_id in ids]
    return info


def tool_list_conflicts(k: Knowledge, district: str | None = None, limit: int = 15) -> dict:
    ids = {d.finding.report_id for d in k.drafts(district)}
    conflicts = [f for f in k.run.flags if f.level == "conflict" and f.report_id in ids]
    limit = max(1, min(int(limit or 15), 30))
    return {"total": len(conflicts), "reports": len({f.report_id for f in conflicts}),
            "conflicts": [{"report_id": f.report_id} | _flag_dict(f) for f in conflicts[:limit]]}


def tool_crews(k: Knowledge, district: str | None = None) -> dict:
    c = load_crews()
    dist = {"D6 Boston": "06", "D1 Western MA": "01"}.get(district or k.district)
    if dist:
        c = c[c["CREW"].str.startswith(f"D{int(dist)}-")]
    return {
        "source": "SIMULATED_crews_calendar.csv",
        "crews": [
            {"crew": r.CREW, "size": r.CREW_SIZE, "hours_per_week": r.HOURS_PER_WEEK_AVAILABLE,
             "booked_through": str(r.BOOKED_THROUGH), "can_do": r.CAN_DO, "cannot_do": r.CANNOT_DO,
             "winter_restriction": r.WINTER_RESTRICTION}
            for r in c.itertuples()
        ],
    }


def tool_show_in_app(k: Knowledge, label: str, page: str | None = None, report_id: str | None = None,
                     item_id: str | None = None) -> dict:
    if report_id:
        if report_id not in k.reports:
            return {"error": f"Unknown report_id {report_id}. Use search_items or get_bridge to find it."}
        action = {"label": label[:60], "report_id": report_id, "item_id": item_id}
    elif page in PAGES:
        action = {"label": label[:60], "page": page}
    else:
        return {"error": f"Give report_id, or page as one of {PAGES}."}
    if action not in k.actions:
        k.actions.append(action)
    return {"ok": True, "note": "A button is now shown under your reply."}


NEXT_STEPS = ["find_way_forward", "ask_inspector", "bridge_story", "prepare_call", "what_am_i_missing",
              "do_together"]


def _item_for(k: Knowledge, item_id: str | None) -> DraftWorkOrder | None:
    if item_id:
        return next((d for d in k.run.drafts if d.item_id == item_id), None)
    if k.open_report:
        return next((d for d in k.run.drafts if d.finding.report_id == k.open_report), None)
    return None


def tool_next_step(k: Knowledge, action: str, item_id: str | None = None, bridge: str | None = None) -> dict:
    """The app's next-step helpers (triage.actions): facts computed in code, each with its sources."""
    from triage import actions as A

    if action == "do_together":
        from ui.geo import coords

        groups = A.job_groups(k.drafts(), k.decisions, coords, k.run.as_of)
        return {"groups": groups[:5], "total": len(groups),
                "note": "Straight-line distance only; no time or cost savings are claimed. Page: 'Do these together'."}
    if action == "bridge_story":
        b = bridge or (k.reports[k.open_report].br_dept_no if k.open_report in k.reports else None)
        if not b:
            return {"error": "Give bridge (BR. DEPT. NO., e.g. B-16-117)."}
        real = next((r.br_dept_no for r in k.run.reports if _norm_bdept(r.br_dept_no) == _norm_bdept(b)), None)
        if real is None:
            return {"error": f"No report for bridge {b} in this run."}
        return A.bridge_story(k.run, real, k.decisions)
    d = _item_for(k, item_id)
    if d is None and bridge:
        d = next((x for x in k.run.drafts if _norm_bdept(x.bdept) == _norm_bdept(bridge)), None)
    if d is None:
        return {"error": "Give item_id (or bridge), or open a report first."}
    dec = k.decisions.get(d.item_id)
    if action == "find_way_forward":
        return {"blocked": A.is_blocked(d, k.run.as_of), **A.way_forward(k.run, d)}
    if action == "ask_inspector":
        flags = [f for f in k.run.flags if f.report_id == d.finding.report_id and f.level == "conflict"]
        flags += [f for f in d.flags if f.level == "conflict" and f not in flags]
        if not flags:
            return {"note": "No conflicting records for this report, so there is nothing to ask the inspector."}
        return {"conflicts": [A.inspector_question(k.run, f) for f in flags[:3]]}
    if action == "prepare_call":
        return A.call_brief(k.run, d, dec)
    if action == "what_am_i_missing":
        return A.readiness(k.run, d, dec)
    return {"error": f"action must be one of {NEXT_STEPS}."}


_DISTRICT = {"type": "string", "enum": list(DISTRICT_FILTERS),
             "description": "Defaults to the district the user has selected."}
TOOLS = [
    {"type": "function", "function": {
        "name": "overview", "description": "Counts, urgency mix, conflicts, sign-off progress, total cost and the top 5 queue items for a district.",
        "parameters": {"type": "object", "properties": {"district": _DISTRICT}}}},
    {"type": "function", "function": {
        "name": "search_items", "description": "Find draft work orders (one per finding) in queue order by urgency, bridge (BR. DEPT. NO. like B-16-117), town, conflicts, sign-off status or text.",
        "parameters": {"type": "object", "properties": {
            "district": _DISTRICT,
            "urgency": {"type": "string", "enum": list(URGENCY_RANK)},
            "bridge": {"type": "string"}, "town": {"type": "string"},
            "has_conflict": {"type": "boolean"},
            "status": {"type": "string", "enum": ["pending", "approved", "rejected"]},
            "text": {"type": "string", "description": "words in the element, finding or work type, e.g. 'joint', 'scour'"},
            "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {
        "name": "get_item", "description": "Everything about one draft work order: finding, cited page, checks that fired with their sources, crew, start date, cost basis, explanation, why it is ranked there, decision.",
        "parameters": {"type": "object", "properties": {"item_id": {"type": "string"}}, "required": ["item_id"]}}},
    {"type": "function", "function": {
        "name": "get_bridge", "description": "One bridge: NBI inventory facts and ratings, its reports in this run, report-level flags, draft work orders and existing work orders.",
        "parameters": {"type": "object", "properties": {"bridge": {"type": "string", "description": "BR. DEPT. NO., e.g. B-16-117"}}, "required": ["bridge"]}}},
    {"type": "function", "function": {
        "name": "list_conflicts", "description": "Reports whose numbers disagree with another record (inventory, previous report, inspection rules), each citing both sources.",
        "parameters": {"type": "object", "properties": {"district": _DISTRICT, "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {
        "name": "crews", "description": "District crews: size, hours, booked-through date, what they can and cannot do, winter restriction.",
        "parameters": {"type": "object", "properties": {"district": _DISTRICT}}}},
    {"type": "function", "function": {
        "name": "next_step", "description": (
            "The app's next-step helpers, facts computed from the records with sources: find_way_forward (what blocks "
            "urgent work and options, never invents crews or dates), ask_inspector (both sides of a conflict and who to "
            "ask), bridge_story (timeline of inspections, recorded rating changes, work orders), prepare_call (who to "
            "call, what to ask, records to have ready), what_am_i_missing (Ready to hand over / Needs information / "
            "Needs engineer review, with each gap), do_together (jobs that could share one crew visit). item_id and "
            "bridge default to the open report."),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": NEXT_STEPS},
            "item_id": {"type": "string"}, "bridge": {"type": "string"}}, "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "show_in_app", "description": "Add a button under your reply that takes the user to a page or opens a report (optionally on one finding).",
        "parameters": {"type": "object", "properties": {
            "label": {"type": "string", "description": "button text, e.g. 'Open B-16-117 special report'"},
            "page": {"type": "string", "enum": PAGES},
            "report_id": {"type": "string"}, "item_id": {"type": "string"}}, "required": ["label"]}}},
]
_IMPL = {
    "overview": tool_overview, "search_items": tool_search_items, "get_item": tool_get_item,
    "get_bridge": tool_get_bridge, "list_conflicts": tool_list_conflicts, "crews": tool_crews,
    "show_in_app": tool_show_in_app, "next_step": tool_next_step,
}


def call_tool(k: Knowledge, name: str, arguments: str | dict | None) -> str:
    """Run one tool; always returns JSON text (errors included) so Grok can recover."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) and arguments.strip() else (arguments or {})
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
        fn = _IMPL.get(name)
        out = fn(k, **clamp_tool_args(args)) if fn else {"error": f"Unknown tool {name}."}
    except Exception as exc:  # noqa: BLE001 - tool errors go back to the model, never crash the UI
        out = {"error": f"{type(exc).__name__}: {exc}"}
    return json.dumps(out, default=str)[:12000]


# ---------- the conversation ----------


@dataclass
class Answer:
    text: str
    followups: list[str]
    actions: list[dict]
    ok: bool = True


def split_followups(text: str) -> tuple[str, list[str]]:
    """Strip the trailing 'FOLLOWUPS: a | b | c' line; return (answer, [a, b, c])."""
    idx = text.rfind(FOLLOWUP_MARK)
    if idx == -1:
        return text.strip(), []
    body, tail = text[:idx], text[idx + len(FOLLOWUP_MARK):]
    qs = [q.strip(" -*\n\"").strip() for q in tail.split("|")]
    return body.strip(), [q for q in qs if q][:3]


def context_line(k: Knowledge) -> str:
    where = f"the report {k.open_report}" if k.open_report else f"the '{k.page or 'Most urgent'}' tab"
    return (f"Today is {AS_OF:%b %d, %Y}. The user has district '{k.district}' selected and is looking at {where}. "
            f"Report ids look like 'B-16-117_3HF_Boston_special_2023-12-03'; item ids add '#n'.")


def starter_questions(k: Knowledge) -> list[str]:
    """Suggestions are the app's next-step helpers, fitted to where the user is."""
    if k.open_report:
        from triage import actions as A

        drafts = [d for d in k.run.drafts if d.finding.report_id == k.open_report]
        if not drafts:
            return ["Tell me this bridge's story", "Explain this report in plain English",
                    "Which jobs could we do together in one crew visit?"]
        qs = []
        if any(A.is_blocked(d, k.run.as_of) for d in drafts):
            qs.append("Find a way forward: what's blocking this work?")
        if any(f.report_id == k.open_report and f.level == "conflict" for f in k.run.flags):
            qs.append("What should I ask the inspector about the conflict?")
        qs += ["Tell me this bridge's story", "Prepare my phone call for this finding",
               "What am I missing before I hand this over?"]
        return qs[:4]
    return ["Which jobs could we do together in one crew visit?", "Which urgent jobs are blocked, and what can we do?",
            "Tell me the story of B-16-117", "What's still missing before work orders can go out?"]


def ask(client, k: Knowledge, history: list[dict], question: str, model: str | None = None) -> Answer:
    """One user turn: Grok may call tools for up to MAX_TOOL_ROUNDS, then answers.

    `history` is prior turns as [{"role": "user"|"assistant", "content": str}]. Never raises.
    """
    model = model or os.environ.get("GROK_ASSISTANT_MODEL") or os.environ.get("GROK_MODEL", DEFAULT_MODEL)
    k.actions = []
    gate = check_question(question)
    if not gate.ok:  # off-topic, prompt injection, too long: answered without calling Grok
        log_blocked("assistant", "question", gate.reason, question)
        return Answer(gate.reply, starter_questions(k)[:3], [])
    messages: list[dict] = [
        {"role": "system", "content": RULES + "\n" + SITE_GUIDE + "\n" + context_line(k) + "\n\n" + ASSISTANT_GUARDRAILS},
        *[{"role": m["role"], "content": str(m["content"])[:MAX_HISTORY_CHARS]}
          for m in history[-MAX_HISTORY:] if m.get("role") in ("user", "assistant")],
        {"role": "user", "content": question},
    ]
    qhash = hashlib.sha256(question.encode()).hexdigest()[:16]
    try:
        for round_no in range(1, MAX_TOOL_ROUNDS + 2):
            last = round_no > MAX_TOOL_ROUNDS
            kwargs = {"model": model, "messages": list(messages)}
            if not last:
                kwargs |= {"tools": TOOLS, "tool_choice": "auto"}
            resp = client.chat.completions.create(**kwargs)
            msg = resp.choices[0].message
            calls = list(getattr(msg, "tool_calls", None) or [])
            usage = getattr(resp, "usage", None)
            log_event("model_call", purpose="assistant", model=model, round=round_no, ok=True,
                      question_sha256=qhash, tools=[c.function.name for c in calls],
                      usage=usage.model_dump() if hasattr(usage, "model_dump") else None)
            if not calls:
                text, followups = split_followups(msg.content or "")
                if not text:
                    text = "I could not find an answer to that. Try asking about a bridge number or a tab."
                reason = check_reply(text)
                if reason:  # never show it: fixed reply, no buttons
                    log_blocked("assistant", "reply", reason, text)
                    return Answer(BLOCKED_REPLY, starter_questions(k)[:3], [])
                followups = [q for q in followups if check_question(q).ok and not check_reply(q)]
                actions = [a | {"label": clean_reply(a["label"])} for a in k.actions if not check_reply(a["label"])]
                return Answer(clean_reply(text), followups or starter_questions(k)[:3], actions)
            messages.append({
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [{"id": c.id, "type": "function",
                                "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
                               for c in calls],
            })
            for c in calls:
                messages.append({"role": "tool", "tool_call_id": c.id,
                                 "content": call_tool(k, c.function.name, c.function.arguments)})
        raise RuntimeError("no answer after the tool rounds")
    except Exception as exc:  # noqa: BLE001 - the chat must never take the app down
        log_event("model_call", purpose="assistant", model=model, ok=False, question_sha256=qhash,
                  error=str(exc)[:500])
        return Answer(
            "Sorry, I couldn't reach Grok just now, so I can't answer that. Everything else in the app "
            "works without me; try again in a moment.",
            starter_questions(k)[:3], list(k.actions), ok=False,
        )
