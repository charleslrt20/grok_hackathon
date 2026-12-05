"""Bridge engineer dashboard: three tabs (most urgent, map, all reports), one thing per tab.

Run: streamlit run dashboard.py
A front end over the same saved run as app.py (python -m triage.cli run). Sign-offs go
through triage.audit, so they show up in app.py and in the audit log too.
Styled with the Commonwealth's Mayflower design system (see ui/theme.py).
"""

import streamlit as st

st.set_page_config(page_title="Bridge Inspection Triage", page_icon="🌉", layout="wide",
                   initial_sidebar_state="collapsed")

from ui import home, impact, pages, review, state  # noqa: E402 - set_page_config must run first
from ui.theme import esc, inject  # noqa: E402

inject()

picked = state.pick_run()
if picked is None:
    st.stop()
store, run_id, run, is_preview = picked

MAIN = {"Most urgent": home.urgent, "Map": home.map_page, "All reports": home.all_reports}
MORE = {
    "Work orders": pages.work_orders,
    "Conflicts": pages.reports_to_check,
    "Read a new report": pages.read_new,
    "Audit log": pages.audit,
    "Impact": impact.render,
}


def go(page: str) -> None:
    st.session_state["page"] = page
    state.close_report()


# -- header band --------------------------------------------------------------
with st.container(key="topbar"):
    brand, dist, name = st.columns([5, 2, 3])
    district = dist.selectbox("District", list(state.DISTRICTS), key="district",
                              label_visibility="collapsed") or "D6 Boston"
    name.text_input("Engineer", key="engineer", placeholder="Your name, to sign off",
                    label_visibility="collapsed")
    brand.markdown(
        f"""<div class="tb-kicker">Prototype for MassDOT bridge engineers</div>
            <div class="tb-title">Bridge Inspection Triage</div>
            <div class="tb-sub">{esc(state.DISTRICT_LONG[district])} · as of {esc(state.nice_date(run.as_of))}
              {"· preview run" if is_preview else ""}</div>""",
        unsafe_allow_html=True,
    )
ctx = state.build(store, run_id, run, is_preview, district)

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
        with st.popover(page if page in MORE else "More"):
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
