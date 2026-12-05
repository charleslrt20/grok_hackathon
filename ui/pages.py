"""The other pages: approved work orders and cost, reports to check, read a new report, audit log."""

import io
import json

import pandas as pd
import streamlit as st

from ui.state import Ctx, cost_range, money, open_report
from ui.theme import esc, section

from ui.review import _flag_box  # same conflict boxes as the review view


def _log_export(ctx: Ctx, what: str, rows: int) -> None:
    ctx.store.log_event("export", {"run_id": ctx.run_id, "what": what, "rows": rows,
                                   "engineer": st.session_state.get("engineer", ""), "via": "dashboard"})


def work_orders(ctx: Ctx) -> None:
    ok = ctx.approved
    lo, hi, missing = cost_range(ok)
    section("Work orders", f"{len(ok)} approved · {money(lo, hi) if ok else '$0'} estimated, material only")
    if not ok:
        st.info("No work orders yet. Open a report from Most urgent and approve its findings: they show up here.")
        return

    by_crew: dict[str, list] = {}
    for d in ok:
        by_crew.setdefault(d.crew or ("Town (notify)" if d.notify_town else "No crew"), []).append(d)
    top = max(cost_range(v)[1] for v in by_crew.values()) or 1
    with st.container(key="panel_crews"):
        st.markdown("**Cost by crew** · high end of the range, material only"
                    + (f" · {missing} work order{'s' if missing > 1 else ''} not costed" if missing else ""))
        rows = ""
        for crew, ds in sorted(by_crew.items(), key=lambda kv: -cost_range(kv[1])[1]):
            clo, chi, _ = cost_range(ds)
            rows += (f'<div class="barrow"><span><b>{esc(crew)}</b> · {len(ds)}</span>'
                     f'<div class="bar"><i style="width:{max(2, 100 * chi / top):.0f}%"></i></div>'
                     f'<span>{esc(money(clo, chi))}</span></div>')
        st.markdown(rows, unsafe_allow_html=True)

    table = pd.DataFrame([{
        "Bridge": d.bdept, "Town": d.town, "Work": d.work_type,
        "Crew": d.crew or ("notify town" if d.notify_town else ""), "Earliest start": d.earliest_start,
        "Cost low": d.cost_low, "Cost high": d.cost_high, "Category": d.category,
        "Urgency": d.finding.urgency or "", "Finding": f"{d.finding.element}: {d.finding.description}"[:80],
        "Signed by": ctx.decisions[d.item_id].engineer,
        "Source": f"{d.finding.citation.file.rsplit('/', 1)[-1]} p. {d.finding.citation.page or '-'}",
        "Data": d.finding.citation.label,
    } for d in ok])
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "Cost low": st.column_config.NumberColumn(format="$%,.0f"),
        "Cost high": st.column_config.NumberColumn(format="$%,.0f"),
    })
    try:
        from triage.export import export_csv  # Task C4, when merged: the district's own columns
        csv = export_csv(ctx.run.drafts, ctx.decisions)
    except Exception:  # noqa: BLE001 - not merged yet: export the table above
        buf = io.StringIO()
        table.to_csv(buf, index=False)
        csv = buf.getvalue()
    st.download_button("Download work orders (CSV)", csv, f"work_orders_run{ctx.run_id}.csv", "text/csv",
                       type="primary", on_click=_log_export, args=(ctx, "work_orders", len(ok)))


def reports_to_check(ctx: Ctx) -> None:
    bad = [c for c in ctx.cases if c.conflicts]
    failed = [c for c in ctx.cases if c.report and c.report.extraction_status == "failed"]
    section("Reports that don't match other records",
            f"{len(bad)} reports. Check these before trusting their ratings.")
    for c in failed:
        st.error(f"{c.bdept} {c.town}: this report could not be read automatically. Read it by hand.")
    if not bad:
        st.success("No conflicts found in this district.")
    for i, c in enumerate(bad):
        with st.container(key=f"panel_chk_{i}"):
            a, b = st.columns([4, 1])
            n = len(c.conflicts)
            a.markdown(f"**{c.bdept} · {c.town}** · {c.title} · {n} conflict{'s' if n > 1 else ''}")
            if b.button("Open report →", key=f"chk_{c.report_id}", width="stretch"):
                open_report(c.report_id)
                st.rerun()
            st.markdown("".join(_flag_box(f) for f in c.conflicts), unsafe_allow_html=True)


def read_new(ctx: Ctx) -> None:
    section("Read a new report", "Grok reads it now, even a scanned paper report.")
    try:
        from triage.live_ui import render_live_tab
    except Exception as exc:  # noqa: BLE001
        st.error(f"Live reading is not available on this machine: {exc}")
        return
    with st.container(key="panel_live"):
        render_live_tab(ctx.run)


def audit(ctx: Ctx) -> None:
    events = ctx.store.events(limit=5000)
    section("Audit log", f"{len(events)} events, newest first. Append-only: every model call, check and sign-off.")
    kinds = sorted({e["kind"] for e in events})
    chosen = st.pills("Event kinds", kinds, default=kinds, selection_mode="multi", label_visibility="collapsed")
    shown = [e for e in events if e["kind"] in (chosen or [])]
    if shown:
        st.dataframe(pd.DataFrame([{"#": e["id"], "When (UTC)": e["at"][:19].replace("T", " "), "What": e["kind"],
                                    "Details": json.dumps(e["payload"])} for e in shown]),
                     hide_index=True, width="stretch", height=480)
    st.download_button("Download audit log (JSONL)", "\n".join(json.dumps(e) for e in reversed(events)),
                       f"audit_run{ctx.run_id}.jsonl", "application/jsonl",
                       on_click=_log_export, args=(ctx, "audit", len(events)))
