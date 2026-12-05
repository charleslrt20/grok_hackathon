"""KPIs for the pitch: what the run measured, and what it saves under stated assumptions.

Plain Python over a saved RunResult and the CSVs, no Grok and no Streamlit, so the numbers
can be tested. Every KPI says how it was computed and whether it is measured on the data
or follows from an assumption the team can change on the Impact page.
"""

import statistics
from dataclasses import asdict, dataclass

import pandas as pd

from triage.config import AS_OF
from triage.models import DraftWorkOrder, Report, RunResult
from triage.paths import BRIDGES_DIR

STATEWIDE_NBI_FILE = BRIDGES_DIR / "stretch" / "PUBLIC_nbi_massachusetts_full_2025.txt"
STATEWIDE_BRIDGES_FALLBACK = 5311  # 2025 NBI records for Massachusetts
INSPECTION_CYCLE_YEARS = 2  # routine NBI cycle: every 24 months
CREW_DISTRICTS = ("01", "06")  # work orders and crews exist only for these


@dataclass
class Assumptions:
    """Manual effort today, per report and per actionable finding. Defaults are deliberately round."""

    read_min_per_report: float = 30  # read the PDF, list the deficiencies
    check_min_per_report: float = 30  # compare with the NBI, the prior report, open work orders
    draft_min_per_item: float = 15  # pick crew, check calendar and winter ban, price it
    review_min_per_item: float = 3  # with the tool: read the cited draft and sign
    rate_per_hour: float = 90  # loaded engineer cost, $/h
    reports_per_year: int = 2650  # statewide: bridges / 2-year cycle
    hours_per_fte: float = 1760


def statewide_bridges() -> int:
    """Bridges in the statewide 2025 NBI file (header excluded), or the known count without the file."""
    try:
        with STATEWIDE_NBI_FILE.open(encoding="utf-8", errors="ignore") as fh:
            return max(sum(1 for _ in fh) - 1, 0) or STATEWIDE_BRIDGES_FALLBACK
    except OSError:
        return STATEWIDE_BRIDGES_FALLBACK


def engineer_time(n_reports: int, n_drafts: int, a: Assumptions) -> dict:
    """Hours for one batch, manual versus with the tool, and what the saving is worth."""
    read = n_reports * a.read_min_per_report / 60
    check = n_reports * a.check_min_per_report / 60
    draft = n_drafts * a.draft_min_per_item / 60
    review = n_drafts * a.review_min_per_item / 60
    manual = read + check + draft
    saved = manual - review
    per_report = saved / n_reports if n_reports else 0.0
    year_hours = per_report * a.reports_per_year
    return {
        "read_h": read, "check_h": check, "draft_h": draft, "review_h": review,
        "manual_h": manual, "tool_h": review, "saved_h": saved,
        "saved_pct": 100 * saved / manual if manual else 0.0,
        "saved_usd": saved * a.rate_per_hour,
        "manual_usd": manual * a.rate_per_hour, "tool_usd": review * a.rate_per_hour,
        "saved_h_per_report": per_report,
        "saved_usd_per_report": per_report * a.rate_per_hour,
        "statewide_h_per_year": year_hours,
        "statewide_fte": year_hours / a.hours_per_fte if a.hours_per_fte else 0.0,
        "statewide_usd_per_year": year_hours * a.rate_per_hour,
    }


def inspection_to_work_order_days(
    drafts: list[DraftWorkOrder], reports: dict[str, Report], work_orders: pd.DataFrame
) -> dict:
    """Days from a report's inspection date to the next work order opened on that bridge.

    The 'before' baseline: how long a finding waited in the district's own history. Only
    MassDOT bridges in Districts 1 and 6 (the only ones with work orders)."""
    opened = (
        work_orders[["STRUCTURE_NUMBER_008", "DATE_OPENED"]].dropna()
        .groupby("STRUCTURE_NUMBER_008")["DATE_OPENED"].apply(lambda s: sorted(s))
    )
    lags: list[tuple[str | None, int]] = []
    for d in drafts:
        r = reports.get(d.finding.report_id)
        if not (r and r.inspection_date and d.structure_number and d.owner == "MassDOT" and d.district in CREW_DISTRICTS):
            continue
        t = pd.Timestamp(r.inspection_date)
        later = [x for x in opened.get(d.structure_number, []) if x >= t]
        if later:
            lags.append((d.finding.urgency, (later[0] - t).days))

    def med(values):
        return statistics.median(values) if values else None

    urgent = [days for u, days in lags if u in ("Immediate", "ASAP")]
    return {"n": len(lags), "median_all": med([days for _, days in lags]),
            "n_urgent": len(urgent), "median_urgent": med(urgent)}


def model_usage(events: list[dict]) -> dict:
    """Grok calls and tokens from the audit log (model_call events)."""
    calls = [e for e in events if e.get("kind") == "model_call"]
    prompt = completion = 0
    for e in calls:
        u = (e.get("payload") or {}).get("usage") or {}
        prompt += int(u.get("prompt_tokens") or 0)
        completion += int(u.get("completion_tokens") or 0)
    return {"calls": len(calls), "ok": sum(bool((e.get("payload") or {}).get("ok")) for e in calls),
            "prompt_tokens": prompt, "completion_tokens": completion}


def _has(d: DraftWorkOrder, check: str, level: str | None = None) -> bool:
    return any(fl.check == check and (level is None or fl.level == level) for fl in d.flags)


def measured(
    run: RunResult,
    drafts: list[DraftWorkOrder],
    queue_reports: list[Report],
    work_orders: pd.DataFrame | None = None,
    pages: int | None = None,
) -> dict:
    """Everything the run itself shows, for the reports and drafts in scope."""
    report_ids = {r.report_id for r in queue_reports}
    flags = [f for f in run.flags if f.report_id in report_ids]
    conflicts = [f for f in flags if f.level == "conflict"]
    findings = [f for r in queue_reports for f in r.findings]
    urgent = [d for d in drafts if d.finding.urgency in ("Immediate", "ASAP")]
    waits = [(d.earliest_start - AS_OF).days for d in urgent if d.crew and d.earliest_start]
    costed = [d for d in drafts if d.cost_low is not None and d.cost_high is not None]
    verified = [f.citation.verified for f in findings]
    out = {
        "reports": len(queue_reports),
        "pages": pages,
        "findings": len(findings),
        "drafts": len(drafts),
        "bridges": len({d.structure_number or d.bdept for d in drafts}),
        "immediate": sum(d.finding.urgency == "Immediate" for d in drafts),
        "asap": sum(d.finding.urgency == "ASAP" for d in drafts),
        "conflicts": len(conflicts),
        "reports_with_conflict": len({f.report_id for f in conflicts}),
        "freq_conflicts": len({f.report_id for f in conflicts if f.check == "rules"}),  # reports, not flags
        "inventory_conflicts": sum(f.check in ("inventory", "identity") for f in conflicts),
        "prior_conflicts": sum(f.check == "prior" for f in conflicts),
        "no_capacity": sum(_has(d, "capacity", "warning") for d in drafts),
        "urgent_wait_weeks": statistics.median(waits) / 7 if waits else None,
        "winter_moved": sum(_has(d, "winter") for d in drafts),
        "duplicates": sum(bool(d.covered_by) for d in drafts),
        "notify_town": sum(d.notify_town for d in drafts),
        "costed": len(costed),
        "cost_low": sum(d.cost_low for d in costed),
        "cost_high": sum(d.cost_high for d in costed),
        "quotes_verified": sum(v is True for v in verified),
        "quotes_total": len(verified),
        "failed_reports": sum(r.extraction_status == "failed" for r in queue_reports),
        "grok_reports": sum(r.extraction_status == "ok" for r in queue_reports),
        "simulated": any(r.label == "SIMULATED" for r in queue_reports),
    }
    if work_orders is not None:
        out["lag"] = inspection_to_work_order_days(drafts, {r.report_id: r for r in run.reports}, work_orders)
        out["history_deferred_winter"] = int((work_orders["STATUS"] == "Deferred - winter").sum())
        out["history_work_orders"] = len(work_orders)
    return out


@dataclass
class Kpi:
    group: str  # "Speed and safety" | "Money" | "Engineer time" | "Trust"
    name: str
    value: str
    before: str
    how: str
    source: str
    basis: str  # "Measured" | "Measured, SIMULATED data" | "Assumption"

    def row(self) -> dict:
        return asdict(self)


def _n(x: float | None, digits: int = 0) -> str:
    return "n/a" if x is None else f"{x:,.{digits}f}"


def kpis(m: dict, t: dict, a: Assumptions, accuracy: dict | None = None) -> list[Kpi]:
    """The KPI list shown as tiles, in the methods table and in the downloads."""
    sim = "Measured, SIMULATED data" if m.get("simulated") else "Measured"
    lag = m.get("lag") or {}
    out = [
        Kpi("Speed and safety", "Inspection to action, ASAP/Immediate items",
            "same day", f"{_n(lag.get('median_urgent'))} days (median)",
            f"Report inspection date to the next work order opened on that bridge, {lag.get('n_urgent', 0)} "
            "urgent MassDOT D1/D6 findings. With the tool the item is ranked and drafted when the report is read.",
            "SIMULATED_work_orders.csv (DATE_OPENED) + report headers", "Measured, SIMULATED data"),
        Kpi("Speed and safety", "Inspection to action, all items", "same day",
            f"{_n(lag.get('median_all'))} days (median)",
            f"Same, all {lag.get('n', 0)} drafted MassDOT D1/D6 findings.",
            "SIMULATED_work_orders.csv + report headers", "Measured, SIMULATED data"),
        Kpi("Speed and safety", "Reports whose records disagree",
            f"{m['reports_with_conflict']} of {m['reports']} ({_pct(m['reports_with_conflict'], m['reports'])})",
            "found only if someone cross-checks by hand",
            f"{m['conflicts']} conflicts, each citing both sides: {m['inventory_conflicts']} with the NBI inventory, "
            f"{m['prior_conflicts']} with the previous report, {m['freq_conflicts']} with inspection rules.",
            "Run flags (level = conflict)", sim),
        Kpi("Speed and safety", "Poor bridges kept on a 24-month cycle", str(m["freq_conflicts"]),
            "not tracked",
            "Report rates an item 4 or lower but keeps the 24-month interval; FHWA coding guide p. 73 says it "
            "should be substantially less.", "fhwa_nbi_coding_guide_1995.pdf p. 73 + reports", sim),
        Kpi("Speed and safety", "Urgent items with no crew for 2+ weeks", str(m["no_capacity"]),
            "found when booking the crew",
            f"ASAP/Immediate drafts whose crew is booked past 14 days; median wait "
            f"{_n(m['urgent_wait_weeks'], 1)} weeks. Flagged on day 1 so the engineer can escalate.",
            "SIMULATED_crews_calendar.csv (BOOKED_THROUGH)", "Measured, SIMULATED data"),
        Kpi("Money", "Duplicate work orders avoided", str(m["duplicates"]),
            "booked twice",
            "Drafts already covered by an open or scheduled work order of the same type on the same bridge.",
            "SIMULATED_work_orders.csv", "Measured, SIMULATED data"),
        Kpi("Money", "Jobs kept out of the winter ban", str(m["winter_moved"]),
            f"{_n(m.get('history_deferred_winter'))} of {_n(m.get('history_work_orders'))} past work orders "
            "ended 'Deferred - winter'",
            "Deck concrete and joint jobs that would start Dec 1 - Mar 31 are moved to Apr 1 when drafted, "
            "instead of being booked and bumped.", "SIMULATED_crews_calendar.csv + work orders", "Measured, SIMULATED data"),
        Kpi("Money", "Cost known when drafted",
            f"${m['cost_low']:,.0f} - ${m['cost_high']:,.0f}", "manual takeoff later",
            f"{m['costed']} of {m['drafts']} drafts priced from real 2026 MassDOT bid items (material only); "
            "the rest need a design quantity.", "DERIVED_unit_costs.csv (bid tabulations)", "Measured"),
        Kpi("Money", "Town bridge findings routed to the town", str(m["notify_town"]), "sorted out by hand",
            "Findings on town-owned bridges flagged 'notify the town' instead of a MassDOT crew.",
            "DERIVED_bridges.csv (OWNER_022)", "Measured"),
        Kpi("Engineer time", "Engineer hours for this batch",
            f"{_n(t['tool_h'])} h", f"{_n(t['manual_h'])} h",
            f"{m['reports']} reports x ({a.read_min_per_report:g} + {a.check_min_per_report:g} min) + "
            f"{m['drafts']} drafts x {a.draft_min_per_item:g} min, versus {a.review_min_per_item:g} min to review "
            "each draft.", "Impact page assumptions", "Assumption"),
        Kpi("Engineer time", "Saved per report",
            f"{_n(t['saved_h_per_report'], 1)} h (${_n(t['saved_usd_per_report'])})", "",
            f"Saved hours / reports, at ${a.rate_per_hour:g}/h loaded.", "Impact page assumptions", "Assumption"),
        Kpi("Engineer time", "Statewide, per year",
            f"{_n(t['statewide_h_per_year'])} h = {_n(t['statewide_fte'], 1)} FTE = ${_n(t['statewide_usd_per_year'])}",
            "",
            f"{a.reports_per_year:,} reports a year (MA bridges / {INSPECTION_CYCLE_YEARS}-year cycle) x saved per report; "
            f"{a.hours_per_fte:g} h per FTE.", "PUBLIC_nbi_massachusetts_full_2025.txt + assumptions", "Assumption"),
        Kpi("Trust", "Findings that cite file and page",
            f"{m['quotes_verified']} of {m['quotes_total']} quotes found on the page", "",
            "Each finding's quote is checked against the page text before it is shown.",
            "Run (citation.verified)", "Measured"),
    ]
    if accuracy:
        tx, sc = accuracy["text"], accuracy["scans"]
        out.append(Kpi("Trust", "Grok extraction accuracy",
                       f"{tx['matched']} of {tx['truth']} findings (text), {sc['matched']} of {sc['truth']} (scans)", "",
                       "Grok's findings matched one-to-one with the deterministic parser on component, element, "
                       "severity and urgency (triage.cli eval).", "SIMULATED reports", "Measured"))
    return out


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "n/a"


def pitch_lines(m: dict, t: dict, a: Assumptions) -> list[str]:
    """Sentences to say out loud, with today's numbers filled in."""
    lag = m.get("lag") or {}
    lines = []
    if lag.get("median_urgent") is not None:
        lines.append(f"In the district's work order history, an ASAP finding waited a median of "
                     f"{lag['median_urgent']:.0f} days before the next work order opened on that bridge. "
                     "Here it is ranked and drafted the day the report arrives.")
    pages = f", {m['pages']} pages" if m.get("pages") else ""
    lines.append(f"This batch is {m['reports']} reports{pages}. "
                 f"By hand that is about {t['manual_h']:.0f} engineer-hours; with us it is {t['tool_h']:.0f} hours of review. "
                 f"That is {t['saved_h_per_report']:.1f} hours saved per report.")
    lines.append(f"Statewide, at about {a.reports_per_year:,} reports a year, "
                 f"that is {t['statewide_fte']:.1f} engineers' worth of time, about ${t['statewide_usd_per_year'] / 1000:,.0f}k a year.")
    lines.append(f"It caught {m['conflicts']} places where a report disagrees with other records, in "
                 f"{m['reports_with_conflict']} of {m['reports']} reports, including {m['freq_conflicts']} Poor "
                 "bridges still on a 24-month inspection cycle.")
    lines.append(f"Before a crew rolls: {m['duplicates']} duplicate work orders avoided and {m['winter_moved']} jobs "
                 "kept out of the winter ban.")
    lines.append("Every line cites its file and page, every model call is logged, and nothing is final until the engineer signs.")
    return lines
