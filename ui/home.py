"""The three main tabs, one thing each: most urgent reports, the map, every report."""

from dataclasses import dataclass, field

import streamlit as st

from ui.geo import coords
from ui.state import Case, Ctx, cost_range, money, open_report, show_on_map
from ui.theme import card_bar_css, esc, section, urgency_pill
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


# -- Map: filters, then the live map with its diagram (ui/live_map.py) ----------------------------

PARTS = {"DECK": "Deck", "SUPER": "Superstructure", "SUB": "Substructure", "CHANNEL": "Channel / scour",
         "CULVERT": "Culvert"}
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


FILTERS = {  # session key -> (label, options)
    "mf_urg": ("Urgency", URGENCIES),
    "mf_part": ("Part of the bridge", list(PARTS.values()) + ["Other"]),
    "mf_status": ("Sign-off", ["Waiting for sign-off", "Signed off"]),
    "mf_flags": ("Records", ["Conflicts", "Flood since last inspection", "Town bridge", "Deck (winter ban)"]),
}


def _clear_filters() -> None:
    for k in [*FILTERS, "mf_town"]:
        st.session_state[k] = []
    _clear_focus()


def _keep(b: Bridge, f: dict) -> bool:
    """One bridge against the filter bar (each group is OR inside, AND across groups)."""
    if f["mf_urg"] and (b.urgency or NOT_STATED) not in f["mf_urg"]:
        return False
    if f["mf_part"] and b.part not in f["mf_part"]:
        return False
    if f["mf_status"]:
        waiting = any(c.pending for c in b.cases)
        if not (("Waiting for sign-off" in f["mf_status"] and waiting)
                or ("Signed off" in f["mf_status"] and not waiting)):
            return False
    if f["mf_flags"]:
        has = {"Conflicts": b.conflicts > 0, "Flood since last inspection": any(c.floods for c in b.cases),
               "Town bridge": any(c.lead.notify_town or c.lead.owner == "Town" for c in b.cases),
               "Deck (winter ban)": b.part == "Deck"}
        if not all(has[x] for x in f["mf_flags"]):
            return False
    if f["mf_town"] and b.lead.town not in f["mf_town"]:
        return False
    return True


def _filter_bar(every: list[Bridge]) -> dict:
    with st.container(key="mfilters"):
        cols = st.columns([1.15, 1.6, 1.05, 1.9, 1.3], gap="small")
        for col, (k, (label, opts)) in zip(cols, FILTERS.items()):
            col.pills(label, opts, selection_mode="multi", key=k, on_change=_clear_focus)
        towns = sorted({b.lead.town for b in every if b.lead.town})
        cols[4].multiselect("Town", towns, key="mf_town", placeholder="All towns", on_change=_clear_focus)
    return {k: st.session_state.get(k) or [] for k in [*FILTERS, "mf_town"]}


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


def _current_filters() -> dict:
    return {k: st.session_state.get(k) or [] for k in [*FILTERS, "mf_town"]}


def _legend(view: str) -> str:
    """What the dot shapes mean; the colours and their counts are in the panel beside the map."""
    from ui.map_panel import CONDITION, DATASET_SLATE, _chip

    if view == CONDITION:
        chips = (_chip("#111827", "Dark outline", "bridge with a report in this district", hollow=True)
                 + _chip("#64748b", "Grey outline", "report in another district", hollow=True))
    else:
        chips = (_chip("#111827", "Ring", "report conflicts with another record", hollow=True)
                 + _chip("#64748b", "Hollow", "all findings signed off", hollow=True)
                 + _chip("#f9a8a8", "Lighter", "report in another district")
                 + _chip(DATASET_SLATE, "Slate", "no open findings"))
    return f'<div style="font-size:.9rem;line-height:1.6;margin:.1rem 0 .3rem">{chips}</div>'


def map_page(ctx: Ctx) -> None:
    """Filter bar, colour switch, then the live map (ui/live_map.py): its diagram recounts the bridges
    in view as the map moves. The layout above the map never changes shape, so a filter change
    updates the same map (it flies to the bridges left) instead of drawing a new one."""
    from ui.live_map import live_map
    from ui.map_panel import FINDINGS, VIEWS, _all_cases, _statewide

    every = _bridges(ctx.cases)
    by_sn = {b.sn: b for b in every}
    f = _filter_bar(every)
    filtered = any(f.values())
    shown = [b for b in every if _keep(b, f)]
    focus = st.session_state.get("map_focus")
    if focus not in by_sn:
        focus = None
    elif focus not in {b.sn for b in shown}:
        shown.append(by_sn[focus])

    ids = {c.report_id for b in shown for c in b.cases}
    cases = [c for c in ctx.cases if c.report_id in ids]
    others = [c for c in _all_cases() if c.report_id not in {x.report_id for x in ctx.cases}]
    if filtered:  # other districts' dots follow the filters too
        keep = {c.report_id for b in _bridges(others) if _keep(b, f) for c in b.cases}
        others = [c for c in others if c.report_id in keep]

    with st.container(key="mstatus"):
        pick, toggle, info = st.columns([4, 1.6, 3], vertical_alignment="center")
        view = pick.segmented_control("Colour the map by", VIEWS, default=FINDINGS, key="map_view",
                                      label_visibility="collapsed") or FINDINGS
        statewide = _statewide()
        show_all = toggle.checkbox("All MA bridges", value=False, disabled=not statewide, key="map_all_ma",
                                   help="The other Massachusetts bridges in the 2025 NBI (PUBLIC), if map/data/ is present.")
        with info:
            if filtered:
                st.button(f"Showing {len(shown)} of {len(every)} bridges · clear all filters", key="map_all",
                          type="tertiary", on_click=_clear_filters)
            else:
                st.caption("Drag or zoom the map: the diagram counts what is in view.")
        st.markdown(_legend(view), unsafe_allow_html=True)

    res = live_map(cases, [*cases, *others], view=view, focus=focus, show_all=bool(show_all and statewide),
                   height=600, key=f"live_map_{ctx.district}")
    if getattr(res, "open", None):
        open_report(res.open)
        st.rerun()

    if focus:
        _bridge_panel(by_sn[focus])
    with st.expander("What do NBI, Poor and these colours mean?"):
        from ui.map_panel import EXPLAINER
        st.markdown(EXPLAINER)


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
