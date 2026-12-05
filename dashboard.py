"""Bridge engineer dashboard: three tabs (most urgent, map, all reports), one thing per tab.

Run: streamlit run dashboard.py
A front end over the same saved run as app.py (python -m triage.cli run). Sign-offs go
through triage.audit, so they show up in app.py and in the audit log too.
Styled after mass.gov (Mayflower design system) and Mass511's map (see ui/theme.py).
"""

import streamlit as st

st.set_page_config(page_title="Bridge Inspection Triage", page_icon="🌉", layout="wide",
                   initial_sidebar_state="collapsed")

from ui import actions, assistant, docview, home, impact, letters, pages, review, state  # noqa: E402 - set_page_config must run first
from ui.theme import esc, inject  # noqa: E402
from ui.widgets import nav_drawer  # noqa: E402

inject()

if docview.wanted():  # "Open full document" from a source preview: the document in its own tab
    docview.viewer_page()
    st.stop()

picked = state.pick_run()
if picked is None:
    st.stop()
store, run_id, run, is_preview = picked

MAIN = {"Most urgent": home.urgent, "Map": home.map_page, "All reports": home.all_reports}
MORE = {
    "Work orders": pages.work_orders,
    "Conflicts": pages.reports_to_check,
    "Do these together": actions.groups_page,
    "Read a new report": pages.read_new,
    "Memo to the Director": letters.director_memo,
    "Letters to towns": letters.town_letters,
    "Impact": impact.render,
}


NAV_POPOVERS = ("nav_more", "ai_pop")  # closed after every navigation


def close_popovers() -> None:
    for k in NAV_POPOVERS:
        if k in st.session_state:
            st.session_state[k] = False


def go(page: str) -> None:
    st.session_state["page"] = page
    state.close_report()
    close_popovers()


LOGO = ("<svg viewBox='0 0 48 48' width='46' height='46' aria-hidden='true'><circle cx='24' cy='24' r='22' "
        "fill='#fff' stroke='#707070' stroke-width='2'/><path d='M8 30 Q24 12 40 30' fill='none' stroke='#388557' "
        "stroke-width='3'/><path d='M7 30h34M14 30v-6M20 30v-10M28 30v-10M34 30v-6' stroke='#388557' "
        "stroke-width='2.5'/></svg>")


def search_go() -> None:
    go("All reports")


# -- header: the Mass.gov layout (black strip, blue menu bar, grey brand bar, green banner, grey tabs) --
with st.container(key="mgstrip"):
    st.markdown("A prototype built for MassDOT bridge engineers. Not an official Commonwealth of Massachusetts website.")

with st.container(key="bluebar"):
    menu, _, dist, name = st.columns([2, 4, 2, 3], vertical_alignment="center")
    with menu:  # slides a panel of every page in from the left (ui/widgets.py: nav_drawer)
        nav = nav_drawer([("Main pages", list(MAIN)), ("More", list(MORE))],
                         st.session_state.get("page", "Most urgent"), key="nav")
        if getattr(nav, "go", None):
            go(nav.go)
            st.rerun()
    district = dist.selectbox("District", list(state.DISTRICTS), key="district",
                              label_visibility="collapsed") or "D6 Boston"
    name.text_input("Engineer", key="engineer", placeholder="Your name, to sign off",
                    label_visibility="collapsed")

with st.container(key="mghead"):
    brand, box, btn = st.columns([6, 4, 1.3], gap=None, vertical_alignment="center")
    brand.markdown(f'<div class="mg-brand">{LOGO}<span>Bridge Triage</span></div>', unsafe_allow_html=True)
    box.text_input("Search", key="search", placeholder="Search bridge number or town",
                   label_visibility="collapsed", on_change=search_go)
    btn.button("Search  🔍", key="search_btn", on_click=search_go, width="stretch")

with st.container(key="banner"):
    st.markdown(
        f"""<div class="mg-title">Bridge Inspection Triage <small>({esc(state.DISTRICT_LONG[district])})</small></div>
            <div class="mg-sub">New inspection reports as of {esc(state.nice_date(run.as_of))}{" (preview run)" if is_preview else ""}:
              what is urgent, what changed, what conflicts. An engineer signs off every work order.</div>""",
        unsafe_allow_html=True,
    )
    st.button("Read a new report  ▸", key="banner_read", on_click=go, args=("Read a new report",))
ctx = state.build(store, run_id, run, is_preview, district)
assistant.render(ctx)  # floating "Ask Grok" bubble, bottom right (ui/assistant.py)

# -- tab bar ------------------------------------------------------------------
page = st.session_state.get("page", "Most urgent")
with st.container(key="tabbar"):
    cols = st.columns(len(MAIN) + 1)
    for col, label in zip(cols, MAIN):
        col.button(label, key=f"tab_{label}", type="primary" if page == label else "secondary",
                   on_click=go, args=(label,))
    with cols[-1]:
        if page in MORE:
            st.markdown('<div class="more-on"></div>', unsafe_allow_html=True)
        with st.popover(page if page in MORE else "More", key="nav_more", on_change="rerun"):
            for label in MORE:
                st.button(label, key=f"more_{label}", width="stretch", on_click=go, args=(label,))

if ctx.any_simulated:
    st.markdown(f'<div class="sim-bar">⚠ {state.BANNER}</div>', unsafe_allow_html=True)

# -- body ---------------------------------------------------------------------
# Deep link: ?report=<report_id> opens that report (handy for the map and for sharing a link).
if "report" in st.query_params:
    state.open_report(st.query_params["report"])
    del st.query_params["report"]
open_id = st.session_state.get("open_report")
if open_id:
    review.render(ctx, open_id)
    st.stop()

{**MAIN, **MORE}.get(page, home.urgent)(ctx)
