"""Deterministic parser for the organizers' SIMULATED inspection report format.

Two uses: the fallback when Grok extraction fails on a SIMULATED text report, and the
ground truth that Grok's extraction is graded against (Task A5).

Page 1 text comes out of pymupdf one table cell per line:
  header labels, then values (BR. DEPT. NO., B.I.N., CITY/TOWN, STRUCTURE NO., DATE, DIST)
  CONDITION RATINGS: rows of ITEM / COMPONENT / RATING / CONDITION
  DEFICIENCY SUMMARY: rows of # / COMPONENT / ELEMENT / DESCRIPTION (may wrap) / QTY / SEVERITY / URGENCY
  ending at the "Severity: Minor / ..." legend.
"""

import re
from datetime import date, datetime
from pathlib import Path

from triage.data import rating_int
from triage.extract.pages import page_texts
from triage.models import Citation, Finding, Report
from triage.paths import rel_to_data, safe_path

SEVERITIES = {"Minor", "Moderate", "Severe", "Critical"}
URGENCIES = {"Immediate", "ASAP", "Prioritize", "Schedule"}
COMPONENTS = {"DECK", "SUPER", "SUB", "CULVERT", "CHANNEL"}
RATING_ITEMS = ("58", "59", "60", "61", "62")

_FILENAME = re.compile(
    r"^(?P<bdept>[A-Z]-\d{2}-\d{3})_(?P<bin>[A-Z0-9]{3})_(?P<town>.+)_(?P<kind>[a-z]+)_"
    r"(?P<date>\d{4}-\d{2}-\d{2})(?:_SCANNED)?$"
)
_QTY = re.compile(r"^(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>[A-Z]{1,3})$")


class ParseError(ValueError):
    """The file does not follow the SIMULATED report format."""


def parse_filename(stem: str) -> tuple[str, str, str, str, date]:
    """'<BDEPT>_<BIN>_<Town>_<kind>_<YYYY-MM-DD>[_SCANNED]' -> (bdept, bin, town, kind, date)."""
    m = _FILENAME.match(stem)
    if not m:
        raise ValueError(f"not a SIMULATED report file name: {stem}")
    return (
        m["bdept"],
        m["bin"],
        m["town"].replace("_", " "),
        m["kind"],
        date.fromisoformat(m["date"]),
    )


def _label_for(path: Path) -> str:
    prefix = path.parent.name.split("_", 1)[0]
    if prefix not in {"PUBLIC", "DERIVED", "SIMULATED"}:
        raise ParseError(f"cannot tell the data label from folder {path.parent.name}")
    return prefix


def _value_after(lines: list[str], label: str, offset: int = 1) -> str:
    try:
        return lines[lines.index(label) + offset].strip()
    except (ValueError, IndexError) as exc:
        raise ParseError(f"missing '{label}'") from exc


def _parse_header(lines: list[str]) -> dict:
    # The six values follow the "2 - DIST" label, in label order.
    start = lines.index("2 - DIST") + 1 if "2 - DIST" in lines else None
    if start is None:
        raise ParseError("missing header block")
    bdept, bin_, town, structno, date_text = (v.strip() for v in lines[start : start + 5])
    try:
        inspected = datetime.strptime(date_text.title(), "%b %d, %Y").date()
    except ValueError as exc:
        raise ParseError(f"bad inspection date '{date_text}'") from exc
    # Structure type is the last value before the "22 - OWNER" label.
    structure_type = _value_after(lines, "22 - OWNER", -1) or None
    return {
        "br_dept_no": bdept,
        "bin": bin_,
        "town": town,
        "structure_number_printed": structno,
        "inspection_date": inspected,
        "structure_type": structure_type,
    }


def _parse_ratings(lines: list[str]) -> dict[str, int | None]:
    try:
        start = lines.index("CONDITION RATINGS (NBI 0-9)")
        end = lines.index("DEFICIENCY SUMMARY")
    except ValueError as exc:
        raise ParseError("missing ratings table") from exc
    block = lines[start:end]
    ratings: dict[str, int | None] = {}
    for i, line in enumerate(block):
        if line.strip() in RATING_ITEMS and i + 2 < len(block):
            ratings[line.strip()] = rating_int(block[i + 2])  # ITEM, COMPONENT, RATING
    if set(ratings) != set(RATING_ITEMS):
        raise ParseError(f"ratings table incomplete: {sorted(ratings)}")
    return ratings


def _deficiency_rows(lines: list[str]) -> list[dict]:
    """Rows of the DEFICIENCY SUMMARY table, in order."""
    try:
        start = lines.index("URGENCY", lines.index("DEFICIENCY SUMMARY")) + 1
    except ValueError as exc:
        raise ParseError("missing deficiency table") from exc
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("Severity: Minor")), None)
    if end is None:
        raise ParseError("deficiency table has no end legend")
    body = [line.strip() for line in lines[start:end]]

    rows, i, expected = [], 0, 1
    while i < len(body):
        if body[i] != str(expected) or i + 1 >= len(body) or " / " not in body[i + 1]:
            i += 1  # e.g. the "- / - / No deficiencies requiring action were noted." placeholder
            continue
        component, element = (part.strip() for part in body[i + 1].split(" / ", 1))
        # Description runs until a line that is a quantity (or "-") followed by a severity.
        j = i + 2
        while j + 1 < len(body) and not (
            (_QTY.match(body[j]) or body[j] in {"-", "—"}) and body[j + 1] in SEVERITIES
        ):
            j += 1
        if j + 2 >= len(body):
            raise ParseError(f"deficiency row {expected} is incomplete")
        qty = _QTY.match(body[j])
        rows.append(
            {
                "component": component if component in COMPONENTS else "OTHER",
                "element": element,
                "description": " ".join(body[i + 2 : j]),
                "quantity": float(qty["num"].replace(",", "")) if qty else None,
                "unit": qty["unit"] if qty else None,
                "severity": body[j + 1],
                "urgency": body[j + 2] if body[j + 2] in URGENCIES else None,
            }
        )
        expected += 1
        i = j + 3
    return rows


def parse_simulated(path: Path) -> Report:
    """Parse one SIMULATED text report into a Report. Raises ParseError on an unexpected layout."""
    path = safe_path(path)
    texts = page_texts(path)
    if not texts or not texts[0].strip():
        raise ParseError(f"{path.name} has no text on page 1 (scanned?)")
    lines = texts[0].splitlines()
    label = _label_for(path)
    file = rel_to_data(path)
    report_id = path.stem
    _, _, _, kind, _ = parse_filename(report_id)
    header = _parse_header(lines)

    findings = [
        Finding(
            finding_id=f"{report_id}#{n}",
            report_id=report_id,
            citation=Citation(file=file, label=label, page=1, quote=row["description"], verified=True),
            **row,
        )
        for n, row in enumerate(_deficiency_rows(lines), start=1)
    ]
    freq = re.search(r"current frequency of (\d+) months", " ".join(" ".join(texts).split()))

    return Report(
        report_id=report_id,
        file=file,
        label=label,
        kind=kind,
        source="simparse",
        ratings=_parse_ratings(lines),
        recommended_freq_months=int(freq.group(1)) if freq else None,
        findings=findings,
        header_citation=Citation(
            file=file, label=label, page=1, quote=header["structure_number_printed"], verified=True
        ),
        **header,
    )
