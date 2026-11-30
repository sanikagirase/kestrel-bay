"""Run every cleaner in order and collect the data issues.

Pure: takes raw DataFrames (all columns as text, exactly as exported) and
returns cleaned DataFrames. The seed script handles reading CSVs and writing
to the database.
"""

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from app.cleaning.common import DataIssue, changed_codes, normalize_item_codes
from app.cleaning.inventory import clean_inventory
from app.cleaning.items import clean_items, flag_likely_inactive
from app.cleaning.purchase_orders import clean_purchase_orders
from app.cleaning.sales import clean_sales
from app.cleaning.vendors import clean_vendors
from app.config import INACTIVE_AFTER_DAYS

RAW_FILES: dict[str, str] = {
    "items": "items.csv",
    "inventory": "inventory_on_hand.csv",
    "sales": "sales_lines.csv",
    "purchase_orders": "purchase_orders.csv",
    "vendors": "vendors.csv",
    "customers": "customers.csv",
    "price_list": "price_list.csv",
}


@dataclass
class CleanedData:
    items: pd.DataFrame
    vendors: pd.DataFrame
    lots: pd.DataFrame
    sales: pd.DataFrame
    purchase_orders: pd.DataFrame
    issues: list[DataIssue] = field(default_factory=list)


def code_variant_issue(raw_frames: dict[str, pd.DataFrame]) -> DataIssue:
    """Count rows in each file whose item code changed after trim + uppercase."""
    counts: list[str] = []
    total = 0
    variants: set[str] = set()
    for key in ("items", "inventory", "sales", "purchase_orders"):
        codes = raw_frames[key]["item_code"].astype(str)
        changed_rows = int((codes != normalize_item_codes(codes)).sum())
        total += changed_rows
        variants.update(changed_codes(codes))
        counts.append(f"{RAW_FILES[key]}: {changed_rows} rows")
    return DataIssue(
        "all files", "codes.normalized", "merged", "Item codes trimmed and uppercased everywhere",
        f"Variants {', '.join(repr(v) for v in sorted(variants))} were folded into their real item. " + "; ".join(counts),
        row_count=total,
        item_codes=sorted({v.strip().upper() for v in variants}),
    )


def last_demand_date(sales: pd.DataFrame) -> pd.Series:
    """Most recent ship date of a real (demand) sale, per item."""
    return sales[sales["is_demand"]].groupby("item_code")["ship_date"].max()


def run_cleaning(
    raw_frames: dict[str, pd.DataFrame],
    as_of: date,
    lead_times: dict[str, int | None] | None = None,
) -> CleanedData:
    """Clean every source file. ``raw_frames`` is keyed like ``RAW_FILES``.

    ``lead_times`` are the lead times Dana has saved in Settings (used for PO
    ETAs). When omitted, the seeded defaults from ``config`` are used.
    """
    issues: list[DataIssue] = [code_variant_issue(raw_frames)]

    vendors, vendor_issues = clean_vendors(raw_frames["vendors"])
    issues.extend(vendor_issues)
    if lead_times is None:
        lead_times = {
            code: (None if pd.isna(days) else int(days))
            for code, days in zip(vendors["vendor_code"], vendors["lead_time_days"])
        }

    items, item_issues = clean_items(raw_frames["items"])
    issues.extend(item_issues)

    sales, sales_issues = clean_sales(raw_frames["sales"], raw_frames["customers"], items)
    issues.extend(sales_issues)

    items, inactive_issues = flag_likely_inactive(items, last_demand_date(sales), as_of, INACTIVE_AFTER_DAYS)
    issues.extend(inactive_issues)

    lots, lot_issues = clean_inventory(raw_frames["inventory"], items, as_of)
    issues.extend(lot_issues)

    purchase_orders, po_issues = clean_purchase_orders(raw_frames["purchase_orders"], items, lead_times, as_of)
    issues.extend(po_issues)

    issues.append(
        DataIssue(
            "price_list.csv", "price_list.out_of_scope", "info", "Price list loaded raw only",
            "Pricing is Marco's area and out of scope for v1; stored exactly as received.",
            row_count=len(raw_frames["price_list"]),
        )
    )
    return CleanedData(items, vendors, lots, sales, purchase_orders, issues)
