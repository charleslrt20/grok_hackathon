"""Impact page: the KPIs and savings for the pitch, with the assumptions on screen.

For the team preparing the demo. Measured numbers come from the loaded run and the CSVs;
engineer-time savings follow from the sliders, which anyone in the room can change.
"""

import io

import pandas as pd
import streamlit as st

from triage.impact import Assumptions, engineer_time, kpis, measured, model_usage, pitch_lines, statewide_bridges
from triage.pipeline import is_queue_report
from ui.state import Ctx
from ui.theme import esc

CSS = """
<style>
.kp { display:grid; grid-template-columns: repeat(4, 1fr); gap:.7rem; margin:.3rem 0 .6rem 0; }
.kp > div { background:#fff; border:1px solid var(--line); border-top:4px solid var(--accent); padding:.8rem 1rem; }
.kp .k { font-size:.76rem; font-weight:700; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }
.kp .v { font-size:1.55rem; font-weight:760; line-height:1.15; margin:.25rem 0 .2rem 0; }
.kp .b { color:var(--muted); font-size:.88rem; }
.kp .b s { text-decoration:none; color:#9b1c1c; font-weight:650; }
.basis { display:inline-block; font-size:.68rem; font-weight:700; padding:.05rem .4rem;
  margin-top:.35rem; background:#eef2f7; color:#475569; }
.basis.sim { background:#fff4e0; color:#8a5300; }
.basis.ass { background:#e8f1f8; color:var(--accent); }
.ba { margin:.2rem 0 1rem 0; }
.ba .t { font-weight:700; margin-bottom:.25rem; }
.ba-row { display:grid; grid-template-columns: 110px 1fr 120px; gap:.7rem; align-items:center; margin:.2rem 0; font-size:.93rem; }
.ba-row b { text-align:right; }
.bar.old i { background:#9aa3b2; }
.wf { display:grid; grid-template-columns: 250px 1fr 150px; gap:.4rem .7rem; align-items:center; font-size:.93rem; }
.wf .trk { position:relative; height:22px; background:var(--section); }
.wf .trk i { position:absolute; top:0; bottom:0; }
.wf .val { text-align:right; font-variant-numeric: tabular-nums; }
.say ol { margin:.2rem 0 0 1.1rem; padding:0; } .say li { margin:.35rem 0; font-size:1.05rem; }
</style>
"""
GREY, GREEN, BLUE = "#9aa3b2", "#388557", "var(--accent)"
GROUP_ORDER = ("Speed and safety", "Money", "Engineer time", "Trust")


def _basis_tag(basis: str) -> str:
    cls = "sim" if "SIMULATED" in basis else ("ass" if basis == "Assumption" else "")
    return f'<span class="basis {cls}">{esc(basis)}</span>'


def _tiles(items: list) -> str:
    cells = "".join(
        f'<div><div class="k">{esc(k.name)}</div><div class="v">{esc(k.value)}</div>'
        f'<div class="b">{"Before: <s>" + esc(k.before) + "</s>" if k.before else "&nbsp;"}</div>{_basis_tag(k.basis)}</div>'
        for k in items
    )
    return f'<div class="kp">{cells}</div>'


def _pair(title: str, before: float, after: float, fmt) -> str:
    top = max(before, after, 1e-9)
    rows = "".join(
        f'<div class="ba-row"><span>{label}</span><div class="bar {cls}"><i style="width:{max(1.5, 100 * v / top):.1f}%"></i></div>'
        f"<b>{esc(fmt(v))}</b></div>"
        for label, v, cls in (("Today", before, "old"), ("With the tool", after, ""))
    )
    return f'<div class="ba"><div class="t">{esc(title)}</div>{rows}</div>'


def _waterfall(t: dict, rate: float) -> str:
    total = max(t["manual_h"], 1e-9)
    steps = [
        ("Manual review today", 0, t["manual_h"], GREY, f"{t['manual_h']:.0f} h"),
        ("Grok reads every report", t["manual_h"] - t["read_h"], t["read_h"], GREEN, f"−{t['read_h']:.0f} h"),
        ("Automatic cross-checks", t["manual_h"] - t["read_h"] - t["check_h"], t["check_h"], GREEN, f"−{t['check_h']:.0f} h"),
        ("Drafted work orders (crew, dates, cost)", 0, t["draft_h"], GREEN, f"−{t['draft_h']:.0f} h"),
        ("Engineer reviews and signs", 0, t["review_h"], BLUE, f"+{t['review_h']:.0f} h"),
        ("With the tool", 0, t["tool_h"], BLUE, f"{t['tool_h']:.0f} h"),
    ]
    rows = ""
    for label, start, length, color, val in steps:
        usd = length * rate
        bold = label in ("Manual review today", "With the tool")
        rows += (f'<span>{"<b>" if bold else ""}{esc(label)}{"</b>" if bold else ""}</span>'
                 f'<div class="trk"><i style="left:{100 * start / total:.2f}%;width:{max(0.6, 100 * length / total):.2f}%;'
                 f'background:{color}"></i></div><span class="val">{esc(val)} · ${usd:,.0f}</span>')
    return f'<div class="wf">{rows}</div>'


def _assumptions(n_bridges_state: int) -> Assumptions:
    d = Assumptions(reports_per_year=round(n_bridges_state / 2 / 50) * 50)
    c1, c2 = st.columns(2)
    return Assumptions(
        read_min_per_report=c1.slider("Read one report by hand (min)", 5, 120, int(d.read_min_per_report), 5, key="imp_read"),
        check_min_per_report=c1.slider("Cross-check NBI, prior report, work orders (min per report)", 0, 120,
                                       int(d.check_min_per_report), 5, key="imp_check"),
        draft_min_per_item=c1.slider("Draft one work order by hand (min)", 0, 60, int(d.draft_min_per_item), 1, key="imp_draft"),
        review_min_per_item=c2.slider("Review and sign one draft with the tool (min)", 0, 20, int(d.review_min_per_item), 1,
                                      key="imp_review"),
        rate_per_hour=c2.slider("Loaded engineer cost ($/h)", 40, 200, int(d.rate_per_hour), 5, key="imp_rate"),
        reports_per_year=c2.slider(f"Statewide reports a year ({n_bridges_state:,} MA bridges / 2-year cycle)", 500, 6000,
                                   d.reports_per_year, 50, key="imp_year"),
    )


def _cached(key: str, fn):
    cache = st.session_state.setdefault("_impact_cache", {})
    if key not in cache:
        try:
            cache[key] = fn()
        except Exception:  # noqa: BLE001 - a missing number must not break the page
            cache[key] = None
    return cache[key]


def _pages(reports) -> int | None:
    import pymupdf

    from triage.paths import safe_path

    total = 0
    for r in reports:
        with pymupdf.open(safe_path(r.file)) as doc:
            total += doc.page_count
    return total


def render(ctx: Ctx) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown('<div class="sec"><div class="t">Impact: numbers for the pitch</div>'
                "<span>For the team preparing the demo. Measured numbers come from this run; "
                "time savings follow from the assumptions below.</span></div>", unsafe_allow_html=True)

    scope = st.segmented_control("Scope", ["Whole run", f"Selected district ({ctx.district})"], default="Whole run",
                                 key="imp_scope", label_visibility="collapsed") or "Whole run"
    if scope == "Whole run":
        drafts = ctx.run.drafts
        queue = [r for r in ctx.run.reports if is_queue_report(r)]
    else:
        drafts = ctx.drafts
        ids = {d.finding.report_id for d in drafts}
        queue = [r for r in ctx.run.reports if r.report_id in ids]

    from triage.data import load_work_orders

    pages = _cached(f"pages_{ctx.run_id}_{scope}", lambda: _pages(queue))
    wo = _cached("work_orders", load_work_orders)
    m = measured(ctx.run, drafts, queue, work_orders=wo, pages=pages)
    accuracy = None
    if m["grok_reports"]:
        from triage.pipeline import evaluate
        accuracy = _cached(f"eval_{ctx.run_id}", lambda: evaluate(ctx.run.reports))
    else:
        st.warning("This run was made without Grok (parser fallback), so there is no accuracy number yet. "
                   "Run `python -m triage.cli extract`, `eval` and `run` before quoting numbers on stage.")
    if m["simulated"]:
        st.caption("Several numbers come from SIMULATED work orders, crews and reports. On stage, say "
                   "\"on the hackathon data\", not \"at MassDOT\".")

    top = st.container()  # pitch and headline tiles, filled once the assumptions are read

    # -- engineer time -----------------------------------------------------------
    st.markdown('<div class="sec"><div class="t">Engineer time and cost</div><span>Change the assumptions: everything '
                "on this page updates</span></div>", unsafe_allow_html=True)
    with st.container(key="panel_imp_assume"):
        a = _assumptions(statewide_bridges())
    t = engineer_time(m["reports"], m["drafts"], a)
    lag = m.get("lag") or {}
    left, right = st.columns([2, 3], gap="medium")
    with left, st.container(key="panel_imp_pairs"):
        st.markdown("**Before and after**", unsafe_allow_html=True)
        html = _pair("Engineer hours, this batch", t["manual_h"], t["tool_h"], lambda v: f"{v:,.0f} h")
        html += _pair("Engineer cost, this batch", t["manual_usd"], t["tool_usd"], lambda v: f"${v:,.0f}")
        if lag.get("median_urgent") is not None:
            html += _pair("Days to action, ASAP items", lag["median_urgent"], 0,
                          lambda v: f"{v:.0f} days" if v else "same day")
        st.markdown(html, unsafe_allow_html=True)
    with right, st.container(key="panel_imp_wf"):
        st.markdown(f"**Where the {t['saved_h']:,.0f} hours go** ({t['saved_pct']:.0f}% of the manual effort, "
                    f"${t['saved_usd']:,.0f} at ${a.rate_per_hour:g}/h)")
        st.markdown(_waterfall(t, a.rate_per_hour), unsafe_allow_html=True)
        st.caption(f"Per report: {t['saved_h_per_report']:.1f} h, ${t['saved_usd_per_report']:,.0f} · "
                   f"per bridge: ${t['saved_usd'] / max(m['bridges'], 1):,.0f} · statewide: "
                   f"{t['statewide_h_per_year']:,.0f} h a year = {t['statewide_fte']:.1f} FTE = "
                   f"${t['statewide_usd_per_year']:,.0f}")

    items = kpis(m, t, a, accuracy)
    lines = pitch_lines(m, t, a)
    with top:
        with st.container(key="panel_imp_say"):
            st.markdown("**Say this** (numbers filled in from this run)")
            st.markdown('<div class="say"><ol>' + "".join(f"<li>{esc(x)}</li>" for x in lines) + "</ol></div>",
                        unsafe_allow_html=True)
            st.code("\n".join(lines), language=None, wrap_lines=True)
        head = [k for k in items if k.name in ("Inspection to action, ASAP/Immediate items", "Engineer hours for this batch",
                                                "Saved per report", "Reports whose records disagree")]
        st.markdown(_tiles(head), unsafe_allow_html=True)

    # -- every KPI by group -------------------------------------------------------
    for group in GROUP_ORDER:
        group_items = [k for k in items if k.group == group]
        if group_items:
            st.markdown(f'<div class="sec"><div class="t">{esc(group)}</div></div>', unsafe_allow_html=True)
            st.markdown(_tiles(group_items), unsafe_allow_html=True)

    # -- Grok usage ---------------------------------------------------------------
    usage = model_usage(ctx.store.events(kind="model_call", limit=100000))
    st.markdown('<div class="sec"><div class="t">Grok usage</div><span>from the audit log</span></div>',
                unsafe_allow_html=True)
    with st.container(key="panel_imp_grok"):
        if not usage["calls"]:
            st.caption("No model calls in the audit log yet (this run was offline or came from the cache).")
        else:
            c = st.columns(4)
            c[0].metric("Model calls", f"{usage['calls']:,}", f"{usage['ok']:,} ok", delta_color="off")
            c[1].metric("Input tokens", f"{usage['prompt_tokens']:,}")
            c[2].metric("Output tokens", f"{usage['completion_tokens']:,}")
            per = (usage["prompt_tokens"] + usage["completion_tokens"]) / max(m["reports"], 1)
            c[3].metric("Tokens per report", f"{per:,.0f}")
            p1, p2, p3 = st.columns(3)
            pin = p1.number_input("$ per 1M input tokens (check x.ai pricing)", 0.0, 100.0, 0.0, 0.05, key="imp_pin")
            pout = p2.number_input("$ per 1M output tokens", 0.0, 200.0, 0.0, 0.05, key="imp_pout")
            cost = (usage["prompt_tokens"] * pin + usage["completion_tokens"] * pout) / 1e6
            p3.metric("Grok cost, all calls", f"${cost:,.2f}" if pin or pout else "enter prices",
                      f"${cost / max(m['reports'], 1):,.3f} per report" if pin or pout else None, delta_color="off")

    # -- methods and downloads ------------------------------------------------------
    st.markdown('<div class="sec"><div class="t">How each number is computed</div>'
                "<span>for Q&A: source and basis of every KPI</span></div>", unsafe_allow_html=True)
    table = pd.DataFrame([k.row() for k in items]).rename(columns={
        "group": "Group", "name": "KPI", "value": "With the tool", "before": "Before", "how": "How",
        "source": "Source", "basis": "Basis"})
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "How": st.column_config.TextColumn(width="large")})
    buf = io.StringIO()
    table.to_csv(buf, index=False)
    md = "## Say this\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1)) + "\n\n## KPIs\n\n"
    md += "| KPI | With the tool | Before | Basis |\n|---|---|---|---|\n"
    md += "".join(f"| {k.name} | {k.value} | {k.before} | {k.basis} |\n" for k in items)
    d1, d2 = st.columns(2)
    d1.download_button("Download KPIs (CSV)", buf.getvalue(), f"kpis_run{ctx.run_id}.csv", "text/csv", width="stretch")
    d2.download_button("Download pitch notes (Markdown)", md, f"pitch_run{ctx.run_id}.md", "text/markdown",
                       type="primary", width="stretch")
