"""The pipeline: extract every report (cached), then check, plan, explain and rank.

This file holds the extraction half (Task A5) and the accuracy eval. Extractions are cached
in the store keyed on (report_id, sha256 of the PDF, PROMPT_VERSION), so a second run makes
no Grok calls unless the file or the prompt changed.
"""

import hashlib
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from triage.config import PROMPT_VERSION
from triage.extract.grok_extract import _empty_report, _label_and_kind, extract_report, extract_scanned
from triage.extract.pages import is_scanned
from triage.extract.simparse import parse_simulated
from triage.models import Report
from triage.paths import BRIDGES_DIR, safe_path
from triage.store import Store, get_store

REPORT_FOLDERS = (
    "SIMULATED_inspection_reports",
    "SIMULATED_inspection_reports_prior",
    "SIMULATED_scanned",
    "PUBLIC_inspection_reports",
)
WORKERS = 4


def report_files() -> list[Path]:
    """Every inspection report PDF (not bid tabulations or town assessments), sorted."""
    docs = BRIDGES_DIR / "docs"
    return sorted(p for folder in REPORT_FOLDERS for p in (docs / folder).glob("*.pdf"))


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _extract_one(client, path: Path, refresh: bool, store: Store) -> tuple[Report, str]:
    """Returns the report and where it came from: "cache" or its extraction_status."""
    path = safe_path(path)
    sha = file_sha256(path)
    if not refresh:
        cached = store.get_extraction(path.stem, sha, PROMPT_VERSION)
        if cached is not None:
            return cached, "cache"
    try:
        report = extract_scanned(client, path) if is_scanned(path) else extract_report(client, path)
    except Exception as exc:  # a bad file must never stop the run
        _log(f"WARNING: extraction crashed for {path.name}: {exc!r}")
        label, kind = _label_and_kind(path)
        report = _empty_report(path, label, kind, "ocr" if "SCANNED" in path.name else "text", "failed")
    # Only real Grok extractions are cached: fallbacks and failures retry on the next run.
    if report.extraction_status == "ok":
        store.put_extraction(report, sha, PROMPT_VERSION)
    return report, report.extraction_status


def extract_all(client, files: list[Path], refresh: bool = False, store: Store | None = None) -> list[Report]:
    """Extract every file (up to WORKERS in parallel), using the cache unless refresh=True.
    Returns reports in the same order as `files`. Never raises for one bad file."""
    store = store or get_store()
    files = list(files)
    done = 0

    def work(path: Path) -> Report:
        nonlocal done
        report, how = _extract_one(client, path, refresh, store)
        done += 1
        _log(f"[{done}/{len(files)}] {how:8} {len(report.findings):3} findings  {Path(path).name}")
        return report

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(work, files))


# -- accuracy eval: Grok vs the deterministic parser ------------------------------------------

def element_key(element: str) -> str:
    """Lowercase, words without a trailing plural 's', so 'Piers' matches 'pier'."""
    words = re.findall(r"[a-z0-9]+", element.lower())
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def finding_keys(report: Report) -> list[tuple]:
    return [(f.component, element_key(f.element), f.severity, f.urgency) for f in report.findings]


def match_count(truth: list[tuple], got: list[tuple]) -> int:
    """Findings matched one-to-one (multiset intersection)."""
    return sum((Counter(truth) & Counter(got)).values())


def _twin(scan: Path) -> Path:
    return BRIDGES_DIR / "docs" / "SIMULATED_inspection_reports" / scan.name.replace("_SCANNED", "")


def evaluate(reports: list[Report]) -> dict:
    """Compare each SIMULATED extraction with parse_simulated() of the same text (scans: of
    their text twin). Matching is on (component, element, severity, urgency).
    Returns totals plus one row per report."""
    rows = []
    for r in reports:
        if r.label != "SIMULATED":
            continue
        path = safe_path(r.file)
        truth_path = _twin(path) if path.parent.name == "SIMULATED_scanned" else path
        truth = parse_simulated(truth_path)
        matched = match_count(finding_keys(truth), finding_keys(r))
        ratings_ok = sum(r.ratings.get(k) == v for k, v in truth.ratings.items())
        rows.append({
            "report_id": r.report_id,
            "scan": path.parent.name == "SIMULATED_scanned",
            "status": r.extraction_status,
            "truth": len(truth.findings),
            "got": len(r.findings),
            "matched": matched,
            "ratings_ok": ratings_ok,
            "ratings_total": len(truth.ratings),
        })

    def summary(subset):
        # Fallbacks are parse_simulated itself, so they would match trivially: count Grok only.
        ok = [row for row in subset if row["status"] == "ok"]
        out = {key: sum(row[key] for row in ok) for key in ("matched", "truth", "got", "ratings_ok", "ratings_total")}
        return {"reports": len(subset), "grok_ok": len(ok), **out}

    quotes = [f.citation.verified for r in reports for f in r.findings if r.source != "simparse"]
    return {
        "prompt_version": PROMPT_VERSION,
        "text": summary([row for row in rows if not row["scan"]]),
        "scans": summary([row for row in rows if row["scan"]]),
        "quotes": {"verified": sum(v is True for v in quotes), "total": len(quotes)},
        "public": {"reports": sum(r.label == "PUBLIC" for r in reports),
                   "findings": sum(len(r.findings) for r in reports if r.label == "PUBLIC"),
                   "failed": sum(r.label == "PUBLIC" and r.extraction_status != "ok" for r in reports)},
        "rows": rows,
    }
