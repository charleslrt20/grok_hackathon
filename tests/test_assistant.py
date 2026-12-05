"""The in-app assistant, with a fake tool-calling client (never the real Grok API)."""

import json
from types import SimpleNamespace as NS

from tests.conftest import needs_data
from tests.fixtures import DRAFT, REPORT, RUN, approve
from triage.assistant import (
    Knowledge,
    ask,
    call_tool,
    split_followups,
    starter_questions,
    tool_get_item,
    tool_overview,
    tool_search_items,
    tool_show_in_app,
)


class ToolFake:
    """Replays scripted turns: each is ("tools", [(name, args_dict), ...]) or ("text", str) or an Exception."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.calls: list[dict] = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        kind, payload = turn
        if kind == "tools":
            tcs = [NS(id=f"c{i}", function=NS(name=n, arguments=json.dumps(a))) for i, (n, a) in enumerate(payload)]
            msg = NS(content="", tool_calls=tcs)
        else:
            msg = NS(content=payload, tool_calls=None)
        return NS(choices=[NS(message=msg)], usage=None)


def _k(**kw) -> Knowledge:
    return Knowledge(run=RUN, **kw)


def test_split_followups():
    text, qs = split_followups("Answer here.\n\nFOLLOWUPS: Why ranked here? | Show conflicts | Next one")
    assert text == "Answer here."
    assert qs == ["Why ranked here?", "Show conflicts", "Next one"]
    assert split_followups("No marker") == ("No marker", [])


def test_overview_counts_and_top_items():
    out = tool_overview(_k())
    assert out["reports"] == 1 and out["draft_work_orders"] == 1
    assert out["by_urgency"]["ASAP"] == 1
    assert out["reports_with_conflicts"] == 1
    assert out["cost_range_usd_material_only"] == [1156.0, 2083.0]
    assert out["top_5_in_queue"][0]["item_id"] == DRAFT.item_id


def test_overview_district_filter():
    assert tool_overview(_k(), district="D1 Western MA")["draft_work_orders"] == 0
    assert tool_overview(_k(), district="D6 Boston")["draft_work_orders"] == 1


def test_search_items_filters():
    k = _k()
    assert tool_search_items(k, bridge="b16117")["matches"] == 1
    assert tool_search_items(k, urgency="Immediate")["matches"] == 0
    assert tool_search_items(k, has_conflict=True)["matches"] == 1
    assert tool_search_items(k, text="pier")["matches"] == 1
    assert tool_search_items(k, status="pending")["matches"] == 1
    signed = _k(decisions={DRAFT.item_id: approve(DRAFT.item_id)})
    assert tool_search_items(signed, status="pending")["matches"] == 0
    assert tool_search_items(signed, status="approved")["matches"] == 1


def test_get_item_has_flags_with_sources_and_decision():
    k = _k(decisions={DRAFT.item_id: approve(DRAFT.item_id)})
    out = tool_get_item(k, DRAFT.item_id)
    assert out["source"].endswith("p. 1")
    assert out["flags"][0]["level"] == "conflict" and len(out["flags"][0]["sources"]) == 2
    assert out["decision"]["action"] == "approve" and out["status"] == "approved"
    assert "error" in tool_get_item(k, "nope#1")


def test_show_in_app_validates_targets():
    k = _k()
    assert tool_show_in_app(k, "Open it", report_id=REPORT.report_id)["ok"]
    assert tool_show_in_app(k, "Conflicts", page="Conflicts")["ok"]
    assert "error" in tool_show_in_app(k, "Bad", report_id="../../etc/passwd")
    assert "error" in tool_show_in_app(k, "Bad", page="Admin")
    assert k.actions == [
        {"label": "Open it", "report_id": REPORT.report_id, "item_id": None},
        {"label": "Conflicts", "page": "Conflicts"},
    ]


def test_call_tool_never_raises():
    k = _k()
    assert "error" in json.loads(call_tool(k, "nope", "{}"))
    assert "error" in json.loads(call_tool(k, "get_item", "{not json"))
    assert "error" in json.loads(call_tool(k, "get_item", '{"wrong_arg": 1}'))


def test_ask_runs_tools_then_answers_with_actions_and_followups():
    fake = ToolFake([
        ("tools", [("search_items", {"bridge": "B-16-117"}),
                   ("show_in_app", {"label": "Open B-16-117", "report_id": REPORT.report_id})]),
        ("text", "B-16-117 has a Severe pier finding (SIMULATED; special report, p. 1).\n"
                 "FOLLOWUPS: Why is it ASAP? | Show the conflicts | Who can do it"),
    ])
    a = ask(fake, _k(district="D6 Boston"), [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}],
            "Show me B-16-117", model="test-model")
    assert a.ok and a.text.startswith("B-16-117 has a Severe")
    assert a.followups == ["Why is it ASAP?", "Show the conflicts", "Who can do it"]
    assert a.actions == [{"label": "Open B-16-117", "report_id": REPORT.report_id, "item_id": None}]
    first, second = fake.calls
    assert first["model"] == "test-model" and first["tools"]
    assert [m["role"] for m in first["messages"]] == ["system", "user", "assistant", "user"]
    tool_msgs = [m for m in second["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 2 and json.loads(tool_msgs[0]["content"])["matches"] == 1


def test_ask_falls_back_on_error_and_logs():
    from triage.store import get_store

    a = ask(ToolFake([RuntimeError("boom")]), _k(), [], "anything", model="m")
    assert not a.ok and "couldn't reach Grok" in a.text
    assert a.followups  # starter questions so the user can keep going
    events = get_store().events("model_call")
    assert any(e["payload"].get("purpose") == "assistant" and e["payload"].get("ok") is False for e in events)


def test_ask_stops_after_max_tool_rounds():
    from triage.assistant import MAX_TOOL_ROUNDS

    turns = [("tools", [("overview", {})])] * MAX_TOOL_ROUNDS + [("text", "Done.")]
    fake = ToolFake(turns)
    a = ask(fake, _k(), [], "loop", model="m")
    assert a.ok and a.text == "Done."
    assert "tools" not in fake.calls[-1]  # last round forces a plain answer


def test_ask_never_logs_the_question_text():
    from triage.store import get_store

    ask(ToolFake([("text", "ok")]), _k(), [], "secret question about B-16-117", model="m")
    dumped = json.dumps(get_store().events("model_call"))
    assert "secret question" not in dumped


def test_starter_questions_are_the_next_steps():
    on_report = starter_questions(_k(open_report=REPORT.report_id))
    assert "Tell me this bridge's story" in on_report and len(on_report) == 4
    assert on_report[0].startswith("Find a way forward")  # the fixture's ASAP finding is blocked
    assert "Which jobs could we do together in one crew visit?" in starter_questions(_k(page="Most urgent"))


def test_next_step_tool_uses_the_open_report():
    from triage.assistant import call_tool

    k = _k(open_report=REPORT.report_id)
    story = json.loads(call_tool(k, "next_step", {"action": "bridge_story"}))
    assert story["bridge"] == "B-16-117" and story["events"]
    ask = json.loads(call_tool(k, "next_step", {"action": "ask_inspector"}))
    assert ask["conflicts"] and "@" not in ask["conflicts"][0]["recipient"]
    ready = json.loads(call_tool(k, "next_step", {"action": "what_am_i_missing"}))
    assert ready["status"] == "Needs engineer review"
    assert "error" in json.loads(call_tool(_k(), "next_step", {"action": "prepare_call"}))


@needs_data
def test_get_bridge_inventory_and_reports():
    from triage.assistant import tool_get_bridge

    out = tool_get_bridge(_k(), "B-16-117")
    assert out["inventory"]["structure_number"] == "B161173HFDOT634"
    assert out["inventory"]["ratings_nbi"]["substructure_60"] == 6
    assert [r["report_id"] for r in out["reports_in_this_run"]] == [REPORT.report_id]
    assert out["draft_work_orders"][0]["item_id"] == DRAFT.item_id
    assert tool_get_bridge(_k(), "Z-99-999")["inventory"].startswith("Not in the NBI")
