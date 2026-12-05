# Demo script (3 minutes)

Runs on Charles's laptop. Audience: MassDOT and town bridge staff judging the Bridges track.

## Before going on stage (by 2:45 PM)

```bash
source .venv/bin/activate
python -m triage.cli extract      # Grok reads every report; cached, so a re-run is instant
python -m triage.cli eval         # prints the accuracy totals used at the end of the demo
python -m triage.cli run          # checks, drafts, ranking, explanations -> saved run
streamlit run app.py
```

- In the app: sidebar **District = D6 Boston**, type an engineer name, and check that the **Run live** tab has `B-16-061_4RM_Boston_routine_2024-03-20_SCANNED.pdf` selected.
- Do one rehearsal click of **Run live** so the model connection is warm.
- Fill in the eval numbers below from `python -m triage.cli eval`.

## Script

**0:00–0:20 · The problem.** "A District 6 bridge engineer gets a pile of new inspection reports, has crews booked into February and can't do deck or joint work until April. They need to know what's urgent, what changed and what doesn't add up, with a source for every line."

**0:20–0:50 · The queue (Action queue tab).** Point at the metrics: Immediate, ASAP, conflicts, reports not to trust. "Every row is a draft work order: finding, crew, earliest start, cost. Nothing is final until the engineer signs." Point at the orange SIMULATED banner: these findings are synthetic.

**0:50–1:40 · One bridge, B-16-117 (Bellevue St over MBTA).** Click the **Piers** row from the Dec 3, 2023 special inspection.
- The quote is highlighted on page 1 of the report.
- Three conflicts, each citing two sources:
  1. The report rates the substructure 4, the national inventory says 6.
  2. It rated 6 just 49 days earlier, in the Oct 15, 2023 routine report.
  3. The FHWA coding guide (p. 73) says a Poor bridge should be inspected more often than every 24 months, but the report keeps 24.
- Draft: contractor work (D6-CONTRACTOR) from **Mar 1, 2027**, flagged "**ASAP but no capacity for 12 weeks**".
- Cost **$1,156 to $2,083**: 45 SF at 3 in depth = 0.42 CY at the item 909.5 unit prices from the 2026 Deerfield MassDOT bid tabulation. Material only.

**1:40–2:10 · Sign-off.** Approve one item. Reject another with a reason. Open **Audit and export**: every model call, fired check and decision is in an append-only log; download the work-order CSV.

**2:10–2:45 · Run live (Run live tab).** "This one is a scan: no text at all." Press **Run live**. Grok vision reads 5 page images, extracts the findings, checks every quote and drafts work orders in about **8 seconds**. The green banner says "matched **5 of 5** findings of the original text report".

**2:45–3:00 · Why it's adoptable.** "On all the reports, Grok matched **X of Y** findings (eval). It runs on one laptop: state is plain files on this machine, and only report text and page images go to Grok. Every call is logged, and every draft waits for the engineer."

## If something breaks

- **Grok or Wi-Fi down:** the queue and B-16-117 come from the saved run and need no network. Skip Run live and go straight to the eval number.
- **No saved run:** `python -m triage.cli run --offline` (no Grok, about 2 seconds).
- **B-16-117 hard to find:** it's the **2nd row** in D6 (ASAP, three conflicts). If the ranking changed, sort by Bridge.
