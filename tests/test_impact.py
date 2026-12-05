"""KPIs for the Impact page: arithmetic on hand-built data, plus a headless smoke test of the page."""

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import needs_data
from tests.fixtures import DRAFT, REPORT, RUN
from triage.impact import Assumptions, engineer_time, inspection_to_work_order_days, kpis, measured, model_usage, pitch_lines
from triage.store import LocalStore, set_store


def test_engineer_time_arithmetic():
    a = Assumptions(read_min_per_report=30, check_min_per_report=30, draft_min_per_item=15,
                    review_min_per_item=3, rate_per_hour=90, reports_per_year=1000, hours_per_fte=2000)
    t = engineer_time(n_reports=10, n_drafts=20, a=a)
    assert t["manual_h"] == pytest.approx(10 * 1 + 20 * 0.25)  # 15 h
    assert t["tool_h"] == pytest.approx(1.0)
    assert t["saved_h"] == pytest.approx(14.0)
    assert t["saved_usd"] == pytest.approx(1260.0)
    assert t["saved_h_per_report"] == pytest.approx(1.4)
    assert t["statewide_fte"] == pytest.approx(0.7)


def test_engineer_time_empty_batch():
    t = engineer_time(0, 0, Assumptions())
    assert t["saved_h"] == 0 and t["saved_h_per_report"] == 0 and t["saved_pct"] == 0


def _wo(*rows):
    return pd.DataFrame(rows, columns=["STRUCTURE_NUMBER_008", "DATE_OPENED", "STATUS"]).assign(
        DATE_OPENED=lambda df: pd.to_datetime(df["DATE_OPENED"]))


def test_lag_uses_next_work_order_after_inspection():
    wo = _wo(("B161173HFDOT634", "2023-11-01", "Closed"),  # before the inspection: ignored
             ("B161173HFDOT634", "2024-03-02", "Closed"),  # 90 days after Dec 3, 2023
             ("B161173HFDOT634", "2024-06-01", "Closed"),
             ("OTHERBRIDGE", "2023-12-04", "Closed"))
    lag = inspection_to_work_order_days([DRAFT], {REPORT.report_id: REPORT}, wo)
    assert lag == {"n": 1, "median_all": 90, "n_urgent": 1, "median_urgent": 90}


def test_lag_skips_town_bridges():
    town = DRAFT.model_copy(update={"owner": "Town"})
    lag = inspection_to_work_order_days([town], {REPORT.report_id: REPORT}, _wo(("B161173HFDOT634", "2024-01-01", "Closed")))
    assert lag["n"] == 0 and lag["median_all"] is None


def test_measured_counts_and_kpis():
    wo = _wo(("B161173HFDOT634", "2024-03-02", "Deferred - winter"))
    m = measured(RUN, RUN.drafts, RUN.reports, work_orders=wo, pages=4)
    assert m["reports"] == 1 and m["drafts"] == 1 and m["asap"] == 1
    assert m["conflicts"] == 1 and m["reports_with_conflict"] == 1 and m["inventory_conflicts"] == 1
    assert m["cost_low"] == 1156 and m["cost_high"] == 2083
    assert m["history_deferred_winter"] == 1
    a = Assumptions()
    t = engineer_time(m["reports"], m["drafts"], a)
    names = {k.name: k for k in kpis(m, t, a)}
    assert names["Inspection to action, ASAP/Immediate items"].before == "90 days (median)"
    assert names["Engineer hours for this batch"].basis == "Assumption"
    assert any("90 days" in line for line in pitch_lines(m, t, a))


def test_model_usage_sums_tokens():
    events = [
        {"kind": "model_call", "payload": {"ok": True, "usage": {"prompt_tokens": 100, "completion_tokens": 20}}},
        {"kind": "model_call", "payload": {"ok": False, "usage": None}},
        {"kind": "check_fired", "payload": {}},
    ]
    assert model_usage(events) == {"calls": 2, "ok": 1, "prompt_tokens": 100, "completion_tokens": 20}


@needs_data
def test_impact_page_renders(tmp_path):
    store = LocalStore(tmp_path / "real")
    set_store(store)
    store.save_run(RUN)
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "dashboard.py"), default_timeout=60)
    at.session_state["page"] = "Impact"
    at.run()
    assert not at.exception, at.exception
    assert any("Say this" in md.value for md in at.markdown)
