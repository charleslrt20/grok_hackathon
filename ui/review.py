"""One report, step by step: what was found, classify, work order, cost, then the engineer signs."""

from datetime import date

import streamlit as st

from triage.audit import make_decision, record_decision
from triage.models import Citation, DraftWorkOrder, Flag
from triage.paths import safe_path
from triage.viewer import highlight_page
from ui import actions, docview
from ui.geo import coords
from ui.state import (Case, Ctx, close_report, district_crews, money, open_report, show_on_map,
                      where, work_types)
from ui.theme import MUTED, URGENCY_DOT, esc, fold_sources, section, tag, urgency_pill

CATEGORIES = ["Emergency", "Repair", "Preventive", "Routine"]
SCHEDULING = {"capacity", "winter", "cold_weather", "work_orders"}
CHECK_NAME = {
    "identity": "Bridge identity", "inventory": "National Bridge Inventory", "prior": "Previous report",
    "self": "Report vs itself", "rules": "Inspection rules", "work_orders": "Existing work orders",
    "quote": "Quote check", "capacity": "Crew capacity", "winter": "Winter ban", "cold_weather": "Cold weather",
    "flood": "Flood since last inspection (NOAA + NBI scour code)",
}
ACTION_WORD = {"approve": "Approved", "edit": "Approved with changes", "reject": "Rejected"}


def _step(n: int, title: str) -> None:
    st.markdown(f'<div class="stepnum"><i>{n}</i>{esc(title)}</div>', unsafe_allow_html=True)


def _src(c: Citation, show_quote: bool = True) -> str:
    """One source line; clicking it shows the cited part of the document, highlighted."""
    q = f' · “{esc(c.quote[:140])}”' if c.quote and show_quote else ""
    return docview.source_line(f"{tag(c.label)} {esc(where(c))}{q}", docview.preview(c.file, c.page, c.quote, c.row))


def _flag_box(f: Flag) -> str:
    cls = {"conflict": "conf", "warning": "conf warn"}.get(f.level, "conf info")
    head = {"conflict": "Doesn't match", "warning": "Watch out", "info": "Note"}[f.level]
    return (f'<div class="{cls}"><b>{head} · {esc(CHECK_NAME.get(f.check, f.check))}</b>{esc(f.message)}'
            + fold_sources([_src(s) for s in f.sources]) + "</div>")


def _header(ctx: Ctx, c: Case) -> None:
    if st.button("← Back", key="back"):
        close_report()
        st.rerun()
    r = c.report
    owner = f"{c.lead.owner}" + (f" · District {int(c.lead.district)}" if c.lead.district and c.lead.district.isdigit() else "")
    st.markdown(
        f"""<div class="rv-title">{esc(c.bdept)}<span>{esc(c.town)}</span></div>
            <div class="rv-meta">{esc(c.place) + " · " if c.place else ""}{esc(c.title)} · {esc(owner)}
              {"· structure " + esc(c.lead.structure_number) if c.lead.structure_number else ""} · {tag(c.label)}</div>""",
        unsafe_allow_html=True,
    )
    if coords(c.lead.structure_number):
        st.button("📍 Show this bridge on the map", key="rv_map", type="tertiary",
                  on_click=show_on_map, args=(c.lead.structure_number,))
    if r and r.extraction_status == "failed":
        st.error("This report could not be read automatically. Read it by hand before acting on it.")
    if c.conflicts:
        n = len(c.conflicts)
        with st.container(key="panel_conf"):
            st.markdown(f"**⚠ This report doesn't match other records ({n} conflict{'s' if n > 1 else ''}).** "
                        "Each one cites both sides. Check them before you trust the ratings.")
            st.markdown("".join(_flag_box(f) for f in c.conflicts), unsafe_allow_html=True)
    if c.floods:
        with st.container(key="panel_flood"):
            st.markdown("**🌊 Flooding since this inspection.** NOAA recorded flooding in the county after the "
                        "report was written, and the bridge's scour code needs action.")
            st.markdown("".join(_flag_box(f) for f in c.floods), unsafe_allow_html=True)


def _picker(c: Case) -> DraftWorkOrder:
    key = f"pick_{c.report_id}"
    goto = st.session_state.pop("_goto_pick", None)
    if goto and goto[0] == c.report_id:
        st.session_state[key] = goto[1]
    ids = [d.item_id for d in c.drafts]
    if st.session_state.get(key) not in ids:
        st.session_state[key] = (c.pending or c.drafts)[0].item_id
    by_id = {d.item_id: d for d in c.drafts}

    def label(i: str) -> str:
        d = by_id[i]
        dec = c.decisions.get(i)
        mark = " ✓" if dec and dec.action != "reject" else (" ✗" if dec else "")
        return f"{URGENCY_DOT[d.finding.urgency]} {d.finding.element}{mark}"

    section("Findings in this report", f"{c.n_signed} of {len(c.drafts)} signed off. Pick one, follow steps 1 to 4, "
            "then sign.", small=True)
    picked = st.segmented_control("Finding", ids, format_func=label, key=key, label_visibility="collapsed")
    return by_id[picked or ids[0]]


def _page_image(d: DraftWorkOrder) -> None:
    cit = d.finding.citation
    with st.container(key="panel_page"):
        st.markdown(f"**The report, as cited** · {tag(cit.label)}", unsafe_allow_html=True)
        if cit.page:
            try:
                png, boxes = highlight_page(cit.file, cit.page, cit.quote)
                st.image(png, caption=where(cit) + (" · quote highlighted" if boxes else " · quote not located on this page"),
                         width="stretch")
            except Exception as exc:  # noqa: BLE001 - a page that won't render must not break the view
                st.caption(f"Could not show {where(cit)}: {exc}")
        else:
            st.caption("No page reference for this finding.")
        st.link_button("Open the full report, quote highlighted ↗",
                       docview.viewer_href(cit.file, cit.page, cit.quote), width="stretch")
        try:
            path = safe_path(cit.file)
            st.download_button("Download the full report (PDF)", path.read_bytes(), path.name, "application/pdf",
                               key=f"pdf_{d.item_id}", width="stretch")
        except Exception:  # noqa: BLE001 - file missing on this machine
            pass


def _sign(ctx: Ctx, c: Case, d: DraftWorkOrder, orig: DraftWorkOrder, chosen: dict) -> None:
    eid = d.item_id
    _step(5, "Sign off")
    dec = ctx.decisions.get(eid)
    if dec:
        cls = "signed rej" if dec.action == "reject" else "signed"
        extra = f" · reason: {esc(dec.reason)}" if dec.reason else ""
        extra += f" · changes: {esc(', '.join(f'{k} → {v}' for k, v in dec.edits.items()))}" if dec.edits else ""
        st.markdown(f'<div class="{cls}"><b>{ACTION_WORD[dec.action]}</b> by {esc(dec.engineer)} on '
                    f'{dec.at:%b} {dec.at.day}, {dec.at:%H:%M} UTC{extra}. You can change it below.</div>',
                    unsafe_allow_html=True)
    engineer = (st.session_state.get("engineer") or "").strip()
    if not engineer:
        st.warning("Type your name at the top right to sign off. Nothing is final until an engineer signs.")

    edits = {}
    for k, v in chosen.items():
        before = getattr(orig, k)
        before = before.isoformat() if isinstance(before, date) else before
        if v is not None and str(v) != str(before or ""):
            edits[k] = v.isoformat() if isinstance(v, date) else v

    def submit(action: str, reason: str = "", ed: dict | None = None) -> None:
        try:
            record_decision(ctx.store, ctx.run_id, make_decision(eid, action, engineer, reason, ed))
        except ValueError as exc:
            st.error(str(exc))
            return
        rest = [x for x in c.pending if x.item_id != eid]
        if rest:
            st.session_state["_goto_pick"] = (c.report_id, rest[0].item_id)
        st.rerun()

    a, r = st.columns([3, 2])
    with a:
        word = "Approve work order" + (f" with {len(edits)} change{'s' if len(edits) > 1 else ''}" if edits else "")
        if st.button(f"✓ {word}", type="primary", disabled=not engineer, key=f"ok_{eid}", width="stretch"):
            submit("edit" if edits else "approve", ed=edits)
    with r:
        with st.popover("✗ Reject", disabled=not engineer, width="stretch"):
            with st.form(f"rej_{eid}"):
                reason = st.text_input("Why? (required, kept in the audit log)")
                if st.form_submit_button("Reject this finding", type="primary"):
                    submit("reject", reason)

    if not c.pending:
        nxt = next((x for x in ctx.cases if x.pending and x.report_id != c.report_id), None)
        st.success("Every finding in this report is signed off.")
        if nxt and st.button(f"Next urgent report: {nxt.bdept} {nxt.town} →", key="next_case"):
            open_report(nxt.report_id)
            st.rerun()


def render(ctx: Ctx, report_id: str) -> None:
    c = ctx.case(report_id)
    if c is None:
        close_report()
        st.rerun()
    _header(ctx, c)
    actions.story(ctx, c)
    d = _picker(c)
    f = d.finding
    orig = next((x for x in ctx.run.drafts if x.item_id == d.item_id), d)
    eid = d.item_id

    left, right = st.columns([11, 9], gap="large")
    with left:
        # 1 -- what was found
        with st.container(key="panel_s1"):
            _step(1, "What the inspector found")
            qty = f" · {f.quantity:g} {f.unit}" if f.quantity else ""
            check = {True: "✓ quote found on the page", False: "✗ quote NOT found on the cited page",
                     None: "quote not checked"}[f.citation.verified]
            found_src = fold_sources([_src(f.citation, show_quote=False)], f"Source · {check}")
            st.markdown(
                f"""<div style="margin-bottom:.5rem">{urgency_pill(f.urgency)}
                      <b style="margin-left:.4rem">{esc(f.severity or "Severity not stated")}</b>
                      <span style="color:{MUTED}"> · {esc(f.element)} ({esc(f.component)}){esc(qty)}</span></div>
                    <div class="quote">“{esc(f.citation.quote or f.description)}”</div>
                    {found_src}""",
                unsafe_allow_html=True,
            )
            if d.explanation:
                st.markdown(f"**In plain words:** {d.explanation}")

        # 2 -- classify
        with st.container(key="panel_s2"):
            _step(2, "Classify")
            shown = {(x.check, x.message) for x in c.conflicts + c.floods}  # already in the report panel above
            checks = [x for x in d.flags if x.check not in SCHEDULING and x.level != "info"
                      and (x.check, x.message) not in shown]
            st.markdown(f"The report says **{f.urgency or 'no urgency'}** and **{f.severity or 'no severity'}**. "
                        "Pick the kind of work this needs.")
            cur = d.category if d.category in CATEGORIES else CATEGORIES[1]
            category = st.segmented_control("Category", CATEGORIES, default=cur, key=f"cat_{eid}") or cur
            if checks:
                st.markdown("".join(_flag_box(x) for x in checks), unsafe_allow_html=True)
            else:
                st.caption("✓ Nothing else to check for this finding." if c.conflicts
                           else "✓ No conflicts found for this finding.")
            if d.rank_reasons:
                st.caption("Why it's ranked here: " + " · ".join(d.rank_reasons))

        # 3 -- work order
        with st.container(key="panel_s3"):
            _step(3, "Work order")
            types = work_types()
            if d.work_type not in types:
                types = [d.work_type, *types]
            wtype = st.selectbox("Work", types, index=types.index(d.work_type), key=f"wt_{eid}")
            g1, g2 = st.columns(2)
            crews = district_crews(d.district)
            if d.crew and d.crew not in crews:
                crews = [d.crew, *crews]
            if crews:
                crew = g1.selectbox("Crew", crews, index=crews.index(d.crew) if d.crew in crews else None,
                                    placeholder="Choose a crew", key=f"crew_{eid}")
            else:
                crew = None
                g1.markdown("**Crew**  \n" + ("Town-owned bridge: no MassDOT crew. Notify the town."
                                              if d.notify_town else "No district crew in the data."))
            start = g2.date_input("Earliest start", value=d.earliest_start or ctx.run.as_of, key=f"start_{eid}",
                                  format="MM/DD/YYYY")
            facts = []
            if d.est_hours:
                facts.append(f"About **{d.est_hours[0]:g} to {d.est_hours[1]:g} hours** (past similar jobs)")
            if d.covered_by:
                facts.append(f"Already covered by work order **{', '.join(d.covered_by)}**")
            if d.needs_contractor:
                facts.append("Needs the district contractor")
            if facts:
                st.markdown(" · ".join(facts))
            for x in [x for x in d.flags if x.check in SCHEDULING]:
                st.markdown(_flag_box(x), unsafe_allow_html=True)

        # 4 -- cost
        with st.container(key="panel_s4"):
            _step(4, "Cost")
            st.markdown(f'<div class="big-cost">{esc(money(d.cost_low, d.cost_high))}</div>', unsafe_allow_html=True)
            cb = d.cost_basis
            if cb:
                st.markdown(
                    f"""<div style="margin-top:.4rem">{esc(cb.assumption)}, at pay item <b>{esc(cb.pay_item)}</b>
                        ({esc(cb.description.lower())}): ${cb.unit_low:,.0f} to ${cb.unit_high:,.0f} per {esc(cb.unit)}.</div>
                        {fold_sources([_src(cb.citation)], "Source of the unit price")}
                        <div class="src">Material only: access, shoring and traffic control are not included.</div>""",
                    unsafe_allow_html=True,
                )
            else:
                st.caption("No unit price matched this work in the bid data. Estimate it by hand.")

        with st.container(key="panel_s5"):
            _sign(ctx, c, d, orig, {"category": category, "work_type": wtype, "crew": crew, "earliest_start": start})

    with right:
        _page_image(d)
        actions.panel(ctx, c, d)
