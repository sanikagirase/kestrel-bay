"""Clean inventory_on_hand.csv into lots with a sellable/not-sellable classification."""

from datetime import date

import pandas as pd

from app.cleaning.common import (
    DataIssue,
    blank_to_none,
    normalize_item_codes,
    parse_iso_date,
    quantities_in_base_uom,
    to_number,
)
from app.config import DAMAGED_LOCATION, HOLD_LOCATION, SELLABLE_LOCATIONS

SOURCE = "inventory_on_hand.csv"
ADJUSTMENT_LOT_PREFIX = "ADJ"

SELLABLE_CLASSES = frozenset({"sellable", "adjustment"})
"""Stock classes counted in the sellable total used for ordering."""


def keep_latest_snapshot(lots: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Keep only the most recent snapshot.

    Dana: "It runs nightly, and sometimes the file has two nights in it.
    There's a date column." Adding both nights would double-count stock.
    """
    latest = lots["snapshot_date"].max()
    older = lots[lots["snapshot_date"] != latest]
    issues = []
    if len(older):
        older_dates = ", ".join(sorted({d.isoformat() for d in older["snapshot_date"]}))
        issues.append(
            DataIssue(
                SOURCE, "inventory.older_snapshot", "excluded", "Older on-hand snapshot ignored",
                f"The file holds more than one night. Using {latest.isoformat()} only; dropped rows from {older_dates}.",
                row_count=len(older),
            )
        )
    return lots[lots["snapshot_date"] == latest].copy(), issues


def drop_zero_quantity(lots: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Lots with qty 0 are leftovers from lot splits (e.g. 'L260911-01B'); they carry no stock."""
    zero = lots[lots["qty"] == 0]
    issues = []
    if len(zero):
        issues.append(
            DataIssue(
                SOURCE, "inventory.zero_qty", "excluded", "Empty lots dropped",
                "Lots with quantity 0 in the latest snapshot.",
                row_count=len(zero), item_codes=sorted(zero["item_code"].unique()),
            )
        )
    return lots[lots["qty"] != 0].copy(), issues


def classify_stock(row: pd.Series, as_of: date) -> str:
    """Decide whether a lot row is sellable, and if not, why.

    Order matters (first match wins):
    1. fresh: out of scope (day boats).
    2. dead: ZZ items from the old system, even if a status says Active.
    3. damaged: DAMAGED location. Excluded entirely (Walt: "gets written off eventually").
    4. hold: QA-HOLD. Not sellable today, but "sometimes it passes and comes back",
       so it's shown separately as "on hold - may come back".
    5. unknown_location: anything not NB / PVD / HCS.
    6. adjustment: negative 'ADJ-xxxx' count corrections with no lot or dates.
       Netted into the sellable total.
    7. expired: expiry before today. Not sellable; "write off".
    8. sellable: NB, PVD and HCS are pooled. Dana: "For ordering, I don't care
       which one stock is in."
    """
    if not row["is_frozen"]:
        return "fresh"
    if row["item_status"] == "dead":
        return "dead"
    if row["location"] == DAMAGED_LOCATION:
        return "damaged"
    if row["location"] == HOLD_LOCATION:
        return "hold"
    if row["location"] not in SELLABLE_LOCATIONS:
        return "unknown_location"
    if row["is_adjustment"]:
        return "adjustment"
    if pd.notna(row["expiry_date"]) and row["expiry_date"] < as_of:
        return "expired"
    return "sellable"


def _convert_lot_quantities(lots: pd.DataFrame) -> pd.DataFrame:
    """Express every lot in the item's base unit, and the unit cost per base unit.

    Unit cost on a lot is per *lot* unit (CAL-RING lot L261005-02 is 132 LB at
    $2.71/lb), so cost is rescaled with the same factor as quantity.
    """
    lots = lots.assign(qty_base=quantities_in_base_uom(lots))
    factor = lots["qty"] / lots["qty_base"]
    lots["unit_cost_base"] = lots["unit_cost"] * factor
    lots["value"] = lots["qty_base"] * lots["unit_cost_base"]
    return lots


def clean_inventory(
    raw: pd.DataFrame,
    items: pd.DataFrame,
    as_of: date,
) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Clean the on-hand export.

    ``items`` is the cleaned item master. Output is one row per lot in the latest
    snapshot with: item_code, location, lot_no, qty, uom, qty_base, base_uom,
    unit_cost, unit_cost_base, value, pack_date, expiry_date, received_date,
    vendor_lot_ref, is_adjustment, stock_class, is_sellable, snapshot_date.
    """
    issues: list[DataIssue] = []
    lots = pd.DataFrame(
        {
            "snapshot_date": parse_iso_date(raw["snapshot_date"]).dt.date,
            "raw_item_code": raw["item_code"].astype(str),
            "item_code": normalize_item_codes(raw["item_code"]),
            "location": raw["location"].astype(str).str.strip().str.upper(),
            "lot_no": blank_to_none(raw["lot_no"]),
            "qty": to_number(raw["qty"]),
            "uom": raw["uom"].astype(str).str.strip().str.upper(),
            "pack_date": parse_iso_date(raw["pack_date"]).dt.date,
            "expiry_date": parse_iso_date(raw["expiry_date"]).dt.date,
            "received_date": parse_iso_date(raw["received_date"]).dt.date,
            "unit_cost": to_number(raw["unit_cost"]),
            "vendor_lot_ref": blank_to_none(raw["vendor_lot_ref"]),
        }
    )
    lots, snapshot_issues = keep_latest_snapshot(lots)
    issues.extend(snapshot_issues)
    lots, zero_issues = drop_zero_quantity(lots)
    issues.extend(zero_issues)

    item_info = items.set_index("item_code")[["base_uom", "lbs_per_case", "status", "is_frozen"]]
    item_info = item_info.rename(columns={"status": "item_status"})
    lots = lots.join(item_info, on="item_code")
    unknown = lots[lots["base_uom"].isna()]
    if len(unknown):
        issues.append(
            DataIssue(
                SOURCE, "inventory.unknown_item", "excluded", "Stock for codes not in the item master",
                "Excluded because we can't tell the unit or vendor.",
                row_count=len(unknown), item_codes=sorted(unknown["item_code"].unique()),
            )
        )
        lots = lots[lots["base_uom"].notna()].copy()

    lots["is_adjustment"] = lots["lot_no"].fillna("").str.upper().str.startswith(ADJUSTMENT_LOT_PREFIX)
    lots = _convert_lot_quantities(lots)
    lots["stock_class"] = lots.apply(classify_stock, axis=1, as_of=as_of)
    lots["is_sellable"] = lots["stock_class"].isin(SELLABLE_CLASSES)

    issues.extend(_conversion_issues(lots))
    issues.extend(_classification_issues(lots))

    columns = [
        "item_code", "location", "lot_no", "qty", "uom", "qty_base", "base_uom", "unit_cost",
        "unit_cost_base", "value", "pack_date", "expiry_date", "received_date", "vendor_lot_ref",
        "is_adjustment", "stock_class", "is_sellable", "snapshot_date",
    ]
    return lots[columns].sort_values(["item_code", "location", "lot_no"]).reset_index(drop=True), issues


def _conversion_issues(lots: pd.DataFrame) -> list[DataIssue]:
    issues: list[DataIssue] = []
    converted = lots[(lots["uom"] != lots["base_uom"]) & lots["qty_base"].notna()]
    if len(converted):
        lines = [
            f"{r.item_code} {r.location} lot {r.lot_no}: {r.qty:g} {r.uom} -> {r.qty_base:.1f} {r.base_uom}"
            for r in converted.itertuples()
        ]
        issues.append(
            DataIssue(
                SOURCE, "inventory.uom_converted", "converted", "Lots received in a different unit",
                "Converted to the item's unit using its pack size (cost rescaled too). " + "; ".join(lines),
                row_count=len(converted), item_codes=sorted(converted["item_code"].unique()),
            )
        )
    failed = lots[lots["qty_base"].isna()]
    if len(failed):
        issues.append(
            DataIssue(
                SOURCE, "inventory.uom_unconvertible", "flagged", "Lots in a unit we can't convert",
                "The item's pack size is missing or unreadable, so the quantity is not counted. Fix the pack size.",
                row_count=len(failed), item_codes=sorted(failed["item_code"].unique()),
            )
        )
    return issues


def _summarize_rows(rows: pd.DataFrame) -> str:
    return "; ".join(
        f"{r.item_code} {r.location} {r.lot_no or ''} {r.qty_base:g} {r.base_uom}".replace("  ", " ")
        for r in rows.itertuples()
    )


def _classification_issues(lots: pd.DataFrame) -> list[DataIssue]:
    descriptions = {
        "fresh": ("inventory.fresh", "excluded", "Fresh stock excluded", "Day-boat stock is out of scope."),
        "dead": (
            "inventory.dead_zz", "excluded", "Dead ZZ stock (not sellable)",
            "Old-system items. Shown as 'dead stock still at Harbor' because they still cost storage.",
        ),
        "damaged": (
            "inventory.damaged", "excluded", "DAMAGED stock excluded",
            "Not sellable and not shown as inventory (written off eventually).",
        ),
        "hold": (
            "inventory.qa_hold", "excluded", "QA-HOLD stock not counted as sellable",
            "Waiting on paperwork or a temperature check. Shown separately as 'on hold - may come back'.",
        ),
        "unknown_location": (
            "inventory.unknown_location", "excluded", "Stock in an unknown location", "Not NB, PVD or HCS.",
        ),
        "expired": (
            "inventory.expired", "excluded", "Expired lots (write off)",
            "Expiry date is before today; not sellable.",
        ),
        "adjustment": (
            "inventory.adjustments", "info", "Count adjustments netted into stock",
            "Negative 'ADJ-' rows have no lot or dates. They are cycle-count corrections, so we subtract "
            "them from the item's sellable total and show them in the drill-down.",
        ),
    }
    issues: list[DataIssue] = []
    for stock_class, (code, kind, title, detail) in descriptions.items():
        rows = lots[lots["stock_class"] == stock_class]
        if rows.empty:
            continue
        issues.append(
            DataIssue(
                SOURCE, code, kind, title, f"{detail} {_summarize_rows(rows)}",
                row_count=len(rows),
                quantity=float(rows["qty_base"].sum()),
                item_codes=sorted(rows["item_code"].unique()),
            )
        )
    return issues
