"""The pipeline: extract every report (cached), then check, plan, explain and rank.

This file holds the extraction (Task A5), the full run (Task D1) and the accuracy eval. Extractions are cached
in the store keyed on (report_id, sha256 of the PDF, PROMPT_VERSION), so a second run makes
no Grok calls unless the file or the prompt changed.
"""

import hashlib
import importlib
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from triage.audit import log_event
from triage.config import AS_OF, PROMPT_VERSION
from triage.extract.grok_extract import _empty_report, _label_and_kind, extract_report, extract_scanned
from triage.extract.codes import apply_codes
from triage.extract.pages import is_scanned
from triage.extract.simparse import parse_simulated
from triage.models import DraftWorkOrder, Flag, Report, RunResult
from triage.paths import BRIDGES_DIR, safe_path
from triage.preview import basic_draft, basic_rank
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
    if client is None:  # offline: no Grok, same fallback rules as a Grok failure
        label, kind = _label_and_kind(path)
        if path.parent.name.startswith("SIMULATED_inspection_reports"):
            return parse_simulated(path).model_copy(update={"extraction_status": "fallback"}), "fallback"
        return _empty_report(path, label, kind, "ocr" if "SCANNED" in path.name else "text", "failed"), "failed"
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


# -- full run (Task D1): check, plan (with cost), rank, explain ----------------------------------------

# Prior reports are comparison sources only; scans are the "read from paper" demo set and are
# not queued, so their findings are not doubled with their text twins.
QUEUE_FOLDERS = ("SIMULATED_inspection_reports", "PUBLIC_inspection_reports")
EXPLAIN_TOP = 30  # Grok explains the top items; the rest get the template sentence
EXPLAIN_WORKERS = 8


def is_queue_report(r: Report) -> bool:
    return Path(r.file).parent.name in QUEUE_FOLDERS


def _optional(module: str, name: str):
    """A teammate's function if it has landed, else None (so the run works at every stage)."""
    try:
        return getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError):
        return None


def _flag_key(fl: Flag) -> tuple:
    return (fl.check, fl.level, fl.message, fl.report_id, fl.finding_id)


def _safe(fn, what: str, default=None):
    try:
        return fn()
    except Exception as exc:  # one bad item must not stop the run
        _log(f"WARNING: {what} failed: {exc!r}")
        return default


def run(client, reports: list[Report], explain_top: int = EXPLAIN_TOP, queue: list[Report] | None = None) -> RunResult:
    """Checks, drafts, costs, ranking and explanations for every queue report (or only `queue`;
    `reports` stays the comparison set for the prior-report check).
    `client=None` runs without Grok (template explanations). Never raises for one bad item."""
    run_report_checks = _optional("triage.checks", "run_report_checks")
    check_work_orders = _optional("triage.checks", "check_work_orders")
    draft_for = _optional("triage.planning", "draft_for")
    explain = _optional("triage.explain", "explain")
    template = _optional("triage.explain", "template_explanation")
    rank = _optional("triage.ranking", "rank")

    # The inspector's printed deficiency codes fill severity/urgency Grok left blank (PUBLIC reports).
    coded = {r.report_id: _safe(lambda: apply_codes(r), f"codes for {r.report_id}", (r, [])) for r in reports}
    for q in queue or []:
        coded.setdefault(q.report_id, _safe(lambda: apply_codes(q), f"codes for {q.report_id}", (q, [])))
    reports = [coded[r.report_id][0] for r in reports]
    if queue is not None:
        queue = [coded[q.report_id][0] for q in queue]

    drafts: list[DraftWorkOrder] = []
    flags: dict[tuple, Flag] = {}
    for r in queue if queue is not None else [r for r in reports if is_queue_report(r)]:
        report_flags = _safe(lambda: run_report_checks(r, reports), f"checks on {r.report_id}", []) if run_report_checks else []
        report_flags = report_flags + coded[r.report_id][1]
        for fl in report_flags:
            flags.setdefault(_flag_key(fl), fl)

        for f in r.findings:
            if f.severity == "Minor" and f.urgency == "Schedule":
                continue  # shown only as a count per bridge
            d = _safe(lambda: draft_for(f, r), f"draft for {f.finding_id}") if draft_for else None
            d = d or basic_draft(f, r)
            extra = [fl for fl in report_flags if fl.finding_id in (None, f.finding_id)]
            covered: list[str] = []
            if check_work_orders and d.structure_number:
                wo_flags, covered = _safe(
                    lambda: check_work_orders(f, d.structure_number, d.work_type), f"work orders for {f.finding_id}", ([], [])
                )
                extra += [fl.model_copy(update={"report_id": r.report_id, "finding_id": f.finding_id}) for fl in wo_flags]
            # Hours and cost come from draft_for (Task C2 wires costs.py into it).
            d = d.model_copy(update={"flags": d.flags + extra, "covered_by": d.covered_by or covered})
            for fl in d.flags:
                flags.setdefault(_flag_key(fl), fl)
            drafts.append(d)

    ranked = (_safe(lambda: rank(drafts, reports=reports), "rank") if rank else None) or basic_rank(drafts)

    def sentence(i: int, d: DraftWorkOrder) -> DraftWorkOrder:
        text = ""
        if explain and client is not None and i < explain_top:
            text = _safe(lambda: explain(client, d), f"explain {d.item_id}", "")
        if not text and template:
            text = _safe(lambda: template(d), f"template {d.item_id}", "")
        return d.model_copy(update={"explanation": text or d.explanation})

    with ThreadPoolExecutor(max_workers=EXPLAIN_WORKERS) as pool:
        ranked = list(pool.map(sentence, range(len(ranked)), ranked))

    for fl in flags.values():
        log_event("check_fired", check=fl.check, level=fl.level, report_id=fl.report_id,
                  finding_id=fl.finding_id, message=fl.message)
    return RunResult(as_of=AS_OF, reports=reports, flags=list(flags.values()), drafts=ranked)


def run_summary(result: RunResult) -> dict:
    queue = [r for r in result.reports if is_queue_report(r)]
    return {
        "reports": len(result.reports),
        "queue_reports": len(queue),
        "findings": sum(len(r.findings) for r in queue),
        "drafts": len(result.drafts),
        "conflicts": sum(fl.level == "conflict" for fl in result.flags),
        "failed_reports": sum(r.extraction_status == "failed" for r in result.reports),
    }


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
