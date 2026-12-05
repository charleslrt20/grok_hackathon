"""Grok-drafted documents: a memo to the District Highway Director and letters to towns.

Both are drafts the engineer edits before sending; nothing is sent from the app.
"""

import streamlit as st

from triage.letters import (
    PROGRAM_FILE,
    draft_memo,
    draft_town_letter,
    eligibility,
    memo_facts,
    town_facts,
)
from ui.state import DISTRICT_LONG, Ctx
from ui.theme import esc, fold_sources, section

MEMO_ITEMS = 8


def _client():
    try:
        from triage.grok import get_client
        return get_client()
    except Exception:  # noqa: BLE001 - no key or no network: the template is used
        return None


def _editor(key: str, name: str) -> None:
    """Editable subject + body (filled by the last draft), with a download button."""
    if f"{key}_body" not in st.session_state:
        return
    by = st.session_state.get(f"{key}_by")
    st.caption(("✦ Drafted by Grok from the facts above." if by else "Drafted from a template (Grok unavailable).")
               + " Edit freely: nothing is sent from this app.")
    st.text_input("Subject", key=f"{key}_subject")
    st.text_area("Text", key=f"{key}_body", height=420, label_visibility="collapsed")
    text = f"Subject: {st.session_state[f'{key}_subject']}\n\n{st.session_state[f'{key}_body']}"
    st.download_button("Download (.txt)", text, f"{name}.txt", "text/plain", key=f"{key}_dl")


def _fill(key: str, letter, by_grok: bool) -> None:
    st.session_state[f"{key}_subject"] = letter.subject
    st.session_state[f"{key}_body"] = letter.body
    st.session_state[f"{key}_by"] = by_grok


def director_memo(ctx: Ctx) -> None:
    approved = ctx.approved
    items = approved or [d for d in ctx.drafts if d.item_id not in ctx.decisions][:MEMO_ITEMS]
    section("Memo to the District Highway Director",
            f"Grok turns {'your ' + str(len(approved)) + ' approved work orders' if approved else 'the top ' + str(len(items)) + ' proposed work orders'} "
            "into a one-page memo, every item cited.")
    if not items:
        st.info("No work orders in this district yet.")
        return
    if not approved:
        st.caption("Nothing approved yet, so the memo uses the most urgent proposed items and says they are unsigned.")
    rids = {d.finding.report_id for d in ctx.drafts}
    flags = [f for f in ctx.run.flags if f.report_id in rids]
    engineer = st.session_state.get("engineer", "")
    with st.container(key="panel_memo_items"):
        st.markdown("**Goes into the memo**")
        st.markdown("".join(
            f'<div class="src">{esc(d.bdept or "?")} · {esc(d.town or "")} · {esc(d.finding.element)} · '
            f'{esc(d.finding.urgency or "no urgency")} · {esc(d.work_type)}</div>' for d in items),
            unsafe_allow_html=True)
    if st.button("✦ Draft the memo with Grok", type="primary", key="memo_go"):
        fx = memo_facts(items, DISTRICT_LONG[ctx.district], engineer, bool(approved), flags)
        with st.spinner("Grok is writing the memo..."):
            letter, by = draft_memo(_client(), fx)
        _fill("memo", letter, by)
    _editor("memo", f"memo_{ctx.district.split()[0]}_run{ctx.run_id}")


def town_letters(ctx: Ctx) -> None:
    section("Letters to towns",
            "Town-owned bridges are the town's to fix. Grok drafts the notice and checks the Municipal Small Bridge Program.")
    by_bridge: dict[str, list] = {}
    for d in ctx.run.drafts:
        if d.owner == "Town" and d.bdept:
            by_bridge.setdefault(d.bdept, []).append(d)
    if not by_bridge:
        st.info("No town-owned bridges in this run.")
        return
    labels = {b: f"{b} · {ds[0].town} · {len(ds)} finding{'s' if len(ds) > 1 else ''}" for b, ds in by_bridge.items()}
    bridge = st.selectbox("Bridge", list(by_bridge), format_func=labels.get, key="town_pick")
    drafts = by_bridge[bridge]
    e = eligibility(drafts[0].structure_number)
    with st.container(key="panel_sbp"):
        verdict = "Appears eligible" if e.get("eligible") else "Does not appear eligible"
        color = "#388557" if e.get("eligible") else "#b25e00"
        st.markdown(f'<b>Municipal Small Bridge Program:</b> <b style="color:{color}">{verdict}</b>'
                    + (" · priority (Poor or posted)" if e.get("eligible") and e.get("priority") else ""),
                    unsafe_allow_html=True)
        st.markdown("".join(f'<div class="src">{esc(x)}</div>' for x in e.get("reasons", [])), unsafe_allow_html=True)
        st.markdown(fold_sources([
            f'<div class="src">Rules: {esc(PROGRAM_FILE.rsplit("/", 1)[-1])} (span 10–20 ft; Phase 1 design up to '
            '$100k, Phase 2 construction up to $500k)</div>',
            '<div class="src">Bridge facts: DERIVED_bridges.csv (NBI 2025)</div>']), unsafe_allow_html=True)
    key = f"town_{bridge}"
    if st.button("✦ Draft the letter with Grok", type="primary", key=f"{key}_go"):
        fx = town_facts(drafts, st.session_state.get("engineer", ""))
        with st.spinner("Grok is writing the letter..."):
            letter, by = draft_town_letter(_client(), fx)
        _fill(key, letter, by)
    _editor(key, f"letter_{bridge}")
