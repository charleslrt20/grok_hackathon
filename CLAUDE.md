# CLAUDE.md

One-day hackathon project (Grok Bot Hackathon: Massachusetts Infrastructure). Four people work on it in parallel. Favor small, working increments over polish.

## What it is

**Track: Bridges.** A Grok-powered agent for MassDOT and MA towns. Their problem: bridge inspection reports pile up faster than engineers can act on them. The demo audience is the real owners (state and municipal staff), so outputs must be accurate, cite their source file and page, and be readable by non-specialists. A human (the engineer) signs off before anything is final.

**Primary user: the MassDOT District Bridge Engineer** (District 6 Boston or District 1 Western MA). They have a backlog of new inspection reports, a few crews booked weeks ahead, and a winter ban on deck and joint work until Mar 31. The core job is to turn the pile of reports into a cited action list they approve, showing what's urgent, what changed since the last cycle, and what conflicts with other records. Towns are a secondary audience.

Event rules and schedule: https://github.com/Enlaye/Grokathon. Hacking stops at 3:00 PM ET on Dec 5, 2026, then a 3-minute demo.

Judging:

| Criterion | Weight | What judges look for |
|---|---|---|
| Owner impact | 30% | A state or town team would use it next month; it saves staff time or money |
| Works on the data | 25% | Runs live on the provided files, not a mock-up |
| Creativity and execution | 25% | Combines sources, goes beyond the data provided, and works |
| Adoptable in government | 20% | Human sign-off, auditability, data privacy, fits how public owners buy |

## Data

Get it once: clone https://github.com/Enlaye/Grokathon and copy its `data/bridges/` into this repo's `data/bridges/`.

- Start with `data/bridges/README.md` (files, join keys, quirks) and `data/bridges/DATA_DICTIONARY.md` (every column).
- 200 real bridges from the 2025 National Bridge Inventory: 140 Greater Boston, 60 Western MA. Everything is also in `data/bridges/bridges.sqlite`.
- Join key: `STRUCTURE_NUMBER_008` (e.g. `A130250FJMUNNBI`). Reports print it as BR. DEPT. NO. `A-13-025` (characters 1-6) + BIN `0FJ` (characters 7-9). In `DERIVED_rating_history.csv`, join on `CURRENT_STRUCTURE_NUMBER_008`.
- File prefixes: `PUBLIC_*` real data, `DERIVED_*` built from public sources by the organizers, `SIMULATED_*` synthetic. Simulated findings are not real bridge conditions; say so wherever the UI shows them.
- `docs/SIMULATED_scanned/` holds 10 image-only PDFs with no text layer: `pymupdf` text extraction returns nothing, so they need OCR or Grok's image input.

### Data facts that shape the design

- 133 of 200 bridges are MassDOT-owned, 47 are town or city.
- Work orders and crews exist only for MassDOT Districts 1 and 6, with one contractor per district for structural and scour work.
- Crew winter ban: no deck concrete or joint work Dec 1 to Mar 31. Crews are booked into Jan or Feb 2027.
- Reports contain planted conflicts. For example, B-16-117's special inspection says its pier finding is "not consistent with routine report rating." 29 bridges have prior-cycle reports to compare against.
- Each deficiency in a report carries a severity (Minor to Critical) and an urgency (Immediate, ASAP, Prioritize, Schedule).

## Stack

- Python 3.11+, dependencies in `requirements.txt`, installed into `.venv`
- Grok via the `openai` SDK with `base_url="https://api.x.ai/v1"`. Key in `XAI_API_KEY`, model in `GROK_MODEL` (both in `.env`).
- Streamlit for the demo UI
- PDFs via `pymupdf`, tables via `pandas` (+ `openpyxl` for xlsx)

## Commands

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

## Conventions

- Add any new package to `requirements.txt` in the same commit.
- Datasets live in `data/` (only `data/bridges/` is used). Code that reads files from model tool calls must stay inside `data/` (resolve the path and check it).
- Tests must not call the real Grok API. Use a fake client.
- `data/` and `.env` are gitignored. Never commit datasets or keys.
- Git: feature branches named `<name>/<feature>`, PRs into `main`. Don't push to `main` directly.
