"""Dashboard page: 4-step strip, map, the most urgent reports in big cards, everything else in a list."""

import pandas as pd
import streamlit as st

from ui.map_panel import render_map
from ui.state import Case, Ctx, cost_range, money, open_report
from ui.theme import URGENCY_DOT, card_bar_css, esc, urgency_pill

N_CARDS = 3


def _steps(ctx: Ctx) -> None:
    urgent = [c for c in ctx.cases if c.urgency in ("Immediate", "ASAP") and c.pending]
    total = len(ctx.drafts)
    signed = sum(d.item_id in ctx.decisions for d in ctx.drafts)
    approved = ctx.approved
    lo, hi, missing = cost_range(approved)
    active = 1 if urgent else (2 if signed < total else 4)
    cells = [
        ("Review urgent reports", str(len(urgent)), "Immediate or ASAP, still waiting"),
        ("Classify findings", f"{signed} / {total}", "findings signed off"),
        ("Create work orders", str(len(approved)), "approved or edited"),
        ("See the cost", money(lo, hi) if approved else "$0",
         "approved work, material only" + (f" · {missing} not costed" if missing else "")),
    ]
    html = "".join(
        f'<div class="step{" active" if i + 1 == active else ""}"><div class="k"><span class="n">{i + 1}</span>{k}</div>'
        f'<div class="v">{esc(v)}</div><div class="s">{esc(s)}</div></div>'
        for i, (k, v, s) in enumerate(cells)
    )
    st.markdown(f'<div class="steps">{html}</div>', unsafe_allow_html=True)


def _chips(c: Case) -> str:
    chips = []
    if c.conflicts:
        n = len(c.conflicts)
        chips.append(f'<span class="chip red">⚠ {n} conflict{"s" if n > 1 else ""} in the records</span>')
    n = len(c.drafts)
    chips.append(f'<span class="chip">{n} finding{"s" if n > 1 else ""}</span>')
    d = c.lead
    if d.crew:
        start = f" from {d.earliest_start:%b} {d.earliest_start.day}" if d.earliest_start else ""
        chips.append(f'<span class="chip">Crew {esc(d.crew)}{esc(start)}</span>')
    elif d.notify_town:
        chips.append('<span class="chip amber">Town bridge: notify the town</span>')
    if c.n_signed:
        chips.append(f'<span class="chip green">✓ {c.n_signed} signed</span>')
    return f'<div class="chips">{"".join(chips)}</div>'


def _card(c: Case, i: int) -> None:
    key = f"card_{i}"
    st.markdown(card_bar_css(key, c.urgency), unsafe_allow_html=True)
    with st.container(key=key):
        f = c.lead.finding
        lo, hi, _ = cost_range(c.drafts)
        st.markdown(
            f"""<div class="c-top">{urgency_pill(c.urgency)}<span class="c-date">{esc(c.title)}</span></div>
                <div class="c-bridge">{esc(c.bdept)}<span>{esc(c.town)}</span></div>
                <div class="c-place">{esc(c.place)}</div>
                <div class="c-head"><b>{esc(f.element)}:</b> {esc(f.description)}</div>
                {_chips(c)}
                <div class="c-cost">{esc(money(lo, hi) if lo or hi else "Cost not estimated")}
                  <span>estimated, all findings</span></div>""",
            unsafe_allow_html=True,
        )
        if st.button("Review this report →", key=f"open_{c.report_id}", type="primary", width="stretch"):
            open_report(c.report_id)
            st.rerun()


def _list(ctx: Ctx, cases: list[Case]) -> None:
    left, right = st.columns([3, 2])
    show = left.segmented_control(
        "Show", ["All", "Waiting for sign-off", "Conflicts", "Signed off"], default="All",
        key="list_filter", label_visibility="collapsed",
    ) or "All"
    q = right.text_input("Search", placeholder="Search bridge number or town", label_visibility="collapsed").strip().lower()
    if show == "Waiting for sign-off":
        cases = [c for c in cases if c.pending]
    elif show == "Conflicts":
        cases = [c for c in cases if c.conflicts]
    elif show == "Signed off":
        cases = [c for c in cases if not c.pending]
    if q:
        cases = [c for c in cases if q in c.bdept.lower() or q in c.town.lower()]
    if not cases:
        st.caption("Nothing matches.")
        return

    rows = []
    for c in cases:
        lo, hi, _ = cost_range(c.drafts)
        rows.append({
            "Urgency": f"{URGENCY_DOT[c.urgency]} {c.urgency or 'not stated'}",
            "Bridge": c.bdept,
            "Town": c.town,
            "Where": c.place,
            "Inspected": c.report.inspection_date if c.report else None,
            "Most urgent finding": f"{c.lead.finding.element}: {c.lead.finding.description}"[:80],
            "Findings": len(c.drafts),
            "Conflicts": len(c.conflicts) or "",
            "Signed": f"{c.n_signed} / {len(c.drafts)}",
            "Est. cost": money(lo, hi) if lo or hi else "",
        })
    picked = st.dataframe(
        pd.DataFrame(rows), hide_index=True, width="stretch", height=min(42 + 35 * len(rows), 460),
        on_select="rerun", selection_mode="single-row",
        key=f"cases_{ctx.district}_{st.session_state.get('list_ver', 0)}",
        column_config={
            "Most urgent finding": st.column_config.TextColumn(width="medium"),
            "Where": st.column_config.TextColumn(width="medium"),
            "Findings": st.column_config.NumberColumn(width="small"),
        },
    ).selection.rows
    st.caption("Click a row to open the report.")
    if picked:
        open_report(cases[picked[0]].report_id)
        st.rerun()


def render(ctx: Ctx) -> None:
    _steps(ctx)
    render_map(ctx.cases)

    waiting = [c for c in ctx.cases if c.pending]
    top = waiting[:N_CARDS]
    st.markdown(
        f'<div class="sec"><div class="t">Start here: most urgent reports</div><span>{len(waiting)} reports waiting for you</span></div>',
        unsafe_allow_html=True,
    )
    if not top:
        st.success("All caught up: every finding in this district is signed off.")
    else:
        cols = st.columns(N_CARDS, gap="medium")
        for i, c in enumerate(top):
            with cols[i]:
                _card(c, i)

    shown = {c.report_id for c in top}
    rest = [c for c in ctx.cases if c.report_id not in shown]
    st.markdown(
        f'<div class="sec"><div class="t">All other reports</div><span>{len(rest)} reports, most urgent first</span></div>',
        unsafe_allow_html=True,
    )
    _list(ctx, rest)
