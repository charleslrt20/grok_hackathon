"""Build the data file behind the interactive bridge map.

Reads the hackathon CSVs in data/bridges/ and writes one record per bridge to
  map/data/bridge_status.json   (for tools, Grok, APIs)
  map/data/bridge_status.js     (same data as `window.BRIDGE_STATUS = {...}`, so map/index.html
                                 also works when opened straight from disk)

Re-run this whenever the data changes (new inspection report, work orders, ...):
  python scripts/build_map_data.py
The map re-reads the file every few minutes, so an open page picks up changes by itself.
"""
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "bridges"
OUT_DIR = ROOT / "map" / "data"
TODAY = pd.Timestamp("2026-12-05")  # analysis date for the hackathon; use pd.Timestamp.today() in production

# Inspections confirmed by reading a report that is newer than the NBI record.
# (Apple Valley: real MassDOT report, page 1, routine inspection 07/07/2025.)
VERIFIED_INSPECTIONS = {"A-13-020": ("2025-07-07", "PUBLIC report ashfield_apple_valley_upper_clesson_brook_2025.pdf, p.1")}

OWNER = {"01": "MassDOT", "31": "MassDOT", "21": "DCR / other state agency", "03": "Town", "04": "City",
         "02": "Other", "25": "Other", "26": "Other", "27": "Other"}
ITEM41 = {"A": "Open", "B": "Open, pending action", "D": "Open, temporary shoring", "E": "Temporary structure",
          "K": "Closed", "P": "Posted for load", "R": "Posted, other reasons"}
MATERIAL = {"1": "Concrete", "2": "Concrete (continuous)", "3": "Steel", "4": "Steel (continuous)",
            "5": "Prestressed concrete", "6": "Prestressed concrete (continuous)", "7": "Wood", "8": "Masonry",
            "9": "Aluminum / iron", "0": "Other"}
HISTORIC = {"1": "On the National Register", "2": "Eligible for the National Register", "3": "Possibly eligible",
            "4": "Not determined", "5": "Not eligible"}
WORK_PROPOSED = {"31": "Replacement (load capacity or geometry)", "32": "Replacement (road relocation)",
                 "33": "Widening", "34": "Widening + deck work", "35": "Rehabilitation (deterioration / strength)",
                 "36": "Deck rehabilitation", "37": "Deck replacement", "38": "Other structural work"}
COMPONENTS = {"deck": "DECK_COND_058", "superstructure": "SUPERSTRUCTURE_COND_059",
              "substructure": "SUBSTRUCTURE_COND_060", "channel": "CHANNEL_COND_061", "culvert": "CULVERT_COND_062"}


def lat_dd(s):
    s = str(s).zfill(8)
    return int(s[:2]) + int(s[2:4]) / 60 + int(s[4:]) / 100 / 3600


def lon_dd(s):
    s = str(s).zfill(9)
    return -(int(s[:3]) + int(s[3:5]) / 60 + int(s[5:]) / 100 / 3600)


def mmyy(s):
    s = str(s).strip()
    if not s or s.lower() == "nan" or not s.isdigit():
        return None
    s = s.zfill(4)
    m, yy = int(s[:2]), int(s[2:])
    if not 1 <= m <= 12:
        return None
    return pd.Timestamp(year=2000 + yy if yy <= TODAY.year % 100 else 1900 + yy, month=m, day=1)


def rating(v):
    v = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(v) else int(v)


def num(v, nd=None):
    v = pd.to_numeric(v, errors="coerce")
    if pd.isna(v):
        return None
    return round(float(v), nd) if nd is not None else (int(v) if float(v).is_integer() else float(v))


def months_between(a, b):
    return round((b - a).days / 30.44, 1)


def extra_inspection(code):  # e.g. "Y24" -> 24-month special regime; "N" / "N00" -> none
    code = str(code)
    if code.startswith("Y"):
        m = re.findall(r"\d+", code)
        return int(m[0]) if m else True
    return None


COUNTY = {"001": "Barnstable", "003": "Berkshire", "005": "Bristol", "007": "Dukes", "009": "Essex", "011": "Franklin",
          "013": "Hampden", "015": "Hampshire", "017": "Middlesex", "019": "Nantucket", "021": "Norfolk", "023": "Plymouth",
          "025": "Suffolk", "027": "Worcester"}


def build_background(hackathon_ids):
    """All Massachusetts NBI bridges (PUBLIC, data/bridges/stretch) as a light background layer.
    Writes map/data/ma_background.json/.js as compact rows and returns statewide totals."""
    src = DATA / "stretch" / "PUBLIC_nbi_massachusetts_full_2025.txt"
    if not src.exists():
        print("no statewide NBI file in data/bridges/stretch; skipping background layer")
        return None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    s = pd.read_csv(src, dtype=str, quotechar="'")
    s = s[s.RECORD_TYPE_005A == "1"].copy()
    s["LAT"] = [lat_dd(v) if str(v).isdigit() else np.nan for v in s.LAT_016]
    s["LON"] = [lon_dd(v) if str(v).isdigit() else np.nan for v in s.LONG_017]
    in_ma = s.LAT.between(41.2, 42.95) & s.LON.between(-73.6, -69.85)
    print(f"statewide NBI: {len(s)} bridges, {(~in_ma).sum()} without usable coordinates (left off the map)")
    s["OWNER"] = s.OWNER_022.map(OWNER).fillna("Other")
    s["COUNTY"] = s.COUNTY_CODE_003.map(COUNTY).fillna("")
    s["LOWEST"] = pd.to_numeric(s.LOWEST_RATING, errors="coerce")
    is_massdot_id = s.STRUCTURE_NUMBER_008.str.match(r"^[A-Z]\d{5}[A-Z0-9]{3}")
    s["REPORT_ID"] = np.where(is_massdot_id, s.STRUCTURE_NUMBER_008.str[0] + "-" + s.STRUCTURE_NUMBER_008.str[1:3] + "-" +
                              s.STRUCTURE_NUMBER_008.str[3:6] + " / BIN " + s.STRUCTURE_NUMBER_008.str[6:9], s.STRUCTURE_NUMBER_008)
    bg = s[in_ma & ~s.STRUCTURE_NUMBER_008.isin(hackathon_ids)]
    fields = ["id", "report_id", "lat", "lon", "condition", "lowest", "status_code", "owner", "adt", "year_built",
              "carries", "crosses", "county"]
    rows = [[r.STRUCTURE_NUMBER_008, r.REPORT_ID, round(r.LAT, 5), round(r.LON, 5), r.BRIDGE_CONDITION if isinstance(r.BRIDGE_CONDITION, str) else None,
             None if pd.isna(r.LOWEST) else int(r.LOWEST), r.OPEN_CLOSED_POSTED_041, r.OWNER, num(r.ADT_029), num(r.YEAR_BUILT_027),
             " ".join(str(r.FACILITY_CARRIED_007).split()), " ".join(str(r.FEATURES_DESC_006A).split()), r.COUNTY]
            for r in bg.itertuples()]
    text = json.dumps({"fields": fields, "rows": rows, "source": "PUBLIC: FHWA NBI 2025, Massachusetts, all records"},
                      ensure_ascii=False, default=lambda o: None)
    (OUT_DIR / "ma_background.json").write_text(text, encoding="utf-8")
    (OUT_DIR / "ma_background.js").write_text("window.MA_BACKGROUND = " + text + ";\n", encoding="utf-8")
    print(f"wrote {len(rows)} background bridges")
    by = lambda col: {k: {c: int(v) for c, v in g.BRIDGE_CONDITION.value_counts().items()} for k, g in s.groupby(col)}
    return {"bridges": int(len(s)), "on_map": int(in_ma.sum()),
            "good": int((s.BRIDGE_CONDITION == "G").sum()), "fair": int((s.BRIDGE_CONDITION == "F").sum()),
            "poor": int((s.BRIDGE_CONDITION == "P").sum()), "rated_5": int((s.LOWEST == 5).sum()),
            "closed": int((s.OPEN_CLOSED_POSTED_041 == "K").sum()), "posted": int(s.OPEN_CLOSED_POSTED_041.isin(["P", "R"]).sum()),
            "condition_by_county": by("COUNTY"), "condition_by_owner": by("OWNER"),
            "source": "PUBLIC: FHWA NBI 2025 Massachusetts (data/bridges/stretch)"}


def main():
    b = pd.read_csv(DATA / "DERIVED_bridges.csv", dtype=str)
    hist = pd.read_csv(DATA / "DERIVED_rating_history.csv", dtype=str, low_memory=False)
    wo = pd.read_csv(DATA / "SIMULATED_work_orders.csv", dtype={"STRUCTURE_NUMBER_008": str})
    elems = pd.read_csv(DATA / "DERIVED_elements.csv", dtype={"STRUCTURE_NUMBER_008": str})
    crews = pd.read_csv(DATA / "SIMULATED_crews_calendar.csv")

    # ---- rating history (real NBI, 1997+ is well covered)
    hist["Y"] = hist["NBI_YEAR"].astype(int)
    hist = hist[hist.Y >= 1997].drop_duplicates(["CURRENT_STRUCTURE_NUMBER_008", "Y"])
    for c in COMPONENTS.values():
        hist[c] = pd.to_numeric(hist[c], errors="coerce")
    hist["LOWEST"] = hist[["DECK_COND_058", "SUPERSTRUCTURE_COND_059", "SUBSTRUCTURE_COND_060", "CULVERT_COND_062"]].min(axis=1)
    hist_by = {k: g.sort_values("Y") for k, g in hist.groupby("CURRENT_STRUCTURE_NUMBER_008")}

    # ---- documents in the repo
    docs = sorted((DATA / "docs").rglob("*.pdf"))

    def docs_for(bdept, bin_, town, facility):
        road = "_".join(w for w in str(facility).split() if w.upper() not in {"HWY", "ST", "US", "I", "RT"} and not w.isdigit()).lower()
        town_key = town.lower().replace(" ", "_")
        out = []
        for p in docs:
            name = p.name
            hit = (f"{bdept}_{bin_}" in name) or (bdept in name and "PUBLIC" in p.parent.name) or \
                  (road and name.lower().startswith(town_key) and road in name.lower())
            if hit:
                d = re.findall(r"(\d{4}-\d{2}-\d{2})", name)
                out.append({"file": name, "folder": p.parent.name,
                            "path": "../" + p.relative_to(ROOT).as_posix(),
                            "date": d[0] if d else (re.findall(r"_(\d{4})\.pdf$", name) or [None])[0],
                            "source": "PUBLIC" if p.parent.name.startswith("PUBLIC") else "SIMULATED",
                            "kind": "scanned" if "scanned" in p.parent.name.lower() else
                                    ("prior cycle" if "prior" in p.parent.name else "inspection report")})
        return sorted(out, key=lambda d: d["date"] or "", reverse=True)

    # ---- work orders
    wo["DATE_OPENED"] = pd.to_datetime(wo["DATE_OPENED"])
    wo["DATE_CLOSED"] = pd.to_datetime(wo["DATE_CLOSED"], errors="coerce")
    open_wo = wo[wo.STATUS != "Closed"]

    # ---- elements: worst-condition elements per bridge (skip defect codes >= 1000)
    elems = elems[elems.ELEMENT_NO < 1000].copy()
    elems["BAD_SHARE"] = (elems.CS3_POOR + elems.CS4_SEVERE) / elems.TOTAL_QTY.replace(0, np.nan)
    elems["SEVERE_SHARE"] = elems.CS4_SEVERE / elems.TOTAL_QTY.replace(0, np.nan)

    records = []
    for _, r in b.iterrows():
        sn = r.STRUCTURE_NUMBER_008
        bdept, bin_ = f"{sn[0]}-{sn[1:3]}-{sn[3:6]}", sn[6:9]
        ratings = {k: rating(r[c]) for k, c in COMPONENTS.items()}
        lowest = rating(r.LOWEST_RATING)

        # history + chronic / recovered
        hb = hist_by.get(sn)
        history, years_poor, first_poor, recovered = [], 0, None, False
        if hb is not None:
            for _, h in hb.iterrows():
                history.append([int(h.Y)] + [rating(h[c]) for c in COMPONENTS.values()] + [rating(h.LOWEST)])
            poor_years = hb.loc[hb.LOWEST <= 4, "Y"]
            first_poor = int(poor_years.min()) if len(poor_years) else None
            for _, h in hb.sort_values("Y", ascending=False).iterrows():  # current consecutive run of Poor
                if h.LOWEST <= 4:
                    years_poor += 1
                else:
                    break
            recovered = bool(len(poor_years)) and (lowest is not None and lowest >= 5)

        # inspections
        last_nbi = mmyy(r.DATE_OF_INSPECT_090)
        freq = num(r.INSPECT_FREQ_MONTHS_091) or 24
        doc_list = docs_for(bdept, bin_, r.TOWN, r.FACILITY_CARRIED_007)
        last_insp, last_src = last_nbi, "NBI 2025 Item 90 (DERIVED)"
        routine_dates = [pd.Timestamp(d["date"]) for d in doc_list
                         if d["date"] and len(d["date"]) == 10 and d["kind"] != "prior cycle"]
        if routine_dates and (last_insp is None or max(routine_dates) > last_insp):
            last_insp, last_src = max(routine_dates), "latest inspection report in repo (SIMULATED)"
        if bdept in VERIFIED_INSPECTIONS:
            d, src = VERIFIED_INSPECTIONS[bdept]
            if last_insp is None or pd.Timestamp(d) > last_insp:
                last_insp, last_src = pd.Timestamp(d), src
        next_due = last_insp + pd.DateOffset(months=int(freq)) if last_insp is not None else None
        months_to_due = months_between(TODAY, next_due) if next_due is not None else None

        # work orders for this bridge
        w = open_wo[open_wo.STRUCTURE_NUMBER_008 == sn].sort_values("DATE_OPENED")
        all_w = wo[wo.STRUCTURE_NUMBER_008 == sn]
        wo_list = [{"id": x.WORK_ORDER_ID, "type": x.WORK_TYPE, "category": x.CATEGORY, "status": x.STATUS,
                    "crew": x.CREW, "est_hours": num(x.EST_HOURS), "opened": x.DATE_OPENED.strftime("%Y-%m-%d"),
                    "age_days": int((TODAY - x.DATE_OPENED).days)} for x in w.itertuples()]

        # elements
        e = elems[elems.STRUCTURE_NUMBER_008 == sn].sort_values("BAD_SHARE", ascending=False)
        elem_list = [{"element": x.ELEMENT_NAME, "total": num(x.TOTAL_QTY), "poor_or_severe_share": round(float(x.BAD_SHARE), 3),
                      "severe_share": round(float(x.SEVERE_SHARE), 3)}
                     for x in e.head(4).itertuples() if pd.notna(x.BAD_SHARE) and x.BAD_SHARE > 0]

        feature = str(r.FEATURES_DESC_006A)
        scour = num(r.SCOUR_CRITICAL_113)
        under_clr = num(r.VERT_CLR_UND_054B, 2)
        cost = num(r.TOTAL_IMP_COST_096)
        records.append({
            "id": sn, "bdept": bdept, "bin": bin_, "report_id": f"{bdept} / BIN {bin_}",
            "town": r.TOWN, "cluster": r.CLUSTER, "district": "District 1 (Western MA)" if r.HIGHWAY_DISTRICT_002 == "01" else "District 6 (Greater Boston)",
            "lat": round(lat_dd(r.LAT_016), 6), "lon": round(lon_dd(r.LONG_017), 6),
            "carries": " ".join(str(r.FACILITY_CARRIED_007).split()), "crosses": " ".join(feature.split()),
            "year_built": num(r.YEAR_BUILT_027), "year_reconstructed": num(r.YEAR_RECONSTRUCTED_106) or None,
            "material": MATERIAL.get(str(r.STRUCTURE_KIND_043A), "Other"),
            "length_m": num(r.STRUCTURE_LEN_MT_049, 1), "deck_area_m2": num(r.DECK_AREA, 0),
            "owner": OWNER.get(r.OWNER_022, "Other"), "owner_code": r.OWNER_022,
            # condition & status
            "condition": r.BRIDGE_CONDITION, "lowest_rating": lowest, "ratings": ratings,
            "watch": lowest == 5,
            "status_code": r.OPEN_CLOSED_POSTED_041, "status": ITEM41.get(r.OPEN_CLOSED_POSTED_041, r.OPEN_CLOSED_POSTED_041),
            "years_poor": years_poor if r.BRIDGE_CONDITION == "P" else 0, "first_poor_year": first_poor,
            "recovered": recovered,
            "history": history,  # [year, deck, super, sub, channel, culvert, lowest]
            # inspections
            "last_inspection": last_insp.strftime("%Y-%m-%d") if last_insp is not None else None,
            "last_inspection_source": last_src,
            "nbi_inspection": last_nbi.strftime("%Y-%m") if last_nbi is not None else None,
            "frequency_months": freq,
            "next_due": next_due.strftime("%Y-%m-%d") if next_due is not None else None,
            "months_to_due": months_to_due,
            "fracture_critical": extra_inspection(r.FRACTURE_092A), "underwater": extra_inspection(r.UNDWATER_LOOK_SEE_092B),
            "special": extra_inspection(r.SPEC_INSPECT_092C),
            # work
            "open_work_orders": wo_list, "open_wo_count": len(wo_list),
            "open_wo_hours": num(w.EST_HOURS.sum()) or 0,
            "open_emergency": int((w.CATEGORY == "Emergency").sum()),
            "winter_deferred": int((w.STATUS == "Deferred - winter").sum()),
            "oldest_open_days": int((TODAY - w.DATE_OPENED.min()).days) if len(w) else None,
            "closed_last_12m": int(((all_w.STATUS == "Closed") & (all_w.DATE_CLOSED >= TODAY - pd.DateOffset(months=12))).sum()),
            # elements, cost, consequence, constraints
            "elements": elem_list,
            "est_improvement_cost_usd": cost * 1000 if cost else None,  # NBI Item 96 is in $1000s
            "work_proposed": WORK_PROPOSED.get(str(r.WORK_PROPOSED_075A)),
            "adt": num(r.ADT_029), "truck_pct": num(r.PERCENT_ADT_TRUCK_109), "detour_km": num(r.DETOUR_KILOS_019),
            "nhs": r.HIGHWAY_SYSTEM_104 == "1", "strahnet": r.STRAHNET_HIGHWAY_100 not in ("0", None),
            "historic": HISTORIC.get(str(r.HISTORY_037)), "historic_flag": str(r.HISTORY_037) in ("1", "2"),
            "over_water": feature.startswith("WATER") or (scour is not None),
            "scour_code": r.SCOUR_CRITICAL_113,
            "scour": None if scour is None else ("Scour critical" if scour <= 3 else ("Monitor" if scour <= 5 else "Stable")),
            "under_clearance_m": under_clr if under_clr and under_clr > 0 else None,
            "low_clearance": bool(under_clr and 0 < under_clr < 4.3),
            # documents
            "documents": doc_list,
            "provenance": {"condition, status, inspection, cost": "DERIVED (FHWA NBI 2025)", "history": "DERIVED (NBI 1997-2025)",
                           "work orders": "SIMULATED", "elements": "DERIVED (NBI element data)",
                           "documents": "PUBLIC and SIMULATED (labeled per file)"},
        })

    recs = pd.DataFrame(records)
    summary = {
        "as_of": TODAY.strftime("%Y-%m-%d"),
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "bridges": len(recs),
        "good": int((recs.condition == "G").sum()), "fair": int((recs.condition == "F").sum()),
        "poor": int((recs.condition == "P").sum()), "watch": int(recs.watch.sum()),
        "closed": int((recs.status_code == "K").sum()), "posted": int(recs.status_code.isin(["P", "R"]).sum()),
        "shored": int((recs.status_code == "D").sum()),
        "chronic_poor_10y": int((recs.years_poor >= 10).sum()), "recovered": int(recs.recovered.sum()),
        "overdue": int((recs.months_to_due < 0).sum()), "overdue_12m": int((recs.months_to_due < -12).sum()),
        "due_6m": int(recs.months_to_due.between(0, 6).sum()),
        "fracture_critical": int(recs.fracture_critical.notna().sum()), "underwater": int(recs.underwater.notna().sum()),
        "open_wo": int(recs.open_wo_count.sum()), "open_wo_hours": float(recs.open_wo_hours.sum()),
        "open_wo_bridges": int((recs.open_wo_count > 0).sum()), "open_emergency": int(recs.open_emergency.sum()),
        "winter_deferred": int(recs.winter_deferred.sum()),
        "with_documents": int((recs.documents.str.len() > 0).sum()),
        "est_cost_total_usd": float(recs.est_improvement_cost_usd.fillna(0).sum()),
        "owners": recs.owner.value_counts().to_dict(),
        "winter_restriction": "No deck concrete or joint work Dec 1 - Mar 31 (in-house crews)",
        "crews": crews.to_dict(orient="records"),
        "sources": [
            {"name": "FHWA National Bridge Inventory 2025 (condition, status, inspection dates, cost estimates)", "label": "DERIVED"},
            {"name": "FHWA NBI 1997-2025 rating history", "label": "DERIVED"},
            {"name": "NBI element-level condition (104 National Highway System bridges)", "label": "DERIVED"},
            {"name": "Maintenance work orders and crew calendar", "label": "SIMULATED"},
            {"name": "Inspection reports in data/bridges/docs", "label": "PUBLIC and SIMULATED"},
        ],
    }
    summary["statewide"] = build_background(set(recs.id))
    payload = {"summary": summary, "bridges": records}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, default=lambda o: None if isinstance(o, float) and np.isnan(o) else str(o))
    (OUT_DIR / "bridge_status.json").write_text(text, encoding="utf-8")
    (OUT_DIR / "bridge_status.js").write_text("window.BRIDGE_STATUS = " + text + ";\n", encoding="utf-8")
    print(f"wrote {len(records)} bridges to {OUT_DIR}")
    print({k: v for k, v in summary.items() if k not in ("crews", "sources", "owners")})
    print(summary["owners"])


if __name__ == "__main__":
    main()
