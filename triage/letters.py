"""Grok drafts the two documents that follow triage: a memo to the District Highway Director
and a letter to a town about its bridge (with a Municipal Small Bridge Program eligibility check).

Grok gets only facts computed here (findings, costs, citations, NBI fields), never file paths
it could open. Every draft is a starting point the engineer edits and sends; a template is
used when Grok is unavailable. Model calls are logged through triage.grok.chat_json.
"""

import json
from datetime import date

from pydantic import BaseModel

from triage.config import AS_OF, PROMPT_VERSION, URGENCY_RANK
from triage.data import load_bridges
from triage.explain import _clean_place
from triage.guardrails import WRITING_GUARDRAILS, safe_text
from triage.models import DraftWorkOrder, Flag

M_PER_FT = 0.3048
SMALL_MIN_FT, SMALL_MAX_FT = 10, 20
PROGRAM_FILE = "bridges/rules/DERIVED_small_bridge_program.md"
DISTRICT_OFFICE = {"01": "MassDOT District 1 (Lenox)", "06": "MassDOT District 6 (Boston)"}


class Letter(BaseModel):
    subject: str
    body: str


def _src(d: DraftWorkOrder) -> str:
    c = d.finding.citation
    return f"{c.file.rsplit('/', 1)[-1]}, p. {c.page or '-'}"


def _money(d: DraftWorkOrder) -> str:
    if d.cost_low is None or d.cost_high is None:
        return "not costed"
    return f"${d.cost_low:,.0f} to ${d.cost_high:,.0f} (material only)"


def _when(x: date | None) -> str:
    return f"{x:%b} {x.day}, {x.year}" if x else "not scheduled"


def item_facts(d: DraftWorkOrder) -> dict:
    f = d.finding
    return {
        "bridge": d.bdept, "town": d.town, "owner": d.owner,
        "finding": f"{f.element}: {f.description}",
        "severity": f.severity, "urgency": f.urgency,
        "work": d.work_type, "crew": d.crew or ("town" if d.owner == "Town" else "none assigned"),
        "earliest_start": _when(d.earliest_start), "cost": _money(d),
        "source": _src(d), "data_label": f.citation.label,
        "conflicts": [fl.message for fl in d.flags if fl.level == "conflict"],
        "warnings": [fl.message for fl in d.flags if fl.level == "warning"
                     and fl.check in ("flood", "capacity", "winter")],
    }


# ---------- memo to the District Highway Director ----------

MEMO_SYSTEM = (
    "You write for a MassDOT District Bridge Engineer. Draft a one-page internal memo to the District "
    "Highway Director. Plain English a non-engineer can read. Use only the facts given: never invent "
    "numbers, dates, names or sources. After each bridge item put its source in square brackets exactly "
    "as given, e.g. [B-16-117_..._special_2023-12-03.pdf, p. 1]. Structure: one-paragraph summary; "
    "'Needs action' as a short list (bridge, town, what, when, cost, source); 'Records that disagree' if "
    "any; 'Decisions needed from you' (e.g. contractor funding, crew priority); one line saying items are "
    "drafts until signed and SIMULATED findings are synthetic test data, if any are SIMULATED. Under 350 words. "
    "Leave the signature as the engineer name given. Reply as JSON with 'subject' and 'body' (plain text)."
) + WRITING_GUARDRAILS


def memo_facts(drafts: list[DraftWorkOrder], district_name: str, engineer: str, approved: bool,
               flags: list[Flag]) -> dict:
    return {
        "date": _when(AS_OF), "district": district_name, "engineer": engineer or "[engineer name]",
        "items_are": "approved by the engineer" if approved else "proposed, not yet signed",
        "items": [item_facts(d) for d in drafts],
        "totals": {
            "work_orders": len(drafts),
            "immediate_or_asap": sum((d.finding.urgency or "") in ("Immediate", "ASAP") for d in drafts),
            "cost_low": sum(d.cost_low or 0 for d in drafts),
            "cost_high": sum(d.cost_high or 0 for d in drafts),
            "records_that_disagree": sum(f.level == "conflict" for f in flags),
            "flood_since_inspection": sum(f.check == "flood" for f in flags),
        },
    }


def template_memo(fx: dict) -> Letter:
    t = fx["totals"]
    lines = [
        f"TO: District Highway Director, {fx['district']}",
        f"FROM: {fx['engineer']}, District Bridge Engineer",
        f"DATE: {fx['date']}", "",
        f"{t['work_orders']} bridge work orders ({fx['items_are']}), {t['immediate_or_asap']} marked "
        f"Immediate or ASAP. Estimated material cost ${t['cost_low']:,.0f} to ${t['cost_high']:,.0f}. "
        f"{t['records_that_disagree']} report figures disagree with other records; "
        f"{t['flood_since_inspection']} bridges had a flood after their last inspection.", "",
        "NEEDS ACTION",
    ]
    for it in fx["items"]:
        lines.append(f"- {it['bridge']} {it['town']}: {it['finding']} ({it['urgency'] or 'no urgency'}). "
                     f"{it['work']}, {it['crew']}, from {it['earliest_start']}. {it['cost']}. [{it['source']}]")
    lines += ["", "All items are drafts until signed by the District Bridge Engineer.",
              "SIMULATED findings are synthetic hackathon data, not real bridge conditions."]
    return Letter(subject=f"Bridge inspection backlog: {t['work_orders']} work orders for review", body="\n".join(lines))


def draft_memo(client, fx: dict) -> tuple[Letter, bool]:
    """(memo, made_by_grok). Falls back to the template when there is no client or Grok fails."""
    if client is None:
        return template_memo(fx), False
    from triage.grok import chat_json
    try:
        out = chat_json(client, [{"role": "system", "content": MEMO_SYSTEM},
                                 {"role": "user", "content": json.dumps(fx, default=str)}], Letter,
                        audit={"purpose": "director_memo", "prompt_version": PROMPT_VERSION,
                               "items": len(fx["items"])})
        checked = _checked(out, "director_memo")
        return (checked, True) if checked else (template_memo(fx), False)
    except Exception:  # noqa: BLE001 - the template keeps the page useful offline
        return template_memo(fx), False


# ---------- letter to a town (notify + Small Bridge Program check) ----------

def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _rating(x) -> int | None:
    s = str(x).strip()
    return int(s) if s.isdigit() else None


def eligibility(structure_number: str | None) -> dict:
    """Municipal Small Bridge Program check from NBI fields: town-owned, span 10-20 ft, need."""
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"] == structure_number] if structure_number else b.iloc[0:0]
    if rows.empty:
        return {"known": False, "eligible": False, "reasons": ["Bridge not found in the inventory."]}
    r = rows.iloc[0]
    span_m = _num(r.get("MAX_SPAN_LEN_MT_048"))
    span_ft = round(span_m / M_PER_FT) if span_m is not None else None
    ratings = {k: _rating(r.get(c)) for k, c in (("deck", "DECK_COND_058"), ("superstructure", "SUPERSTRUCTURE_COND_059"),
                                                 ("substructure", "SUBSTRUCTURE_COND_060"), ("culvert", "CULVERT_COND_062"))}
    known = [v for v in ratings.values() if v is not None]
    poor = bool(known) and min(known) <= 4
    posted = str(r.get("OPEN_CLOSED_POSTED_041", "")).strip().upper() in ("P", "B", "R", "D", "E")
    town_owned = str(r.get("OWNER_022", "")).strip().zfill(2) in ("03", "04")
    in_range = span_ft is not None and SMALL_MIN_FT <= span_ft <= SMALL_MAX_FT
    reasons = [
        f"Owner: {'town or city' if town_owned else 'not the town'} (NBI item 22 = {r.get('OWNER_022')}).",
        f"Longest span: {span_ft} ft (NBI item 48 = {span_m} m); the program covers spans of "
        f"{SMALL_MIN_FT} to {SMALL_MAX_FT} ft." if span_ft is not None else "Longest span not recorded (NBI item 48).",
        f"Condition: lowest rating {min(known) if known else 'n/a'} ({'Poor' if poor else 'not Poor'})"
        f"{', load-posted' if posted else ''}. The program favors structurally deficient or posted bridges.",
    ]
    return {
        "known": True, "eligible": town_owned and in_range, "priority": poor or posted,
        "span_ft": span_ft, "town_owned": town_owned, "poor": poor, "posted": posted, "reasons": reasons,
        "carries": _clean_place(r.get("FACILITY_CARRIED_007")), "crosses": _clean_place(r.get("FEATURES_DESC_006A")),
        "year_built": str(r.get("YEAR_BUILT_027", "")).strip(), "ratings": ratings,
    }


TOWN_SYSTEM = (
    "You write for a MassDOT District Bridge Engineer. Draft a short, courteous letter to a Massachusetts "
    "town's Department of Public Works about a bridge the town owns, based on a recent inspection. Plain "
    "English for town staff and select board members who are not engineers. Use only the facts given: "
    "never invent numbers, dates, programs, contacts or sources. Cover: what was found and how urgent "
    "(cite each finding's source in square brackets exactly as given); what the town should do and by when; "
    "the Municipal Small Bridge Program: say clearly whether the bridge appears eligible based on the "
    "eligibility facts and why (Phase 1 design and permitting up to $100,000, Phase 2 construction up to "
    "$500,000, applications through MassDOT Grant Central). If not eligible, say so and why, and invite "
    "them to contact the district about options without naming any other program. If any finding is "
    "SIMULATED, add one line that it is synthetic test data. Under 300 words. Sign as the engineer given, "
    "District Bridge Engineer, with the district office. Reply as JSON with 'subject' and 'body'."
) + WRITING_GUARDRAILS


def _checked(out: Letter, purpose: str) -> Letter | None:
    """The letter with links and paths removed, or None if it fails the guardrails (use the template)."""
    subject, body = safe_text(out.subject, purpose), safe_text(out.body, purpose)
    return Letter(subject=subject, body=body) if subject and body else None


def town_facts(drafts: list[DraftWorkOrder], engineer: str) -> dict:
    d0 = drafts[0]
    drafts = sorted(drafts, key=lambda d: -URGENCY_RANK.get(d.finding.urgency or "", 0))
    return {
        "date": _when(AS_OF), "engineer": engineer or "[engineer name]",
        "district_office": DISTRICT_OFFICE.get(d0.district or "", "MassDOT District Bridge Engineer"),
        "town": d0.town, "bridge": d0.bdept, "structure_number": d0.structure_number,
        "findings": [item_facts(d) for d in drafts],
        "small_bridge_program": eligibility(d0.structure_number),
        "program_source": PROGRAM_FILE,
    }


def template_town(fx: dict) -> Letter:
    e = fx["small_bridge_program"]
    lines = [f"To the {fx['town']} Department of Public Works,", "",
             f"A recent inspection of bridge {fx['bridge']}"
             + (f" ({e.get('carries')} over {e.get('crosses')})" if e.get("carries") else "")
             + " found the following:"]
    for it in fx["findings"]:
        lines.append(f"- {it['finding']} ({it['severity'] or '-'}, {it['urgency'] or 'no urgency'}). [{it['source']}]")
    lines += ["", "Municipal Small Bridge Program: this bridge "
              + ("appears eligible" if e.get("eligible") else "does not appear eligible") + "."]
    lines += [f"- {x}" for x in e.get("reasons", [])]
    lines += ["", "Please contact the district office to discuss next steps.", "",
              f"{fx['engineer']}, District Bridge Engineer, {fx['district_office']}"]
    if any(it["data_label"] == "SIMULATED" for it in fx["findings"]):
        lines += ["", "Note: SIMULATED findings are synthetic hackathon data, not real bridge conditions."]
    return Letter(subject=f"Bridge {fx['bridge']} inspection findings, {fx['town']}", body="\n".join(lines))


def draft_town_letter(client, fx: dict) -> tuple[Letter, bool]:
    if client is None:
        return template_town(fx), False
    from triage.grok import chat_json
    try:
        out = chat_json(client, [{"role": "system", "content": TOWN_SYSTEM},
                                 {"role": "user", "content": json.dumps(fx, default=str)}], Letter,
                        audit={"purpose": "town_letter", "prompt_version": PROMPT_VERSION, "bridge": fx["bridge"]})
        checked = _checked(out, "town_letter")
        return (checked, True) if checked else (template_town(fx), False)
    except Exception:  # noqa: BLE001
        return template_town(fx), False
