"""A stand-in run for building the UI before the full pipeline (Task D1) exists.

It parses the SIMULATED text reports with the deterministic parser (no Grok call) and
drafts one work order per finding. Wherever the real pieces have landed (Louis's
checks, Achille's planning and ranking) it uses them; otherwise it fills simple
placeholders. It is saved to its own store under data/cache/preview/, so its
decisions and audit events never mix with a real run's.
"""

import sys
from pathlib import Path

from triage.config import AS_OF, CACHE_DIR, SEVERITY_RANK, URGENCY_RANK
from triage.data import bdept_bin_to_prefix, bridge_by_prefix, owner_kind
from triage.models import DraftWorkOrder, Finding, Flag, Report, RunResult
from triage.paths import BRIDGES_DIR
from triage.store import LocalStore

PREVIEW_DIR = CACHE_DIR / "preview"
QUEUE_FOLDER = "SIMULATED_inspection_reports"
PRIOR_FOLDER = "SIMULATED_inspection_reports_prior"


def preview_store() -> LocalStore:
    return LocalStore(PREVIEW_DIR)


def _warn(msg: str) -> None:
    print(f"WARNING (preview): {msg}", file=sys.stderr)


def _category(f: Finding) -> str:
    return {"Immediate": "Emergency", "ASAP": "Repair", "Prioritize": "Preventive"}.get(f.urgency or "", "Routine")


def basic_draft(f: Finding, r: Report) -> DraftWorkOrder:
    """Placeholder draft: bridge identity from the inventory, no crew, date or cost."""
    bridge = bridge_by_prefix(bdept_bin_to_prefix(r.br_dept_no, r.bin)) if r.br_dept_no and r.bin else None
    get = (lambda col: None if bridge is None else str(bridge[col])) # noqa: E731
    return DraftWorkOrder(
        item_id=f.finding_id,
        finding=f,
        structure_number=get("STRUCTURE_NUMBER_008") or r.structure_number_printed,
        bdept=r.br_dept_no,
        town=(get("TOWN") or r.town or "").title() or None,
        owner=owner_kind(get("OWNER_022")) if bridge is not None else "Other",
        district=(get("HIGHWAY_DISTRICT_002") or "").zfill(2) or None,
        work_type="Engineer review needed",
        category=_category(f),
        needs_contractor=False,
        crew=None,
        earliest_start=None,
        est_hours=None,
        hours_citation=None,
        cost_low=None,
        cost_high=None,
        cost_basis=None,
        flags=[],
    )


def basic_rank(drafts: list[DraftWorkOrder]) -> list[DraftWorkOrder]:
    def key(d: DraftWorkOrder):
        has_conflict = any(fl.level == "conflict" for fl in d.flags)
        return (
            -URGENCY_RANK.get(d.finding.urgency or "", 0),
            not has_conflict,
            -SEVERITY_RANK.get(d.finding.severity or "", 0),
        )

    return sorted(drafts, key=key)


def _parse_folder(folder: str) -> list[Report]:
    from triage.extract.simparse import parse_simulated

    reports = []
    for pdf in sorted((BRIDGES_DIR / "docs" / folder).glob("*.pdf")):
        try:
            reports.append(parse_simulated(Path("bridges/docs") / folder / pdf.name))
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the preview
            _warn(f"could not parse {pdf.name}: {exc}")
    return reports


def build_preview_run() -> RunResult:
    queue = _parse_folder(QUEUE_FOLDER)
    reports = queue + _parse_folder(PRIOR_FOLDER)

    try:
        from triage.checks import run_report_checks
    except ImportError:
        run_report_checks = None
    try:
        from triage.planning import draft_for
    except ImportError:
        draft_for = None
    try:
        from triage.ranking import rank
    except ImportError:
        rank = None

    flags: list[Flag] = []
    drafts: list[DraftWorkOrder] = []
    for r in queue:
        report_flags: list[Flag] = []
        if run_report_checks:
            try:
                report_flags = run_report_checks(r, reports)
            except Exception as exc:  # noqa: BLE001
                _warn(f"checks failed on {r.report_id}: {exc}")
        flags += report_flags
        for f in r.findings:
            if f.severity == "Minor" and f.urgency == "Schedule":
                continue
            d = None
            if draft_for:
                try:
                    d = draft_for(f, r)
                except Exception as exc:  # noqa: BLE001
                    _warn(f"draft_for failed on {f.finding_id}: {exc}")
            d = d or basic_draft(f, r)
            mine = [fl for fl in report_flags if fl.finding_id in (None, f.finding_id)]
            d = d.model_copy(update={"flags": d.flags + mine})
            flags += [fl for fl in d.flags if fl not in flags]
            drafts.append(d)

    ranked = None
    if rank:
        try:
            ranked = rank(drafts)
        except Exception as exc:  # noqa: BLE001
            _warn(f"rank failed: {exc}")
    return RunResult(as_of=AS_OF, reports=reports, flags=flags, drafts=ranked or basic_rank(drafts))
