"""The "Next steps" panel on the review page and the "Do these together" page (triage.actions).

Facts are computed in code and shown at once, with sources. Grok wording is fetched only when the
engineer clicks, cached under a hash of the facts (so it refreshes when records or decisions change),
and can be retried. Drafts are editable and copyable; nothing is sent.
"""

import streamlit as st

from triage import actions as A
from ui.geo import coords
from ui.state import Case, Ctx, open_report
from ui.theme import esc, section, tag

CACHE = "act_cache"


@st.cache_resource(show_spinner=False)
def _client():
    from triage.grok import get_client

    return get_client()


def _srcs(sources: list[dict]) -> str:
    return "".join(f'<div class="src">{tag(s["label"])} {esc(s["where"])}'
                   + (f' · “{esc(s["quote"][:160])}”' if s.get("quote") else "")
                   + (f' · <b>{esc(s["quote_check"])}</b>' if s.get("quote_check") else "") + "</div>"
                   for s in sources)


def _items(title: str, rows: list[dict]) -> None:
    st.markdown(f"**{title}**")
    if not rows:
        st.caption("Nothing in our records.")
    for r in rows:
        st.markdown(f'<div class="act-row">{esc(r["text"])}{_srcs(r.get("sources", []))}</div>',
                    unsafe_allow_html=True)


def _sim(facts: dict) -> None:
    if facts.get("simulated"):
        st.caption(f"⚠ {A.SIM_LINE}")


def _written(facts: dict, label: str, key: str, draft: bool = True) -> None:
    """Button -> Grok text (cached by facts hash), retry on failure, editable + copyable draft."""
    cache = st.session_state.setdefault(CACHE, {})
    ck = f"{facts['kind']}:{A.facts_key(facts)}"
    got = cache.get(ck)
    c1, c2 = st.columns([3, 2], vertical_alignment="center")
    if got is None:
        if c1.button(label, key=f"gen_{key}", type="primary"):
            with st.spinner("Grok is writing…"):
                try:
                    client = _client()
                except Exception:  # noqa: BLE001 - no key: template only
                    client = None
                got = A.generate(client, facts) if client else (A.template(facts), False,
                                                                 "Grok isn't set up here. Showing a template.")
            cache[ck] = got
            st.rerun()
        c2.caption("Uses one Grok call. You edit before sending anything.")
        return
    w, ok, note = got
    if not ok:
        st.warning(note)
        if c1.button("Try Grok again", key=f"retry_{key}"):
            cache.pop(ck, None)
            st.rerun()
    st.markdown(f'<div class="act-sum">{esc(w.summary)}</div>', unsafe_allow_html=True)
    if w.questions:
        st.markdown("**Questions to ask**\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(w.questions, 1)))
    if draft and (w.subject or w.body):
        subj = st.text_input("Subject", w.subject, key=f"subj_{key}_{ck}")
        body = st.text_area("Message", w.body, height=220, key=f"body_{key}_{ck}")
        st.caption("Copy (icon at the top right of the box). Nothing is sent from this app.")
        st.code(f"Subject: {subj}\n\n{body}", language=None, wrap_lines=True)
    elif facts["kind"] == "call":
        text = (f"{w.summary}\n\nQuestions:\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(w.questions, 1))
                + "\n\nHave ready:\n" + "\n".join(f"- {r['where']}" for r in facts["records"]))
        st.caption("Copy the briefing (icon at the top right of the box).")
        st.code(text, language=None, wrap_lines=True)


# -- the five per-finding / per-bridge actions --------------------------------------------------

def _way_forward(ctx: Ctx, d) -> None:
    f = A.way_forward(ctx.run, d)
    _sim(f)
    _items("What's blocking this?", f["blockers"])
    _items("What can we do next?", f["options"])
    st.markdown("**Draft request for help**")
    _written(f, "Draft the request", f"wf_{d.item_id}")


def _inspector(ctx: Ctx, c: Case) -> None:
    flags = c.conflicts
    pick = 0
    if len(flags) > 1:
        pick = st.selectbox("Which conflict?", range(len(flags)), format_func=lambda i: flags[i].message[:90],
                            key=f"insp_pick_{c.report_id}")
    f = A.inspector_question(ctx.run, flags[pick])
    _sim(f)
    a, b = f["side_a"], f["side_b"]
    cols = st.columns(2)
    for col, side, name in ((cols[0], a, "One record"), (cols[1], b, "The other record")):
        if side:
            what = f'“{esc(side["quote"])}”' if side.get("quote") else "A data row (no quote)"
            col.markdown(f'<div class="act-row"><b>{name}</b><br>{what}{_srcs([{**side, "quote": ""}])}</div>',
                         unsafe_allow_html=True)
    st.markdown(f"**The disagreement:** {f['disagreement']}  \nWe don't assume which record is right. "
                f"Send to: {f['recipient']}.")
    _written(f, "Draft the email", f"insp_{c.report_id}_{pick}")


def _story(ctx: Ctx, c: Case) -> None:
    f = A.bridge_story(ctx.run, c.bdept, ctx.decisions)
    _sim(f)
    _written(f, "Summarize with Grok", f"story_{c.bdept}", draft=False)
    if not f["enough_history"]:
        st.info("Only one inspection of this bridge is in our records: not enough history to compare.")
    icon = {"inspection": "🔎", "change": "↕", "work_order": "🛠"}
    st.markdown("**Timeline**")
    for e in f["events"]:
        st.markdown(f'<div class="act-row"><b>{esc(e["date"])}</b> {icon[e["type"]]} {esc(e["text"])}'
                    f'{_srcs(e["sources"])}</div>', unsafe_allow_html=True)
    if f["closed_work_orders_hidden"]:
        st.caption(f"{f['closed_work_orders_hidden']} older closed work orders not shown.")
    _items("Still needs attention", f["open_questions"])


def _call(ctx: Ctx, d) -> None:
    f = A.call_brief(ctx.run, d, ctx.decisions.get(d.item_id))
    _sim(f)
    st.markdown(f"**Who:** {f['contact']}  \n**Issue:** {f['issue']} ({f['urgency'] or 'no urgency'}, "
                f"{f['severity'] or 'severity not stated'})  \n**Status:** {f['status']}  \n"
                f"**Answer needed:** {f['decision_needed']}")
    if f["constraints"]:
        st.markdown("**Known constraints:** " + " ".join(f["constraints"]))
    st.markdown("**Have ready**" + _srcs(f["records"]), unsafe_allow_html=True)
    _written(f, "Write the briefing", f"call_{d.item_id}")


def _readiness(ctx: Ctx, d) -> None:
    f = A.readiness(ctx.run, d, ctx.decisions.get(d.item_id))
    color = {A.READY: "green", A.NEEDS_INFO: "amber", A.NEEDS_REVIEW: "red"}.get(f["status"], "")
    st.markdown(f'<span class="chip {color}" style="font-size:1rem">{esc(f["status"])}</span>',
                unsafe_allow_html=True)
    rows = "".join(f'<div class="act-row">{"✓" if r["ok"] else "✗"} <b>{esc(r["check"])}</b>: {esc(r["detail"])}'
                   + ("" if r["ok"] or r["blocks"] == "nothing" else f' <i>(needed: {esc(r["blocks"])})</i>')
                   + "</div>" for r in f["checks"])
    st.markdown(rows, unsafe_allow_html=True)
    st.caption("Ready = all of: identity, report page, work, crew or owner, timing (else “Needs information”), "
               "plus engineer approval, no open conflicts, quote found (else “Needs engineer review”). "
               "Quantity and cost never block. " + f["note"])
    if f["missing"]:
        _written(f, "Explain and draft a request", f"ready_{d.item_id}")


def panel(ctx: Ctx, c: Case, d) -> None:
    """The actions relevant to this finding and bridge, one at a time."""
    opts = []
    if A.is_blocked(d, ctx.run.as_of):
        opts.append("Find a way forward")
    if c.conflicts:
        opts.append("Ask the inspector")
    opts += ["What am I missing?", "Bridge story", "Prepare my call"]
    with st.container(key="panel_next"):
        st.markdown("#### Next steps")
        st.caption("Grok drafts, the app checks the facts, you decide. Nothing is sent.")
        pick = st.segmented_control("Next step", opts, key=f"next_{d.item_id}", label_visibility="collapsed")
        if not pick:
            return
        if pick == "Find a way forward":
            _way_forward(ctx, d)
        elif pick == "Ask the inspector":
            _inspector(ctx, c)
        elif pick == "Bridge story":
            _story(ctx, c)
        elif pick == "Prepare my call":
            _call(ctx, d)
        else:
            _readiness(ctx, d)


# -- 6. do these together --------------------------------------------------------------------

def groups_page(ctx: Ctx) -> None:
    section("Do these together?", "Jobs that might share one crew visit: same crew, bridges close together, "
            "a start date that delays no urgent work. Suggestions only, not a schedule.")
    groups = A.job_groups(ctx.drafts, ctx.decisions, coords, ctx.run.as_of)
    if not groups:
        st.info(f"No jobs to group in {ctx.district}: no two jobs share a crew, a nearby bridge and a start "
                "that delays no urgent work. Rejected items and jobs without a crew or start date are left out.")
        return
    st.caption(f"{len(groups)} suggestion(s). Distances are straight-line between bridge coordinates "
               f"(National Bridge Inventory), not road travel. No time or cost savings are claimed.")
    for i, g in enumerate(groups):
        with st.container(border=True, key=f"grp_{i}"):
            st.markdown(f"**{g['crew']}** · {len(g['jobs'])} jobs · start {g['start']} · "
                        f"within {g['straight_line_km']} km straight-line")
            _sim(g)
            for j in g["jobs"]:
                cols = st.columns([5, 1], vertical_alignment="center")
                status = "✓ approved" if j["status"] == "approved" else "draft (not signed)"
                cols[0].markdown(f'<div class="act-row"><b>{esc(j["bridge"])}</b> {esc(j["town"] or "")} · '
                                 f'{esc(j["work_type"])} · {esc(j["urgency"] or "")} · {status} · earliest '
                                 f'{esc(j["earliest_start"])}{_srcs([j["source"]])}</div>', unsafe_allow_html=True)
                rid = j["item_id"].split("#")[0]
                cols[1].button("Open", key=f"grp_open_{i}_{j['item_id']}", on_click=open_report,
                               args=(rid, j["item_id"]))
            st.markdown("**Why they could fit**\n" + "\n".join(f"- {w}" for w in g["why"]))
            if g["constraints"]:
                st.markdown("**Known constraints**\n" + "\n".join(f"- {w}" for w in g["constraints"]))
            st.markdown("**Still to confirm**\n" + "\n".join(f"- {w}" for w in g["to_confirm"]))
            _written(g, "Explain with Grok", f"grp_{i}", draft=False)
