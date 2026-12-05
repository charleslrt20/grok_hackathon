# CLAUDE.md

One-day hackathon project (Grok Bot Hackathon: Massachusetts Infrastructure). Four people work on it in parallel. Favor small, working increments over polish.

## What it is

Grok-powered agents for public owners of MA school buildings and bridges: read inspection report PDFs, rank capital projects from spreadsheets, draft paperwork, flag stalled projects. The demo audience is the real owners (municipal and state staff), so outputs must be accurate, cite their source file and page, and be readable by non-specialists. The project idea isn't chosen yet. Datasets are provided at the event.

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
- Datasets live in `data/`. Code that reads files from model tool calls must stay inside `data/` (resolve the path and check it).
- Tests must not call the real Grok API. Use a fake client.
- `data/` and `.env` are gitignored. Never commit datasets or keys.
- Git: feature branches named `<name>/<feature>`, PRs into `main`. Don't push to `main` directly.
