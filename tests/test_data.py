import math

from tests.conftest import needs_data
from triage.data import (
    bdept_bin_to_prefix,
    bridge_by_prefix,
    load_bridges,
    nbi_ratings,
    owner_kind,
    rating_int,
)


def test_rating_int():
    assert [rating_int(x) for x in ["6", "N", "", None, math.nan]] == [6, None, None, None, None]


def test_prefix():
    assert bdept_bin_to_prefix("B-16-117", "3HF") == "B161173HF"


def test_owner_kind_codes():
    assert [owner_kind(c) for c in ["01", "03", "04", "21", "26", "31"]] == [
        "MassDOT", "Town", "Town", "Other", "Other", "Other",
    ]


@needs_data
def test_bridge_lookup():
    assert bridge_by_prefix("B161173HF")["STRUCTURE_NUMBER_008"] == "B161173HFDOT634"


@needs_data
def test_bridge_lookup_unknown_is_none():
    assert bridge_by_prefix("ZZZZZZZZZ") is None


@needs_data
def test_owner_counts():
    kinds = load_bridges()["OWNER_022"].map(owner_kind).value_counts()
    assert kinds["MassDOT"] == 133 and kinds["Town"] == 47


@needs_data
def test_nbi_ratings_b16117():
    r, y = nbi_ratings("B161173HFDOT634", 2025)
    assert r["60"] == 6 and y == 2025


@needs_data
def test_nbi_ratings_future_year_uses_latest_earlier():
    r, y = nbi_ratings("B161173HFDOT634", 2026)
    assert y == 2025 and set(r) == {"58", "59", "60", "61", "62"}


@needs_data
def test_nbi_ratings_unknown_bridge_is_none():
    assert nbi_ratings("NOTABRIDGE", 2025) is None
