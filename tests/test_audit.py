import pytest

from triage.audit import make_decision, record_decision
from triage.store import LocalStore


def test_record_decision_saves_and_logs(tmp_path):
    store = LocalStore(tmp_path)
    run_id = 7
    d = make_decision("X#1", "approve", "A. Engineer")
    record_decision(store, run_id, d)

    assert store.decisions(run_id)["X#1"] == d
    events = store.events("decision")
    assert len(events) == 1
    assert events[0]["payload"] == {
        "run_id": 7, "item_id": "X#1", "action": "approve",
        "engineer": "A. Engineer", "reason": "", "edits": {},
    }


def test_reject_without_reason_raises():
    with pytest.raises(ValueError, match="reason"):
        make_decision("X#1", "reject", "A. Engineer")


@pytest.mark.parametrize("name", ["", "   ", None])
def test_empty_engineer_raises(name):
    with pytest.raises(ValueError, match="engineer"):
        make_decision("X#1", "approve", name)


def test_unknown_action_raises():
    with pytest.raises(ValueError):
        make_decision("X#1", "delete", "A. Engineer")


def test_edit_needs_a_change_and_keeps_it_as_text():
    with pytest.raises(ValueError, match="change"):
        make_decision("X#1", "edit", "A. Engineer", edits={"crew": ""})
    d = make_decision("X#1", "edit", "A. Engineer", edits={"crew": "D6-BRG2", "earliest_start": None})
    assert d.edits == {"crew": "D6-BRG2"}


def test_approve_drops_stray_edits_and_trims():
    d = make_decision("X#1", "approve", "  A. Engineer ", reason=" ok ", edits={"crew": "D6-BRG2"})
    assert (d.engineer, d.reason, d.edits) == ("A. Engineer", "ok", {})


def test_latest_decision_wins_but_log_keeps_both(tmp_path):
    store = LocalStore(tmp_path)
    record_decision(store, 1, make_decision("X#1", "approve", "A. Engineer"))
    record_decision(store, 1, make_decision("X#1", "reject", "A. Engineer", reason="duplicate"))
    assert store.decisions(1)["X#1"].action == "reject"
    assert [e["payload"]["action"] for e in store.events("decision")] == ["reject", "approve"]
