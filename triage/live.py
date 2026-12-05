"""Live run (Task D4): read one report now, with Grok, and show its checks and drafts.

Uses a fast non-reasoning model (GROK_LIVE_MODEL) so a scanned report finishes in seconds
during the demo; the batch extraction keeps GROK_MODEL. Live results are not written to the
extraction cache, so the cache only ever holds the batch model's output.
"""

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from triage.audit import log_event
from triage.config import CACHE_DIR
from triage.extract.grok_extract import _empty_report, _label_and_kind, extract_report, transcribe_scanned
from triage.extract.pages import is_scanned, page_texts
from triage.extract.simparse import parse_simulated
from triage.grok import GrokError
from triage.models import DraftWorkOrder, Flag, Report
from triage.paths import BRIDGES_DIR, rel_to_data, safe_path
from triage.pipeline import finding_keys, match_count, run

LIVE_MODEL_DEFAULT = "grok-4.20-0309-non-reasoning"
LIVE_TRANSCRIBE_WORKERS = 4
# Uploaded reports are real owner documents, so they carry the PUBLIC label (folder prefix).
UPLOAD_DIR = CACHE_DIR / "uploads" / "PUBLIC_uploads"


def live_model() -> str:
    return os.environ.get("GROK_LIVE_MODEL", LIVE_MODEL_DEFAULT)


@dataclass
class LiveResult:
    report: Report
    flags: list[Flag]
    drafts: list[DraftWorkOrder]
    seconds: float
    model: str
    scanned: bool
    twin_match: tuple[int, int] | None = None  # scans: (matched, findings in the original text report)
    steps: list[str] = field(default_factory=list)


def save_upload(name: str, data: bytes) -> Path:
    """Save an uploaded PDF under data/cache/uploads/ with a safe file name."""
    stem = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in Path(name).stem)[:80] or "upload"
    path = safe_path(UPLOAD_DIR / f"{stem}.pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def text_twin(path: Path) -> Path | None:
    """The text original of a SIMULATED scan, if there is one."""
    if "_SCANNED" not in path.name:
        return None
    twin = BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports" / path.name.replace("_SCANNED", "")
    return twin if twin.exists() else None


def live_run(client, path: Path, all_reports: list[Report], step=lambda msg: None) -> LiveResult:
    """Extract one report with Grok now (no cache), then check, plan and rank its findings.
    `all_reports` is the comparison set (prior reports). `step(msg)` reports progress."""
    path = safe_path(path)
    model = live_model()
    steps: list[str] = []

    def say(msg: str) -> None:
        steps.append(msg)
        step(msg)

    start = time.time()
    n_pages = len(page_texts(path))
    scanned = is_scanned(path)
    try:
        if scanned:
            say(f"No text layer: sending {n_pages} page images to Grok vision ({model})")
            pages = transcribe_scanned(client, path, model=model, workers=LIVE_TRANSCRIBE_WORKERS)
            say(f"Transcribed {n_pages} pages in {time.time() - start:.0f}s; extracting deficiencies")
            report = extract_report(client, path, pages=pages, source="ocr", model=model)
        else:
            say(f"Sending {n_pages} pages of text to Grok ({model})")
            report = extract_report(client, path, model=model)
    except GrokError as exc:
        say(f"Grok failed: {exc}")
        label, kind = _label_and_kind(path)
        report = _empty_report(path, label, kind, "ocr" if scanned else "text", "failed")

    verified = sum(f.citation.verified is True for f in report.findings)
    say(f"{len(report.findings)} findings ({report.extraction_status}); "
        f"{verified}/{len(report.findings)} quotes found on the cited page")

    twin_match = None
    twin = text_twin(path)
    if twin is not None and report.extraction_status == "ok":
        truth = parse_simulated(twin)
        twin_match = (match_count(finding_keys(truth), finding_keys(report)), len(truth.findings))
        say(f"Matches the original text report on {twin_match[0]} of {twin_match[1]} findings")

    say("Running the cross-checks and planning crews, dates and costs")
    others = [r for r in all_reports if r.report_id != report.report_id]
    result = run(client, others + [report], explain_top=0, queue=[report])
    seconds = time.time() - start
    say(f"Done in {seconds:.0f}s: {len(result.drafts)} draft work orders, "
        f"{sum(fl.level == 'conflict' for fl in result.flags)} conflicts")

    log_event("live_run", file=rel_to_data(path), model=model, status=report.extraction_status,
              findings=len(report.findings), drafts=len(result.drafts), seconds=round(seconds, 1))
    return LiveResult(report=report, flags=result.flags, drafts=result.drafts, seconds=seconds,
                      model=model, scanned=scanned, twin_match=twin_match, steps=steps)
