"""The three main tabs, one thing each: most urgent reports, the map, every report."""

from dataclasses import dataclass, field

import streamlit as st

from ui.geo import coords
from ui.state import Case, Ctx, cost_range, money, open_report, show_on_map
from ui.theme import URGENCY_COLOR, card_bar_css, esc, section, urgency_pill
from ui.widgets import bridge_map, reports_table

N_CARDS = 6  # two rows of three
URGENCIES = ["Immediate", "ASAP", "Prioritize", "Schedule"]


# -- Most urgent ---------------------------------------------------------------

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


# -- Map (Mass511 layout: filters on the left, map on the right) ----------------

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


def _bridges(cases: list[Case]) -> list[Bridge]:
    out: dict[str, Bridge] = {}
    for c in cases:  # already most urgent first
        sn = c.lead.structure_number
        xy = coords(sn)
        if not xy:
            continue
        out.setdefault(sn, Bridge(sn, *xy)).cases.append(c)
    return list(out.values())


def _set_filter(name: str) -> None:
    st.session_state["map_filter"] = None if st.session_state.get("map_filter") == name else name
    st.session_state["map_focus"] = None


def _clear_focus() -> None:
    st.session_state["map_focus"] = None


def _filter_icons(bridges: list[Bridge]) -> None:
    active = st.session_state.get("map_filter")
    icons = [
        ("Immediate", sum(b.urgency == "Immediate" for b in bridges)),
        ("ASAP", sum(b.urgency == "ASAP" for b in bridges)),
        ("Prioritize", sum(b.urgency == "Prioritize" for b in bridges)),
        ("Conflicts", sum(b.conflicts > 0 for b in bridges)),
    ]
    cols = st.columns(len(icons))
    for col, (name, n) in zip(cols, icons):
        with col:
            st.button(str(n), key=f"ico_{name}", type="primary" if active == name else "secondary",
                      on_click=_set_filter, args=(name,), help=f"Show only {name.lower()} bridges")
            st.markdown(f'<div class="ico-l">{esc(name)}</div>', unsafe_allow_html=True)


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
    st.markdown('<div class="ms-h">Critical information</div>', unsafe_allow_html=True)
    with st.container(key="crit"):
        for b in crit[:4]:
            st.button(f"{b.lead.bdept} {b.lead.town} · {b.urgency}: {b.lead.lead.finding.element.lower()}",
                      key=f"crit_{b.sn}", type="tertiary", on_click=show_on_map, args=(b.sn,))


def map_page(ctx: Ctx) -> None:
    every = _bridges(ctx.cases)
    flt = st.session_state.get("map_filter")
    shown = [b for b in every if flt is None or (b.conflicts > 0 if flt == "Conflicts" else b.urgency == flt)]
    focus = st.session_state.get("map_focus")
    by_sn = {b.sn: b for b in every}
    if focus not in by_sn:
        focus = None
    elif focus not in {b.sn for b in shown}:
        shown.append(by_sn[focus])

    left, right = st.columns([2, 3], gap="large")
    with left:
        with st.container(key="mside"):
            st.markdown('<div class="ms-h">What are you looking for?</div>', unsafe_allow_html=True)
            _filter_icons(every)
            if flt:
                st.button(f"Showing {flt.lower()} only · show all", key="map_all", type="tertiary",
                          on_click=_set_filter, args=(flt,))
            if focus:
                _bridge_panel(by_sn[focus])
            else:
                _critical(every)
                st.caption(f"{len(shown)} bridges on the map. Click a dot to see its reports. "
                           "A dashed red ring means a report conflicts with other records.")
    with right:
        points = [{
            "id": b.sn, "report": b.lead.report_id, "lat": b.lat, "lon": b.lon,
            "color": URGENCY_COLOR[b.urgency], "urgency": b.urgency or "Urgency not stated",
            "bdept": b.lead.bdept, "town": b.lead.town, "place": b.lead.place, "conflicts": b.conflicts,
        } for b in shown]
        res = bridge_map(points, focus, view_key=f"{ctx.district}|{flt}|{focus}", height=620, key="bridge_map")
        legend = " ".join(f'<span><span class="dot" style="background:{URGENCY_COLOR[u]}"></span>{u}</span>'
                          for u in URGENCIES)
        st.markdown(f'<div class="map-legend">{legend}<span class="ring">Dashed ring: conflict</span></div>',
                    unsafe_allow_html=True)
    if getattr(res, "open", None):
        open_report(res.open)
        st.rerun()
    sel = getattr(res, "select", None)
    if sel and sel != focus:
        st.session_state["map_focus"] = sel
        st.rerun()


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
