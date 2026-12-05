from datetime import date

from tests.conftest import needs_data
from tests.fixtures import FINDING, REPORT
from triage.planning import draft_for, earliest_start, pick_crew, work_type_for

JOINT = FINDING.model_copy(update={
    "finding_id": REPORT.report_id + "#2",
    "component": "DECK",
    "element": "Deck joints",
    "description": "Strip seal joint at abutment 2 torn and leaking.",
    "quantity": 40,
    "unit": "LF",
    "severity": "Moderate",
    "urgency": "Prioritize",
})


def _report_for(structure_number: str):
    """A copy of the fixture report pointing at another bridge from the inventory."""
    sn = structure_number
    return REPORT.model_copy(update={
        "br_dept_no": f"{sn[0]}-{sn[1:3]}-{sn[3:6]}",
        "bin": sn[6:9],
        "structure_number_printed": sn,
    })


def _first_bridge(district: str, owners: tuple[str, ...]) -> str:
    from triage.data import load_bridges

    b = load_bridges()
    rows = b[(b["HIGHWAY_DISTRICT_002"] == district) & b["OWNER_022"].isin(owners)]
    return rows.iloc[0]["STRUCTURE_NUMBER_008"]


def test_work_type_keywords():
    assert work_type_for(JOINT) == ("Reseal deck joint", False)
    scour = FINDING.model_copy(update={"description": "Scour hole undermining pier 2 footing."})
    assert work_type_for(scour) == ("Scour countermeasures (contract)", True)
    drains = FINDING.model_copy(update={
        "component": "DECK", "element": "Drainage", "description": "Scuppers clogged.",
        "severity": "Minor", "urgency": "Schedule",
    })
    assert work_type_for(drains) == ("Clean deck drains and scuppers", False)
    other = FINDING.model_copy(update={
        "component": "OTHER", "element": "Utilities", "description": "Conduit hanger loose.",
        "severity": "Minor", "urgency": "Schedule",
    })
    assert work_type_for(other) == ("Engineer review needed", False)


def test_immediate_moderate_sub_is_emergency_shoring():
    f = FINDING.model_copy(update={
        "description": "Abutment backwall tipping.", "severity": "Moderate", "urgency": "Immediate",
    })
    assert work_type_for(f) == ("Emergency shoring / temporary repair", True)


@needs_data
def test_pick_crew():
    assert pick_crew("06", True) == "D6-CONTRACTOR"
    assert pick_crew("06", False) == "D6-BRG1"  # all booked to Jan 15; most hours, first listed
    assert pick_crew("01", False) == "D1-BRG1"
    assert pick_crew("04", False) is None
    assert pick_crew(None, True) is None


@needs_data
def test_b16117_pier_draft():
    d = draft_for(FINDING, REPORT)
    assert (d.work_type, d.needs_contractor) == ("Structural concrete repair (contract)", True)
    assert d.crew == "D6-CONTRACTOR"
    assert d.earliest_start == date(2027, 3, 1)
    assert d.owner == "MassDOT" and d.district == "06"
    assert d.category == "Repair"
    capacity = [fl for fl in d.flags if fl.check == "capacity"]
    assert capacity and "12 weeks" in capacity[0].message
    assert any(fl.check == "cold_weather" for fl in d.flags)
    assert all(fl.report_id == REPORT.report_id and fl.finding_id == FINDING.finding_id for fl in d.flags)


@needs_data
def test_d6_joint_winter_ban():
    d = draft_for(JOINT, REPORT)
    assert d.work_type == "Reseal deck joint"
    assert d.crew == "D6-BRG1"
    assert d.earliest_start == date(2027, 4, 1)
    winter = [fl for fl in d.flags if fl.check == "winter"]
    assert winter and "Apr 1, 2027" in winter[0].message
    assert d.category == "Preventive"


@needs_data
def test_winter_ban_not_applied_to_drains():
    start, flags = earliest_start("D6-BRG1", "Clean deck drains and scuppers")
    assert start == date(2027, 1, 16)
    assert flags == []


@needs_data
def test_town_bridge_has_no_crew():
    d = draft_for(FINDING, _report_for(_first_bridge("01", ("03", "04"))))
    assert d.owner == "Town"
    assert d.crew is None and d.earliest_start is None
    assert d.notify_town is True


@needs_data
def test_district_04_no_crew():
    d = draft_for(FINDING, _report_for(_first_bridge("04", ("01",))))
    assert d.owner == "MassDOT" and d.district == "04"
    assert d.crew is None
    assert any("No district crew in the data for District 04" in fl.message for fl in d.flags)


@needs_data
def test_unknown_bridge_and_none_urgency_do_not_crash():
    f = FINDING.model_copy(update={"urgency": None, "severity": None})
    r = REPORT.model_copy(update={"br_dept_no": None, "bin": None, "structure_number_printed": None})
    d = draft_for(f, r)
    assert d.crew is None and d.owner == "Other"
    assert d.earliest_start is None
    assert d.category == "Routine"
    assert any("not found in the inventory" in fl.message for fl in d.flags)


def test_severe_corrosion_on_steel_is_steel_repair_not_concrete():
    f = FINDING.model_copy(update={
        "component": "SUPER", "element": "Beams/girders",
        "description": "Paint system failed; active corrosion at fascia beams",
    })
    assert work_type_for(f) == ("Structural steel repair (contract)", True)


def test_spalled_bearing_seat_is_not_bearing_cleaning():
    f = FINDING.model_copy(update={
        "element": "Abutments", "description": "Spalled bridge seat; bearing area reduced",
        "severity": "Minor", "urgency": "Schedule",
    })
    assert work_type_for(f)[0] != "Clean and lubricate bearings"


def test_joint_rule_is_deck_only():
    wingwall = FINDING.model_copy(update={
        "element": "Wingwalls", "description": "Wingwall rotation and open joint",
        "severity": "Minor", "urgency": "Schedule",
    })
    assert work_type_for(wingwall)[0] != "Reseal deck joint"
    deck = JOINT.model_copy(update={
        "element": "Deck",
        "description": "Partial-depth deck repair required over 240 SF of delaminated concrete near joints.",
    })
    assert work_type_for(deck) == ("Deck concrete patching", False)


def test_frozen_bearings_are_bearing_replacement():
    f = FINDING.model_copy(update={
        "component": "SUPER", "element": "Bearings",
        "description": "Bearings frozen and tipped; masonry plate corroded",
    })
    assert work_type_for(f) == ("Bearing replacement (contract)", True)
