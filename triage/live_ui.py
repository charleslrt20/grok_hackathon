"""The "Run live" tab (Task D4). app.py calls render_live_tab(run) inside its own tab.

Pick any report (a scan reads best on stage) or upload a PDF, press Run, and watch Grok read
it, the checks fire and the drafts appear, with each step shown as it happens.
"""

import pandas as pd
import streamlit as st

from triage.extract.pages import page_png
from triage.grok import get_client
from triage.live import live_model, live_run, save_upload
from triage.models import RunResult
from triage.paths import rel_to_data, safe_path
from triage.pipeline import report_files
from triage.viewer import highlight_page

BANNER = "SIMULATED findings: synthetic hackathon data, not real bridge conditions."
DEMO_FILE = "B-16-061_4RM_Boston_routine_2024-03-20_SCANNED.pdf"


def _choices() -> list[str]:
    files = [rel_to_data(p) for p in report_files()]
    # Scans first: "a scanned paper report, read live" is the point of this tab.
    return sorted(files, key=lambda f: ("SIMULATED_scanned" not in f, f))


def _money(lo, hi) -> str:
    return "" if lo is None or hi is None else f"${lo:,.0f} to ${hi:,.0f}"


def render_live_tab(run: RunResult | None) -> None:
    st.markdown(
        "Read one report **now** with Grok: no cache. Scanned reports have no text layer, so Grok "
        f"vision transcribes each page image first. Model: `{live_model()}`."
    )
    choices = _choices()
    default = next((i for i, f in enumerate(choices) if f.endswith(DEMO_FILE)), 0)
    left, right = st.columns([3, 2])
    picked = left.selectbox("Report", choices, index=default, format_func=lambda f: f.rsplit("/", 1)[-1])
    upload = right.file_uploader("…or upload a PDF", type=["pdf"])

    if st.button("Run live", type="primary"):
        path = save_upload(upload.name, upload.getvalue()) if upload is not None else safe_path(picked)
        try:
            client = get_client()
        except Exception as exc:  # missing key: say so, don't crash the app
            st.error(f"Grok is not configured on this machine: {exc}")
            return
        with st.status(f"Reading {path.name}", expanded=True) as status:
            res = live_run(client, path, run.reports if run else [], step=status.write)
            status.update(label=f"{path.name}: done in {res.seconds:.0f}s", state="complete")
        st.session_state["live_result"] = res

    res = st.session_state.get("live_result")
    if res is None:
        return
    r = res.report
    if r.label == "SIMULATED":
        st.warning(BANNER)

    m = st.columns(4)
    m[0].metric("Findings", len(r.findings))
    m[1].metric("Quotes verified", f"{sum(f.citation.verified is True for f in r.findings)}/{len(r.findings)}")
    m[2].metric("Draft work orders", len(res.drafts))
    m[3].metric("Time", f"{res.seconds:.0f}s")
    if res.twin_match:
        st.success(f"Read from the scan, Grok matched **{res.twin_match[0]} of {res.twin_match[1]}** findings "
                   "of the original text report (component, element, severity, urgency).")
    if r.extraction_status != "ok":
        st.error(f"Extraction {r.extraction_status}: shown as a report to check, nothing is drafted from a guess.")

    st.caption(f"{r.br_dept_no or '?'} · BIN {r.bin or '?'} · {r.town or ''} · inspected {r.inspection_date or '?'} · "
               f"NBI 58/59/60: {r.ratings.get('58')}/{r.ratings.get('59')}/{r.ratings.get('60')} · source: {r.source}")

    if res.drafts:
        st.dataframe(pd.DataFrame([{
            "Rank": i + 1,
            "Finding": f"{d.finding.element}: {d.finding.description}"[:90],
            "Severity": d.finding.severity or "",
            "Urgency": d.finding.urgency or "not stated",
            "Flags": ", ".join(sorted({f"{fl.level}: {fl.check}" for fl in d.flags})),
            "Crew": d.crew or ("notify town" if d.notify_town else ""),
            "Start": d.earliest_start,
            "Cost": _money(d.cost_low, d.cost_high),
            "Quote verified": d.finding.citation.verified,
        } for i, d in enumerate(res.drafts)]), hide_index=True, width="stretch")

    conflicts = [fl for fl in res.flags if fl.level != "info"]
    if conflicts:
        st.markdown("**Flags**")
        for fl in conflicts:
            cites = " · ".join(f"{s.file.rsplit('/', 1)[-1]}" + (f" p. {s.page}" if s.page else f" {s.row or ''}")
                               for s in fl.sources)
            st.markdown(f"- **{fl.level}** ({fl.check}): {fl.message}  \n  _{cites}_")

    if r.findings:
        f = r.findings[0] if not res.drafts else res.drafts[0].finding
        page = f.citation.page or 1
        st.markdown(f"**Top finding, as cited:** \"{f.citation.quote}\" ({r.file.rsplit('/', 1)[-1]}, p. {page})")
        try:
            png = page_png(safe_path(r.file), page) if res.scanned else highlight_page(r.file, page, f.citation.quote)[0]
            st.image(png, caption=f"Page {page}" + (" (scanned image; quote checked against Grok's transcription)"
                                                    if res.scanned else ", quote highlighted"))
        except Exception as exc:  # a page that won't render must not break the tab
            st.caption(f"Page image unavailable: {exc}")

    with st.expander("Steps"):
        for s in res.steps:
            st.write(s)

