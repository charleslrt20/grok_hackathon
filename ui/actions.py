"""The "Next steps" panel on the review page and the "Do these together" page (triage.actions).

Facts are computed in code and shown at once, with sources. Grok wording is fetched only when the
engineer clicks, cached under a hash of the facts (so it refreshes when records or decisions change),
and can be retried. Drafts are editable and copyable; nothing is sent.
"""

from datetime import date

import streamlit as st

from triage import actions as A
from ui import docview
from ui.geo import coords
from ui.state import Case, Ctx, open_report
from ui.theme import esc, fold_sources, section, tag

CACHE = "act_cache"


@st.cache_resource(show_spinner=False)
def _client():
    from triage.grok import get_client

    return get_client()


def _srcs(sources: list[dict], previews: bool = False) -> str:
    """Source lines; with previews, clicking a line shows the cited part of its document."""
    return "".join(docview.source_line(
        f'{tag(s["label"])} {esc(s["where"])}'
        + (f' · “{esc(s["quote"][:160])}”' if s.get("quote") and not s.get("hide_quote") else "")
        + (f' · <b>{esc(s["quote_check"])}</b>' if s.get("quote_check") else ""),
        docview.preview(s.get("file"), s.get("page"), s.get("quote", ""), s.get("row")) if previews else "")
        for s in sources)


def _items(title: str, rows: list[dict]) -> None:
    st.markdown(f"**{title}**")
    if not rows:
        st.caption("Nothing in our records.")
    for r in rows:
        st.markdown(f'<div class="act-row">{esc(r["text"])}{_fold_src(r.get("sources", []))}</div>',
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


# -- the per-finding actions (the bridge story sits above them, on every report page) --------------------------------------------------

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
            col.markdown(f'<div class="act-row"><b>{name}</b><br>{what}{_fold_src([{**side, "hide_quote": True}])}</div>',
                         unsafe_allow_html=True)
    st.markdown(f"**The disagreement:** {f['disagreement']}  \nWe don't assume which record is right. "
                f"Send to: {f['recipient']}.")
    _written(f, "Draft the email", f"insp_{c.report_id}_{pick}")


TL_TITLE = {"inspection": "Inspection", "change": "Rating changed", "work_order": "Work order"}


def _day(s: str) -> str:
    try:
        d = date.fromisoformat(str(s)[:10])
        return f"{d:%b} {d.day}, {d.year}"
    except ValueError:
        return str(s)


def _fold_src(sources: list[dict]) -> str:
    return fold_sources([_srcs([x], previews=True) for x in sources])


def story(ctx: Ctx, c: Case) -> None:
    """The bridge's story as a foldable timeline at the top of every report page, each step with its source."""
    if c.bdept == "?":
        st.caption("This report has no bridge number we could read, so its history can't be shown.")
        return
    f = A.bridge_story(ctx.run, c.bdept, ctx.decisions)
    ev = f["events"]
    n_change = sum(e["type"] == "change" for e in ev)
    n_open = sum(e["type"] == "work_order" and "Recorded status: Closed" not in e["text"] for e in ev)  # not closed
    bits = [f"{f['inspections']} inspection{'s' if f['inspections'] != 1 else ''}",
            f"{n_change} rating change{'s' if n_change != 1 else ''}",
            f"{n_open} unfinished work order{'s' if n_open != 1 else ''}"]
    here = A.cite(c.report.header_citation)["where"] if c.report else None
    with st.expander(f"**{c.bdept}'s story** · " + " · ".join(bits), icon=":material/timeline:"):
        _sim(f)
        if not f["enough_history"]:
            st.caption("Only one inspection of this bridge is in our records: not enough history to compare.")
        rows = []
        for e in ev:
            now = here and e["type"] == "inspection" and e["sources"] and e["sources"][0]["where"] == here
            mark = ' <span class="chip">this report</span>' if now else ""
            title, text = TL_TITLE[e["type"]], e["text"]
            if e["type"] != "change" and ": " in text:  # "Special inspection: 1 finding reported."
                title, text = text.split(": ", 1)
            if e["type"] == "work_order" and "Recorded status: Closed" not in text:
                status = text.rsplit("Recorded status: ", 1)[-1].rstrip(".").lower()
                mark += f' <span class="chip amber">{esc(status)}</span>'
            rows.append(f'<div class="tl-item tl-{e["type"]}"><div class="tl-date">{esc(_day(e["date"]))}</div>'
                        f'<div class="tl-title">{esc(title)}'
                        f'{mark}</div>'
                        f'<div class="tl-text">{esc(text)}</div>{_fold_src(e["sources"])}</div>')
        st.markdown(f'<div class="tl">{"".join(rows)}</div>', unsafe_allow_html=True)
        if f["closed_work_orders_hidden"]:
            st.caption(f"{f['closed_work_orders_hidden']} older closed work orders not shown.")
        if f["open_questions"]:
            st.markdown("**Still needs attention**")
            st.markdown("".join(f'<div class="act-row">{esc(q["text"])}{_fold_src(q["sources"])}</div>'
                                for q in f["open_questions"]), unsafe_allow_html=True)
        _written(f, "Tell the story in plain words (Grok)", f"story_{c.bdept}", draft=False)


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
    opts += ["What am I missing?", "Prepare my call"]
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
                                 f'{esc(j["earliest_start"])}{_fold_src([j["source"]])}</div>', unsafe_allow_html=True)
                rid = j["item_id"].split("#")[0]
                cols[1].button("Open", key=f"grp_open_{i}_{j['item_id']}", on_click=open_report,
                               args=(rid, j["item_id"]))
            st.markdown("**Why they could fit**\n" + "\n".join(f"- {w}" for w in g["why"]))
            if g["constraints"]:
                st.markdown("**Known constraints**\n" + "\n".join(f"- {w}" for w in g["constraints"]))
            st.markdown("**Still to confirm**\n" + "\n".join(f"- {w}" for w in g["to_confirm"]))
            _written(g, "Explain with Grok", f"grp_{i}", draft=False)
