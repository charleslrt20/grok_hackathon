import pytest

from tests.conftest import needs_data
from tests.fixtures import DRAFT, FLAG, REPORT, approve
from ui.map_panel import CONDITION, FINDINGS, condition_class, dms_to_decimal, map_points
from ui.state import Case


def test_dms_to_decimal():
    assert dms_to_decimal("42232420") == pytest.approx(42.39006, abs=1e-4)
    assert dms_to_decimal("071023027", 3) == pytest.approx(71.04174, abs=1e-4)
    assert dms_to_decimal("") is None and dms_to_decimal("N") is None


@needs_data
def test_map_points_one_dot_per_bridge_with_hover_facts():
    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    older = Case("older-report", REPORT, [DRAFT], [], 1)
    points = map_points([case, older])
    assert len(points) == 1
    p = points[0]
    assert p["report_id"] == REPORT.report_id  # the most urgent report is the one opened
    assert p["lat"] == pytest.approx(42.2835, abs=1e-3) and p["lon"] == pytest.approx(-71.1564, abs=1e-3)
    assert p["ring"] is True and p["conflicts"] == "inventory"
    assert p["bdept"] == "B-16-117" and "Bellevue St over MBTA" in p["place"]
    assert p["urgency"] == "ASAP" and p["color_f"] == [249, 115, 22, 255]  # ASAP orange, filled
    assert p["more"] == " (+1 more report)"
    assert "D6-CONTRACTOR from Mar 1, 2027" in p["plan"] and p["cost"] == "$1,156 – $2,083"
    assert p["nbi"] == "Fair, rated 5 (one step from Poor) · 3,100 vehicles/day"
    assert p["color_c"] == [251, 179, 21, 255] and p["line_c"][:3] == [17, 24, 39]  # amber, dark outline
    assert p["label"] == "SIMULATED"


@needs_data
def test_signed_bridge_turns_hollow():
    case = Case(REPORT.report_id, REPORT, [DRAFT], [], 0, {DRAFT.item_id: approve(DRAFT.item_id)})
    p = map_points([case])[0]
    assert p["color_f"] == [255, 255, 255, 255] and p["line_f"] == [249, 115, 22, 255]
    assert p["ring"] is False


def test_condition_class_matches_standalone_map():
    assert condition_class("P", "6") == "poor" and condition_class("F", "4") == "poor"
    assert condition_class("F", "5") == "watch" and condition_class("F", "6") == "fair"
    assert condition_class("G", "7") == "good" and condition_class("G", "N") == "good"
    assert condition_class("", "") == "none"


@needs_data
def test_radius_units_are_literal_pixels():
    """pydeck turns plain strings into JS expressions; "@@=pixels" made dots cover the whole map."""
    import json

    from ui.map_panel import build_deck

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    spec = json.loads(build_deck([case], map_points([case]), show_all=False).to_json())
    dots = [layer for layer in spec["layers"] if layer["@@type"] == "ScatterplotLayer"]
    assert dots and {layer["radiusUnits"] for layer in dots} == {"pixels"}


def _card_fields():
    import re

    from ui.map_panel import TOOLTIP

    return set(re.findall(r"{(\w+)}", TOOLTIP["html"]))


@needs_data
def test_nbi_bridges_without_reports_get_their_own_card():
    from ui.map_panel import nbi_points

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    shown = {DRAFT.structure_number}
    nbi = nbi_points(shown)
    assert len(nbi) == 199  # the other hackathon bridges; the one with a report is not repeated
    poor = [p for p in nbi if p["nbi"].startswith("Poor")]
    assert poor and all(p["color_c"][:3] == [220, 60, 61] for p in poor)  # red in the condition view
    assert all(p["color_f"][:3] == [71, 85, 105] and p["radius_f"] == 4 for p in nbi)  # slate, visible
    first = nbi[0]
    assert first["title"] == "B-16-017 / BIN 4WY · Boston"
    assert first["sub"] == "US 1 Nb/Low Deck over Chelsea Local Stre"
    assert first["l1"] == "No open findings in this view" and "MassDOT · Built 1950" == first["l2"]
    assert first["l3"] == "Last NBI inspection Nov 2023, every 12 months"
    assert map_points([case])[0]["l1b"] == "ASAP (within weeks)"


@needs_data
def test_every_hoverable_point_fills_every_card_field_with_plain_text():
    from ui.map_panel import _statewide, nbi_points

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    fields = _card_fields()
    for p in map_points([case]) + nbi_points(set()) + list(_statewide())[:500]:
        assert fields <= set(p), fields - set(p)
        # Streamlit escapes field values itself, so they must not carry HTML or entities
        assert not any("<" in str(p[f]) or "&amp;" in str(p[f]) for f in fields)


def test_map_is_confined_to_massachusetts():
    import json

    from ui.map_panel import MIN_ZOOM, build_deck

    spec = json.loads(build_deck([], [], show_all=False).to_json())
    layers = {layer["id"]: layer for layer in spec["layers"]}
    mask = layers["outside_ma"]["data"][0]["polygon"]
    assert mask[0][0] == [-179.9, -85.0]  # the world ...
    assert len(mask) == 5 and len(mask[1]) > 500  # ... with the mainland and 3 islands cut out
    assert "ma_outline" in layers
    assert spec["initialViewState"]["minZoom"] == MIN_ZOOM
    assert list(layers).index("outside_ma") < list(layers).index("cases")  # dots drawn on top


@needs_data
def test_each_view_uses_its_own_colours():
    import json

    from ui.map_panel import build_deck

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    pts = map_points([case])
    for view, key in ((FINDINGS, "color_f"), (CONDITION, "color_c")):
        layers = {l["id"]: l for l in json.loads(build_deck([case], pts, False, view).to_json())["layers"]}
        assert layers["cases"]["getFillColor"] == f"@@={key}"
        assert layers["nbi"]["getFillColor"] == f"@@={key}"


@needs_data
def test_legends_explain_each_view():
    from ui.map_panel import legend_html

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    pts = map_points([case])
    f = legend_html(FINDINGS, pts, {case.report_id}, False)
    assert "ASAP · 1" in f and "within weeks" in f and "conflicts with another record" in f
    c = legend_html(CONDITION, pts, {case.report_id}, True)
    assert "Poor" in c and "lowest rating 4 or less" in c and "of 200" in c and "statewide" in c


@needs_data
def test_other_districts_keep_their_priority_lighter_and_say_where():
    import json

    from ui.map_panel import build_deck

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    other = map_points([case], in_view=False)[0]
    assert other["color_f"] == [249, 115, 22, 150]  # still ASAP orange, lighter
    assert other["district"] == "D6 Boston" and "D6 Boston: pick it in the district switch" in other["foot"]
    assert map_points([case], in_view=False, skip={DRAFT.structure_number}) == []
    layers = {l["id"]: l for l in json.loads(build_deck([], [], False, FINDINGS, [case], [other]).to_json())["layers"]}
    assert len(layers["other_districts"]["data"]) == 1
    assert len(layers["nbi"]["data"]) == 199  # the bridge is not drawn twice
    assert layers["other_districts"]["pickable"] and "cases" in layers  # hover only; clicks read "cases"


@needs_data
def test_live_map_payload_is_json_and_counts_parts():
    """The live map's browser data: plain JSON, each dot knows its part of the bridge, a stable fit key."""
    import json

    from ui.live_map import payload

    case = Case(REPORT.report_id, REPORT, [DRAFT], [FLAG], 0)
    data = payload([case], [case], FINDINGS, None, False, 600)
    json.dumps(data)
    assert len(data["points"]) == 1 and data["points"][0]["part"] in data["parts"]
    assert data["view_key"] == payload([case], [case], CONDITION, None, False, 600)["view_key"]  # colour switch: no fly
    assert payload([case], [case], FINDINGS, data["points"][0]["sn"], False, 600)["view"]["zoom"] == 13.5
