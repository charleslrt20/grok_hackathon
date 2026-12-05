"""Bridge coordinates from the National Bridge Inventory (LAT_016 / LONG_017, packed DMS)."""

from functools import lru_cache

from triage.data import load_bridges


def _dms(packed: str | None) -> float | None:
    """'42232420' -> 42°23'24.20" -> 42.39; longitude '071023027' works the same way (degrees west)."""
    try:
        v = int(str(packed).strip())
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    deg, mins, secs = v // 1_000_000, (v // 10_000) % 100, (v % 10_000) / 100
    return deg + mins / 60 + secs / 3600


@lru_cache(maxsize=1)
def _all() -> dict[str, tuple[float, float]]:
    out = {}
    for sn, lat, lon in load_bridges()[["STRUCTURE_NUMBER_008", "LAT_016", "LONG_017"]].itertuples(index=False):
        la, lo = _dms(lat), _dms(lon)
        if la and lo and 41 < la < 43.5 and 69 < lo < 74:  # inside Massachusetts, else bad data
            out[sn] = (round(la, 6), -round(lo, 6))
    return out


def coords(structure_number: str | None) -> tuple[float, float] | None:
    return _all().get(structure_number or "")
