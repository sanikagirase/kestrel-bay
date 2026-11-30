"""Clean sales_lines.csv and decide which lines count as real demand.

Every line is kept. Lines that are not demand get an ``exclusion_reason`` so
they can be counted in Data issues and shown (greyed out) in the drill-down.
"""

import pandas as pd

from app.cleaning.common import (
    DataIssue,
    normalize_item_codes,
    parse_iso_or_us_date,
    quantities_in_base_uom,
    to_number,
)
from app.config import CORE_CUSTOMER_TYPES, OUTLIER_MULTIPLIER

SOURCE = "sales_lines.csv"
CREDIT_MEMO_PREFIX = "CM-"

# Reasons, in the order they are checked. The first match wins.
REASON_CANCELLED = "cancelled"
REASON_OPEN_ORDER = "open_order"
REASON_CREDIT = "credit"
REASON_SAMPLE = "sample"
REASON_TRANSFER = "transfer"
REASON_OUT_OF_SCOPE = "out_of_scope"
REASON_OUTLIER = "outlier"


def week_start(dates: pd.Series) -> pd.Series:
    """Monday of the week each date falls in (weeks run Monday-Sunday)."""
    timestamps = pd.to_datetime(dates)
    return (timestamps - pd.to_timedelta(timestamps.dt.day_of_week, unit="D")).dt.normalize()


def base_exclusion_reason(row: pd.Series) -> str | None:
    """Why a line is not demand, before outlier detection. None means it is demand.

    - CANCELLED: never shipped.
    - OPEN: booked but not shipped. Dana: "That stock is already spoken for."
      These are handled as open orders in the projection, not as history.
    - Credit memos (CM- orders, negative qty). Marco: "When a chef sends
      something back, accounting enters a credit." Returns are *excluded* from
      demand rather than netted: the chef still ordered it, so the sale reflects
      demand we had to supply. (Logged as a question for Dana.)
    - $0 lines are samples. Marco: "When I give a chef samples, I have to enter
      a zero-dollar order."
    - INTERNAL customers are transfers between buildings. Marco: "moving stock
      from New Bedford to Providence gets entered as a sale to 'TRANSFER - PVD'."
    - Fresh, dead and unknown items are out of scope.
    """
    if row["status"] == "CANCELLED":
        return REASON_CANCELLED
    if row["status"] == "OPEN":
        return REASON_OPEN_ORDER
    if row["order_no"].startswith(CREDIT_MEMO_PREFIX) or row["qty"] < 0 or row["ext_price"] < 0:
        return REASON_CREDIT
    if row["ext_price"] == 0:
        return REASON_SAMPLE
    if row["customer_type"] == "INTERNAL":
        return REASON_TRANSFER
    if not row["in_scope"]:
        return REASON_OUT_OF_SCOPE
    return None


def median_weekly_demand(demand_lines: pd.DataFrame) -> pd.Series:
    """Median of each item's weekly demand, over weeks in which it sold.

    Weeks with no sales are left out so a slow item's median is not zero
    (which would make every order look like an outlier).
    """
    weekly = demand_lines.groupby(["item_code", "week_start"])["qty_base"].sum()
    return weekly.groupby(level="item_code").median()


def flag_outliers(lines: pd.DataFrame, multiplier: float = OUTLIER_MULTIPLIER) -> pd.Series:
    """Boolean mask of one-off lines that would distort the forecast.

    Rule: a single line greater than ``multiplier`` x the item's median weekly
    demand, from a customer type other than RESTAURANT/GROCERY.
    Marco: "last spring we had a cruise line order, about six weeks of shrimp
    in one go. They never came back. That was a one-off."
    Big orders from restaurants and grocers are normal business and are kept.
    """
    demand = lines[lines["exclusion_reason"].isna()]
    medians = median_weekly_demand(demand)
    line_median = lines["item_code"].map(medians)
    is_big = lines["qty_base"] > multiplier * line_median
    non_core = ~lines["customer_type"].isin(CORE_CUSTOMER_TYPES)
    return lines["exclusion_reason"].isna() & is_big.fillna(False) & non_core


def clean_sales(
    raw: pd.DataFrame,
    customers: pd.DataFrame,
    items: pd.DataFrame,
) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Clean sales lines and tag each with ``exclusion_reason`` (None = real demand).

    ``customers`` is the raw customers file; ``items`` is the cleaned item master.
    Output columns: order_no, line_no, order_date, ship_date, week_start,
    customer_code, customer_name, customer_type, item_code, qty, uom, qty_base,
    unit_price, ext_price, status, salesperson, exclusion_reason, is_demand.
    """
    issues: list[DataIssue] = []
    us_format = raw["ship_date"].astype(str).str.contains("/") | raw["order_date"].astype(str).str.contains("/")
    lines = pd.DataFrame(
        {
            "order_no": raw["order_no"].astype(str).str.strip(),
            "line_no": to_number(raw["line_no"]).astype("Int64"),
            "order_date": parse_iso_or_us_date(raw["order_date"]).dt.date,
            "ship_date": parse_iso_or_us_date(raw["ship_date"]).dt.date,
            "customer_code": raw["customer_code"].astype(str).str.strip().str.upper(),
            "customer_name": raw["customer_name"].astype(str).str.strip(),
            "raw_item_code": raw["item_code"].astype(str),
            "item_code": normalize_item_codes(raw["item_code"]),
            "qty": to_number(raw["qty"]),
            "uom": raw["uom"].astype(str).str.strip().str.upper(),
            "unit_price": to_number(raw["unit_price"]),
            "ext_price": to_number(raw["ext_price"]),
            "status": raw["status"].astype(str).str.strip().str.upper(),
            "salesperson": raw["salesperson"].astype(str).str.strip(),
        }
    )
    if us_format.any():
        issues.append(
            DataIssue(
                SOURCE, "sales.us_dates", "converted", "Dates in MM/DD/YYYY format",
                "Parsed explicitly as month/day/year (the rest are YYYY-MM-DD).",
                row_count=int(us_format.sum()),
            )
        )
    unparsed_dates = lines["ship_date"].isna()
    if unparsed_dates.any():
        issues.append(
            DataIssue(
                SOURCE, "sales.bad_dates", "excluded", "Unreadable ship dates",
                "These lines can't be placed in a week and are left out.",
                row_count=int(unparsed_dates.sum()),
            )
        )

    customer_types = customers.assign(
        customer_code=customers["customer_code"].astype(str).str.strip().str.upper(),
        customer_type=customers["customer_type"].astype(str).str.strip().str.upper(),
    ).set_index("customer_code")["customer_type"]
    lines["customer_type"] = lines["customer_code"].map(customer_types).fillna("UNKNOWN")

    item_info = items.set_index("item_code")[["base_uom", "lbs_per_case", "status", "is_frozen"]]
    item_info = item_info.rename(columns={"status": "item_status"})
    lines = lines.join(item_info, on="item_code")
    lines["in_scope"] = lines["is_frozen"].fillna(False).astype(bool) & (lines["item_status"] != "dead")
    lines["qty_base"] = quantities_in_base_uom(lines)
    lines["week_start"] = week_start(lines["ship_date"]).dt.date

    lines["exclusion_reason"] = lines.apply(base_exclusion_reason, axis=1)
    outliers = flag_outliers(lines)
    lines.loc[outliers, "exclusion_reason"] = REASON_OUTLIER
    lines["is_demand"] = lines["exclusion_reason"].isna()

    issues.extend(_exclusion_issues(lines))

    columns = [
        "order_no", "line_no", "order_date", "ship_date", "week_start", "customer_code", "customer_name",
        "customer_type", "item_code", "qty", "uom", "qty_base", "unit_price", "ext_price", "status",
        "salesperson", "exclusion_reason", "is_demand",
    ]
    return lines[columns].reset_index(drop=True), issues


def _exclusion_issues(lines: pd.DataFrame) -> list[DataIssue]:
    catalog = {
        REASON_CANCELLED: ("sales.cancelled", "excluded", "Cancelled lines", "Never shipped; not demand.", None),
        REASON_OPEN_ORDER: (
            "sales.open_orders", "info", "Open customer orders (booked, not shipped)",
            "Not history. Subtracted from stock on their ship date as 'already spoken for'.", None,
        ),
        REASON_CREDIT: (
            "sales.credit_memos", "excluded", "Credit memos / returns",
            "CM- orders with negative quantities. Excluded from demand, not netted against it: the "
            "original sale still reflects what customers needed from us.",
            "Should returns reduce demand (net), or stay excluded as we do now?",
        ),
        REASON_SAMPLE: ("sales.samples", "excluded", "$0 sample lines", "Samples to chefs; not demand.", None),
        REASON_TRANSFER: (
            "sales.transfers", "excluded", "Internal transfers (TRANSFER - PVD)",
            "Stock moved between buildings, entered as a sale. Not demand.", None,
        ),
        REASON_OUT_OF_SCOPE: (
            "sales.out_of_scope", "excluded", "Fresh / dead-item sales",
            "Out of scope for frozen ordering.", None,
        ),
        REASON_OUTLIER: (
            "sales.outliers", "excluded", "One-off outlier orders",
            f"Single line > {OUTLIER_MULTIPLIER:g}x the item's median weekly demand from a customer that isn't a "
            "restaurant or grocer.", None,
        ),
    }
    issues: list[DataIssue] = []
    for reason, (code, kind, title, detail, question) in catalog.items():
        rows = lines[lines["exclusion_reason"] == reason]
        if rows.empty:
            continue
        if reason == REASON_OUTLIER:
            detail += " " + "; ".join(
                f"{r.order_no} {r.customer_name} ({r.customer_type}) {r.ship_date}: {r.qty:g} {r.uom} {r.item_code}"
                for r in rows.itertuples()
            )
        issues.append(
            DataIssue(
                SOURCE, code, kind, title, detail,
                row_count=len(rows),
                item_codes=sorted(rows["item_code"].unique()),
                question_for_dana=question,
            )
        )
    return issues
