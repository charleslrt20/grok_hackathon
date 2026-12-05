"""The inspector's own MassDOT deficiency codes, read from a report's condition table.

MassDOT Bridge Inspection Handbook (BIH) section 4.6.4: the Team Leader gives each deficient
sub-element a code, a category (M Minor, S Severe/Major, C-S Critical-Structural, C-H
Critical-Hazard) and an urgency (P Prioritize, A ASAP, I Immediate), printed next to its
rating, e.g. "Girders or Beams 5 S-A". Grok's extraction reads the narrative and leaves
severity blank when the narrative states none; this fills it from the printed code. No model
call: plain text matching, same answer every time, and the table page is cited.
"""

import re

import pymupdf

from triage.models import Citation, Finding, Flag, Report
from triage.paths import safe_path

CATEGORY = {"M": "Minor", "S": "Severe", "C-S": "Critical", "C-H": "Critical"}
URGENCY = {"P": "Prioritize", "A": "ASAP", "I": "Immediate"}

# Table label -> (components it can apply to, words that identify the finding's element).
# Order matters: the first match wins, so specific labels come before general ones.
ELEMENTS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    ("Appr. Sidewalk Settlement", ("OTHER", "DECK"), ("approach sidewalk",)),
    ("Appr. Pavement Condition", ("OTHER",), ("approach pavement", "approach roadway", "approaches")),
    ("Wearing Surface", ("DECK",), ("wearing surface",)),
    ("Paint/Coating", ("SUPER",), ("paint", "coating")),
    ("Bearing Devices", ("SUPER", "SUB"), ("bearing",)),
    ("Girders or Beams", ("SUPER",), ("girder", "beam")),
    ("Pedestals", ("SUB",), ("pedestal",)),
    ("Bridge Seats", ("SUB",), ("bridge seat",)),
    ("Backwalls", ("SUB",), ("backwall",)),
    ("Scour", ("SUB", "CHANNEL"), ("scour", "footing")),
    ("Footings", ("SUB",), ("footing",)),
    ("Wingwalls", ("SUB",), ("wingwall",)),
    ("Breastwalls", ("SUB",), ("breastwall", "breast wall", "abutment")),
    ("Curbs", ("DECK", "OTHER"), ("curb",)),
    ("Sidewalks", ("DECK",), ("sidewalk",)),
    ("Parapets", ("DECK", "OTHER"), ("parapet",)),
    ("Railing", ("OTHER", "DECK"), ("railing",)),
    ("Deck Condition", ("DECK",), ("deck",)),
]

_LABELS = sorted({label for label, _, _ in ELEMENTS} | {"Paint / Coating"}, key=len, reverse=True)
_ROW = re.compile(
    r"(?<![A-Za-z.])(" + "|".join(re.escape(x) for x in _LABELS) + r")\s+(?:N\s+)?(\d)\s+(?:N\s+)?"
    r"(M|S|C-S|C-H)\s*[-/]\s*(P|A|I)\b",
    re.IGNORECASE,
)
TABLE_PAGES = 2  # the condition table is on the first page or two of a MassDOT routine report


def _canon(label: str) -> str:
    low = label.lower().replace(" / ", "/")
    return next(x for x, _, _ in ELEMENTS if x.lower() == low)


def table_codes(path) -> dict[str, dict]:
    """{table label: {rating, code, urgency, page, quote}} for every coded row found."""
    out: dict[str, dict] = {}
    with pymupdf.open(safe_path(path)) as doc:
        for page in range(min(TABLE_PAGES, len(doc))):
            text = " ".join(doc[page].get_text().split())
            for m in _ROW.finditer(text):
                label = _canon(m.group(1))
                if label not in out:  # first (page 1) occurrence wins
                    out[label] = {"rating": int(m.group(2)), "code": m.group(3).upper(),
                                  "urgency": m.group(4).upper(), "page": page + 1, "quote": m.group(0)}
    return out


def table_label(f: Finding) -> str | None:
    """Which condition-table row a finding belongs to, if any."""
    el = f.element.lower()
    for label, components, words in ELEMENTS:
        if f.component in components and any(w in el for w in words):
            return label
    return None


def apply_codes(r: Report) -> tuple[Report, list[Flag]]:
    """Fill blank severity/urgency on PUBLIC findings from the printed codes.
    Returns the updated report and one info flag per filled finding (citing the table)."""
    if r.label != "PUBLIC":
        return r, []
    try:
        codes = table_codes(r.file)
    except Exception:  # an unreadable PDF just keeps Grok's reading
        return r, []
    if not codes:
        return r, []
    findings, flags = [], []
    for f in r.findings:
        label = table_label(f)
        c = codes.get(label) if label else None
        if c is None or (f.severity is not None and f.urgency is not None):
            findings.append(f)
            continue
        update = {}
        if f.severity is None:
            update["severity"] = CATEGORY[c["code"]]
        if f.urgency is None:
            update["urgency"] = URGENCY[c["urgency"]]
        findings.append(f.model_copy(update=update))
        flags.append(Flag(
            check="code", level="info", report_id=r.report_id, finding_id=f.finding_id,
            message=(f"Severity and urgency from the inspector's deficiency code {c['code']}-{c['urgency']} "
                     f"for {label} in the condition table (MassDOT BIH 4.6.4)."),
            sources=[Citation(file=r.file, label=r.label, page=c["page"], quote=c["quote"])],
        ))
    return r.model_copy(update={"findings": findings}), flags
