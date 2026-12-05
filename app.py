"""Streamlit UI for the District Bridge Engineer: ranked action queue, cited detail, sign-off.

Run: streamlit run app.py
Reads the latest run from the store (written by `python -m triage.cli run`). Until a run
exists, it offers a preview run built from the SIMULATED reports (see triage/preview.py).
"""

import json
from datetime import date

import pandas as pd
import streamlit as st

from triage.audit import make_decision, record_decision
from triage.data import load_crews
from triage.models import Citation, Decision, DraftWorkOrder, Flag, RunResult
from triage.preview import build_preview_run, preview_store
from triage.store import Store, get_store
from triage.viewer import highlight_page
from triage.live_ui import render_live_tab

BANNER = "SIMULATED findings: synthetic hackathon data, not real bridge conditions."
LABEL_COLOR = {"PUBLIC": "green", "DERIVED": "blue", "SIMULATED": "orange"}
STATUS_OF = {"approve": "Approved", "edit": "Edited", "reject": "Rejected"}
DISTRICTS = {
    "D6 Boston": lambda d: d.owner == "MassDOT" and d.district == "06",
    "D1 Western MA": lambda d: d.owner == "MassDOT" and d.district == "01",
    "Towns": lambda d: d.owner == "Town",
    "All": lambda d: True,
}
FALLBACK_WORK_TYPES = [
    "Scour countermeasures (contract)", "Structural steel repair (contract)",
    "Structural concrete repair (contract)", "Bearing replacement (contract)",
    "Emergency shoring / temporary repair", "Reseal deck joint", "Patch potholes on bridge deck",
    "Seal deck cracks", "Spot-paint corroded steel", "Clean and lubricate bearings",
    "Clean deck drains and scuppers", "Remove debris at piers / upstream face",
    "Clear vegetation from abutments and wingwalls",
    "Repair guardrail / bridge railing after collision",
    "Install / replace signs (clearance, posting, object markers)", "Deck concrete patching",
    "Engineer review needed",
]

st.set_page_config(page_title="Bridge Report Triage", layout="wide")


# -- helpers ------------------------------------------------------------------

def tag(label: str) -> str:
    return f":{LABEL_COLOR.get(label, 'gray')}-badge[{label}]"


def money(lo: float | None, hi: float | None) -> str:
    return "" if lo is None or hi is None else f"${lo:,.0f} to ${hi:,.0f}"


def where(c: Citation) -> str:
    name = c.file.rsplit("/", 1)[-1]
    if c.page:
        return f"{name}, p. {c.page}"
    return f"{name}, {c.row}" if c.row else name


def work_types() -> list[str]:
    try:
        from triage.planning import WORK_TYPES
        return [w[0] for w in WORK_TYPES]
    except Exception:  # noqa: BLE001 - planning (Task C1) may not be merged yet
        return FALLBACK_WORK_TYPES


def district_crews(district: str | None) -> list[str]:
    if not district or not district.isdigit():
        return []
    prefix = f"D{int(district)}-"
    return [c for c in load_crews()["CREW"] if c.startswith(prefix)]


def flag_badges(flags: list[Flag]) -> str:
    n_conf = sum(f.level == "conflict" for f in flags)
    n_warn = sum(f.level == "warning" for f in flags)
    parts = [f"{n_conf} conflict" + ("s" if n_conf > 1 else "")] if n_conf else []
    parts += [f"{n_warn} warning" + ("s" if n_warn > 1 else "")] if n_warn else []
    parts += sorted({f.check for f in flags if f.check in ("winter", "capacity")})
    return " · ".join(parts)


def status(d: DraftWorkOrder, decisions: dict[str, Decision]) -> str:
    dec = decisions.get(d.item_id)
    return STATUS_OF[dec.action] if dec else "Pending"


def apply_edits(d: DraftWorkOrder, dec: Decision | None) -> DraftWorkOrder:
    if not dec or dec.action != "edit":
        return d
    upd = dict(dec.edits)
    if "earliest_start" in upd:
        upd["earliest_start"] = date.fromisoformat(upd["earliest_start"])
    return d.model_copy(update={k: v for k, v in upd.items() if k in DraftWorkOrder.model_fields})


def log_export(store: Store, run_id: int, what: str, rows: int) -> None:
    store.log_event("export", {"run_id": run_id, "what": what, "rows": rows,
                               "engineer": st.session_state.get("engineer", "")})


# -- pick the store and run ---------------------------------------------------

def choose_run() -> tuple[Store, int, RunResult, bool] | None:
    real, prev = get_store(), preview_store()
    real_run, prev_run = real.latest_run(), prev.latest_run()
    if real_run and prev_run:
        use_preview = st.sidebar.toggle("Use preview run", value=False)
    else:
        use_preview = real_run is None
    if not use_preview:
        return real, *real_run, False
    if prev_run is None:
        st.info(
            "No pipeline run in the store yet (`python -m triage.cli run` writes one). "
            "You can build a preview from the SIMULATED reports: parsed without Grok, "
            "with checks and planning wherever those modules are merged."
        )
        if st.button("Build preview run", type="primary"):
            with st.spinner("Parsing reports..."):
                prev.save_run(build_preview_run())
            st.rerun()
        return None
    return prev, *prev_run, True


# -- sidebar ------------------------------------------------------------------

st.sidebar.title("Bridge Report Triage")
st.sidebar.warning(BANNER)
district = st.sidebar.radio("District", list(DISTRICTS), index=0)
engineer = st.sidebar.text_input("Engineer name (required to sign off)", key="engineer").strip()
st.sidebar.markdown(f"Data labels: {tag('PUBLIC')} {tag('DERIVED')} {tag('SIMULATED')}")

picked = choose_run()
if picked is None:
    st.stop()
store, run_id, run, is_preview = picked
decisions = store.decisions(run_id)
st.sidebar.caption(f"Run {run_id} · as of {run.as_of:%b %d, %Y} · store: {store.name}"
                   + (" (preview)" if is_preview else ""))
if is_preview:
    st.sidebar.caption("Preview run: placeholders where checks/planning are not merged yet.")
    if st.sidebar.button("Rebuild preview"):
        with st.spinner("Parsing reports..."):
            store.save_run(build_preview_run())
        st.rerun()

drafts = [apply_edits(d, decisions.get(d.item_id)) for d in run.drafts if DISTRICTS[district](d)]
reports = {r.report_id: r for r in run.reports}
any_simulated = any(d.finding.citation.label == "SIMULATED" for d in drafts)

# -- header and metrics -------------------------------------------------------

st.title(f"Action list · {district}")
if any_simulated:
    st.warning(BANNER)

shown_ids = {d.finding.report_id for d in drafts}
report_flags = [f for f in run.flags if f.report_id in shown_ids]
untrusted = {f.report_id for f in report_flags if f.level == "conflict"}
untrusted |= {rid for rid in shown_ids if reports.get(rid) and reports[rid].extraction_status == "failed"}
m = st.columns(5)
m[0].metric("Immediate", sum(d.finding.urgency == "Immediate" for d in drafts))
m[1].metric("ASAP", sum(d.finding.urgency == "ASAP" for d in drafts))
m[2].metric("Conflicts", sum(f.level == "conflict" for f in report_flags))
m[3].metric("Reports not to trust", len(untrusted))
m[4].metric("Signed off", f"{sum(d.item_id in decisions for d in drafts)} / {len(drafts)}")

tab_queue, tab_reports, tab_audit, tab_live = st.tabs(
    ["Action queue", "Reports to check", "Audit and export", "Run live"]
)

# -- action queue -------------------------------------------------------------

with tab_queue:
    if not drafts:
        st.info("No draft work orders for this filter.")
    else:
        rows = pd.DataFrame([{
            "Rank": i + 1,
            "Bridge": d.bdept or "?",
            "Town": d.town or "",
            "Finding": f"{d.finding.element}: {d.finding.description}"[:90],
            "Severity": d.finding.severity or "",
            "Urgency": d.finding.urgency or "not stated",
            "Flags": flag_badges(d.flags),
            "Crew": d.crew or ("notify town" if d.notify_town else ""),
            "Start": d.earliest_start,
            "Cost": money(d.cost_low, d.cost_high),
            "Status": status(d, decisions),
            "Source": d.finding.citation.label,
        } for i, d in enumerate(drafts)])
        picked_rows = st.dataframe(
            rows, hide_index=True, width="stretch", height=360,
            on_select="rerun", selection_mode="single-row", key=f"queue_{district}",
        ).selection.rows
        d = drafts[picked_rows[0] if picked_rows else 0]
        f = d.finding
        r = reports.get(f.report_id)

        st.divider()
        st.subheader(f"{d.bdept} · {d.town or ''} · {f.element}")
        if f.citation.label == "SIMULATED":
            st.caption(BANNER)
        left, right = st.columns([3, 2])

        with left:
            st.markdown(
                f"**{f.severity or 'Severity not stated'}** · **{f.urgency or 'urgency not stated'}** · "
                f"{f.component}" + (f" · {f.quantity:g} {f.unit}" if f.quantity else "")
                + f"  {tag(f.citation.label)}"
            )
            st.markdown(f"> {f.citation.quote or f.description}")
            verified = {True: "quote verified on page", False: "quote NOT found on the cited page",
                        None: "quote not checked"}[f.citation.verified]
            st.caption(f"{where(f.citation)} · {verified}")
            if d.explanation:
                st.info(d.explanation)

            st.markdown("**Flags**")
            if not d.flags:
                st.caption("No flags fired for this item.")
            for fl in d.flags:
                box = {"conflict": st.error, "warning": st.warning}.get(fl.level, st.info)
                box(f"**{fl.level.upper()}** ({fl.check}): {fl.message}")
                if fl.sources:
                    cols = st.columns(len(fl.sources))
                    for col, src in zip(cols, fl.sources):
                        col.markdown(f"{tag(src.label)} {where(src)}")
                        if src.quote:
                            col.caption(f"“{src.quote}”")

            st.markdown("**Draft work order**")
            fields = {
                "Work type": d.work_type,
                "Category": d.category,
                "Crew": d.crew or ("none: town-owned, notify the town" if d.notify_town else "none in the data"),
                "Earliest start": d.earliest_start.isoformat() if d.earliest_start else "not planned",
                "Hours (p25 to p75)": f"{d.est_hours[0]:g} to {d.est_hours[1]:g}" if d.est_hours else "",
                "Cost range": money(d.cost_low, d.cost_high),
                "Already covered by": ", ".join(d.covered_by),
                "Owner / district": f"{d.owner} / {d.district or '?'}",
                "Structure number": d.structure_number or "",
            }
            st.table(pd.DataFrame({"Field": fields.keys(), "Value": fields.values()}).set_index("Field"))
            if d.hours_citation:
                st.caption(f"Hours: {tag(d.hours_citation.label)} {where(d.hours_citation)}")
            if d.cost_basis:
                cb = d.cost_basis
                st.caption(
                    f"Cost: pay item {cb.pay_item} {cb.description}, ${cb.unit_low:,.0f} to "
                    f"${cb.unit_high:,.0f}/{cb.unit}; {cb.assumption}. {tag(cb.citation.label)} "
                    f"{where(cb.citation)}. Material item only; access, shoring and traffic "
                    "items not included."
                )
            if d.rank_reasons:
                st.caption("Ranked here because: " + " · ".join(d.rank_reasons))

        with right:
            if f.citation.page:
                try:
                    png, boxes = highlight_page(f.citation.file, f.citation.page, f.citation.quote)
                    st.image(png, caption=where(f.citation)
                             + ("" if boxes else " (quote not located on this page)"))
                except Exception as exc:  # noqa: BLE001 - show the problem, keep the UI up
                    st.error(f"Could not render {where(f.citation)}: {exc}")
            else:
                st.caption("No page reference for this finding.")

        # -- sign-off --
        st.markdown("**Sign-off**")
        current = decisions.get(d.item_id)
        if current:
            st.success(
                f"{STATUS_OF[current.action]} by {current.engineer} at {current.at:%Y-%m-%d %H:%M} UTC"
                + (f": {current.reason}" if current.reason else "")
                + (f" · edits: {current.edits}" if current.edits else "")
            )
        if not engineer:
            st.caption("Enter your name in the sidebar to approve, edit or reject.")

        def submit(action: str, reason: str = "", edits: dict | None = None) -> None:
            try:
                record_decision(store, run_id, make_decision(d.item_id, action, engineer, reason, edits))
            except ValueError as exc:
                st.error(str(exc))
                return
            st.rerun()

        a, e, rj = st.columns(3)
        with a:
            if st.button("Approve", type="primary", disabled=not engineer, key=f"ok_{d.item_id}"):
                submit("approve")
        with e:
            with st.popover("Edit", disabled=not engineer, width="stretch"):
                with st.form(f"edit_{d.item_id}"):
                    crews = district_crews(d.district)
                    crew = st.selectbox("Crew", crews, index=crews.index(d.crew) if d.crew in crews else None,
                                        placeholder="no district crew" if not crews else "choose")
                    start = st.date_input("Earliest start", value=d.earliest_start or run.as_of)
                    types = work_types()
                    wtype = st.selectbox("Work type", types,
                                         index=types.index(d.work_type) if d.work_type in types else None)
                    note = st.text_input("Note (optional)")
                    if st.form_submit_button("Save edit"):
                        changes = {}
                        if crew and crew != d.crew:
                            changes["crew"] = crew
                        if start != d.earliest_start:
                            changes["earliest_start"] = start.isoformat()
                        if wtype and wtype != d.work_type:
                            changes["work_type"] = wtype
                        submit("edit", note, changes)
        with rj:
            with st.popover("Reject", disabled=not engineer, width="stretch"):
                with st.form(f"reject_{d.item_id}"):
                    reason = st.text_input("Reason (required)")
                    if st.form_submit_button("Reject item"):
                        submit("reject", reason)

# -- reports to check ---------------------------------------------------------

with tab_reports:
    by_bridge: dict[str, list[Flag]] = {}
    for fl in report_flags:
        if fl.level == "conflict":
            rep = reports.get(fl.report_id)
            by_bridge.setdefault((rep.br_dept_no if rep else None) or fl.report_id, []).append(fl)
    failed = [reports[rid] for rid in shown_ids if rid in reports and reports[rid].extraction_status == "failed"]
    if not by_bridge and not failed:
        st.info("No report conflicts for this filter."
                + (" Checks (Workstream B) are not in this run yet." if not run.flags else ""))
    for rep in failed:
        st.error(f"{rep.report_id}: extraction failed; read this report by hand.")
    for bridge, fls in sorted(by_bridge.items(), key=lambda kv: -len(kv[1])):
        with st.expander(f"{bridge} · {len(fls)} conflict" + ("s" if len(fls) > 1 else "")):
            for fl in fls:
                st.markdown(f"**{fl.check}** in `{fl.report_id}`: {fl.message}")
                for src in fl.sources:
                    st.caption(f"{src.label} · {where(src)}" + (f" · “{src.quote}”" if src.quote else ""))

# -- audit and export ---------------------------------------------------------

with tab_audit:
    signed = [d for d in run.drafts if decisions.get(d.item_id) and decisions[d.item_id].action != "reject"]
    st.markdown(f"**Exports** · {len(signed)} approved or edited items in run {run_id}")
    c1, c2, c3 = st.columns(3)
    try:
        from triage.export import export_citations_csv, export_csv
    except ImportError:
        export_csv = export_citations_csv = None
    if export_csv:
        wo_csv = export_csv(run.drafts, decisions)
        c1.download_button("Work orders (district CSV)", wo_csv, f"work_orders_run{run_id}.csv", "text/csv",
                           on_click=log_export, args=(store, run_id, "work_orders", len(signed)))
        cit_csv = export_citations_csv(run.drafts, decisions)
        c2.download_button("Citations CSV", cit_csv, f"citations_run{run_id}.csv", "text/csv",
                           on_click=log_export, args=(store, run_id, "citations", len(signed)))
    else:
        c1.button("Work orders (district CSV)", disabled=True, help="Waiting on Task C4: triage/export.py")
        c2.button("Citations CSV", disabled=True, help="Waiting on Task C4: triage/export.py")
    events = store.events(limit=5000)
    c3.download_button("Audit log (JSONL)", "\n".join(json.dumps(e) for e in reversed(events)),
                       f"audit_run{run_id}.jsonl", "application/jsonl",
                       on_click=log_export, args=(store, run_id, "audit", len(events)))

    st.markdown("**Audit log** (append-only, newest first)")
    kinds = sorted({e["kind"] for e in events})
    chosen = st.multiselect("Event kinds", kinds, default=kinds)
    shown = [e for e in events if e["kind"] in chosen]
    if shown:
        st.dataframe(pd.DataFrame([{"#": e["id"], "At (UTC)": e["at"][:19], "Kind": e["kind"],
                                    "Details": json.dumps(e["payload"])} for e in shown]),
                     hide_index=True, width="stretch")
    else:
        st.caption("No events yet.")

# -- run live (Task D4, triage/live_ui.py) -----------------------------------

with tab_live:
    render_live_tab(run)
