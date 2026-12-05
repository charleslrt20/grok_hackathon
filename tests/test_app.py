"""Smoke tests for the Streamlit app, run headless with AppTest on the fixture run."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.fixtures import DRAFT, RUN
from triage import preview
from triage.store import LocalStore, set_store

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def stores(tmp_path, monkeypatch):
    real = LocalStore(tmp_path / "real")
    set_store(real)
    monkeypatch.setattr(preview, "PREVIEW_DIR", tmp_path / "preview")
    return real


def run_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    return at


def test_no_run_offers_preview(stores):
    at = run_app()
    assert any(b.label == "Build preview run" for b in at.button)


def test_queue_shows_run_and_sign_off_needs_name(stores):
    stores.save_run(RUN)
    at = run_app()
    assert "Action list" in at.title[0].value
    assert {m.label: m.value for m in at.metric}["ASAP"] == "1"
    approve = at.button(key=f"ok_{DRAFT.item_id}")
    assert approve.disabled  # no engineer name yet


def test_approve_records_decision_and_audit(stores):
    run_id = stores.save_run(RUN)
    at = run_app()
    at.text_input(key="engineer").set_value("A. Engineer").run()
    at.button(key=f"ok_{DRAFT.item_id}").click().run()
    assert not at.exception, at.exception
    assert stores.decisions(run_id)[DRAFT.item_id].action == "approve"
    assert stores.events("decision")[0]["payload"]["engineer"] == "A. Engineer"


def test_town_filter_hides_massdot_item(stores):
    stores.save_run(RUN)
    at = run_app()
    at.sidebar.radio[0].set_value("Towns").run()
    assert not at.exception, at.exception
    assert any("No draft work orders" in i.value for i in at.info)
