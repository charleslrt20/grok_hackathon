# Massachusetts bridges map

An interactive map of the 200 hackathon bridges with five views, a detail panel per bridge, and an **Ask Grok** box that answers from the same data.

| View | Shows |
|---|---|
| **Condition** | Good / Fair / rated 5 (one step from Poor) / Poor, plus closed ✕, posted P, shored S, temporary T |
| **Inspections** | Next inspection due: overdue > 12 months, overdue, due within 6 months, on schedule; FC = fracture-critical |
| **Work backlog** | Open work-order hours; ⚠ open emergency, ❄ deferred for winter (SIMULATED data) |
| **Who acts** | Owner: MassDOT, town, city, DCR / other state agency |
| **History** | Condition in any year 1997-2025 (slider and Play), chronic-Poor and brought-back lists |

**v2: all Massachusetts bridges.** Under the 200 hackathon bridges, the other 5,111 MA bridges from the statewide 2025 NBI (`data/bridges/stretch/PUBLIC_nbi_massachusetts_full_2025.txt`) are drawn as small faint dots. They are colored by condition in the Condition view and by owner in the Who acts view, and gray elsewhere. Clicking one shows its NBI record only, with no history, work orders or reports. Turn them off with the **All MA bridges** checkbox. Grok gets the statewide totals (by county and owner), not the 5,111 rows.

Click a bridge for its ratings, a 1997-2025 rating chart, inspection dates, open work orders, worst elements, cost estimate, constraints, and links to its inspection reports.

## Run it

From the repo root:

```
python map/server.py
```

Then open http://localhost:8000. The server uses only Python's standard library, so there's nothing to install.

- **Ask Grok** needs an xAI API key in a `.env` file at the repo root (one line: `XAI_API_KEY=xai-...`). Each teammate uses their own key. `.env` is in `.gitignore`: **never commit it.** Optionally add `XAI_MODEL=grok-4.7` to choose another model.
- The key stays on your machine. The browser only talks to `server.py`, which calls the xAI API. The server refuses to serve `.env` or any hidden file, and it only listens on localhost.
- Without the server you can still open `map/index.html` directly. The map works, but Ask Grok shows as offline.

## Update the data

The map reads `map/data/bridge_status.json` and `map/data/ma_background.json` (plus `.js` copies of both, for opening from disk). Rebuild it whenever the source data changes:

```
python scripts/build_map_data.py        # needs pandas + numpy
```

An open map re-reads the file every 5 minutes, so changes show up without reloading. This file is the single place where updates land, for example when the Grok agent ingests a new inspection report and an engineer approves the changes.

## Shareable links

Open a view directly: `#lens=work`, `#lens=history&year=2005`, `#bridge=A130200FMMUNNBI` (Apple Valley Rd, Ashfield), `#zoom=boston`. Combine with `&`.

## Data labels

PUBLIC = real published data, DERIVED = built from public sources (FHWA NBI), SIMULATED = synthetic stand-ins (work orders, crews, most inspection reports). The map labels each section. Inspection dates come from the 2025 federal snapshot unless a newer report is in the repo, so "overdue" means "check the owner's log".

Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors. Map library: Leaflet (loaded from unpkg.com).
