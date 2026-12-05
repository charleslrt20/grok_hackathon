"""Task C2: hours from past closed work orders, cost from real 2026 MassDOT bid prices.

Plain Python only. Every number carries a citation: hours cite SIMULATED_work_orders.csv,
costs cite the DERIVED_unit_costs.csv row (bid tab PDF + item number).
"""

from typing import Callable

from triage.data import load_unit_costs, load_work_orders
from triage.models import Citation, CostBasis

WORK_ORDERS_FILE = "bridges/SIMULATED_work_orders.csv"
UNIT_COSTS_FILE = "bridges/DERIVED_unit_costs.csv"

# Shown with every cost (the app adds it next to cost_basis).
COST_NOTE = "Material item only; access, shoring and traffic items not included."

Converter = Callable[[float, str], tuple[float, str] | None]


def _norm_unit(unit: str) -> str:
    u = (unit or "").strip().upper().rstrip(".")
    return {"SQ FT": "SF", "FT2": "SF", "FT": "LF", "LIN FT": "LF", "TONS": "TON", "LBS": "LB"}.get(u, u)


def _sf_to_cy_3in(qty: float, unit: str) -> tuple[float, str] | None:
    if _norm_unit(unit) != "SF":
        return None
    cy = qty * 0.25 / 27
    return cy, f"{qty:g} SF at 3 in average depth = {cy:.2f} CY"


def _sf_to_ton_hma_2in(qty: float, unit: str) -> tuple[float, str] | None:
    if _norm_unit(unit) != "SF":
        return None
    tons = qty * (2 / 12) * 145 / 2000
    return tons, f"{qty:g} SF at 2 in depth, 145 lb/cu ft = {tons:.2f} TON"


def _lf_to_ft(qty: float, unit: str) -> tuple[float, str] | None:
    if _norm_unit(unit) != "LF":
        return None
    return qty, f"{qty:g} LF of joint = {qty:g} FT"


def _same_unit(pay_unit: str) -> Converter:
    def convert(qty: float, unit: str) -> tuple[float, str] | None:
        if _norm_unit(unit) != pay_unit:
            return None
        return qty, f"{qty:g} {pay_unit} as reported"
    return convert


# work type -> (pay item no., converter from finding qty/unit to the pay unit + assumption text)
PAY_ITEMS: dict[str, tuple[str, Converter]] = {
    "Structural concrete repair (contract)": ("909.5", _sf_to_cy_3in),
    "Deck concrete patching": ("909.5", _sf_to_cy_3in),
    "Patch potholes on bridge deck": ("451.", _sf_to_ton_hma_2in),
    "Reseal deck joint": ("482.31", _lf_to_ft),
    "Scour countermeasures (contract)": ("983.12", _same_unit("TON")),
    "Structural steel repair (contract)": ("107.97", _same_unit("LB")),
}

# Item 909.5 is used for two different products in the bid tabs; keep only the repair product.
ITEM_DESCRIPTION_FILTER = {"909.5": "RAPID HARDENING"}


def hours_for(work_type: str) -> tuple[tuple[float, float] | None, Citation | None]:
    """p25/p75 of ACTUAL_HOURS over Closed orders of that WORK_TYPE; (None, None) if no history."""
    w = load_work_orders()
    hours = w[(w["STATUS"] == "Closed") & (w["WORK_TYPE"] == work_type)]["ACTUAL_HOURS"].dropna()
    if hours.empty:
        return None, None
    p25, p75 = round(float(hours.quantile(0.25)), 1), round(float(hours.quantile(0.75)), 1)
    cite = Citation(file=WORK_ORDERS_FILE, label="SIMULATED", row=f"{len(hours)} closed {work_type} jobs")
    return (p25, p75), cite


def _price_rows(item_no: str):
    u = load_unit_costs()
    rows = u[u["item_no"] == item_no]
    needle = ITEM_DESCRIPTION_FILTER.get(item_no)
    if needle:
        rows = rows[rows["item_description"].str.upper().str.contains(needle, regex=False)]
    return rows


def cost_for(work_type: str, qty: float | None, unit: str | None) -> CostBasis | None:
    """Unit price range from the bid tabs times the finding's quantity in pay units, or None
    when the work type has no pay item, the quantity is missing or the unit does not convert."""
    if work_type not in PAY_ITEMS or qty is None or not unit:
        return None
    item_no, convert = PAY_ITEMS[work_type]
    converted = convert(float(qty), unit)
    rows = _price_rows(item_no)
    if converted is None or rows.empty:
        return None
    prices = rows[["office_estimate_unit", "low_bid_unit", "avg_other_bids_unit"]].stack().dropna()
    first = rows.iloc[0]
    quantity, assumption = converted
    return CostBasis(
        pay_item=item_no,
        description=str(first["item_description"]),
        unit=str(first["unit"]),
        unit_low=float(prices.min()),
        unit_high=float(prices.max()),
        quantity_converted=quantity,
        assumption=assumption,
        citation=Citation(
            file=UNIT_COSTS_FILE, label="DERIVED",
            row=f"source_pdf={first['source_pdf']}, item_no={item_no}",
        ),
    )


def cost_range(basis: CostBasis | None) -> tuple[float | None, float | None]:
    """(cost_low, cost_high) in dollars, rounded to whole dollars."""
    if basis is None:
        return None, None
    return round(basis.quantity_converted * basis.unit_low), round(basis.quantity_converted * basis.unit_high)


def missing_cost_reason(work_type: str, qty: float | None, unit: str | None) -> str | None:
    """Why a work type that has a pay item got no cost (None if it has one or has no pay item)."""
    if work_type not in PAY_ITEMS or cost_for(work_type, qty, unit) is not None:
        return None
    item_no, _ = PAY_ITEMS[work_type]
    given = f"{qty:g} {unit}" if qty is not None and unit else "no quantity"
    return f"No cost estimate: pay item {item_no} needs a design quantity (report gives {given})."
