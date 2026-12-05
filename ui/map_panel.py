"""Map of the bridges on the dashboard, confined to Massachusetts.

`render_map(cases)` gets the report cases shown on the dashboard (already filtered by district,
most urgent first). The engineer picks one of two views; each uses a single colour scale so the
two never clash:

- "Open findings" (default): only bridges with open findings are coloured, hot = act now,
  cool = can wait. Signed-off bridges turn hollow; a dark ring means the report conflicts with
  another record. Every other bridge is a small pale dot for context.
- "Bridge condition (NBI)": every bridge coloured by its federal NBI condition, on the same scale
  as the standalone map in map/ (Poor red, rated 5 amber, Fair grey, Good green). Bridges in the
  engineer's queue get a dark outline.

Every dot has a hover card; a click on a bridge with findings opens its report
(`ui.state.open_report`) without reloading, so the session (engineer name) is kept.
Coordinates come from the NBI inventory (LAT_016 / LONG_017, DMS strings). If
`map/data/ma_background.json` exists (scripts/build_map_data.py), the other 5,111 Massachusetts
bridges are drawn too. Outside Massachusetts is masked with the US Census state outline.
"""

import json
import math
from functools import lru_cache
from pathlib import Path

import pydeck as pdk
import streamlit as st

from triage.explain import _clean_place

HEIGHT = 560  # the map has the whole Map tab
PIXELS = pdk.types.String("pixels")  # plain strings become JS expressions in pydeck
ROOT = Path(__file__).resolve().parents[1]
BACKGROUND_FILE = ROOT / "map" / "data" / "ma_background.json"
BOUNDARY_FILE = Path(__file__).resolve().parent / "ma_boundary.json"  # US Census outline, public domain
PAGE_BG = [255, 255, 255, 255]  # .stApp background in ui/theme.py (white)
WORLD = [[-179.9, -85.0], [179.9, -85.0], [179.9, 85.0], [-179.9, 85.0]]
MIN_ZOOM, MAX_ZOOM = 6.6, 15  # at MIN_ZOOM the whole state fits; no zooming out to other states
MA_CENTER = (42.25, -71.8)

FINDINGS, CONDITION = "Open findings", "Bridge condition (NBI)"
VIEWS = [FINDINGS, CONDITION]

ORDER = ["Immediate", "ASAP", "Prioritize", "Schedule"]
# Map palette: hot = act now, cool = can wait. (hex, plain meaning, radius in pixels)
URGENCY_STYLE = {
    "Immediate": ("#b91c1c", "act now", 10),
    "ASAP": ("#f97316", "within weeks", 8.5),
    "Prioritize": ("#2563eb", "plan this season", 7),
    "Schedule": ("#93c5fd", "routine", 6),
    None: ("#9ca3af", "no urgency stated", 6),
}
# Same condition scale as the standalone map (map/app.js). (hex, name, what it means)
CONDITION_STYLE = {
    "poor": ("#dc3c3d", "Poor", "lowest rating 4 or less"),
    "watch": ("#fbb315", "Rated 5", "Fair, one step from Poor"),
    "fair": ("#8d99a6", "Fair", "lowest rating 6"),
    "good": ("#0aac23", "Good", "lowest rating 7 to 9"),
    "none": ("#cbd5e1", "Not rated", "no NBI rating"),
}
CONDITION_ORDER = ["poor", "watch", "fair", "good"]
CONTEXT_GREY = [148, 163, 184]  # statewide background dots
DATASET_SLATE = "#475569"  # the 200 hackathon bridges without open findings (findings view)
DARK = [17, 24, 39]
WHITE = [255, 255, 255]

OWNER = {"01": "MassDOT", "03": "Town", "04": "City", "21": "DCR / other state agency",
         "26": "Private", "31": "State toll authority"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

EXPLAINER = """
**NBI** is the **National Bridge Inventory**: the federal database (FHWA) to which every state reports
each public bridge's condition every year. This map uses the 2025 Massachusetts file (PUBLIC data).

Inspectors rate each main part of a bridge on a **0 to 9 scale** (9 = excellent, 0 = failed): the
**deck**, the **superstructure** (beams and girders), the **substructure** (piers and abutments), and
**culverts**. A bridge is only as good as its weakest part, so its condition is set by its
**lowest rating**:

| Condition | Lowest rating | What it means |
|---|---|---|
| **Good** | 7 to 9 | Sound; routine maintenance |
| **Fair** | 5 or 6 | Some deterioration; keep an eye on it |
| **Rated 5** | 5 | One step from Poor (shown in amber) |
| **Poor** | 4 or less | Advanced deterioration; needs major repair or replacement |

**Poor does not mean unsafe.** A bridge that is unsafe is closed or posted for lower loads.

**How likely is a rated-5 bridge to turn Poor?** In the 1992-2025 history of these 200 bridges,
**8% of bridges rated 5 were Poor two years later** (91 of 1,134 cases, DERIVED from the NBI).

**Open findings** are a different source: the deficiencies in the inspection reports in the
engineer's queue (SIMULATED for this hackathon). Their urgency says how soon to act:
**Immediate** (act now), **ASAP** (within weeks), **Prioritize** (plan this season), **Schedule** (routine).
"""


def dms_to_decimal(s, degree_digits: int = 2) -> float | None:
    """NBI DMS string to decimal degrees: "42232420" -> 42 + 23/60 + 24.20/3600.
    Longitude uses 3 degree digits ("071023027"); the caller negates it (west)."""
    text = str(s or "").strip()
    if not text.isdigit() or len(text) < degree_digits + 4:
        return None
    deg = int(text[:degree_digits])
    minutes = int(text[degree_digits:degree_digits + 2])
    seconds = int(text[degree_digits + 2:]) / 100
    return deg + minutes / 60 + seconds / 3600


def _rgba(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


def _int(s) -> int | None:
    text = str(s if s is not None else "").strip()
    return int(text) if text.isdigit() else None


def condition_class(letter, lowest) -> str:
    """NBI condition class from BRIDGE_CONDITION (G/F/P) and LOWEST_RATING, as in map/app.js."""
    low = _int(lowest)
    if letter == "P" or (low is not None and low <= 4):
        return "poor"
    if low == 5:
        return "watch"
    if low == 6:
        return "fair"
    if low is not None and low >= 7:
        return "good"
    return {"G": "good", "F": "fair"}.get(str(letter or "").strip(), "none")


def condition_text(cls: str, lowest) -> str:
    """'Poor (lowest rating 4 of 9)' for hover cards."""
    low = _int(lowest)
    name = CONDITION_STYLE[cls][1] if cls != "watch" else "Fair, rated 5 (one step from Poor)"
    return f"{name} (lowest rating {low} of 9)" if low is not None and cls != "watch" else name


def _bdept_bin(sn: str) -> str:
    """'B161173HFDOT634' -> 'B-16-117 / BIN 3HF' (the way reports print it)."""
    if len(sn) >= 9 and sn[0].isalpha() and sn[1:6].isdigit():
        return f"{sn[0]}-{sn[1:3]}-{sn[3:6]} / BIN {sn[6:9]}"
    return sn


def _mmyy(s) -> str | None:
    """NBI inspection date '1123' -> 'Nov 2023'."""
    text = str(s or "").strip().zfill(4)
    if not text.isdigit() or not 1 <= int(text[:2]) <= 12:
        return None
    return f"{MONTHS[int(text[:2]) - 1]} 20{text[2:]}"


def _nbi_line(cls: str, lowest, adt) -> str:
    traffic = f" · {adt:,} vehicles/day" if isinstance(adt, int) else ""
    return f"{condition_text(cls, lowest)}{traffic}"


@lru_cache(maxsize=1)
def _inventory() -> dict[str, dict]:
    """structure number -> position and the NBI facts shown on hover, for the hackathon bridges."""
    from triage.data import load_bridges

    out = {}
    for _, b in load_bridges().iterrows():
        lat, lon = dms_to_decimal(b["LAT_016"], 2), dms_to_decimal(b["LONG_017"], 3)
        if lat is None or lon is None:
            continue
        sn = b["STRUCTURE_NUMBER_008"]
        cls = condition_class(str(b["BRIDGE_CONDITION"]).strip(), b["LOWEST_RATING"])
        carried, crossed = _clean_place(b["FACILITY_CARRIED_007"]), _clean_place(b["FEATURES_DESC_006A"])
        inspected, freq, year = _mmyy(b["DATE_OF_INSPECT_090"]), _int(b["INSPECT_FREQ_MONTHS_091"]), _int(b["YEAR_BUILT_027"])
        out[sn] = {
            "lat": lat, "lon": -lon, "cls": cls,
            "nbi_line": _nbi_line(cls, b["LOWEST_RATING"], _int(b["ADT_029"])),
            "title": f"{_bdept_bin(sn)} · {b['TOWN']}",
            "sub": f"{carried} over {crossed}" if carried and crossed else carried or crossed,
            "owner": OWNER.get(str(b["OWNER_022"]).strip().zfill(2), "Other owner"),
            "built": f"Built {year}" if year else "Year built not recorded",
            "inspected": (f"Last NBI inspection {inspected}" + (f", every {freq} months" if freq else ""))
            if inspected else "No NBI inspection date",
        }
    return out


def _nbi_point(facts: dict, statewide: bool, foot: str) -> dict:
    """A bridge with no open report in this view: the NBI record only.
    Carries its look for both views (color_f/radius_f, color_c/radius_c)."""
    hex_c = CONDITION_STYLE[facts["cls"]][0]
    return {
        "lat": facts["lat"], "lon": facts["lon"],
        # the 200 hackathon bridges must stand out from the 5,111 statewide ones in both views
        "color_f": CONTEXT_GREY + [35] if statewide else _rgba(DATASET_SLATE, 215),
        "radius_f": 1.5 if statewide else 4,
        "color_c": _rgba(hex_c, 70 if statewide else 240), "radius_c": 1.8 if statewide else 5,
        "line_c": WHITE + [0 if statewide else 200],
        "title": facts["title"], "sub": facts["sub"],
        "l1b": "", "l1": "No open findings in this view",
        "l2": f"{facts['owner']} · {facts['built']}",
        "l3": facts["inspected"], "l4": "",
        "nbi": facts["nbi_line"], "foot": foot,
    }


def nbi_points(exclude: set[str]) -> list[dict]:
    """The hackathon bridges from the NBI inventory that have no open report in this view."""
    return [_nbi_point(f, False, "PUBLIC · FHWA NBI 2025") for sn, f in _inventory().items() if sn not in exclude]


@lru_cache(maxsize=1)
def _statewide() -> tuple[dict, ...]:
    """The other Massachusetts NBI bridges (PUBLIC), if the standalone map's data is present."""
    if not BACKGROUND_FILE.exists():
        return ()
    data = json.loads(BACKGROUND_FILE.read_text(encoding="utf-8"))
    i = {name: n for n, name in enumerate(data["fields"])}
    out = []
    for r in data["rows"]:
        if not r[i["lat"]] or not r[i["lon"]]:
            continue
        cls = condition_class(r[i["condition"]], r[i["lowest"]])
        carried, crossed = _clean_place(r[i["carries"]]), _clean_place(r[i["crosses"]])
        adt = r[i["adt"]] if isinstance(r[i["adt"]], int) else None
        year = r[i["year_built"]]
        facts = {
            "lat": r[i["lat"]], "lon": r[i["lon"]], "cls": cls,
            "title": f"{r[i['report_id']] or r[i['id']]} · {r[i['county']]} County",
            "sub": f"{carried} over {crossed}" if carried and crossed else carried or crossed,
            "owner": r[i["owner"]] or "Other owner",
            "built": f"Built {year}" if year else "Year built not recorded",
            "inspected": "Statewide NBI record only (no reports or work orders)",
            "nbi_line": _nbi_line(cls, r[i["lowest"]], adt),
        }
        p = _nbi_point(facts, True, "PUBLIC · FHWA NBI 2025 (statewide)")
        p["cls"] = cls
        out.append(p)
    return tuple(out)


@lru_cache(maxsize=1)
def _boundary() -> list[list[list[float]]]:
    """Massachusetts outer rings ([lon, lat]): mainland first, then the islands."""
    if not BOUNDARY_FILE.exists():
        return []
    return json.loads(BOUNDARY_FILE.read_text(encoding="utf-8"))["polygons"]


def _ma_layers() -> list[pdk.Layer]:
    """Hide everything outside Massachusetts: the world in the page colour with the state cut
    out (each island is a hole too), plus a thin state outline. Drawn under the bridge dots."""
    rings = _boundary()
    if not rings:
        return []
    return [
        pdk.Layer("PolygonLayer", [{"polygon": [WORLD, *rings]}], id="outside_ma", get_polygon="polygon",
                  get_fill_color=PAGE_BG, stroked=False, pickable=False),
        pdk.Layer("PathLayer", [{"path": r + r[:1]} for r in rings], id="ma_outline", get_path="path",
                  get_color=[100, 116, 139, 200], width_min_pixels=1.2, pickable=False),
    ]


def _money(d) -> str:
    return "not costed" if d.cost_low is None else f"${d.cost_low:,.0f} – ${d.cost_high:,.0f}"


def _plan(d) -> str:
    if d.owner == "Town":
        return "Town bridge: notify the town"
    if not d.crew:
        return "No district crew: engineer to assign"
    when = f" from {d.earliest_start:%b} {d.earliest_start.day}, {d.earliest_start.year}" if d.earliest_start else ""
    return f"{d.crew}{when}"


def _district_of(case) -> str:
    """The dashboard district switch option that holds this report ("D1 Western MA", ...)."""
    from ui.state import DISTRICTS

    return next((name for name, keep in DISTRICTS.items() if name != "All" and keep(case.lead)), "All")


def map_points(cases, in_view: bool = True, skip: set[str] = frozenset()) -> list[dict]:
    """One point per bridge with open findings (its most urgent report), with its hover card
    and its look in both views. in_view=False: reports outside the selected district, drawn
    lighter and not clickable (the review screen only opens reports of the current district).
    skip: structure numbers already drawn."""
    inv = _inventory()
    points, seen = [], {}
    for c in cases:  # most urgent first, so the first case per bridge is the one shown
        sn = c.lead.structure_number
        if sn in skip:
            continue
        if sn in seen:
            seen[sn]["reports"] += 1
            continue
        where = inv.get(sn)
        if where is None:
            continue
        f = c.lead.finding
        hex_u, meaning, radius = URGENCY_STYLE.get(c.urgency, URGENCY_STYLE[None])
        done = not c.pending
        conflict_kinds = sorted({fl.check for fl in c.conflicts})
        p = {
            "report_id": c.report_id, "sn": sn, "component": (f.component or "").upper(),
            "lat": where["lat"], "lon": where["lon"],
            "urgency_key": c.urgency, "done": done, "cls": where["cls"],
            # Open findings view: filled in its urgency colour; hollow once every finding is signed
            "color_f": WHITE + [255] if done else _rgba(hex_u),
            "line_f": _rgba(hex_u) if done else WHITE + [255],
            "radius_f": radius,
            # Condition view: its NBI condition colour, dark outline = in the queue
            "color_c": _rgba(CONDITION_STYLE[where["cls"]][0]), "line_c": DARK + [255], "radius_c": 7,
            "ring": bool(c.conflicts),
            "bdept": c.bdept, "town": c.town, "place": c.place or "",
            "urgency": c.urgency or "No urgency stated",
            "finding": f"{f.element}: {f.description}"[:110],
            "findings": f"{len(c.drafts)} finding{'s' if len(c.drafts) != 1 else ''}, {c.n_signed} signed",
            "conflicts": ", ".join(conflict_kinds) if conflict_kinds else "none",
            "work": c.lead.work_type, "plan": _plan(c.lead), "cost": _money(c.lead),
            "nbi": where["nbi_line"],
            "label": c.label,
            "reports": 1,
            "in_view": in_view, "district": _district_of(c),
        }
        if not in_view:  # same colours, lighter, so the selected district stays in front
            p["color_f"] = p["color_f"][:3] + [150]
            p["line_f"] = p["line_f"][:3] + [170] if done else WHITE + [170]
            p["radius_f"] = radius - 1
            p["color_c"] = p["color_c"][:3] + [190]
            p["line_c"] = [100, 116, 139, 200]
            p["radius_c"] = 5.5
        p["urgency_text"] = f"{p['urgency']} ({meaning})" if c.urgency else p["urgency"]
        seen[sn] = p
        points.append(p)
    for p in points:  # the shared hover-card fields (TOOLTIP), filled the same way for every layer
        more = f" (+{p['reports'] - 1} more report{'s' if p['reports'] > 2 else ''})" if p["reports"] > 1 else ""
        p["more"] = more
        p["title"] = f"{p['bdept']} · {p['town']}{more}"
        p["sub"] = p["place"]
        p["l1b"] = p["urgency_text"]
        p["l1"] = f" · {p['finding']}"
        p["l2"] = f"{p['findings']} · conflicts: {p['conflicts']}"
        p["l3"] = f"Proposed: {p['work']}"
        p["l4"] = f"{p['plan']} · {p['cost']}"
        p["foot"] = (f"{p['label']} findings · click to open the report" if p["in_view"] else
                     f"{p['label']} findings · {p['district']}: pick it in the district switch above to open")
    return points


def _view(points: list[dict]) -> pdk.ViewState:
    if not points:
        return pdk.ViewState(latitude=MA_CENTER[0], longitude=MA_CENTER[1], zoom=7.2,
                             min_zoom=MIN_ZOOM, max_zoom=MAX_ZOOM)
    lats, lons = [p["lat"] for p in points], [p["lon"] for p in points]
    span = max(max(lats) - min(lats), (max(lons) - min(lons)) * 0.75, 0.02)
    zoom = max(MIN_ZOOM + 0.2, min(12.5, math.log2(360 / span) - 1.6))
    return pdk.ViewState(latitude=(min(lats) + max(lats)) / 2, longitude=(min(lons) + max(lons)) / 2, zoom=zoom,
                         min_zoom=MIN_ZOOM, max_zoom=MAX_ZOOM)


# One card for every layer; each point fills the same fields (an empty l4 just leaves a short gap).
# Streamlit HTML-escapes each {field} value, so fields hold plain text only.
TOOLTIP = {
    "html": (
        "<div style='font-size:13px;line-height:1.45;max-width:340px'>"
        "<b style='font-size:14px'>{title}</b><br/>"
        "<span style='color:#5b6472'>{sub}</span><br/>"
        "<b>{l1b}</b>{l1}<br/>{l2}<br/>{l3}<br/>{l4}"
        "<div style='color:#5b6472'>NBI condition: {nbi}</div>"
        "<div style='color:#b45309'>{foot}</div>"
        "</div>"
    ),
    "style": {"backgroundColor": "#ffffff", "color": "#111827", "border": "1px solid #e3e6eb",
              "borderRadius": "8px", "padding": "8px 10px"},
}


def build_deck(cases, points: list[dict], show_all: bool, view: str = FINDINGS,
               other_cases=(), other_points: list[dict] | None = None, focus: str | None = None) -> pdk.Deck:
    """The map for one view: mask, statewide bridges (optional), the other hackathon bridges,
    bridges with findings in other districts (lighter), conflict rings, this district's dots."""
    k = "c" if view == CONDITION else "f"
    other_points = other_points or []
    shown = {c.lead.structure_number for c in [*cases, *other_cases]}
    statewide = list(_statewide()) if show_all else []
    layers = _ma_layers()
    if statewide:
        layers.append(pdk.Layer("ScatterplotLayer", statewide, id="statewide", get_position=["lon", "lat"],
                                pickable=True, get_fill_color=f"color_{k}", get_radius=f"radius_{k}",
                                radius_units=PIXELS))
    layers += [
        pdk.Layer("ScatterplotLayer", nbi_points(shown), id="nbi", get_position=["lon", "lat"], pickable=True,
                  get_fill_color=f"color_{k}", get_radius=f"radius_{k}", radius_units=PIXELS,
                  stroked=True, get_line_color="line_c", line_width_min_pixels=1),
        pdk.Layer("ScatterplotLayer", other_points, id="other_districts", get_position=["lon", "lat"],
                  pickable=True, get_fill_color=f"color_{k}", get_radius=f"radius_{k}", radius_units=PIXELS,
                  stroked=True, get_line_color=f"line_{k}", line_width_min_pixels=1.5),
        pdk.Layer("ScatterplotLayer", [p for p in other_points if p["ring"]], id="other_rings",
                  get_position=["lon", "lat"], filled=False, stroked=True, get_line_color=DARK + [120],
                  line_width_min_pixels=1.5, get_radius=f"radius_{k} + 3.5", radius_units=PIXELS),
        pdk.Layer("ScatterplotLayer", [p for p in points if p["ring"]], id="rings", get_position=["lon", "lat"],
                  filled=False, stroked=True, get_line_color=DARK + [235], line_width_min_pixels=2.5,
                  get_radius=f"radius_{k} + 4.5", radius_units=PIXELS),
        pdk.Layer("ScatterplotLayer", points, id="cases", get_position=["lon", "lat"], pickable=True,
                  get_fill_color=f"color_{k}", get_radius=f"radius_{k}", radius_units=PIXELS, stroked=True,
                  get_line_color=f"line_{k}", line_width_min_pixels=2 if k == "f" else 1.5),
    ]
    view_state = _view(points)
    spot = _inventory().get(focus or "")
    if spot:  # "Show on map" from a card, a row or a report: zoom on that bridge
        view_state = pdk.ViewState(latitude=spot["lat"], longitude=spot["lon"], zoom=13.5,
                                   min_zoom=MIN_ZOOM, max_zoom=MAX_ZOOM)
    return pdk.Deck(layers=layers, initial_view_state=view_state, tooltip=TOOLTIP,
                    map_provider="carto", map_style=pdk.map_styles.CARTO_LIGHT)


def _chip(hex_color: str, label: str, note: str = "", hollow: bool = False) -> str:
    style = (f"background:#fff;border:2.5px solid {hex_color}" if hollow else f"background:{hex_color}")
    note = f' <span style="color:#5b6472">{note}</span>' if note else ""
    return (f'<span style="display:inline-flex;align-items:center;gap:.35rem;margin:0 1.1rem .2rem 0">'
            f'<span style="width:13px;height:13px;border-radius:50%;display:inline-block;{style}"></span>'
            f"<b style='color:#111827;font-weight:650'>{label}</b>{note}</span>")


def legend_html(view: str, points: list[dict], shown: set[str], with_statewide: bool,
                other_points: list[dict] | None = None) -> str:
    other_points = other_points or []
    n_dataset = len(_inventory()) - len(points) - len(other_points)
    lighter = (_chip("#f9a8a8", f"Lighter · {len(other_points)}",
                     "bridges with findings in other districts (hover for which)") if other_points else "")
    if view == FINDINGS:
        counts = {u: sum(p["urgency_key"] == u for p in points) for u in ORDER}
        others = {u: sum(p["urgency_key"] == u for p in other_points) for u in ORDER}
        chips = "".join(
            _chip(URGENCY_STYLE[u][0], f"{u} · {counts[u]}",
                  URGENCY_STYLE[u][1] + (f" (+{others[u]} elsewhere)" if others[u] else ""))
            for u in ORDER)
        extra = (lighter + _chip("#111827", "Ring", "report conflicts with another record", hollow=True)
                 + _chip("#64748b", "Hollow", "all findings signed off", hollow=True)
                 + _chip(DATASET_SLATE, f"Slate · {n_dataset}", "the other hackathon bridges, no open findings here")
                 + (_chip("#cbd5e1", "Faint dots", "the other 5,111 MA bridges") if with_statewide else ""))
        return (f'<div style="font-size:.9rem;line-height:1.6"><div style="color:#5b6472;margin-bottom:.15rem">'
                f"Bridges with open findings, by how soon to act (counted per bridge)</div>{chips}<br/>{extra}</div>")
    inv = _inventory()
    here = {c: sum(f["cls"] == c for f in inv.values()) for c in CONDITION_ORDER}
    state = {c: sum(p["cls"] == c for p in _statewide()) + here[c] for c in CONDITION_ORDER} if with_statewide else None
    chips = "".join(
        _chip(CONDITION_STYLE[c][0], CONDITION_STYLE[c][1],
              f"{CONDITION_STYLE[c][2]} · {here[c]} of {len(inv)}"
              + (f" · {state[c]:,} statewide" if state else ""))
        for c in CONDITION_ORDER
    )
    return (f'<div style="font-size:.9rem;line-height:1.6"><div style="color:#5b6472;margin-bottom:.15rem">'
            f"Federal NBI 2025 condition, set by the bridge's lowest 0-9 rating</div>{chips}<br/>"
            + _chip("#111827", "Dark outline", f"in this district's queue ({len(shown)} bridges)", hollow=True)
            + (_chip("#64748b", "Grey outline", f"findings in other districts ({len(other_points)})", hollow=True)
               if other_points else "")
            + "</div>")


def _all_cases():
    """Every report case in the run the dashboard shows, whatever district is picked, so the map
    can show other districts' priorities without the caller passing them. [] if unavailable."""
    try:
        from triage.store import get_store
        from ui.state import build, preview_store

        for store, is_preview in ((get_store(), False), (preview_store(), True)):  # as ui.state.pick_run
            got = store.latest_run()
            if got:
                return build(store, *got, is_preview, "All").cases
    except Exception:  # noqa: BLE001 - other districts are context; the map works without them
        pass
    return []


def render_map(cases, all_cases=None, focus: str | None = None, height: int = HEIGHT) -> None:
    """Drop-in for the dashboard's map slot: `render_map(ctx.cases)`.

    cases: this district's reports (clickable). all_cases: every report in the run, so bridges
    with findings in other districts still show their priority, lighter; looked up when omitted.
    focus: a structure number to zoom on ("Show on map" links)."""
    from ui.state import open_report

    if all_cases is None:
        all_cases = _all_cases()

    points = map_points(cases)
    in_view = {c.report_id for c in cases}
    other_cases = [c for c in (all_cases or []) if c.report_id not in in_view]
    other_points = map_points(other_cases, in_view=False,
                              skip={c.lead.structure_number for c in cases})
    statewide = _statewide()
    shown = {p["report_id"] for p in points}

    pick, toggle = st.columns([5, 2], vertical_alignment="center")
    view = pick.segmented_control("Colour the map by", VIEWS, default=FINDINGS, key="map_view",
                                  label_visibility="collapsed") or FINDINGS
    show_all = toggle.checkbox("All MA bridges", value=False,  # on: ~5 MB per rerun, off: ~0.4 MB
                                disabled=not statewide,
                               help="The 5,111 other Massachusetts bridges in the 2025 NBI (PUBLIC), "
                                    "from the standalone map's data in map/data/.")
    st.markdown(legend_html(view, points, shown, bool(show_all and statewide), other_points),
                unsafe_allow_html=True)

    deck = build_deck(cases, points, show_all, view, other_cases, other_points, focus)
    event = st.pydeck_chart(deck, height=height, on_select="rerun", selection_mode="single-object",
                            key=f"bridge_map_{view}_{st.session_state.get('list_ver', 0)}")
    picked = (event.selection.get("objects", {}) if event and event.selection else {}).get("cases") or []
    if picked:
        open_report(picked[0]["report_id"])
        st.rerun()
    if len(points) < len({c.lead.structure_number for c in cases}):
        st.caption("Some bridges have no coordinates in the inventory and are not on the map.")
    with st.expander("What do NBI, Poor and these colours mean?"):
        st.markdown(EXPLAINER)
