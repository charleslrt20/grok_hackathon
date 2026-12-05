# Integrating the bridge map into the dashboard

For a teammate's Claude Code session. Read all of it before changing anything. Follow the project
rules in `CLAUDE.md`: run `pytest -q` before any push, don't commit `.env` or `data/`, and ask
the user before pushing.

## What the map is

The branch `achille/map` fills the dashboard's map slot (`ui/map_panel.py`, the **Map** tab of
`dashboard.py`) with a real map:

- **It shows Massachusetts only.** Everything outside the state is masked in the page colour, using
  the US Census outline in `ui/ma_boundary.json`. You can't zoom out past the state.
- **There are two views**, picked with a switch above the map:
  - **Open findings** (the default) colours only the bridges that have findings, by urgency. A dark
    ring means the report conflicts with another record. A hollow dot means every finding is
    signed. Bridges in other districts are drawn lighter. Bridges with no findings are slate.
  - **Bridge condition (NBI)** colours every bridge by its federal condition: Poor, Rated 5, Fair
    or Good. Bridges in the queue have a dark outline.
- **Every dot has a hover card**, for all 5,311 bridges. Clicking a bridge with findings in the
  current district opens its report in the review screen.
- An **explainer** under the map covers what NBI, the 0–9 ratings, Poor and Rated 5 mean.

**Its interface is** `render_map(cases)`. It looks up the other districts' reports itself
(`_all_cases()` in `ui/map_panel.py`).

## Read this first: `main` now has its own map (since 299486f)

Paul's commit `299486f` ("Mass.gov-style header, Mass511-style map") replaced the Map tab.
`ui/home.py: map_page()` now draws **its own Leaflet map** (`ui/widgets.py: bridge_map`, with
coordinates from `ui/geo.py`), with a filter sidebar and a bridge panel. It **no longer calls
`render_map`**. So merging this branch adds `ui/map_panel.py` without errors, **but nothing
shows it**. Before you change any code, ask the user and Paul which option they want:

- **Option A (recommended): keep Paul's map and port the features it lacks.** Use
  `ui/map_panel.py` as the reference and the data source. These parts are plain Python and
  framework-free, so his component can use them directly:
  - `condition_class()` and `CONDITION_STYLE`: the "Bridge condition (NBI)" view (Poor, Rated 5,
    Fair, Good).
  - `EXPLAINER`: what NBI, the 0–9 ratings, Poor and Rated 5 mean, including the measured 8% of
    rated-5 bridges that were Poor two years later.
  - `nbi_points()`, `_inventory()` and `_statewide()`: hover cards for the 200 bridges without
    findings and the 5,111 statewide bridges.
  - `ui/ma_boundary.json`: the Massachusetts outline. In Leaflet, mask with an inverted polygon
    (world ring + MA holes) and set `maxBounds` to the state. Leaflet *can* stop panning, which
    pydeck could not.
  - `_all_cases()` and `_district_of()`: show other districts' priorities, lighter.
- **Option B: use this map in the Map tab.** In `ui/home.py: map_page()`, replace the right
  column's `bridge_map(...)` with `render_map(ctx.cases)` (and keep or drop Paul's sidebar). This
  loses his sidebar's click-to-focus behaviour unless you wire it in.

## The commits on `achille/map` (on top of `main` at 299486f)

| Commit | Contents | Needed for the dashboard map? |
|---|---|---|
| `5ae798e` | Standalone Leaflet map (`map/`) + `scripts/build_map_data.py` | No |
| `c0d4806` | Built map data `map/data/` (2.7 MB, PUBLIC/DERIVED/SIMULATED) | Only for the faint statewide dots |
| `5976f29` | `ui/map_panel.py`, `ui/ma_boundary.json`, `tests/test_map_panel.py` | **Yes** |

Without `map/data/`, the dashboard map still works. It just leaves out the 5,111 statewide dots,
and the "All MA bridges" checkbox greys out. Ask the user whether the team wants data in git
before you take `c0d4806`.

## Steps

1. Get the branch. If it's already on GitHub: `git fetch origin achille/map`. Otherwise, ask
   Achille to push it.
2. On a clean `main` (`git status` shows nothing), choose **one**:
   - Everything: `git merge origin/achille/map` (fast-forward).
   - Dashboard map only: `git cherry-pick 5976f29`. If `ui/map_panel.py` conflicts, keep the
     branch version (on `main` it is still the original placeholder).
   - Then do Option A or B above. Merging alone shows nothing new in the Map tab.
3. `pip install -r requirements.txt`. No new package is needed: pydeck ships with Streamlit.
4. `pytest -q`. Everything should pass, including the 11 tests in `tests/test_map_panel.py`.
5. Look at it in a real browser. The headless tests can't catch rendering bugs in the browser.
   - `streamlit run dashboard.py`, then open the **Map** tab.
   - Hover over a coloured dot, a slate dot and a faint dot.
   - Click a coloured dot: its report should open.
   - Switch between both views.
6. Make the colour changes in the next section, then repeat steps 4 and 5.
7. Recommended: set the **"All MA bridges" checkbox off by default** in `render_map`
   (`value=False`). With it on, every rerun of the Map tab sends about 5 MB of points and hover
   cards to the browser. With it off, it sends about 0.4 MB.

## Task: use the new Mayflower colours

This applies to whichever map ends up in the Map tab. Paul's map currently uses the theme's
`URGENCY_COLOR` (the warm trio below). This branch's map was built before the Mayflower restyle,
so it hard-codes its own colours. Make
`ui/theme.py` the single source of truth, and make the map read from it.

**Constraint from the user:** the colour coding must stay **easy to tell apart on small dots**.
The current `URGENCY_COLOR` in `ui/theme.py` is red `#cd0d0d`, dark orange `#c75000` and dark
mustard `#ac8a13`. Those three warm colours look alike at 8 px, and that is exactly what the
user rejected. Keep a **hot = act now, cool = can wait** scale, built from Mayflower tokens:

```python
# ui/theme.py (owner: Paul). Add next to URGENCY_COLOR:
MAP_URGENCY_COLOR = {          # hot = act now, cool = can wait; all Mayflower tokens
    "Immediate": RED,          # #cd0d0d
    "ASAP": "#c75000",         # same as URGENCY_COLOR["ASAP"]
    "Prioritize": BAY_BLUE,    # #14558f
    "Schedule": FOCUS,         # #3e94cf
    None: "#9a9a9a",
}
CONDITION_COLOR = {            # NBI condition, same order as the standalone map
    "poor": RED,               # Poor: lowest rating 4 or less
    "watch": YELLOW,           # Rated 5: one step from Poor (#f6c51b)
    "fair": "#9a9a9a",         # Fair: rated 6
    "good": GREEN,             # Good: 7 to 9 (#388557)
    "none": LINE,              # not rated
}
```

Ask Paul (or the user) whether the **report cards** should switch to `MAP_URGENCY_COLOR` too.
Map and cards should match. If he keeps the warm cards, keep the separate map palette and say
so in a comment.

Then in `ui/map_panel.py`, replace the hard-coded values with theme imports:

| In `ui/map_panel.py` | Now | Use |
|---|---|---|
| `URGENCY_STYLE[...][0]` (keep the meaning text and radius) | Tailwind red/orange/blue/light blue | `MAP_URGENCY_COLOR[...]` |
| `CONDITION_STYLE[...][0]` (keep the name and meaning text) | `#dc3c3d`, `#fbb315`, `#8d99a6`, `#0aac23`, `#cbd5e1` | `CONDITION_COLOR[...]` |
| `PAGE_BG` (the colour of the mask outside MA) | `[255, 255, 255, 255]` | must equal `.stApp` background (white now). If the background changes, this must change too, or a box shows around the state |
| `DATASET_SLATE` (bridges without findings) | `#475569` | `GREY` `#707070` |
| `CONTEXT_GREY` (statewide dots) | `[148, 163, 184]` | RGB of `LINE`-ish `#b9b9b9` (keep it faint) |
| `DARK` (conflict rings, queue outline) | `[17, 24, 39]` | RGB of `INK` `#141414` |
| `ma_outline` `get_color` and the other-district `line_c` | `[100, 116, 139, 200]` | RGB of `GREY` |
| `TOOLTIP` html and style, `_chip`, `legend_html` text colours | `#111827`, `#5b6472`, `#e3e6eb` | `INK`, `MUTED`, `LINE` |
| `TOOLTIP` footer (SIMULATED label) | `#b45309` | `LABEL_COLOR["SIMULATED"]` |
| `legend_html` chips | `#f9a8a8`, `#64748b`, `#cbd5e1` | lighter `RED_LIGHTEST`-ish, `GREY`, `LINE` |

pydeck takes `[r, g, b, a]` lists, not hex. Use the existing `_rgba(hex, alpha)` helper.
If a colour's *meaning* changes (for example "amber" becoming yellow), also update the words in
`EXPLAINER` and the legend notes.

## Gotchas (each one has bitten us)

- **pydeck turns every plain string into JavaScript.** `radius_units="pixels"` became
  `"@@=pixels"`, and one dot covered the whole map in solid colour. Pass literal strings as
  `pdk.types.String(...)` (already done: `PIXELS`). Strings like `get_radius="radius_f"` are
  meant to be expressions.
- **Streamlit HTML-escapes every `{field}` in the tooltip.** Fields must hold plain text: no
  `<b>` and no `esc()`, or the card shows `&amp;amp;` and literal tags. Put formatting in the
  `TOOLTIP["html"]` template. Every hoverable point must have every field in the template;
  a test checks this.
- **Clicks only open reports from the `cases` layer** (`event.selection["objects"]["cases"]`).
  Keep that layer id. Other-district dots are hover-only on purpose: the review screen only
  opens reports from the current district.
- **The selection key includes `list_ver`** (Option B), so coming back from a report doesn't
  reopen it. Keep `key=f"bridge_map_{view}_{list_ver}"`.
- **The map relies on** `ui.state.DISTRICTS`, `build`, `preview_store`, `open_report` and `Case`,
  and on `triage.explain._clean_place`. If you rename any of them, update `ui/map_panel.py`.
- **The basemap is Carto's light map and needs internet.** If it's blocked, the dots and the
  state outline still show; only the streets disappear.

## Done when

- The user and Paul have picked Option A or B, and the Map tab shows the result.
- `pytest -q` passes.
- The Map tab shows only Massachusetts, in Mayflower colours, in both views.
- Urgency colours are easy to tell apart and match the report cards (or the difference is a
  documented decision).
- Hover cards read cleanly, with no `&amp;` and no `{field}`.
- A click opens the report.
- No hard-coded colour is left in the map code except through `ui/theme.py`.
