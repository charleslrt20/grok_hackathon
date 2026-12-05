"""Load the saved run and shape it for the dashboard: one Case per inspection report."""

from dataclasses import dataclass, field
from datetime import date

import streamlit as st

from triage.config import URGENCY_RANK
from triage.data import load_crews
from triage.models import Decision, DraftWorkOrder, Flag, Report, RunResult
from triage.preview import build_preview_run, preview_store
from triage.store import Store, get_store

BANNER = "SIMULATED findings: synthetic hackathon data, not real bridge conditions."
DISTRICTS = {
    "D6 Boston": lambda d: d.owner == "MassDOT" and d.district == "06",
    "D1 Western MA": lambda d: d.owner == "MassDOT" and d.district == "01",
    "Towns": lambda d: d.owner == "Town",
    "All": lambda d: True,
}
DISTRICT_LONG = {
    "D6 Boston": "MassDOT District 6 · Boston",
    "D1 Western MA": "MassDOT District 1 · Western MA",
    "Towns": "Town and city bridges",
    "All": "All bridges",
}
SIGNED_OK = ("approve", "edit")
KIND_NAME = {"routine": "Routine inspection", "special": "Special inspection", "public": "Inspection report"}


def nice_date(d: date | None) -> str:
    return f"{d:%b} {d.day}, {d.year}" if d else "date not stated"


def money(lo: float | None, hi: float | None) -> str:
    return "not costed" if lo is None or hi is None else f"${lo:,.0f} – ${hi:,.0f}"


def where(c) -> str:
    name = c.file.rsplit("/", 1)[-1]
    if c.page:
        return f"{name}, page {c.page}"
    return f"{name}, {c.row}" if c.row else name


def cost_range(drafts: list[DraftWorkOrder]) -> tuple[float, float, int]:
    """Sum of low and high cost, and how many drafts have no cost."""
    costed = [d for d in drafts if d.cost_low is not None and d.cost_high is not None]
    return sum(d.cost_low for d in costed), sum(d.cost_high for d in costed), len(drafts) - len(costed)


def apply_edits(d: DraftWorkOrder, dec: Decision | None) -> DraftWorkOrder:
    if not dec or dec.action != "edit":
        return d
    upd = dict(dec.edits)
    if "earliest_start" in upd:
        upd["earliest_start"] = date.fromisoformat(upd["earliest_start"])
    return d.model_copy(update={k: v for k, v in upd.items() if k in DraftWorkOrder.model_fields})


def district_crews(district: str | None) -> list[str]:
    if not district or not district.isdigit():
        return []
    prefix = f"D{int(district)}-"
    return [c for c in load_crews()["CREW"] if c.startswith(prefix)]


def work_types() -> list[str]:
    try:
        from triage.planning import WORK_TYPES
        return [w[0] for w in WORK_TYPES]
    except Exception:  # noqa: BLE001 - keep the UI up if planning changes shape
        return []


@dataclass
class Case:
    """One inspection report and the draft work orders that came out of it."""

    report_id: str
    report: Report | None
    drafts: list[DraftWorkOrder]  # in queue rank order
    flags: list[Flag]  # report-level flags from the checks
    rank: int  # position of its best draft in the queue (0 = most urgent)
    decisions: dict[str, Decision] = field(default_factory=dict)

    @property
    def lead(self) -> DraftWorkOrder:
        return self.drafts[0]

    @property
    def bdept(self) -> str:
        return self.lead.bdept or (self.report.br_dept_no if self.report else None) or "?"

    @property
    def town(self) -> str:
        return self.lead.town or (self.report.town if self.report else "") or ""

    @property
    def place(self) -> str:
        """'Bellevue St over MBTA', from the inventory."""
        try:
            from triage.explain import _place
            return _place(self.lead) or ""
        except Exception:  # noqa: BLE001 - a name is nice to have, never required
            return ""

    @property
    def urgency(self) -> str | None:
        us = [d.finding.urgency for d in self.drafts if d.finding.urgency]
        return max(us, key=lambda u: URGENCY_RANK[u]) if us else None

    @property
    def title(self) -> str:
        r = self.report
        if not r:
            return "Inspection report"
        return f"{KIND_NAME.get(r.kind, r.kind.title())} · {nice_date(r.inspection_date)}"

    @property
    def conflicts(self) -> list[Flag]:
        return [f for f in self.flags if f.level == "conflict"]

    @property
    def floods(self) -> list[Flag]:
        return [f for f in self.flags if f.check == "flood"]

    @property
    def pending(self) -> list[DraftWorkOrder]:
        return [d for d in self.drafts if d.item_id not in self.decisions]

    @property
    def n_signed(self) -> int:
        return len(self.drafts) - len(self.pending)

    @property
    def label(self) -> str:
        return self.lead.finding.citation.label


@dataclass
class Ctx:
    store: Store
    run_id: int
    run: RunResult
    is_preview: bool
    district: str
    decisions: dict[str, Decision]
    drafts: list[DraftWorkOrder]  # filtered by district, edits applied, rank order
    cases: list[Case]
    reports: dict[str, Report]

    @property
    def any_simulated(self) -> bool:
        return any(d.finding.citation.label == "SIMULATED" for d in self.drafts)

    def case(self, report_id: str) -> Case | None:
        return next((c for c in self.cases if c.report_id == report_id), None)

    @property
    def approved(self) -> list[DraftWorkOrder]:
        return [d for d in self.drafts if d.item_id in self.decisions and self.decisions[d.item_id].action in SIGNED_OK]


def pick_run() -> tuple[Store, int, RunResult, bool] | None:
    """The latest saved run; falls back to a preview run built from the SIMULATED reports."""
    real = get_store()
    got = real.latest_run()
    if got:
        return real, *got, False
    prev = preview_store()
    got = prev.latest_run()
    if got:
        return prev, *got, True
    st.info("No saved run yet. Ask Charles to run `python -m triage.cli run`, "
            "or build a quick preview from the SIMULATED reports (no Grok needed).")
    if st.button("Build preview run", type="primary"):
        with st.spinner("Reading reports..."):
            prev.save_run(build_preview_run())
        st.rerun()
    return None


def build(store: Store, run_id: int, run: RunResult, is_preview: bool, district: str) -> Ctx:
    decisions = store.decisions(run_id)
    keep = DISTRICTS[district]
    drafts = [apply_edits(d, decisions.get(d.item_id)) for d in run.drafts if keep(d)]
    reports = {r.report_id: r for r in run.reports}

    by_report: dict[str, list[DraftWorkOrder]] = {}
    first_rank: dict[str, int] = {}
    for i, d in enumerate(drafts):
        rid = d.finding.report_id
        by_report.setdefault(rid, []).append(d)
        first_rank.setdefault(rid, i)

    flags_by_report: dict[str, list[Flag]] = {}
    for f in run.flags:
        flags_by_report.setdefault(f.report_id, []).append(f)

    cases = [
        Case(rid, reports.get(rid), ds, flags_by_report.get(rid, []), first_rank[rid],
             {d.item_id: decisions[d.item_id] for d in ds if d.item_id in decisions})
        for rid, ds in by_report.items()
    ]
    cases.sort(key=lambda c: c.rank)
    return Ctx(store, run_id, run, is_preview, district, decisions, drafts, cases, reports)


# -- navigation ---------------------------------------------------------------

def open_report(report_id: str, item_id: str | None = None) -> None:
    st.session_state["open_report"] = report_id
    if item_id:
        st.session_state[f"pick_{report_id}"] = item_id
    st.session_state["list_ver"] = st.session_state.get("list_ver", 0) + 1  # clears table selections


def close_report() -> None:
    st.session_state.pop("open_report", None)


def show_on_map(structure_number: str | None) -> None:
    """Switch to the Map tab, zoomed on this bridge."""
    st.session_state["map_focus"] = structure_number
    st.session_state["page"] = "Map"
    close_report()
