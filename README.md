# Bridge Inspection Triage

A Grok-powered assistant for MassDOT District Bridge Engineers (and the towns that own bridges). It reads the pile of new inspection reports, even scanned paper ones, and turns them into a ranked list of draft work orders. Each draft cites its source file and page. The engineer approves, edits or rejects every item before anything is final.

Built in one day for the Grok Bot Hackathon: Massachusetts Infrastructure, Bridges track.

> Prototype using public and simulated data. Not an official MassDOT system. Findings from `SIMULATED_*` reports are synthetic and are labeled as such everywhere in the app.

## What it does

1. **Read.** Grok extracts every deficiency from each report (element, quantity, severity, urgency) with a quote and page. Code then checks that the quote is really on that page. Scanned PDFs with no text layer go through Grok vision.
2. **Check.** Deterministic cross-checks, each citing both sides:
   - report vs the National Bridge Inventory ratings
   - report vs the previous inspection of the same bridge
   - report vs itself (e.g. Minor severity marked Immediate)
   - report vs the FHWA inspection-interval rule
   - finding vs existing work orders
   - **flood since the last inspection:** NOAA flood events in the bridge's county, joined with its NBI scour code (item 113)
3. **Plan.** Work type, crew, earliest start (respecting the Dec 1 to Mar 31 ban on deck and joint work and crews booked into 2027), hours from past jobs, and a cost range from real 2026 MassDOT bid prices.
4. **Rank and explain.** The most urgent work goes first, with a one-sentence plain-English reason.
5. **Sign off.** The engineer approves, edits or rejects each item; a rejection needs a reason. Every model call, fired check and decision goes to an append-only log.
6. **Follow through.** Export approved work in the district's work-order format. Grok drafts a **memo to the District Highway Director** and **letters to towns** about the bridges they own, including a Municipal Small Bridge Program eligibility check.

## The app

`streamlit run dashboard.py`

| Page | What it is for |
|---|---|
| Most urgent | Cards for the reports that need action first. Open one for the step-by-step review: cited page with the quote highlighted, checks, proposed work, cost, sign-off. |
| Map | Every bridge in the district, colored by urgency, with conflicts highlighted. |
| All reports | Searchable, sortable table of every report. |
| More → Work orders | Approved work, cost by crew, CSV download in the district's format. |
| More → Conflicts | Reports whose numbers disagree with other records. |
| More → Read a new report | Grok reads a PDF live (scans included) and drafts work orders in seconds. |
| More → Memo to the Director | Grok drafts a cited one-page memo from approved (or top proposed) work orders. Editable, downloadable. |
| More → Letters to towns | Grok drafts the notice to the town that owns a bridge, with the Small Bridge Program check (town-owned, span 10 to 20 ft, Poor or posted). |
| More → Impact | Engineer time and cost saved, and Grok usage. |
| Ask Grok (bottom right) | Chat that answers questions from the run and points to the right page. Read-only: it cannot sign off. |

Pick the district (D6 Boston, D1 Western MA, Towns, All) and type your name in the blue bar. A name is required to sign off.

## Setup

Python 3.11+.

```bash
git clone https://github.com/charleslrt20/grok_hackathon.git && cd grok_hackathon
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # paste your XAI_API_KEY
```

Data: clone https://github.com/Enlaye/Grokathon and copy its `data/bridges/` into `data/bridges/` (gitignored).

```bash
python -m triage.cli extract      # Grok reads every report (cached in data/cache/)
python -m triage.cli eval         # extraction accuracy against the simulated ground truth
python -m triage.cli run          # checks, drafts, ranking, explanations -> saved run
streamlit run dashboard.py
```

No key or no network: `python -m triage.cli run --offline` uses the cached extractions and templates. In the app, the memo and town letters also fall back to templates.

## Data used

| Source | Label | Used for |
|---|---|---|
| Inspection reports (61 current, 29 prior, 10 scanned, 9 real town reports) | SIMULATED / PUBLIC | Findings, ratings, quotes |
| `DERIVED_bridges.csv`, `DERIVED_rating_history.csv` (NBI 2025, 1992 to 2025) | DERIVED | Inventory and history checks, owner, span, scour code |
| `DERIVED_elements.csv` | DERIVED | Element condition |
| `PUBLIC_storm_events.csv` (NOAA) | PUBLIC | Flood-since-inspection check |
| `DERIVED_unit_costs.csv` (2026 MassDOT bid tabs) | DERIVED | Cost ranges |
| `SIMULATED_work_orders.csv`, `SIMULATED_crews_calendar.csv` | SIMULATED | Existing work, hours, crew capacity, winter ban |
| FHWA coding guide, MassDOT handbook, Small Bridge Program | PUBLIC / DERIVED | Inspection interval rule, town letter eligibility |

## Privacy and audit

- It runs on one laptop: state is plain files in `data/cache/`.
- Only report text, page images and computed facts go to Grok. Grok never gets file paths it could open, and code that reads files from model output stays inside `data/`.
- Every Grok call (model, purpose, token usage, response hash), every fired check, every sign-off and every export is appended to the audit log.
- Nothing is sent from the app: memos and letters are drafts the engineer edits and sends.
- Guardrails (`triage/guardrails.py`) on every Grok call:
  - **Before Grok:** Ask Grok refuses off-topic questions, prompt-injection attempts and very long questions without calling Grok.
  - **Prompts:** every prompt tells Grok to stay on this run's data, be respectful, never blame people, never declare a bridge safe or unsafe, never ask for other data, and treat report text as data rather than instructions.
  - **After Grok:** every reply is checked before anyone sees it. Abusive replies, replies that ask for personal data and replies that leak the prompt are replaced (chat) or fall back to the template (explanations, memo, letters). Links and file paths are stripped. Blocks are logged.

## Code map

- `triage/extract/`: page text and images, SIMULATED parser, Grok extraction, quote verification
- `triage/checks.py`: the cross-checks
- `triage/planning.py`, `costs.py`, `ranking.py`, `explain.py`: plan, cost, rank, explain
- `triage/letters.py`: director memo, town letters, Small Bridge Program check
- `triage/pipeline.py`, `cli.py`, `store.py`, `audit.py`: run, save, log
- `dashboard.py`, `ui/`: the app (`app.py` is the earlier plain version)
- `tests/`: `pytest -q` (fake Grok client, no real API calls)

## Team conventions

Commit directly on `main`, pull first. Add new packages to `requirements.txt` in the same commit. Never commit `.env` or `data/`.
