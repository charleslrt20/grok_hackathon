"""Loaders for the bridge CSVs, plus rating and structure-number helpers.

NBI files are read with dtype=str so codes like "01" and ratings like "N" survive.
"""

from functools import lru_cache
from typing import Literal

import pandas as pd

from triage.paths import BRIDGES_DIR

RATING_COLUMNS = {
    "58": "DECK_COND_058",
    "59": "SUPERSTRUCTURE_COND_059",
    "60": "SUBSTRUCTURE_COND_060",
    "61": "CHANNEL_COND_061",
    "62": "CULVERT_COND_062",
}


def rating_int(s) -> int | None:
    """NBI 0-9 rating as int; "N", "", None and NaN become None."""
    if s is None:
        return None
    text = str(s).strip()
    return int(text) if text.isdigit() else None


def bdept_bin_to_prefix(bdept: str, bin_: str) -> str:
    """("B-16-117", "3HF") -> "B161173HF", the first 9 characters of STRUCTURE_NUMBER_008."""
    return bdept.replace("-", "").strip().upper() + bin_.strip().upper()


def owner_kind(owner_code: str) -> Literal["MassDOT", "Town", "Other"]:
    """NBI Item 22: 01 State Highway Agency; 03 Town; 04 City/Municipal; others (21, 26, 31...)."""
    code = str(owner_code).strip().zfill(2)
    if code == "01":
        return "MassDOT"
    if code in ("03", "04"):
        return "Town"
    return "Other"


@lru_cache(maxsize=1)
def load_bridges() -> pd.DataFrame:
    return pd.read_csv(BRIDGES_DIR / "DERIVED_bridges.csv", dtype=str)


@lru_cache(maxsize=1)
def load_history() -> pd.DataFrame:
    df = pd.read_csv(BRIDGES_DIR / "DERIVED_rating_history.csv", dtype=str)
    df["NBI_YEAR"] = df["NBI_YEAR"].astype(int)
    return df


@lru_cache(maxsize=1)
def load_work_orders() -> pd.DataFrame:
    """DATE_OPENED and DATE_CLOSED are parsed to datetimes; ACTUAL_HOURS and EST_HOURS are numbers."""
    return pd.read_csv(
        BRIDGES_DIR / "SIMULATED_work_orders.csv",
        dtype={"STRUCTURE_NUMBER_008": str, "BDEPT": str},
        parse_dates=["DATE_OPENED", "DATE_CLOSED"],
    )


@lru_cache(maxsize=1)
def load_crews() -> pd.DataFrame:
    """BOOKED_THROUGH is parsed to a datetime.date."""
    df = pd.read_csv(BRIDGES_DIR / "SIMULATED_crews_calendar.csv")
    df["BOOKED_THROUGH"] = pd.to_datetime(df["BOOKED_THROUGH"]).dt.date
    return df


@lru_cache(maxsize=1)
def load_storms() -> pd.DataFrame:
    """NOAA storm events (PUBLIC). BEGIN_DATE is parsed from BEGIN_YEARMONTH + BEGIN_DAY."""
    df = pd.read_csv(BRIDGES_DIR / "PUBLIC_storm_events.csv", dtype=str)
    df["BEGIN_DATE"] = pd.to_datetime(df["BEGIN_YEARMONTH"] + df["BEGIN_DAY"].str.zfill(2), format="%Y%m%d").dt.date
    return df


@lru_cache(maxsize=1)
def load_unit_costs() -> pd.DataFrame:
    """item_no stays a string ("451.", "909.5") so it matches the bid tab exactly."""
    return pd.read_csv(BRIDGES_DIR / "DERIVED_unit_costs.csv", dtype={"item_no": str, "project_id": str})


def bridge_by_prefix(prefix9: str) -> pd.Series | None:
    """The bridge whose STRUCTURE_NUMBER_008 starts with BR. DEPT. NO. + BIN, or None."""
    b = load_bridges()
    hits = b[b["STRUCTURE_NUMBER_008"].str[:9] == prefix9.upper()]
    return None if hits.empty else hits.iloc[0]


def nbi_ratings(structure_number: str, year: int) -> tuple[dict[str, int | None], int] | None:
    """Ratings for items 58-62 from the NBI year matching `year`, else the nearest earlier
    year, else the nearest later year. Returns (ratings, year_used), or None if unknown."""
    h = load_history()
    rows = h[h["CURRENT_STRUCTURE_NUMBER_008"] == structure_number]
    if rows.empty:
        return None
    earlier = rows[rows["NBI_YEAR"] <= year]
    row = (
        earlier.loc[earlier["NBI_YEAR"].idxmax()]
        if not earlier.empty
        else rows.loc[rows["NBI_YEAR"].idxmin()]
    )
    ratings = {item: rating_int(row[col]) for item, col in RATING_COLUMNS.items()}
    return ratings, int(row["NBI_YEAR"])
