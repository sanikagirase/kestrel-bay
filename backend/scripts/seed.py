"""Load the BlueTide exports into the database.

Usage (from backend/):  python -m scripts.seed

1. Reads ../data/*.csv as text, exactly as received.
2. Replaces the raw_* tables with those rows.
3. Runs the cleaning pipeline and replaces the cleaned tables + data issues.
4. Seeds editable settings (lead times, Harbor cost...) only where missing,
   so Dana's edits and "I've handled this" entries survive a reseed.
5. Builds the forecast for every item and precomputes all projections.
"""

import math
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.cleaning.common import DataIssue
from app.cleaning.pipeline import RAW_FILES, CleanedData, run_cleaning
from app.config import (
    AS_OF_DATE,
    DEFAULT_CASES_PER_PALLET,
    DEFAULT_HARBOR_COST_PER_PALLET_MONTH,
    VENDOR_LEAD_TIME_SEEDS,
    settings,
)
from app.db import Base, SessionLocal
from app.forecast.demand import forecast_items
from app.services.analysis import recompute_projections, store_forecasts
from app.models import (
    RAW_MODELS,
    AppSetting,
    DataIssueRecord,
    InventoryLot,
    Item,
    PurchaseOrderLine,
    SalesLine,
    Vendor,
    VendorSetting,
    model_columns,
)

APP_SETTING_DEFAULTS: list[tuple[str, float, str, str]] = [
    (
        "harbor_cost_per_pallet_month", DEFAULT_HARBOR_COST_PER_PALLET_MONTH, "Harbor cost per pallet per month ($)",
        "Walt: Harbor charges by the pallet every month. Placeholder rate until Dana confirms.",
    ),
    (
        "cases_per_pallet", DEFAULT_CASES_PER_PALLET, "Cases per pallet",
        "Used to turn cases at Harbor into pallets. Placeholder until Dana confirms.",
    ),
]


def read_raw_files(data_dir: Path) -> dict[str, pd.DataFrame]:
    """Read every export as text. No type inference, no NA guessing: blanks stay blank."""
    frames: dict[str, pd.DataFrame] = {}
    for key, filename in RAW_FILES.items():
        frames[key] = pd.read_csv(data_dir / filename, dtype=str, keep_default_na=False, encoding="utf-8")
    return frames


def to_db_value(value: Any) -> Any:
    """Convert pandas/numpy scalars to plain Python values the DB driver understands."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if np.isnan(value) else float(value)
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, (date, datetime, str, bool, int, float, list)):
        return value
    return value


def frame_to_records(frame: pd.DataFrame, columns: list[str]) -> list[dict[str, Any]]:
    """Rows of ``frame`` as dicts limited to ``columns`` (the target table's columns)."""
    present = [column for column in columns if column in frame.columns]
    records: list[dict[str, Any]] = []
    for row in frame[present].itertuples(index=False, name=None):
        records.append({column: to_db_value(value) for column, value in zip(present, row)})
    return records


def replace_table(session: Session, model: type[Base], records: list[dict[str, Any]]) -> None:
    session.execute(delete(model))
    if records:
        session.execute(insert(model), records)


def replace_raw_tables(session: Session, raw_frames: dict[str, pd.DataFrame]) -> None:
    """Store each export exactly as received, with its 1-based row number."""
    for key, model in RAW_MODELS.items():
        frame = raw_frames[key].copy()
        frame.insert(0, "row_number", range(1, len(frame) + 1))
        replace_table(session, model, frame_to_records(frame, model_columns(model)))


def replace_clean_tables(session: Session, cleaned: CleanedData) -> None:
    replace_table(session, Item, frame_to_records(cleaned.items, model_columns(Item)))
    replace_table(session, Vendor, frame_to_records(cleaned.vendors, model_columns(Vendor)))
    replace_table(session, InventoryLot, frame_to_records(cleaned.lots, model_columns(InventoryLot)))
    replace_table(session, SalesLine, frame_to_records(cleaned.sales, model_columns(SalesLine)))
    replace_table(session, PurchaseOrderLine, frame_to_records(cleaned.purchase_orders, model_columns(PurchaseOrderLine)))


def replace_data_issues(session: Session, issues: list[DataIssue]) -> None:
    records = [
        {
            "source": issue.source,
            "code": issue.code,
            "kind": issue.kind,
            "title": issue.title,
            "detail": issue.detail,
            "row_count": issue.row_count,
            "quantity": issue.quantity,
            "quantity_uom": issue.quantity_uom,
            "item_codes": list(issue.item_codes),
            "question_for_dana": issue.question_for_dana,
        }
        for issue in issues
    ]
    replace_table(session, DataIssueRecord, records)


def seed_settings_if_missing(session: Session, vendors: pd.DataFrame) -> None:
    """Insert default lead times / app settings, leaving anything Dana already edited alone."""
    existing_vendors = set(session.scalars(select(VendorSetting.vendor_code)))
    for vendor_code in vendors["vendor_code"]:
        if vendor_code in existing_vendors:
            continue
        seed = VENDOR_LEAD_TIME_SEEDS.get(vendor_code)
        session.add(
            VendorSetting(
                vendor_code=vendor_code,
                lead_time_days=seed.lead_time_days if seed else None,
                safety_days=seed.safety_days if seed else 0,
                is_reorder_vendor=bool(seed and seed.is_reorder_vendor),
                note=seed.source_note if seed else None,
            )
        )
    existing_keys = set(session.scalars(select(AppSetting.key)))
    for key, value, label, description in APP_SETTING_DEFAULTS:
        if key not in existing_keys:
            session.add(AppSetting(key=key, value=value, label=label, description=description))


def current_lead_times(session: Session) -> dict[str, int | None]:
    """Lead times from the editable settings table (falls back to seeds on first run)."""
    stored = {row.vendor_code: row.lead_time_days for row in session.scalars(select(VendorSetting))}
    if stored:
        return stored
    return {code: seed.lead_time_days for code, seed in VENDOR_LEAD_TIME_SEEDS.items()}


def seed_session(session: Session, raw_frames: dict[str, pd.DataFrame]) -> tuple[CleanedData, int]:
    """Everything the seed does, inside the caller's transaction. Returns (cleaned data, items projected)."""
    lead_time_overrides = current_lead_times(session)
    cleaned = run_cleaning(raw_frames, AS_OF_DATE, lead_time_overrides)
    replace_raw_tables(session, raw_frames)
    replace_clean_tables(session, cleaned)
    replace_data_issues(session, cleaned.issues)
    seed_settings_if_missing(session, cleaned.vendors)
    session.flush()

    forecasts = forecast_items(cleaned.sales, cleaned.items, AS_OF_DATE)
    store_forecasts(session, forecasts)
    projected = recompute_projections(session)
    return cleaned, projected


def seed(data_dir: Path) -> CleanedData:
    started = time.perf_counter()
    raw_frames = read_raw_files(data_dir)
    print(f"Read {sum(len(f) for f in raw_frames.values())} raw rows from {data_dir}")

    with SessionLocal() as session, session.begin():
        cleaned, projected = seed_session(session, raw_frames)

    print(
        f"Seeded {len(cleaned.items)} items, {len(cleaned.lots)} lots, {len(cleaned.sales)} sales lines, "
        f"{len(cleaned.purchase_orders)} PO lines, {len(cleaned.issues)} data issues; "
        f"forecast + projected {projected} items in {time.perf_counter() - started:.1f}s"
    )
    return cleaned


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.data_dir
    seed(data_dir)


if __name__ == "__main__":
    main()
