import pytest

from tests.conftest import needs_data
from tests.fixtures import FINDING, REPORT
from triage.costs import cost_for, cost_range, hours_for, missing_cost_reason

pytestmark = needs_data


def test_structural_concrete_cost_from_bid_prices():
    cb = cost_for("Structural concrete repair (contract)", 45, "SF")
    assert cb.pay_item == "909.5" and cb.unit == "CY"
    assert cb.unit_low == 2775 and cb.unit_high == 5000
    low, high = cost_range(cb)
    assert low == pytest.approx(1156, abs=1) and high == pytest.approx(2083, abs=1)
    assert "3 in" in cb.assumption
    assert cb.citation.label == "DERIVED" and "item_no=909.5" in cb.citation.row


def test_no_pay_item_means_no_cost():
    assert cost_for("Clean deck drains and scuppers", 10, "EA") is None
    assert missing_cost_reason("Clean deck drains and scuppers", 10, "EA") is None


def test_wrong_unit_means_no_cost_and_a_reason():
    assert cost_for("Scour countermeasures (contract)", 30, "LF") is None
    assert "design quantity" in missing_cost_reason("Scour countermeasures (contract)", 30, "LF")
    assert cost_for("Structural concrete repair (contract)", None, None) is None


def test_joint_and_pothole_conversions():
    joint = cost_for("Reseal deck joint", 40, "LF")
    assert joint.quantity_converted == 40 and joint.unit == "FT"
    pothole = cost_for("Patch potholes on bridge deck", 120, "SF")
    assert pothole.quantity_converted == pytest.approx(120 * (2 / 12) * 145 / 2000)


def test_hours_from_closed_jobs():
    (p25, p75), cite = hours_for("Reseal deck joint")
    assert 0 < p25 <= p75
    assert cite.label == "SIMULATED" and "closed Reseal deck joint jobs" in cite.row
    assert hours_for("Structural concrete repair (contract)") == (None, None)


def test_draft_for_fills_hours_and_cost():
    from triage.planning import draft_for

    d = draft_for(FINDING, REPORT)
    assert (d.cost_low, d.cost_high) == (1156, 2083)
    assert d.cost_basis.pay_item == "909.5"
    assert d.est_hours is None  # no closed history for the new contract work types
