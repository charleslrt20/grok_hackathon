from tests.fixtures import REPORT, RUN, approve, reject
from triage.audit import log_event
from triage.store import LocalStore, Store, get_store


def store_contract(s: Store):
    """Behaviour every Store must have. Reused by the Supabase test in Task S1."""
    # extraction round-trips; a different sha or prompt_version misses
    s.put_extraction(REPORT, "sha1", "v1")
    assert s.get_extraction(REPORT.report_id, "sha1", "v1") == REPORT
    assert s.get_extraction(REPORT.report_id, "sha2", "v1") is None
    assert s.get_extraction(REPORT.report_id, "sha1", "v2") is None

    s.put_explanation("X#1", "v1", "One sentence.")
    assert s.get_explanation("X#1", "v1") == "One sentence."
    assert s.get_explanation("X#1", "v2") is None

    run_id = s.save_run(RUN)
    assert s.latest_run() == (run_id, RUN)

    s.add_decision(run_id, approve("X#1"))
    s.add_decision(run_id, reject("X#1", reason="dup"))
    assert s.decisions(run_id)["X#1"].action == "reject"  # latest wins

    s.log_event("decision", {"item_id": "X#1"})
    assert s.events("decision")[0]["payload"]["item_id"] == "X#1"


def test_local_store_contract(tmp_path):
    store_contract(LocalStore(tmp_path))


def test_local_store_empty(tmp_path):
    s = LocalStore(tmp_path)
    assert s.latest_run() is None
    assert s.events() == []
    assert s.get_extraction("nope", "sha", "v1") is None


def test_latest_run_is_newest(tmp_path):
    s = LocalStore(tmp_path)
    first = s.save_run(RUN)
    second = s.save_run(RUN)
    assert second > first and s.latest_run()[0] == second


def test_events_newest_first_and_filtered(tmp_path):
    s = LocalStore(tmp_path)
    s.log_event("model_call", {"n": 1})
    s.log_event("decision", {"n": 2})
    s.log_event("model_call", {"n": 3})
    assert [e["payload"]["n"] for e in s.events("model_call")] == [3, 1]
    assert len(s.events(limit=2)) == 2


def test_report_id_cannot_escape_store_root(tmp_path):
    s = LocalStore(tmp_path / "root")
    evil = REPORT.model_copy(update={"report_id": "../../escaped"})
    s.put_extraction(evil, "sha1", "v1")
    assert not (tmp_path / "escaped.json").exists()
    assert s.get_extraction("../../escaped", "sha1", "v1") == evil


def test_audit_log_event_goes_to_current_store():
    log_event("export", rows=3)
    assert get_store().events("export")[0]["payload"]["rows"] == 3
