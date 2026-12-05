"""The three main tabs, one thing each: most urgent reports, the map, every report."""

import pandas as pd
import streamlit as st

from ui.map_panel import render_map
from ui.state import Case, Ctx, cost_range, money, open_report
from ui.theme import URGENCY_DOT, card_bar_css, esc, section, urgency_pill

N_CARDS = 6  # two rows of three


def _chips(c: Case) -> str:
    chips = []
    if c.conflicts:
        n = len(c.conflicts)
        chips.append(f'<span class="chip red">⚠ {n} conflict{"s" if n > 1 else ""} in the records</span>')
    if c.lead.notify_town:
        chips.append('<span class="chip amber">Town bridge: notify the town</span>')
    if c.n_signed:
        chips.append(f'<span class="chip green">✓ {c.n_signed} of {len(c.drafts)} signed</span>')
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
                <div class="c-place">{esc(c.place) or "&nbsp;"}</div>
                <div class="c-head"><b>{esc(f.element)}:</b> {esc(f.description)}</div>
                {_chips(c)}
                <div class="c-cost">{esc(money(lo, hi)) + " <span>estimated</span>" if lo or hi
                                     else "<span>Cost not estimated yet</span>"}</div>""",
            unsafe_allow_html=True,
        )
        if st.button("Review this report", key=f"open_{c.report_id}", type="primary", width="stretch"):
            open_report(c.report_id)
            st.rerun()


def urgent(ctx: Ctx) -> None:
    waiting = [c for c in ctx.cases if c.pending]
    top = waiting[:N_CARDS]
    section("Most urgent reports",
            f"{len(waiting)} reports waiting for sign-off. Open one, check what the inspector found, "
            "confirm the work order, then approve. Nothing is final until you sign.")
    if not top:
        st.success("All caught up: every finding in this district is signed off.")
        return
    for row in range(0, len(top), 3):
        cols = st.columns(3, gap="medium")
        for j, c in enumerate(top[row:row + 3]):
            with cols[j]:
                _card(c, row + j)
    if len(waiting) > N_CARDS:
        st.caption(f"{len(waiting) - N_CARDS} more reports are waiting. See them all in the All reports tab.")


def map_page(ctx: Ctx) -> None:
    section("Map", f"{len(ctx.cases)} bridges with findings in this district, coloured by urgency.")
    render_map(ctx.cases)


def all_reports(ctx: Ctx) -> None:
    section("All reports", f"{len(ctx.cases)} reports, most urgent first. Click a row to open it.")
    cases = ctx.cases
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
            "Inspected": c.report.inspection_date if c.report else None,
            "Most urgent finding": f"{c.lead.finding.element}: {c.lead.finding.description}"[:80],
            "Conflicts": str(len(c.conflicts)) if c.conflicts else "",
            "Signed": f"{c.n_signed} / {len(c.drafts)}",
            "Est. cost": money(lo, hi) if lo or hi else "",
        })
    picked = st.dataframe(
        pd.DataFrame(rows), hide_index=True, width="stretch", height=min(42 + 35 * len(rows), 640),
        on_select="rerun", selection_mode="single-row",
        key=f"cases_{ctx.district}_{st.session_state.get('list_ver', 0)}",
        column_config={"Most urgent finding": st.column_config.TextColumn(width="large")},
    ).selection.rows
    if picked:
        open_report(cases[picked[0]].report_id)
        st.rerun()
