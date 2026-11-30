"""Shared helpers for the cleaning modules.

Nothing in ``app.cleaning`` imports FastAPI or the database. Every cleaner is a
pure function ``DataFrame -> (clean DataFrame, list[DataIssue])`` so it can be
unit-tested with plain DataFrames.
"""

from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

IssueKind = Literal["excluded", "merged", "converted", "flagged", "question", "info"]


@dataclass
class DataIssue:
    """One thing we changed, dropped or noticed in the raw exports.

    Every excluded row must be traceable to one of these (no silent data loss).
    They are shown in Settings -> Data issues.
    """

    source: str
    """Raw file the issue came from, e.g. ``sales_lines.csv``."""
    code: str
    """Stable machine key, e.g. ``sales.sample_lines``."""
    kind: IssueKind
    title: str
    detail: str
    row_count: int = 0
    quantity: float | None = None
    quantity_uom: str | None = None
    item_codes: list[str] = field(default_factory=list)
    question_for_dana: str | None = None


def normalize_item_code(code: object) -> str:
    """Trim whitespace and uppercase an item code.

    The exports contain 'COD-LOIN ' (trailing space), 'Sal-Por6' and
    'shr-1620 ' as separate codes for the same physical item.
    """
    if code is None or (isinstance(code, float) and pd.isna(code)):
        return ""
    return str(code).strip().upper()


def normalize_item_codes(codes: pd.Series) -> pd.Series:
    return codes.map(normalize_item_code)


def changed_codes(raw_codes: pd.Series) -> list[str]:
    """Raw codes that differ from their normalized form (for reporting)."""
    distinct = pd.Series(raw_codes.unique())
    changed = distinct[distinct != distinct.map(normalize_item_code)]
    return sorted(changed.tolist())


def parse_iso_or_us_date(values: pd.Series) -> pd.Series:
    """Parse dates that arrive as either ``YYYY-MM-DD`` or ``MM/DD/YYYY``.

    BlueTide's sales export mixes both formats (~51 rows are US style). We parse
    each format explicitly instead of letting pandas guess, which would
    silently swap day and month on ambiguous dates.
    Returns a ``datetime64`` Series; blanks and unparseable values become NaT.
    """
    text = values.fillna("").astype(str).str.strip()
    iso = pd.to_datetime(text.where(text.str.fullmatch(r"\d{4}-\d{2}-\d{2}")), format="%Y-%m-%d", errors="coerce")
    us = pd.to_datetime(text.where(text.str.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}")), format="%m/%d/%Y", errors="coerce")
    return iso.fillna(us)


def parse_iso_date(values: pd.Series) -> pd.Series:
    """Parse ``YYYY-MM-DD`` strings; blanks become NaT."""
    text = values.fillna("").astype(str).str.strip()
    return pd.to_datetime(text.where(text != ""), format="%Y-%m-%d", errors="coerce")


def to_number(values: pd.Series) -> pd.Series:
    """Convert text to float; blanks become NaN."""
    text = values.fillna("").astype(str).str.strip().str.replace(",", "", regex=False)
    return pd.to_numeric(text.where(text != ""), errors="coerce")


def blank_to_none(values: pd.Series) -> pd.Series:
    """Turn empty/whitespace strings into None so 'missing' is explicit."""
    text = values.fillna("").astype(str).str.strip()
    return text.where(text != "", None)


def convert_to_base_uom(
    qty: float,
    from_uom: str,
    base_uom: str,
    lbs_per_case: float | None,
) -> float | None:
    """Convert a quantity between cases and pounds for one item.

    Dana: "Sometimes a vendor ships a case item in pounds and the warehouse
    receives it that way. Each lot has a unit column that says CS or LB."
    Returns None when a conversion is needed but the pack size is unknown,
    so the caller can flag it instead of guessing (never silently zero).
    """
    from_uom = (from_uom or "").strip().upper()
    base_uom = (base_uom or "").strip().upper()
    if from_uom == base_uom or from_uom == "":
        return qty
    if not lbs_per_case:
        return None
    if from_uom == "LB" and base_uom == "CS":
        return qty / lbs_per_case
    if from_uom == "CS" and base_uom == "LB":
        return qty * lbs_per_case
    return None


def quantities_in_base_uom(rows: pd.DataFrame, qty_column: str = "qty") -> pd.Series:
    """Vectorised wrapper around ``convert_to_base_uom``.

    ``rows`` needs ``qty_column``, ``uom``, ``base_uom`` and ``lbs_per_case``.
    Rows whose item is unknown (no base_uom) or can't be converted come back as NA.
    """
    converted: list[float | None] = []
    for row in rows[[qty_column, "uom", "base_uom", "lbs_per_case"]].itertuples(index=False):
        qty, uom, base_uom, lbs_per_case = row
        if pd.isna(qty) or pd.isna(base_uom):
            converted.append(None)
            continue
        lbs = None if pd.isna(lbs_per_case) else float(lbs_per_case)
        converted.append(convert_to_base_uom(float(qty), uom, base_uom, lbs))
    return pd.Series(pd.array(converted, dtype="Float64"), index=rows.index)
