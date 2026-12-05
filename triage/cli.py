"""Command line: python -m triage.cli extract [--refresh] [--file PATH] | run [--offline] | eval [--refresh]

extract  runs Grok over every inspection report (cached in data/cache/), prints one line per file.
run      extracts (cached), checks, plans, ranks and explains, then saves the run for the app.
         --offline uses no Grok: cached extractions, the parser for SIMULATED text reports, templates.
eval     compares Grok's findings with the deterministic parser on the SIMULATED reports
         (scans against their text twin) and records the totals as an "eval" audit event.
"""

import argparse
import sys

from triage.grok import get_client
from triage.paths import safe_path
from triage.pipeline import evaluate, extract_all, report_files, run, run_summary
from triage.store import get_store


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "0/0"


def cmd_extract(args) -> int:
    files = [safe_path(args.file)] if args.file else report_files()
    reports = extract_all(get_client(), files, refresh=args.refresh)
    statuses = {s: sum(r.extraction_status == s for r in reports) for s in ("ok", "fallback", "failed")}
    findings = sum(len(r.findings) for r in reports)
    print(f"{len(reports)} reports, {findings} findings; status {statuses}")
    return 0 if statuses["failed"] == 0 else 1


def cmd_run(args) -> int:
    client = None if args.offline else get_client()
    reports = extract_all(client, report_files())
    result = run(client, reports, explain_top=args.explain_top)
    store = get_store()
    run_id = store.save_run(result)
    s = run_summary(result)
    print(f"store={store.name} run_id={run_id} reports={s['reports']} (queue {s['queue_reports']}) "
          f"findings={s['findings']} drafts={s['drafts']} conflicts={s['conflicts']} failed={s['failed_reports']}")
    for d in result.drafts[:10]:
        f = d.finding
        print(f"  {d.bdept or '?':9} {f.element[:22]:22} {f.severity or '-':8} {f.urgency or '-':10} "
              f"{d.crew or '-':14} {d.earliest_start or '-'}  {', '.join(d.rank_reasons)}")
    return 0


def cmd_eval(args) -> int:
    reports = extract_all(get_client(), report_files(), refresh=args.refresh)
    result = evaluate(reports)

    print(f"{'report':58} {'status':8} {'matched':>9} {'ratings':>7}")
    for row in result["rows"]:
        tag = " (scan)" if row["scan"] else ""
        print(f"{row['report_id'] + tag:58} {row['status']:8} "
              f"{row['matched']:>3}/{row['truth']:<3} got {row['got']:<3} {row['ratings_ok']}/{row['ratings_total']}")

    for name in ("text", "scans"):
        s = result[name]
        print(f"\n{name.upper()}: Grok extracted {s['grok_ok']}/{s['reports']} reports; "
              f"findings matched {_pct(s['matched'], s['truth'])}, Grok returned {s['got']}; "
              f"NBI ratings matched {_pct(s['ratings_ok'], s['ratings_total'])}")
    q, p = result["quotes"], result["public"]
    print(f"QUOTES: verified on the cited page {_pct(q['verified'], q['total'])}")
    print(f"PUBLIC: {p['reports']} real reports, {p['findings']} findings, {p['failed']} failed (no ground truth)")

    get_store().log_event("eval", {k: v for k, v in result.items() if k != "rows"})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m triage.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="extract findings from every report (cached)")
    p.add_argument("--refresh", action="store_true", help="ignore the cache and call Grok again")
    p.add_argument("--file", help="one PDF, relative to data/ or absolute (must be inside data/)")
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("run", help="full run, saved to the store for the app")
    p.add_argument("--offline", action="store_true", help="no Grok calls at all")
    p.add_argument("--explain-top", type=int, default=30, help="how many top items Grok explains")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("eval", help="Grok vs the deterministic parser on SIMULATED reports")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=cmd_eval)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
