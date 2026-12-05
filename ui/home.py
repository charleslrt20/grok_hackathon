"""The three main tabs, one thing each: most urgent reports, the map, every report."""

from dataclasses import dataclass, field

import altair as alt
import pandas as pd
import streamlit as st

from ui.geo import coords
from ui.state import Case, Ctx, cost_range, money, open_report, show_on_map
from ui.theme import (BAY_BLUE, FOCUS, GREEN, GREY, INK, LINE, MUTED, card_bar_css, esc,
                      section, urgency_pill)
from ui.map_panel import URGENCY_STYLE, render_map
from ui.widgets import reports_table

N_CARDS = 6  # two rows of three
URGENCIES = ["Immediate", "ASAP", "Prioritize", "Schedule"]


# -- Most urgent ---------------------------------------------------------------

def _chips(c: Case) -> str:
    chips = []
    if c.conflicts:
        n = len(c.conflicts)
        chips.append(f'<span class="chip red">⚠ {n} conflict{"s" if n > 1 else ""} in the records</span>')
    if c.floods:
        chips.append('<span class="chip amber">🌊 Flood since last inspection</span>')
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
                <div class="c-bridge">{esc(c.bdept)}<span>{esc(c.town)}</span></div>""",
            unsafe_allow_html=True,
        )
        has_map = coords(c.lead.structure_number) is not None
        st.button(f"📍 {c.place or 'Show on map'}", key=f"cmap_{c.report_id}", type="tertiary", disabled=not has_map,
                  help="Show this bridge on the map" if has_map else "No coordinates for this bridge",
                  on_click=show_on_map, args=(c.lead.structure_number,))
        st.markdown(
            f"""<div class="c-head"><b>{esc(f.element)}:</b> {esc(f.description)}</div>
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


# -- Map: the map on the left (ui/map_panel.py), a bar chart of the bridges on the right --------

PARTS = {"DECK": "Deck", "SUPER": "Superstructure", "SUB": "Substructure", "CHANNEL": "Channel / scour",
         "CULVERT": "Culvert"}
PART_COLOR = {"Deck": BAY_BLUE, "Superstructure": FOCUS, "Substructure": GREEN, "Channel / scour": "#8cc7a5",
              "Culvert": GREY, "Other": "#b9b9b9"}
NOT_STATED = "Not stated"


@dataclass
class Bridge:
    sn: str
    lat: float
    lon: float
    cases: list[Case] = field(default_factory=list)  # most urgent first

    @property
    def lead(self) -> Case:
        return self.cases[0]

    @property
    def urgency(self) -> str | None:
        return self.lead.urgency

    @property
    def conflicts(self) -> int:
        return sum(len(c.conflicts) for c in self.cases)

    @property
    def part(self) -> str:
        return PARTS.get((self.lead.lead.finding.component or "").upper(), "Other")


def _bridges(cases: list[Case]) -> list[Bridge]:
    out: dict[str, Bridge] = {}
    for c in cases:  # already most urgent first
        sn = c.lead.structure_number
        xy = coords(sn)
        if not xy:
            continue
        out.setdefault(sn, Bridge(sn, *xy)).cases.append(c)
    return list(out.values())


def _clear_focus() -> None:
    st.session_state["map_focus"] = None


def _toggle_conflicts() -> None:
    st.session_state["map_conf_only"] = not st.session_state.get("map_conf_only", False)
    _clear_focus()


def _show_all() -> None:
    st.session_state["map_conf_only"] = False
    st.session_state["map_chart_ver"] = st.session_state.get("map_chart_ver", 0) + 1  # clears the chart's selection
    _clear_focus()


def _picked(event, name: str, fld: str) -> set[str]:
    """Values clicked in the chart for one selection parameter."""
    sel = (getattr(event, "selection", None) or {}).get(name) or []
    if isinstance(sel, dict):
        sel = [sel]
    return {s.get(fld) for s in sel if isinstance(s, dict) and s.get(fld)}


def _chart(bridges: list[Bridge], colors: dict, key: str):
    """Stacked bars: one bar per urgency (the bridge count), split by the part of the bridge with the
    most urgent finding. Click a bar to show only that urgency on the map; click the legend for a part."""
    order = URGENCIES + ([NOT_STATED] if any(b.urgency is None for b in bridges) else [])
    counts: dict[tuple[str, str], int] = {}
    for b in bridges:
        k = (b.urgency or NOT_STATED, b.part)
        counts[k] = counts.get(k, 0) + 1
    df = pd.DataFrame([{"urgency": u, "part": p, "bridges": n} for (u, p), n in counts.items()],
                      columns=["urgency", "part", "bridges"])
    totals = pd.DataFrame([{"urgency": u, "total": sum(n for (uu, _), n in counts.items() if uu == u)}
                           for u in order])
    parts = [p for p in PART_COLOR if p in set(df["part"])]
    label_color = "{" + ",".join(f"'{u}':'{colors.get(u, GREY)}'" for u in order) + "}[datum.value]"

    by_urg = alt.selection_point(name="urgency", fields=["urgency"])
    by_part = alt.selection_point(name="part", fields=["part"], bind="legend")
    x = alt.X("urgency:N", scale=alt.Scale(domain=order), title=None,
              axis=alt.Axis(labelAngle=0, labelFontSize=13, labelFontWeight="bold", labelColor=alt.expr(label_color),
                            labelPadding=8, ticks=False, domainColor=LINE, labelOverlap=False, labelLimit=0))
    bars = alt.Chart(df).mark_bar(size=38, stroke="#fff", strokeWidth=1, cursor="pointer").encode(
        x=x,
        y=alt.Y("sum(bridges):Q", title="Bridges",
                axis=alt.Axis(tickMinStep=1, format="d", gridColor="#ececec", domain=False, titleColor=MUTED)),
        color=alt.Color("part:N", scale=alt.Scale(domain=parts, range=[PART_COLOR[p] for p in parts]),
                        legend=alt.Legend(title="Part of the bridge", orient="bottom", direction="horizontal",
                                          columns=2, labelFontSize=12, titleFontSize=12, symbolType="square",
                                          titleColor=MUTED, labelColor=INK)),
        order=alt.Order("part:N"),
        opacity=alt.condition(by_urg & by_part, alt.value(1.0), alt.value(0.25)),
        tooltip=[alt.Tooltip("urgency:N", title="Urgency"), alt.Tooltip("part:N", title="Part"),
                 alt.Tooltip("sum(bridges):Q", title="Bridges")],
    ).add_params(by_urg, by_part)
    labels = alt.Chart(totals).mark_text(dy=-9, fontSize=14, fontWeight="bold", color=INK).encode(
        x=x, y=alt.Y("total:Q"), text="total:Q")
    chart = (bars + labels).properties(height=300).configure_view(stroke=None).configure_axis(
        labelFont="Noto Sans", titleFont="Noto Sans").configure_legend(labelFont="Noto Sans", titleFont="Noto Sans")
    return st.altair_chart(chart, key=key, on_select=_clear_focus, selection_mode=["urgency", "part"],
                           width="stretch")


def _bridge_panel(b: Bridge) -> None:
    lead = b.lead
    with st.container(key="panel_mapsel"):
        st.markdown(
            f"""<div class="c-top">{urgency_pill(b.urgency)}</div>
                <div class="c-bridge">{esc(lead.bdept)}<span>{esc(lead.town)}</span></div>
                <div class="c-place">{esc(lead.place)}</div>""",
            unsafe_allow_html=True,
        )
        for c in b.cases:
            f = c.lead.finding
            warn = f' · <b style="color:#cd0d0d">⚠ {len(c.conflicts)} conflict(s)</b>' if c.conflicts else ""
            st.markdown(f'<div class="ms-rep"><b>{esc(c.title)}</b>{warn}<br>{esc(f.element)}: {esc(f.description)}</div>',
                        unsafe_allow_html=True)
            if st.button("Review this report", key=f"mopen_{c.report_id}", type="primary", width="stretch"):
                open_report(c.report_id)
                st.rerun()
        st.button("← All bridges", key="map_clear", on_click=_clear_focus, type="tertiary")


def _critical(bridges: list[Bridge]) -> None:
    crit = [b for b in bridges if b.urgency == "Immediate"] or [b for b in bridges if b.urgency == "ASAP"]
    if not crit:
        return
    with st.container(key="crit"):
        st.markdown('<div class="crit-h">Act first</div>', unsafe_allow_html=True)
        for b in crit[:4]:
            st.button(f"{b.lead.bdept} {b.lead.town} · {b.urgency}: {b.lead.lead.finding.element.lower()}",
                      key=f"crit_{b.sn}", type="tertiary", on_click=show_on_map, args=(b.sn,))


def _map(ctx: Ctx, shown: list[Bridge], focus: str | None) -> None:
    from ui.map_panel import _all_cases

    ids = {c.report_id for b in shown for c in b.cases}
    hidden = {c.report_id for c in ctx.cases if c.report_id not in ids}  # filtered out by the chart
    cases = [c for c in ctx.cases if c.report_id in ids]
    all_cases = [c for c in _all_cases() if c.report_id not in hidden]
    render_map(cases, all_cases, focus=focus, height=560)


def map_page(ctx: Ctx) -> None:
    every = _bridges(ctx.cases)
    by_sn = {b.sn: b for b in every}
    colors = {u: URGENCY_STYLE[u][0] for u in URGENCIES}  # the map's dot colours, so labels match the dots

    left, right = st.columns([3, 2], gap="large")
    with right:  # drawn first: the chart's selection filters the map
        with st.container(key="mside"):
            st.markdown('<div class="ms-h">Bridges by urgency</div>', unsafe_allow_html=True)
            event = _chart(every, colors, key=f"mchart_{ctx.district}_{st.session_state.get('map_chart_ver', 0)}")
            urg, parts = _picked(event, "urgency", "urgency"), _picked(event, "part", "part")
            conf_only = st.session_state.get("map_conf_only", False)
            n_conf = sum(b.conflicts > 0 for b in every)
            n_deck = sum(b.part == "Deck" for b in every)
            st.button(f"⚠ {n_conf} bridge{'s' if n_conf != 1 else ''} with conflicts in the records"
                      + (" · showing only these" if conf_only else " · show only these"),
                      key="map_conf", type="primary" if conf_only else "secondary", width="stretch",
                      on_click=_toggle_conflicts, disabled=not n_conf and not conf_only)
            if n_deck:
                st.caption(f"{n_deck} bridge{'s' if n_deck != 1 else ''} with a deck finding: deck concrete and "
                           "joint work can't start before April 1 (winter ban).")

    shown = [b for b in every
             if (not urg or (b.urgency or NOT_STATED) in urg) and (not parts or b.part in parts)
             and (not conf_only or b.conflicts > 0)]
    focus = st.session_state.get("map_focus")
    if focus not in by_sn:
        focus = None
    elif focus not in {b.sn for b in shown}:
        shown.append(by_sn[focus])

    with right:
        filtered = bool(urg or parts or conf_only)
        if filtered:
            what = ", ".join(sorted(urg) + sorted(parts) + (["with conflicts"] if conf_only else []))
            st.button(f"Showing {len(shown)} of {len(every)} bridges ({what}) · show all", key="map_all",
                      type="tertiary", on_click=_show_all)
        if focus:
            _bridge_panel(by_sn[focus])
        else:
            _critical(shown)
            st.caption(f"{len(shown)} bridges on the map. Click a bar to show one urgency, "
                       "click a dot to open its report.")

    with left:
        _map(ctx, shown, focus)


# -- All reports -----------------------------------------------------------------

def _row(c: Case) -> dict:
    lo, hi, _ = cost_range(c.drafts)
    n_conf = len(c.conflicts)
    done = not c.pending
    return {
        "id": c.report_id,
        "label": f"{c.bdept} {c.town}",
        "map": coords(c.lead.structure_number) is not None,
        "cells": {
            "urgency": {"text": c.urgency or "Not stated", "cls": f"urg u-{c.urgency or 'none'}"},
            "bridge": {"text": c.bdept, "cls": "bridge"},
            "town": {"text": c.town, "cls": "nowrap"},
            "where": {"text": c.place},
            "date": {"text": c.report.inspection_date.isoformat() if c.report and c.report.inspection_date else "",
                     "cls": "nowrap"},
            "finding": {"text": f"{c.lead.finding.element}: {c.lead.finding.description}"},
            "conflicts": {"text": str(n_conf) if n_conf else "", "cls": "num bad" if n_conf else "num"},
            "signed": {"text": f"{c.n_signed} / {len(c.drafts)}", "cls": "num done" if done else "num"},
            "cost": {"text": money(lo, hi) if lo or hi else "", "cls": "money"},
        },
    }


COLUMNS = [
    {"key": "urgency", "label": "Urgency"}, {"key": "bridge", "label": "Bridge"}, {"key": "town", "label": "Town"},
    {"key": "where", "label": "Where"}, {"key": "date", "label": "Inspected"},
    {"key": "finding", "label": "Most urgent finding"}, {"key": "conflicts", "label": "Conflicts"},
    {"key": "signed", "label": "Signed"}, {"key": "cost", "label": "Est. cost"},
]


def _reset_order() -> None:
    st.session_state.pop("report_order", None)
    st.session_state["table_ver"] = st.session_state.get("table_ver", 0) + 1


def _clear_search() -> None:
    st.session_state["search"] = ""


def all_reports(ctx: Ctx) -> None:
    section("All reports", f"{len(ctx.cases)} reports, most urgent first. Click a row to open it, "
            "drag ☰ to move a report up or down, or click Map to see the bridge.")
    cases = ctx.cases
    order = st.session_state.get("report_order")
    if order:
        pos = {rid: i for i, rid in enumerate(order)}
        cases = sorted(cases, key=lambda c: (pos.get(c.report_id, len(pos)), c.rank))

    left, right = st.columns([3, 2], vertical_alignment="center")
    show = left.segmented_control(
        "Show", ["All", "Waiting for sign-off", "Conflicts", "Signed off"], default="All",
        key="list_filter", label_visibility="collapsed",
    ) or "All"
    if show == "Waiting for sign-off":
        cases = [c for c in cases if c.pending]
    elif show == "Conflicts":
        cases = [c for c in cases if c.conflicts]
    elif show == "Signed off":
        cases = [c for c in cases if not c.pending]
    q = (st.session_state.get("search") or "").strip().lower()
    with right:
        if q:
            st.button(f"Search: “{q}” · clear", key="clear_q", type="tertiary", on_click=_clear_search)
        if order:
            st.button("Your own order · reset to most urgent first", key="reset_order", type="tertiary",
                      on_click=_reset_order)
    if q:
        cases = [c for c in cases if q in c.bdept.lower() or q in c.town.lower() or q in c.place.lower()]
    if not cases:
        st.caption("Nothing matches.")
        return

    res = reports_table(COLUMNS, [_row(c) for c in cases],
                        key=f"rt_{ctx.district}_{st.session_state.get('table_ver', 0)}")
    if getattr(res, "open", None):
        open_report(res.open)
        st.rerun()
    if getattr(res, "map", None):
        c = ctx.case(res.map)
        if c:
            show_on_map(c.lead.structure_number)
            st.rerun()
    new = list(getattr(res, "order", None) or [])
    ids = [c.report_id for c in cases]
    if new and set(new) == set(ids) and new != ids:  # a drag in this view: fold it into the full order
        base = list(order or [c.report_id for c in ctx.cases])
        base += [c.report_id for c in ctx.cases if c.report_id not in base]
        moved = set(new)
        slots = [i for i, rid in enumerate(base) if rid in moved]
        for i, rid in zip(slots, new):
            base[i] = rid
        st.session_state["report_order"] = base
        st.rerun()
