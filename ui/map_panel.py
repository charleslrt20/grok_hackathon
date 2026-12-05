"""MAP SLOT: placeholder until the real map is dropped in.

To plug the map in, replace the body of `render_map` only. It gets the report cases shown on
the dashboard (already filtered by district, most urgent first). Each case has:

    case.lead.structure_number   join key to NBI (LAT_016 / LONG_017 in data/bridges, DMS strings)
    case.bdept, case.town        e.g. "B-16-117", "Boston"
    case.urgency                 "Immediate" | "ASAP" | "Prioritize" | "Schedule" | None
    case.conflicts               list of conflict flags (show a ring if non-empty)
    case.report_id               pass to `ui.state.open_report(report_id)` on click, then st.rerun()

Colours to reuse: `ui.theme.URGENCY_COLOR[urgency]`. It has the whole Map tab: around 560 px tall.
"""

import streamlit as st

from ui.theme import URGENCY_COLOR

ORDER = ["Immediate", "ASAP", "Prioritize", "Schedule"]


def render_map(cases) -> None:
    counts = {u: sum(c.urgency == u for c in cases) for u in ORDER}
    legend = "".join(
        f'<div><span class="dot" style="background:{URGENCY_COLOR[u]}"></span>{u} · {counts[u]}</div>'
        for u in ORDER
    )
    st.markdown(
        f"""<div class="mapph">
              <div class="legend"><b>Bridges by urgency</b>{legend}</div>
              <div class="msg"><b>Map of bridges</b>
                <span>{len(cases)} bridges with open findings will show here, coloured by urgency.</span>
              </div>
            </div>""",
        unsafe_allow_html=True,
    )
