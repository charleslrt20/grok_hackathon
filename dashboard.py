"""Bridge engineer dashboard: urgent reports first, classify, work order, cost, sign off.

Run: streamlit run dashboard.py
A new front end over the same saved run as app.py (python -m triage.cli run). Sign-offs go
through triage.audit, so they show up in app.py and in the audit log too.
"""

import streamlit as st

st.set_page_config(page_title="Bridge Triage", page_icon="🌉", layout="wide", initial_sidebar_state="collapsed")

from ui import home, pages, review, state  # noqa: E402 - set_page_config must run first
from ui.theme import esc, inject  # noqa: E402

inject()

picked = state.pick_run()
if picked is None:
    st.stop()
store, run_id, run, is_preview = picked

# -- top bar ------------------------------------------------------------------
brand, dist, name = st.columns([5, 4, 3], vertical_alignment="center")
district = dist.segmented_control("District", list(state.DISTRICTS), default="D6 Boston", key="district",
                                  label_visibility="collapsed") or "D6 Boston"
name.text_input("Engineer", key="engineer", placeholder="Your name (needed to sign off)", label_visibility="collapsed")
ctx = state.build(store, run_id, run, is_preview, district)
brand.markdown(
    f"""<div class="tb-brand"><div class="tb-logo">BT</div><div>
          <div class="tb-title">Bridge Inspection Triage</div>
          <div class="tb-sub">{esc(state.DISTRICT_LONG[district])} · as of {esc(state.nice_date(run.as_of))}
            {"· preview run" if is_preview else ""}</div></div></div>""",
    unsafe_allow_html=True,
)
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

PAGES = {
    "Dashboard": home.render,
    "Work orders & cost": pages.work_orders,
    "Reports to check": pages.reports_to_check,
    "Read a new report": pages.read_new,
    "Audit log": pages.audit,
}
st.markdown(
    '<div class="howto">Start with the red cards. Open a report, check what the inspector found, confirm the '
    "work order and its cost, then approve. <b>Nothing is final until you sign.</b></div>",
    unsafe_allow_html=True,
)
nav = st.segmented_control("Page", list(PAGES), default="Dashboard", key="nav", label_visibility="collapsed")
PAGES[nav or "Dashboard"](ctx)
