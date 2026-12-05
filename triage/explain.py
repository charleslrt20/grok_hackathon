"""Task C3: one plain-English sentence per draft work order.

Grok writes it from the draft's facts only (no file paths, no free text beyond the finding).
If Grok fails or breaks the rules, a template sentence is used instead. Grok sentences are
cached in the store; template sentences are not, so a later run can still get Grok's.
"""

import hashlib
import json

from pydantic import BaseModel

from triage.config import PROMPT_VERSION
from triage.data import load_bridges
from triage.grok import GrokError, chat_json
from triage.guardrails import WRITING_GUARDRAILS, safe_text
from triage.models import DraftWorkOrder
from triage.store import get_store

MAX_WORDS = 30
_TYPE_CODES = {"HWY", "RR", "COMB", "WATER", "PED", "OTHER"}
_ACRONYMS = {"MBTA", "CSX", "DCR", "US", "I-90", "I-93", "I-95", "MA"}

SYSTEM = (
    "You write one sentence for a MassDOT District Bridge Engineer's action queue. "
    f"Plain English a non-engineer can read, at most {MAX_WORDS} words. "
    "Use only the facts in the JSON; do not add numbers, causes or advice that are not there. "
    "Say which bridge and element, what is wrong, and what is proposed and when. "
    "If label is SIMULATED, end with '(simulated finding)'. "
    'Reply as JSON: {"sentence": "..."}'
) + WRITING_GUARDRAILS


class Explanation(BaseModel):
    sentence: str


def _clean_place(text) -> str:
    words = str(text or "").split()
    if words and words[0].upper() in _TYPE_CODES and len(words) > 1:
        words = words[1:]
    return " ".join(w.upper() if w.upper() in _ACRONYMS else w.title() for w in words)


def _place(d: DraftWorkOrder) -> str | None:
    """'Bellevue St over MBTA' from the inventory, or None."""
    if not d.structure_number:
        return None
    b = load_bridges()
    rows = b[b["STRUCTURE_NUMBER_008"] == d.structure_number]
    if rows.empty:
        return None
    row = rows.iloc[0]
    carried, crossed = _clean_place(row["FACILITY_CARRIED_007"]), _clean_place(row["FEATURES_DESC_006A"])
    return f"{carried} over {crossed}" if carried and crossed else (carried or crossed or None)


def _when(d: DraftWorkOrder) -> str:
    who = "contractor" if d.needs_contractor else (d.crew or "district crew")
    if d.owner == "Town":
        return "town to be notified"
    if d.crew is None:
        return "no district crew available; engineer to assign"
    if d.earliest_start:
        return f"{who} work proposed from {d.earliest_start:%b} {d.earliest_start.day}, {d.earliest_start.year}"
    return f"{who} work proposed"


def facts(d: DraftWorkOrder) -> dict:
    """What Grok may use. No file paths, quotes or citations."""
    f = d.finding
    return {
        "bridge": d.bdept,
        "town": d.town,
        "location": _place(d),
        "owner": d.owner,
        "element": f.element,
        "finding": f.description,
        "quantity": f"{f.quantity:g} {f.unit}" if f.quantity is not None and f.unit else None,
        "severity": f.severity,
        "urgency": f.urgency,
        "label": f.citation.label,
        "proposed_work": d.work_type,
        "crew": d.crew,
        "earliest_start": d.earliest_start.isoformat() if d.earliest_start else None,
        "cost_range_usd": [d.cost_low, d.cost_high] if d.cost_low is not None else None,
        "issues": [fl.message for fl in d.flags if fl.level in ("conflict", "warning")],
        "proposal": _when(d),
    }


def _first_clause(text: str, max_words: int = 10) -> str:
    clause = text.split(";")[0].split(". ")[0].strip().rstrip(".")
    words = clause.split()
    return " ".join(words[:max_words]) + ("..." if len(words) > max_words else "")


def template_explanation(d: DraftWorkOrder) -> str:
    f = d.finding
    where = _place(d)
    subject = f"{f.element} on {where}" if where else f.element
    bridge = f" ({d.bdept})" if d.bdept else ""
    sev = f"{f.severity.lower()} " if f.severity else ""
    what = _first_clause(f.description)
    what = what[0].lower() + what[1:] if what else what
    tail = " (simulated finding)" if f.citation.label == "SIMULATED" else ""
    return f"{subject}{bridge}: {sev}{what}; {_when(d)}.{tail}"


def _cache_key(d: DraftWorkOrder, fx: dict) -> str:
    digest = hashlib.sha256(json.dumps(fx, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return f"{d.item_id}@{digest}"


def _acceptable(sentence: str, d: DraftWorkOrder) -> str | None:
    s = " ".join((safe_text(sentence, "explain") or "").split())
    if not s or len(s.replace("(simulated finding)", "").split()) > MAX_WORDS:
        return None
    if d.finding.citation.label == "SIMULATED" and "simulated" not in s.lower():
        s = s.rstrip(".") + ". (simulated finding)"
    return s


def explain(client, d: DraftWorkOrder) -> str:
    """One sentence, at most 30 words, only facts in the draft; template on any Grok failure."""
    fx = facts(d)
    key = _cache_key(d, fx)
    store = get_store()
    cached = store.get_explanation(key, PROMPT_VERSION)
    if cached:
        return cached
    try:
        out = chat_json(
            client,
            [{"role": "system", "content": SYSTEM},
             {"role": "user", "content": json.dumps(fx, default=str)}],
            Explanation,
            audit={"item_id": d.item_id, "prompt_version": PROMPT_VERSION, "purpose": "explain"},
        )
    except GrokError:
        return template_explanation(d)
    sentence = _acceptable(out.sentence, d)
    if sentence is None:
        return template_explanation(d)
    store.put_explanation(key, PROMPT_VERSION, sentence)
    return sentence
