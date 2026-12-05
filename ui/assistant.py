"""The "Ask Grok" bubble: a floating chat in the bottom-right corner of the dashboard.

It answers from the saved run and the bridge data (triage.assistant), cites sources, offers
follow-up questions and buttons that take the user to the right page or report. It never signs off.
Call `render(ctx)` once per script run, before the page body (it is fixed-positioned, so where
it is called does not change where it shows).
"""

import os

import streamlit as st

from triage.assistant import Knowledge, ask, starter_questions
from triage.guardrails import MAX_QUESTION_CHARS
from ui import state
from ui.theme import BAY_BLUE, BAY_BLUE_DARK, BAY_BLUE_LIGHTEST, LINE, MUTED

MSGS = "ai_msgs"
PENDING = "ai_pending"

CSS = f"""
<style>
.st-key-ai_fab {{ position: fixed; right: 28px; bottom: 28px; z-index: 999990; width: auto !important; }}
.st-key-ai_fab [data-testid="stPopover"] > div > button,
.st-key-ai_fab [data-testid="stPopover"] button {{
  background: {BAY_BLUE} !important; color: #fff !important; border: none !important; border-radius: 999px !important;
  padding: .65rem 1.15rem !important; font-weight: 600; box-shadow: 0 8px 24px rgba(10,43,72,.35);
  transition: transform .15s ease, background .15s ease; }}
.st-key-ai_fab [data-testid="stPopover"] button:hover {{ background: {BAY_BLUE_DARK} !important; transform: translateY(-2px); }}
.st-key-ai_fab [data-testid="stPopover"] button p {{ color: #fff !important; }}
div[data-testid="stPopoverBody"]:has(.ai-head) {{ width: min(460px, 94vw) !important; max-width: 94vw !important; }}
/* popover body is capped at 70vh; the scroll box sits in a fixed-height flex parent */
div:has(> .st-key-ai_box), .st-key-ai_box {{ max-height: clamp(160px, calc(70vh - 220px), 400px) !important; }}
.ai-head {{ display: flex; align-items: center; gap: .6rem; margin-bottom: .2rem; }}
.ai-head .orb {{ width: 30px; height: 30px; border-radius: 50%; background: {BAY_BLUE}; color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: 16px; }}
.ai-head b {{ font-size: 1.02rem; }}
.ai-sub {{ color: {MUTED}; font-size: .8rem; margin: 0 0 .5rem 0; line-height: 1.3; }}
.ai-hint {{ color: {MUTED}; font-size: .78rem; margin: .3rem 0 .15rem 0; }}
[class*="st-key-ai_chip_"] button, [class*="st-key-ai_go_"] button {{
  border-radius: 999px !important; font-size: .82rem !important; padding: .2rem .75rem !important;
  min-height: 0 !important; text-align: left; }}
[class*="st-key-ai_chip_"] button {{ background: #fff !important; border: 1px solid {LINE} !important; color: {BAY_BLUE} !important; }}
[class*="st-key-ai_chip_"] button:hover {{ background: {BAY_BLUE_LIGHTEST} !important; border-color: {BAY_BLUE} !important; }}
[class*="st-key-ai_go_"] button {{ background: {BAY_BLUE_LIGHTEST} !important; border: 1px solid {BAY_BLUE} !important; color: {BAY_BLUE_DARK} !important; font-weight: 600; }}
</style>
"""


@st.cache_resource(show_spinner=False)
def _client():
    from triage.grok import get_client

    return get_client()


def _queue(q: str) -> None:
    st.session_state[PENDING] = q


def _go(action: dict) -> None:
    st.session_state["ai_pop"] = False  # close the chat so the user sees where they landed
    if action.get("report_id"):
        state.open_report(action["report_id"], action.get("item_id"))
    elif action.get("page"):
        st.session_state["page"] = action["page"]
        state.close_report()


def _clear() -> None:
    st.session_state[MSGS] = []


def _chips(questions: list[str], key: str) -> None:
    for i, q in enumerate(questions):
        st.button(q, key=f"ai_chip_{key}_{i}", on_click=_queue, args=(q,))


def _actions(actions: list[dict], key: str) -> None:
    for i, a in enumerate(actions):
        st.button(f"→ {a['label']}", key=f"ai_go_{key}_{i}", on_click=_go, args=(a,))


def _show(m: dict, i: int, last: bool) -> None:
    with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/assistant:"):
        st.markdown(m["content"])
        if m["role"] == "assistant":
            _actions(m.get("actions", []), str(i))
            if last and m.get("followups"):
                st.markdown('<div class="ai-hint">Ask next</div>', unsafe_allow_html=True)
                _chips(m["followups"], str(i))


def render(ctx) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    msgs: list[dict] = st.session_state.setdefault(MSGS, [])
    k = Knowledge(
        run=ctx.run,
        decisions=ctx.decisions,
        district=ctx.district,
        page=st.session_state.get("page", "Most urgent"),
        open_report=st.session_state.get("open_report"),
    )

    with st.container(key="ai_fab"):
        with st.popover("✦ Ask Grok", key="ai_pop", on_change="rerun"):
            head, clear = st.columns([5, 1])
            head.markdown('<div class="ai-head"><span class="orb">✦</span><b>Bridge assistant</b></div>',
                          unsafe_allow_html=True)
            if msgs:
                clear.button("Clear", key="ai_clear", on_click=_clear, type="tertiary")
            st.markdown('<p class="ai-sub">Answers from this run\'s reports and bridge data, with sources. '
                        'It can take you to any report or tab. Only you sign off.</p>', unsafe_allow_html=True)

            box = st.container(height=400, border=False, key="ai_box")
            typed = st.chat_input("Ask about a bridge, a finding or the app…", key="ai_input",
                                  max_chars=MAX_QUESTION_CHARS)
            question = typed or st.session_state.pop(PENDING, None)

            with box:
                if not msgs and not question:
                    st.markdown("Hi! I know every report, finding, conflict and draft work order in this run. "
                                "Try one of these:")
                    _chips(starter_questions(k), "start")
                for i, m in enumerate(msgs):
                    _show(m, i, last=(i == len(msgs) - 1 and not question))
                if question:
                    msgs.append({"role": "user", "content": question})
                    _show(msgs[-1], len(msgs) - 1, last=False)
                    if not os.environ.get("XAI_API_KEY") and not _key_in_dotenv():
                        ans_text, followups, actions = ("Grok isn't set up on this machine (no XAI_API_KEY in .env), "
                                                        "so I can't answer yet.", [], [])
                    else:
                        with st.spinner("Looking it up…"):
                            history = [{"role": m["role"], "content": m["content"]} for m in msgs[:-1]]
                            try:
                                a = ask(_client(), k, history, question)
                                ans_text, followups, actions = a.text, a.followups, a.actions
                            except Exception:  # noqa: BLE001 - e.g. client creation failed
                                ans_text, followups, actions = ("Sorry, I couldn't reach Grok just now. "
                                                                "Try again in a moment.", [], [])
                    msgs.append({"role": "assistant", "content": ans_text, "followups": followups, "actions": actions})
                    _show(msgs[-1], len(msgs) - 1, last=True)


def _key_in_dotenv() -> bool:
    from dotenv import load_dotenv

    load_dotenv()
    return bool(os.environ.get("XAI_API_KEY"))
