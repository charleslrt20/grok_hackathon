# Demo script (3 minutes)

Runs on Charles's laptop. Audience: MassDOT and town bridge staff judging the Bridges track.

## Before going on stage (by 2:45 PM)

```bash
git pull
source .venv/bin/activate
python -m triage.cli extract      # Grok reads every report; cached, so a re-run is instant
python -m triage.cli eval         # prints the accuracy totals used at the end of the demo
python -m triage.cli run          # checks (incl. the new flood check), drafts, ranking -> saved run
streamlit run dashboard.py
```

- **Re-run `triage.cli run` after pulling.** The flood flags only appear in a run made with the new code. A new run starts with no sign-offs.
- In the blue bar: **District = D6 Boston**, type an engineer name (required to sign off).
- Warm up Grok: one click of **Draft the memo with Grok** (More → Memo to the Director) and one of **Read a new report**, with `B-16-061_4RM_Boston_routine_2024-03-20_SCANNED.pdf` selected.
- Check that **D1 Western MA** shows the 🌊 chip on Buckland **B-28-004** (or Conway C-20-004 / Colrain C-18-036).
- Fill in the eval numbers below from `python -m triage.cli eval`.

## Script

**0:00–0:20 · The problem.** "A District 6 bridge engineer gets a pile of new inspection reports, has crews booked into February and can't do deck or joint work until April. They need to know what's urgent, what changed and what doesn't add up, with a source for every line."

**0:20–0:45 · Most urgent.** Cards of the reports to act on first, each with chips: conflicts, town bridge, flood. Point at the orange SIMULATED banner: these findings are synthetic. "Every finding is a draft work order: crew, earliest start, cost. Nothing is final until the engineer signs."

**0:45–1:30 · One bridge, B-16-117 (Bellevue St over MBTA).** It's the **2nd card** in D6. Click **Review this report**.
- Three conflicts, each citing both sources:
  1. The report rates the substructure 4, the national inventory says 6.
  2. It rated 6 just 49 days earlier, in the Oct 15, 2023 routine report.
  3. The FHWA coding guide (p. 73) says a Poor bridge should be inspected more often than every 24 months, but the report keeps 24.
- Step 1: the pier quote highlighted on page 1 of the report.
- Draft: contractor work (D6-CONTRACTOR) from **Mar 1, 2027**, flagged "**ASAP but no capacity for 12 weeks**".
- Cost **$1,156 to $2,083**: 45 SF at 3 in depth = 0.42 CY at item 909.5 unit prices from the 2026 Deerfield MassDOT bid tabulation. Material only.
- **Approve** it. Then reject another item with a reason.

**1:30–1:50 · Beyond the reports: floods.** Switch district to **D1 Western MA**, open **B-28-004 Buckland**. "NOAA recorded a flash flood in Franklin County on Jul 29, 2026, after this bridge's last inspection, and its scour code says the foundations need protecting. No report says that: we joined public storm data with the inventory." Two sources: the NOAA event ID and the NBI row.

**1:50–2:20 · Read a new report (More menu).** "This one is a scan: no text at all." Press **Run live**. Grok vision reads the page images, extracts the findings, checks every quote and drafts work orders in about **8 seconds**. The green banner says "matched **5 of 5** findings of the original text report".

**2:20–2:45 · The paperwork after triage (More menu).**
- **Memo to the Director:** one click, Grok writes a cited one-page memo from the approved work orders, plus the decisions needed (contractor funding, crew priority). Editable, downloadable.
- **Letters to towns:** pick a town bridge (e.g. C-15-003 Clarksburg). The app checks the Municipal Small Bridge Program (town-owned, span 10–20 ft, Poor or posted) and Grok drafts the letter to the town's DPW. "This one's span is 27 ft, so the letter tells the town it isn't eligible, which saves them an application."

**2:45–3:00 · Why it's adoptable.** "On all the reports, Grok matched **X of Y** findings (eval). It runs on one laptop: state is plain files on this machine, and only report text and page images go to Grok. Every model call, check and sign-off is logged, every draft waits for the engineer, and nothing is sent without them."

## Next steps panel (dashboard.py), about 40 seconds, use instead of or after Sign-off

Open B-16-117 (Most urgent, 2nd card). Under the report page on the right is **Next steps**. It only offers the actions that fit the finding. The facts show at once with sources; Grok writes the wording only when you click, and the result is cached until the records or the sign-off change. Nothing is sent: drafts are editable and copyable.

1. **Find a way forward** (shown only for blocked urgent work): what's blocking it (no capacity for 12 weeks, from the crew calendar), what we can do next (ask District 1 about capacity, check the open work order), then **Draft the request**.
2. **Ask the inspector** (shown only when the report has a conflict): both values side by side with sources, then **Draft the email**. It never says which record is right and has no email address.
3. **What am I missing?**: Ready to hand over, Needs information, or Needs engineer review, with every check listed. Approve the finding and watch the status update. Cost never blocks.
4. **Bridge story**: the Oct 15 routine report, then the Dec 3 special, with the substructure change marked as a *recorded* change, plus work orders and open questions.
5. **Prepare my call**: who to call (a role, never an invented name), the answer needed, three questions, and the pages to have ready.
6. **More → Do these together**: jobs for the same crew within a few km (straight-line, not road), with a start that delays no urgent job. Approved and draft jobs are labelled. Suggestions only.

If Grok is down, each action shows a template draft built from the same records, with a **Try Grok again** button.

## If something breaks

- **Grok or Wi-Fi down:** the queue, B-16-117 and the flood flag come from the saved run and need no network. The memo and letters fall back to templates (the page says so). Skip Read a new report and go straight to the eval number.
- **No saved run:** `python -m triage.cli run --offline` (no Grok, about 2 seconds).
- **B-16-117 hard to find:** type `B-16-117` in the search box, or open **All reports**. If the ranking changed, sort by Bridge.
- **No 🌊 chip:** the saved run predates the flood check. Re-run `python -m triage.cli run`.
- **Ask Grok** (bottom-right bubble) can explain one bridge's flags if a judge asks, e.g. "Why is B-28-004 flagged?" (it looks up one bridge at a time, so don't ask it to list every flooded bridge).
