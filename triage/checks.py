"""Workstream B: the deterministic cross-checks. Every check returns list[Flag].

Pure functions over the Task 0 models and the CSV loaders in triage.data. A `conflict`
always cites both sides. No Grok, no store writes: the pipeline logs fired flags.
"""

import re
from datetime import date

import pandas as pd

from triage.config import SEVERITY_RANK, URGENCY_RANK
from triage.data import (
    bdept_bin_to_prefix,
    bridge_by_prefix,
    load_bridges,
    load_storms,
    load_work_orders,
    nbi_ratings,
    rating_int,
)
from triage.extract.pages import page_texts
from triage.extract.simparse import parse_filename
from triage.models import Citation, Finding, Flag, Report

BRIDGES_FILE = "bridges/DERIVED_bridges.csv"
HISTORY_FILE = "bridges/DERIVED_rating_history.csv"
WORK_ORDERS_FILE = "bridges/SIMULATED_work_orders.csv"
STORMS_FILE = "bridges/PUBLIC_storm_events.csv"
FLOOD_TYPES = ("Flood", "Flash Flood")
SCOUR_ACTION = {"0", "1", "2", "3", "4", "U"}  # NBI item 113: 3 or lower is scour critical, 4 needs action
CODING_GUIDE_FILE = "bridges/rules/PUBLIC_massdot_inspection_handbook/fhwa_nbi_coding_guide_1995.pdf"
CODING_GUIDE_PAGE = 73
CODING_GUIDE_QUOTE = (
    "For posted, understrength bridges, this interval should be substantially less "
    "than the 24-month standard."
)

ITEM_NAMES = {
    "58": "Deck",
    "59": "Superstructure",
    "60": "Substructure",
    "61": "Channel",
    "62": "Culvert",
}
ITEM_COMPONENT = {"58": "DECK", "59": "SUPER", "60": "SUB", "61": "CHANNEL", "62": "CULVERT"}
INVENTORY_ITEMS = ("58", "59", "60", "62")  # items compared with NBI and used for "Poor"
PRIOR_ITEMS = ("58", "59", "60", "61", "62")
POOR = 4  # NBI rating <= 4 is Poor
ACTIVE_WO_STATUSES = {"Open", "Scheduled", "Deferred - winter"}


# ---------- helpers ----------


def _norm(s: str | None) -> str:
    return " ".join(str(s or "").replace("_", " ").split()).upper()


def _fmt(d: date | None) -> str:
    return f"{d:%b} {d.day}, {d.year}" if d else "an unknown date"


def _poor(v: int | None) -> bool:
    return v is not None and v <= POOR


def _report_cite(r: Report, quote: str = "", page: int | None = None) -> Citation:
    """The report itself (header page by default), as a source."""
    h = r.header_citation
    return Citation(
        file=h.file or r.file,
        label=h.label,
        page=page if page is not None else h.page,
        quote=quote,
        verified=None,
    )


def _nbi_bridge(r: Report) -> pd.Series | None:
    if not r.br_dept_no or not r.bin:
        return None
    return bridge_by_prefix(bdept_bin_to_prefix(r.br_dept_no, r.bin))


def _wo_cite(wo_id: str) -> Citation:
    return Citation(file=WORK_ORDERS_FILE, label="SIMULATED", row=f"WORK_ORDER_ID={wo_id}")


def _recommendation_page(r: Report) -> int | None:
    """1-based page of the report that states the inspection frequency, if it can be read."""
    try:
        texts = page_texts(r.file)
    except Exception:  # noqa: BLE001 - missing/unreadable file: cite the report without a page
        return None
    for i, text in enumerate(texts, start=1):
        if re.search(r"frequency", " ".join(text.split()), re.IGNORECASE):
            return i
    return None


# ---------- B1: identity and inventory ----------


def check_identity(r: Report) -> list[Flag]:
    flags: list[Flag] = []

    def add(level, msg, sources):
        flags.append(Flag(check="identity", level=level, message=msg, report_id=r.report_id, sources=sources))

    if not r.br_dept_no or not r.bin:
        add(
            "warning",
            "The report does not give both a BR. DEPT. NO. and a BIN, so it cannot be matched to the inventory.",
            [_report_cite(r)],
        )
        return flags

    prefix = bdept_bin_to_prefix(r.br_dept_no, r.bin)
    bridge = bridge_by_prefix(prefix)
    if bridge is None:
        add(
            "conflict",
            f"Bridge number not in inventory: {r.br_dept_no} BIN {r.bin} matches no bridge in the NBI file.",
            [
                _report_cite(r, quote=f"{r.br_dept_no} {r.bin}"),
                Citation(file=BRIDGES_FILE, label="DERIVED", row=f"STRUCTURE_NUMBER_008={prefix}*"),
            ],
        )
    else:
        sn = str(bridge["STRUCTURE_NUMBER_008"])
        nbi_cite = Citation(file=BRIDGES_FILE, label="DERIVED", row=f"STRUCTURE_NUMBER_008={sn}")
        printed = re.sub(r"[\s-]", "", r.structure_number_printed or "").upper()  # "A13020-0FM-MUN-NBI" is A130200FMMUNNBI
        if printed and printed != sn.upper():
            add(
                "conflict",
                f"Structure number printed on the report ({r.structure_number_printed}) "
                f"does not match the inventory ({sn}).",
                [_report_cite(r, quote=r.structure_number_printed or ""), nbi_cite],
            )
        nbi_town = bridge.get("TOWN")
        if r.town and isinstance(nbi_town, str) and _norm(r.town) != _norm(nbi_town):
            add(
                "warning",
                f"Town on the report ({r.town}) differs from the inventory town ({nbi_town}).",
                [_report_cite(r, quote=r.town), nbi_cite],
            )

    try:
        f_bdept, f_bin, *_ = parse_filename(r.report_id.removesuffix("_SCANNED"))
    except ValueError:
        return flags  # not a SIMULATED-style file name (e.g. PUBLIC reports): nothing to compare
    if f_bdept.upper() != r.br_dept_no.upper() or f_bin.upper() != r.bin.upper():
        add(
            "warning",
            f"File name says {f_bdept} BIN {f_bin} but the report header says {r.br_dept_no} BIN {r.bin}.",
            [_report_cite(r, quote=f"{r.br_dept_no} {r.bin}")],
        )
    return flags


def check_inventory(r: Report) -> list[Flag]:
    if r.inspection_date is None:
        return []
    bridge = _nbi_bridge(r)
    if bridge is None:
        return []
    found = nbi_ratings(str(bridge["STRUCTURE_NUMBER_008"]), r.inspection_date.year)
    if found is None:
        return []
    nbi, year_used = found
    flags: list[Flag] = []
    for item in INVENTORY_ITEMS:
        rep, inv = r.ratings.get(item), nbi.get(item)
        if rep is None or inv is None:
            continue
        if abs(rep - inv) >= 2 or (_poor(rep) != _poor(inv)):
            name = ITEM_NAMES[item]
            flags.append(
                Flag(
                    check="inventory",
                    level="conflict",
                    message=(
                        f"{name} (item {item}) is rated {rep} in the inspection report "
                        f"but {inv} in the NBI inventory ({year_used})."
                    ),
                    report_id=r.report_id,
                    sources=[
                        _report_cite(r, quote=f"{name.upper()} {rep}"),
                        Citation(file=HISTORY_FILE, label="DERIVED", row=f"NBI_YEAR={year_used}"),
                    ],
                )
            )
    return flags


# ---------- B2: self, rules, quotes ----------


def check_self(r: Report) -> list[Flag]:
    flags: list[Flag] = []
    for f in r.findings:
        if f.severity is None or f.urgency is None:
            continue
        if abs(SEVERITY_RANK[f.severity] - URGENCY_RANK[f.urgency]) >= 2:
            flags.append(
                Flag(
                    check="self",
                    level="warning",
                    message=f"{f.severity} severity but {f.urgency} urgency on {f.element}: check the report.",
                    report_id=r.report_id,
                    finding_id=f.finding_id,
                    sources=[f.citation],
                )
            )
    for item in PRIOR_ITEMS:
        rating = r.ratings.get(item)
        if not _poor(rating):
            continue
        comp = ITEM_COMPONENT[item]
        serious = [
            f for f in r.findings
            if f.component == comp and f.severity is not None and SEVERITY_RANK[f.severity] > 1
        ]
        if not serious:
            flags.append(
                Flag(
                    check="self",
                    level="warning",
                    message=(
                        f"{ITEM_NAMES[item]} is rated {rating} (Poor) but the report lists "
                        f"no {ITEM_NAMES[item].lower()} finding above Minor."
                    ),
                    report_id=r.report_id,
                    sources=[_report_cite(r, quote=f"{ITEM_NAMES[item].upper()} {rating}")],
                )
            )
    return flags


def _poor_bridge_frequency_info() -> tuple[int, int]:
    """(Poor bridges inspected every 12 months or less, all Poor bridges) in the inventory."""
    b = load_bridges()
    cols = ["DECK_COND_058", "SUPERSTRUCTURE_COND_059", "SUBSTRUCTURE_COND_060", "CULVERT_COND_062"]
    poor = b[b[cols].apply(lambda row: any(_poor(rating_int(v)) for v in row), axis=1)]
    freq = pd.to_numeric(poor["INSPECT_FREQ_MONTHS_091"], errors="coerce")
    return int((freq <= 12).sum()), len(poor)


def check_rules(r: Report) -> list[Flag]:
    if r.recommended_freq_months is None or r.recommended_freq_months < 24:
        return []
    poor_items = [i for i in INVENTORY_ITEMS if _poor(r.ratings.get(i))]
    if not poor_items:
        return []
    names = ", ".join(f"{ITEM_NAMES[i].lower()} {r.ratings[i]}" for i in poor_items)
    flags = [
        Flag(
            check="rules",
            level="conflict",
            message=(
                f"Report keeps a {r.recommended_freq_months}-month inspection interval although it rates "
                f"{names} (Poor); the FHWA coding guide says this interval should be substantially less."
            ),
            report_id=r.report_id,
            sources=[
                _report_cite(
                    r,
                    quote=f"current frequency of {r.recommended_freq_months} months",
                    page=_recommendation_page(r),
                ),
                Citation(
                    file=CODING_GUIDE_FILE,
                    label="PUBLIC",
                    page=CODING_GUIDE_PAGE,
                    quote=CODING_GUIDE_QUOTE,
                ),
            ],
        )
    ]
    short, total = _poor_bridge_frequency_info()
    flags.append(
        Flag(
            check="rules",
            level="info",
            message=f"For context: {short} of {total} Poor bridges in the inventory are inspected every 12 months or less.",
            report_id=r.report_id,
            sources=[Citation(file=BRIDGES_FILE, label="DERIVED", row="INSPECT_FREQ_MONTHS_091<=12")],
        )
    )
    return flags


def check_quotes(r: Report) -> list[Flag]:
    return [
        Flag(
            check="quote",
            level="warning",
            message="Quote not found on the cited page: check the finding against the report.",
            report_id=r.report_id,
            finding_id=f.finding_id,
            sources=[f.citation],
        )
        for f in r.findings
        if f.citation.verified is False
    ]


# ---------- B3: previous report ----------


def find_previous(r: Report, all_reports: list[Report]) -> Report | None:
    if not r.br_dept_no or not r.bin or r.inspection_date is None:
        return None
    key = (r.br_dept_no.upper(), r.bin.upper())
    earlier = [
        p for p in all_reports
        if p.report_id != r.report_id
        and p.br_dept_no and p.bin and p.inspection_date is not None
        and (p.br_dept_no.upper(), p.bin.upper()) == key
        and p.inspection_date < r.inspection_date
    ]
    return max(earlier, key=lambda p: p.inspection_date) if earlier else None


def _closed_work_between(r: Report, start: date, end: date) -> bool:
    wo = load_work_orders()
    bridge = _nbi_bridge(r)
    if bridge is not None:
        on = wo[wo["STRUCTURE_NUMBER_008"] == str(bridge["STRUCTURE_NUMBER_008"])]
    else:
        on = wo[wo["BDEPT"].astype(str).str.upper() == (r.br_dept_no or "").upper()]
    closed = on[(on["STATUS"] == "Closed") & on["DATE_CLOSED"].notna()]
    d = closed["DATE_CLOSED"].dt.date
    return bool(((d >= start) & (d <= end)).any())


def check_prior(r: Report, prev: Report | None) -> list[Flag]:
    if prev is None or r.inspection_date is None or prev.inspection_date is None:
        return []
    days = (r.inspection_date - prev.inspection_date).days
    since = _fmt(prev.inspection_date)
    flags: list[Flag] = []

    def add(level, msg, sources, finding_id=None):
        flags.append(
            Flag(check="prior", level=level, message=msg, report_id=r.report_id,
                 finding_id=finding_id, sources=sources)
        )

    for item in PRIOR_ITEMS:
        now, before = r.ratings.get(item), prev.ratings.get(item)
        if now is None or before is None or before - now < 1:
            continue
        drop = before - now
        name = ITEM_NAMES[item]
        sources = [_report_cite(r, quote=f"{name.upper()} {now}"), _report_cite(prev, quote=f"{name.upper()} {before}")]
        if drop >= 2 and days <= 180:
            add("conflict", f"{name} (item {item}) dropped from {before} to {now} in {days} days (previous report {since}).", sources)
        else:
            add("info", f"{name} (item {item}) dropped from {before} to {now} since the {since} report.", sources)

    def key(f: Finding) -> tuple[str, str]:
        return (f.component, f.element.strip().lower())

    prev_by_key: dict[tuple[str, str], list[Finding]] = {}
    for f in prev.findings:
        prev_by_key.setdefault(key(f), []).append(f)
    current_keys = {key(f) for f in r.findings}

    for f in r.findings:
        matches = prev_by_key.get(key(f))
        if not matches:
            add("info", f"{f.element} ({f.component}): new since {since}.", [f.citation], f.finding_id)
            continue
        ranked = [m for m in matches if m.severity is not None]
        if f.severity is None or not ranked:
            continue
        worst = max(ranked, key=lambda m: SEVERITY_RANK[m.severity])
        if SEVERITY_RANK[f.severity] > SEVERITY_RANK[worst.severity]:
            add(
                "warning",
                f"{f.element} ({f.component}): worse since {since}, {worst.severity} then, {f.severity} now.",
                [f.citation, worst.citation],
                f.finding_id,
            )

    # A special inspection only looks at selected elements, so a finding it does not repeat
    # has not "disappeared"; only routine-style reports are compared for missing findings.
    gone = [fs[0] for k, fs in prev_by_key.items() if k not in current_keys] if r.kind != "special" else []
    if gone and not _closed_work_between(r, prev.inspection_date, r.inspection_date):
        bridge = _nbi_bridge(r)
        row = (
            f"STRUCTURE_NUMBER_008={bridge['STRUCTURE_NUMBER_008']}" if bridge is not None
            else f"BDEPT={r.br_dept_no}"
        )
        wo_cite = Citation(file=WORK_ORDERS_FILE, label="SIMULATED", row=row)
        for g in gone:
            add(
                "warning",
                f"{g.element} ({g.component}) from the {since} report disappeared without a repair on record.",
                [g.citation, wo_cite],
            )
    return flags


# ---------- B4: work orders ----------


def check_work_orders(f: Finding, structure_number: str, work_type: str) -> tuple[list[Flag], list[str]]:
    wo = load_work_orders()
    hits = wo[
        (wo["STRUCTURE_NUMBER_008"] == structure_number)
        & (wo["STATUS"].isin(ACTIVE_WO_STATUSES))
        & (wo["WORK_TYPE"] == work_type)
    ]
    if hits.empty:
        return [], []
    ids = [str(i) for i in hits["WORK_ORDER_ID"]]
    flags = [
        Flag(
            check="work_orders",
            level="info",
            message=f"Already covered by {', '.join(ids)} ({work_type}).",
            report_id=f.report_id,
            finding_id=f.finding_id,
            sources=[f.citation] + [_wo_cite(i) for i in ids],
        )
    ]
    deferred = [str(i) for i in hits.loc[hits["STATUS"] == "Deferred - winter", "WORK_ORDER_ID"]]
    if deferred and f.urgency in ("ASAP", "Immediate"):
        flags.append(
            Flag(
                check="work_orders",
                level="warning",
                message=f"Urgent finding ({f.urgency}) sits on a winter-deferred work order: {', '.join(deferred)}.",
                report_id=f.report_id,
                finding_id=f.finding_id,
                sources=[f.citation] + [_wo_cite(i) for i in deferred],
            )
        )
    return flags, ids


# ---------- flood and scour: NOAA storm events x NBI item 113 ----------


def check_flood(r: Report, as_of: date | None = None) -> list[Flag]:
    """Floods in the bridge's county after this inspection, on a bridge whose scour code needs action.

    Joins PUBLIC NOAA storm events (county FIPS) with NBI item 113 (scour critical) and item 3
    (county). One warning per report, citing the most recent flood and the NBI row.
    """
    from triage.config import AS_OF

    as_of = as_of or AS_OF
    b = _nbi_bridge(r)
    if b is None or r.inspection_date is None:
        return []
    scour = str(b.get("SCOUR_CRITICAL_113", "")).strip().upper()
    county = str(b.get("COUNTY_CODE_003", "")).strip()
    if scour not in SCOUR_ACTION or not county.isdigit():
        return []
    s = load_storms()
    hits = s[
        s["EVENT_TYPE"].isin(FLOOD_TYPES)
        & (s["CZ_TYPE"] == "C")
        & (pd.to_numeric(s["CZ_FIPS"], errors="coerce") == int(county))
        & (s["BEGIN_DATE"] > r.inspection_date)
        & (s["BEGIN_DATE"] <= as_of)
    ]
    if hits.empty:
        return []
    last = hits.sort_values("BEGIN_DATE").iloc[-1]
    n = len(hits)
    county_name = str(last["CZ_NAME"]).title()
    where = str(last.get("BEGIN_LOCATION") or "").strip().title()
    more = f" ({n} flood events in the county since then)" if n > 1 else ""
    msg = (f"{last['EVENT_TYPE']} in {county_name} County on {_fmt(last['BEGIN_DATE'])}"
           f"{' near ' + where if where and where.lower() != 'nan' else ''}, after this {_fmt(r.inspection_date)} "
           f"inspection{more}. The bridge's scour code is {scour} (NBI item 113: "
           f"{'scour critical' if scour != '4' else 'foundations stable, action needed to protect them'}). "
           "Consider a post-flood scour inspection before relying on this report.")
    narrative = str(last.get("EVENT_NARRATIVE") or last.get("EPISODE_NARRATIVE") or "")
    return [Flag(
        check="flood", level="warning", message=msg, report_id=r.report_id,
        sources=[
            Citation(file=STORMS_FILE, label="PUBLIC", row=f"EVENT_ID={last['EVENT_ID']}",
                     quote=narrative[:200] if narrative.lower() != "nan" else ""),
            Citation(file=BRIDGES_FILE, label="DERIVED", row=f"STRUCTURE_NUMBER_008={b['STRUCTURE_NUMBER_008']}",
                     quote=f"SCOUR_CRITICAL_113 = {scour}"),
        ],
    )]


# ---------- all report-level checks ----------


def run_report_checks(r: Report, all_reports: list[Report]) -> list[Flag]:
    """Every check except work orders (those run per draft, once the work type is known)."""
    return (
        check_identity(r)
        + check_inventory(r)
        + check_self(r)
        + check_rules(r)
        + check_quotes(r)
        + check_prior(r, find_previous(r, all_reports))
        + check_flood(r)
    )
