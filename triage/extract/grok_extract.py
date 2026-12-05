"""Grok reads a report's pages and returns deficiencies, each with a page and a verbatim quote.

Code, not Grok, then checks every quote against the page text (verify.py). Grok does
language only; nothing here decides priority, dates or money.
"""

import base64
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from triage.config import PROMPT_VERSION
from triage.data import rating_int
from triage.extract.pages import page_png, page_texts
from triage.extract.simparse import ParseError, parse_filename, parse_simulated
from triage.extract.verify import verify_quote
from triage.grok import DEFAULT_MODEL, GrokError, chat_json
from triage.guardrails import DOCUMENT_IS_DATA
from triage.models import Citation, Finding, Report
from triage.paths import rel_to_data, safe_path

CHUNK_PAGES = 6

SYSTEM_PROMPT = """You extract deficiencies from a bridge inspection report for a MassDOT District Bridge Engineer.

Rules:
- Use only what the pages say. Return null when a field is not stated. Never guess.
- One finding per distinct deficiency the report lists or describes (a damaged element, a defect, a recommended repair). Skip photo captions that repeat a finding.
- component: DECK, SUPER (superstructure, incl. bearings and joints on beams), SUB (abutments, piers, wingwalls), CULVERT, CHANNEL (scour, embankment, channel protection), or OTHER (railings, approaches, signs, utilities).
- severity must be one of Minor, Moderate, Severe, Critical, or null if the report does not state it.
- urgency must be one of Immediate, ASAP, Prioritize, Schedule, or null if the report does not state it.
- quantity and unit only when the report gives them (unit like SF, LF, EA, CY).
- page: the page number from the === PAGE n === marker where the quote appears.
- quote: copy the words verbatim from that page, at most 200 characters. Do not paraphrase, fix typos or join text from different places.
- Header: BR. DEPT. NO. looks like B-16-117; BIN is 3 characters like 3HF; NBI ratings are 0-9 or N for items 58 deck, 59 superstructure, 60 substructure, 61 channel, 62 culvert. inspection_date as YYYY-MM-DD.
- If these pages contain no header information, return null for header fields."""

ComponentOut = Literal["DECK", "SUPER", "SUB", "CULVERT", "CHANNEL", "OTHER"]


class FindingOut(BaseModel):
    component: ComponentOut
    element: str = Field(description="Element name, e.g. 'Piers', 'Deck joints', 'Bearings'")
    description: str = Field(description="One plain-English sentence describing the deficiency")
    quantity: float | None
    unit: str | None
    severity: Literal["Minor", "Moderate", "Severe", "Critical"] | None
    urgency: Literal["Immediate", "ASAP", "Prioritize", "Schedule"] | None
    page: int
    quote: str


class ExtractionOut(BaseModel):
    br_dept_no: str | None
    bin: str | None
    structure_number_printed: str | None
    town: str | None
    inspection_date: str | None
    structure_type: str | None
    rating_deck: str | None
    rating_superstructure: str | None
    rating_substructure: str | None
    rating_channel: str | None
    rating_culvert: str | None
    recommended_freq_months: int | None
    findings: list[FindingOut]


_HEADER_FIELDS = (
    "br_dept_no", "bin", "structure_number_printed", "town", "inspection_date", "structure_type",
    "rating_deck", "rating_superstructure", "rating_substructure", "rating_channel", "rating_culvert",
    "recommended_freq_months",
)
_RATING_KEYS = {
    "58": "rating_deck", "59": "rating_superstructure", "60": "rating_substructure",
    "61": "rating_channel", "62": "rating_culvert",
}


def _label_and_kind(path: Path) -> tuple[str, str]:
    label = path.parent.name.split("_", 1)[0]
    if label == "PUBLIC":
        return "PUBLIC", "public"
    try:
        return label, parse_filename(path.stem)[3]
    except ValueError:
        return label, "unknown"


def _parse_date(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _chunk_message(pages: list[str], first_page: int) -> str:
    parts = [f"=== PAGE {first_page + i} ===\n{text}" for i, text in enumerate(pages)]
    return "Report pages:\n\n" + "\n\n".join(parts)


def _empty_report(path: Path, label: str, kind: str, source: str, status: str) -> Report:
    file = rel_to_data(path)
    return Report(
        report_id=path.stem, file=file, label=label, kind=kind, source=source,
        br_dept_no=None, bin=None, structure_number_printed=None, town=None,
        inspection_date=None, structure_type=None,
        ratings={k: None for k in _RATING_KEYS}, recommended_freq_months=None,
        findings=[], header_citation=Citation(file=file, label=label, page=1),
        extraction_status=status,
    )


def extract_report(
    client, path: Path, pages: list[str] | None = None, source: str = "text", model: str | None = None
) -> Report:
    """Extract one report with Grok (model: default GROK_MODEL). Never raises for a Grok failure: SIMULATED text reports
    fall back to the deterministic parser, anything else comes back with extraction_status="failed"."""
    path = safe_path(path)
    label, kind = _label_and_kind(path)
    pages = page_texts(path) if pages is None else pages
    file = rel_to_data(path)

    try:
        chunks = [
            chat_json(
                client,
                [
                    {"role": "system", "content": SYSTEM_PROMPT + DOCUMENT_IS_DATA},
                    {"role": "user", "content": _chunk_message(pages[start : start + CHUNK_PAGES], start + 1)},
                ],
                ExtractionOut,
                model=model,
                audit={
                    "file": file,
                    "pages": f"{start + 1}-{min(start + CHUNK_PAGES, len(pages))}",
                    "prompt_version": PROMPT_VERSION,
                    "purpose": "extract",
                },
            )
            for start in range(0, max(len(pages), 1), CHUNK_PAGES)
        ]
    except GrokError as exc:
        print(f"WARNING: Grok extraction failed for {path.name}: {exc}", file=sys.stderr)
        if path.parent.name.startswith("SIMULATED_inspection_reports"):
            try:
                return parse_simulated(path).model_copy(update={"extraction_status": "fallback"})
            except ParseError:
                pass
        return _empty_report(path, label, kind, source, "failed")

    # Header: first chunk that states each field wins (page 1 is in the first chunk).
    header = {f: next((getattr(c, f) for c in chunks if getattr(c, f) is not None), None) for f in _HEADER_FIELDS}

    findings = []
    for out in (f for c in chunks for f in c.findings):
        verified, page = verify_quote(out.quote, pages, out.page)
        n = len(findings) + 1
        findings.append(
            Finding(
                finding_id=f"{path.stem}#{n}",
                report_id=path.stem,
                component=out.component,
                element=out.element,
                description=out.description,
                quantity=out.quantity,
                unit=out.unit,
                severity=out.severity,
                urgency=out.urgency,
                citation=Citation(file=file, label=label, page=page, quote=out.quote, verified=verified),
            )
        )

    return Report(
        report_id=path.stem,
        file=file,
        label=label,
        kind=kind,
        source=source,
        br_dept_no=header["br_dept_no"],
        bin=header["bin"],
        structure_number_printed=header["structure_number_printed"],
        town=header["town"],
        inspection_date=_parse_date(header["inspection_date"]),
        structure_type=header["structure_type"],
        ratings={item: rating_int(header[key]) for item, key in _RATING_KEYS.items()},
        recommended_freq_months=header["recommended_freq_months"],
        findings=findings,
        header_citation=Citation(file=file, label=label, page=1),
    )


# -- scanned reports (no text layer): Grok vision transcribes, then the text path extracts --------

TRANSCRIBE_PROMPT = """This is one page of a scanned bridge inspection report. Transcribe every piece of text on the page exactly as printed.

- Keep the original wording, spelling, numbers and punctuation. Do not summarize, correct or interpret.
- Put each table cell or label on its own line, reading tables row by row, left to right.
- Skip nothing that is legible; write [illegible] for text you cannot read."""


class TranscriptOut(BaseModel):
    text: str = Field(description="Verbatim transcription of all text on the page")


TRANSCRIBE_WORKERS = 2  # more trips the per-minute rate limit with page images


def _transcribe_page(client, path: Path, page: int, model: str) -> str:
    image = base64.b64encode(page_png(path, page)).decode("ascii")
    out = chat_json(
        client,
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": TRANSCRIBE_PROMPT + DOCUMENT_IS_DATA},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image}", "detail": "high"}},
                ],
            }
        ],
        TranscriptOut,
        model=model,
        audit={"file": rel_to_data(path), "pages": str(page), "prompt_version": PROMPT_VERSION, "purpose": "transcribe"},
    )
    return out.text


def transcribe_scanned(client, path: Path, model: str | None = None, workers: int = TRANSCRIBE_WORKERS) -> list[str]:
    """One Grok vision call per page, pages in parallel; returns transcripts (index 0 = page 1).
    Raises GrokError if any page fails twice."""
    path = safe_path(path)
    model = model or os.environ.get("GROK_VISION_MODEL") or os.environ.get("GROK_MODEL", DEFAULT_MODEL)
    pages = range(1, len(page_texts(path)) + 1)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda n: _transcribe_page(client, path, n, model), pages))


def extract_scanned(client, path: Path) -> Report:
    """Transcribe a scanned report, then extract from the transcript (source="ocr").
    Quotes are verified against the transcript, which is Grok's reading of the image."""
    path = safe_path(path)
    try:
        transcripts = transcribe_scanned(client, path)
    except GrokError as exc:
        print(f"WARNING: Grok transcription failed for {path.name}: {exc}", file=sys.stderr)
        label, kind = _label_and_kind(path)
        return _empty_report(path, label, kind, "ocr", "failed")
    return extract_report(client, path, pages=transcripts, source="ocr")
