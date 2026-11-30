"""Clean items.csv: merge duplicate codes, normalize status/category, parse pack size."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from app.cleaning.common import DataIssue, blank_to_none, normalize_item_codes, parse_iso_date, to_number

SOURCE = "items.csv"
KG_TO_LB = 2.20462

ACTIVE_STATUS_VALUES = {"", "ACTIVE", "A"}
DISCONTINUED_STATUS_VALUES = {"DISC", "DISCONTINUED"}
DEAD_CODE_PREFIX = "ZZ"
FRESH_STORAGE = "FRESH"
FRESH_CATEGORY = "Fresh"

# Pack-size phrases that mean "this item is sold by weight".
# Dana: "Salmon sides, because they're catch weight ... The bulk pollock blocks too."
_WEIGHT_TRACKED_PATTERN = re.compile(r"catch\s*wt|per\s*lb|block")
# "6x2.2lb", "5 x 2 lb", "5x2#", "10/2#": N inner packs of M units each.
_MULTI_PACK_PATTERN = re.compile(r"^(?P<count>\d+(?:\.\d+)?)\s*[x/]\s*(?P<each>\d+(?:\.\d+)?)\s*(?P<unit>lb|#|kg)$")
# "10 lb cs", "10#", "15 lb case", "5kg", "16.5 lb block": one weight per case.
_SINGLE_PACK_PATTERN = re.compile(r"^(?P<weight>\d+(?:\.\d+)?)\s*(?P<unit>lb|#|kg)(?:\s*(?:cs|case|block))?$")


@dataclass(frozen=True)
class PackSize:
    """Result of parsing BlueTide's free-text pack size."""

    lbs_per_case: float | None
    tracked_in_lb: bool
    parsed: bool


def _to_pounds(amount: float, unit: str) -> float:
    return amount * KG_TO_LB if unit == "kg" else amount


def parse_pack_size(text: object) -> PackSize:
    """Turn a free-text pack size into pounds per case.

    Dana: "The pack size is on the item, but it's whatever someone typed, like
    '10 lb cs' or '4x2.5lb'. It's not a number."

    Rules:
    - ``NxM lb`` / ``N/M#`` / ``N x M lb``: N packs of M lb -> N*M lb per case.
    - ``N lb``, ``N#``, ``N lb cs``, ``N lb case``: N lb per case. ``#`` means pounds.
    - ``N kg``: converted to pounds (5 kg = 11.023 lb).
    - ``catch wt``, ``per lb`` and ``... block``: the item is tracked in pounds.
      A block still has a nominal weight (16.5 lb), kept for approximate case counts.
    - Anything else (including blank) is *unparsed*: we never treat it as zero.
    """
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return PackSize(None, False, False)
    normalized = re.sub(r"\s+", " ", str(text).strip().lower())
    if normalized == "":
        return PackSize(None, False, False)

    tracked_in_lb = bool(_WEIGHT_TRACKED_PATTERN.search(normalized))

    multi = _MULTI_PACK_PATTERN.match(normalized)
    if multi:
        pounds = float(multi["count"]) * _to_pounds(float(multi["each"]), multi["unit"])
        return PackSize(round(pounds, 3), tracked_in_lb, True)

    single = _SINGLE_PACK_PATTERN.match(normalized)
    if single:
        pounds = _to_pounds(float(single["weight"]), single["unit"])
        return PackSize(round(pounds, 3), tracked_in_lb, True)

    if tracked_in_lb:
        return PackSize(None, True, True)
    return PackSize(None, False, False)


def normalize_status(raw_status: object, item_code: str) -> str:
    """Map BlueTide's status variants to active / discontinued / dead.

    - Active / A / active / blank -> active.
    - DISC / Discontinued -> discontinued.
    - Any code starting with ZZ is dead regardless of status. Dana: "Anything
      starting with ZZ is from the old system ... people don't always set it."
      (ZZ-SCL-0002 says Active and is still dead.)
    """
    if item_code.startswith(DEAD_CODE_PREFIX):
        return "dead"
    value = "" if raw_status is None or pd.isna(raw_status) else str(raw_status).strip().upper()
    if value in DISCONTINUED_STATUS_VALUES:
        return "discontinued"
    if value in ACTIVE_STATUS_VALUES:
        return "active"
    return "active"


def normalize_category(raw_category: object) -> str:
    """'groundfish', 'SALMON', 'shrimp' and 'SHRIMP' become 'Groundfish', 'Salmon', 'Shrimp'."""
    if raw_category is None or pd.isna(raw_category):
        return "Unknown"
    value = str(raw_category).strip()
    return value.title() if value else "Unknown"


def _is_missing(value: object) -> bool:
    return value is None or (not isinstance(value, (list, tuple)) and pd.isna(value))


def _completeness_score(row: pd.Series) -> int:
    """How many of the fields Dana's merge rule cares about are filled in."""
    return sum(1 for column in ("shelf_life_months", "status", "upc") if not _is_missing(row[column]))


def merge_duplicate_items(items: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Collapse rows whose codes normalize to the same item.

    The preferred row is the one with non-null shelf life, status and UPC (the
    original record). Fields still missing are filled from the other rows.
    """
    issues: list[DataIssue] = []
    merged_rows: list[pd.Series] = []
    for code, group in items.groupby("item_code", sort=True):
        if len(group) == 1:
            row = group.iloc[0].copy()
            row["source_codes"] = row["raw_item_code"]
            merged_rows.append(row)
            continue
        ranked = group.assign(_score=group.apply(_completeness_score, axis=1))
        ranked = ranked.sort_values("_score", ascending=False, kind="stable").drop(columns="_score")
        preferred = ranked.iloc[0].copy()
        for _, other in ranked.iloc[1:].iterrows():
            for column in ranked.columns:
                if _is_missing(preferred[column]) and not _is_missing(other[column]):
                    preferred[column] = other[column]
        variants = [repr(value) for value in group["raw_item_code"]]
        preferred["source_codes"] = " | ".join(group["raw_item_code"])
        merged_rows.append(preferred)
        issues.append(
            DataIssue(
                source=SOURCE,
                code=f"items.merged.{code}",
                kind="merged",
                title=f"Merged duplicate item code {code}",
                detail=f"{', '.join(variants)} are the same item after trimming spaces and uppercasing. "
                f"Kept the row with shelf life/status/UPC filled in. The same variants are merged in "
                f"sales, inventory and POs.",
                row_count=len(group) - 1,
                item_codes=[code],
            )
        )
    return pd.DataFrame(merged_rows).reset_index(drop=True), issues


def clean_items(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Clean the item master.

    Output columns: item_code, description, category, storage, pack_size,
    sell_uom, base_uom, lbs_per_case, pack_size_parsed, vendor_code,
    shelf_life_months, status, raw_status, upc, default_bin, created_date,
    is_frozen, source_codes.
    """
    issues: list[DataIssue] = []
    items = pd.DataFrame(
        {
            "raw_item_code": raw["item_code"].astype(str),
            "item_code": normalize_item_codes(raw["item_code"]),
            "description": raw["description"].astype(str).str.strip(),
            "raw_category": raw["category"],
            "storage": raw["storage"].astype(str).str.strip().str.upper(),
            "pack_size": blank_to_none(raw["pack_size"]),
            "sell_uom": raw["sell_uom"].astype(str).str.strip().str.upper(),
            "vendor_code": blank_to_none(raw["vendor_code"]),
            "shelf_life_months": blank_to_none(raw["shelf_life_months"]),
            "status": blank_to_none(raw["status"]),
            "upc": blank_to_none(raw["upc"]),
            "default_bin": blank_to_none(raw["default_bin"]),
            "created_date": blank_to_none(raw["created_date"]),
        }
    )
    items, merge_issues = merge_duplicate_items(items)
    issues.extend(merge_issues)

    items["raw_status"] = items["status"]
    items["status"] = [normalize_status(s, c) for s, c in zip(items["raw_status"], items["item_code"])]
    items["category"] = items["raw_category"].map(normalize_category)
    items["shelf_life_months"] = to_number(items["shelf_life_months"].fillna(""))
    items["created_date"] = parse_iso_date(items["created_date"].fillna("")).dt.date

    packs = items["pack_size"].map(parse_pack_size)
    items["lbs_per_case"] = [p.lbs_per_case for p in packs]
    items["pack_size_parsed"] = [p.parsed for p in packs]
    items["base_uom"] = [
        "LB" if (sell == "LB" or pack.tracked_in_lb) else "CS" for sell, pack in zip(items["sell_uom"], packs)
    ]
    items["is_frozen"] = (items["storage"] != FRESH_STORAGE) & (items["category"] != FRESH_CATEGORY)

    issues.extend(_status_issues(items))
    issues.extend(_category_issues(items))
    issues.extend(_pack_size_issues(items))
    issues.extend(_scope_issues(items))

    columns = [
        "item_code", "description", "category", "storage", "pack_size", "sell_uom", "base_uom",
        "lbs_per_case", "pack_size_parsed", "vendor_code", "shelf_life_months", "status", "raw_status",
        "upc", "default_bin", "created_date", "is_frozen", "source_codes",
    ]
    return items[columns].sort_values("item_code").reset_index(drop=True), issues


def _status_issues(items: pd.DataFrame) -> list[DataIssue]:
    issues: list[DataIssue] = []
    raw_upper = items["raw_status"].fillna("").str.upper()
    blank_status = items[items["raw_status"].isna() & (items["status"] == "active")]
    if len(blank_status):
        issues.append(
            DataIssue(
                SOURCE, "items.status_blank", "info", "Blank status treated as active",
                "Status was empty; treated as active (Active / A / active / blank all mean active).",
                row_count=len(blank_status), item_codes=blank_status["item_code"].tolist(),
            )
        )
    dead = items[items["status"] == "dead"]
    dead_marked_active = dead[raw_upper[dead.index].isin(ACTIVE_STATUS_VALUES)]
    issues.append(
        DataIssue(
            SOURCE, "items.dead_zz", "excluded", "ZZ items treated as dead",
            "Codes starting with ZZ are from the old system and are never reordered, whatever the status says. "
            f"Still marked active in BlueTide: {', '.join(dead_marked_active['item_code']) or 'none'}.",
            row_count=len(dead), item_codes=dead["item_code"].tolist(),
        )
    )
    return issues


def _category_issues(items: pd.DataFrame) -> list[DataIssue]:
    changed = items[items["raw_category"].astype(str).str.strip() != items["category"]]
    if changed.empty:
        return []
    pairs = sorted({f"'{raw}' -> {clean}" for raw, clean in zip(changed["raw_category"], changed["category"])})
    return [
        DataIssue(
            SOURCE, "items.category_case", "converted", "Category spelling normalized",
            "; ".join(pairs), row_count=len(changed), item_codes=changed["item_code"].tolist(),
        )
    ]


def _pack_size_issues(items: pd.DataFrame) -> list[DataIssue]:
    issues: list[DataIssue] = []
    unparsed = items[~items["pack_size_parsed"]]
    if len(unparsed):
        issues.append(
            DataIssue(
                SOURCE, "items.pack_size_unparsed", "flagged", "Pack size could not be read",
                "No pounds-per-case available, so case/pound conversions for these items are skipped "
                "(never treated as zero). Fix the pack size in Settings or BlueTide.",
                row_count=len(unparsed), item_codes=unparsed["item_code"].tolist(),
            )
        )
    by_weight = items[items["base_uom"] == "LB"]
    issues.append(
        DataIssue(
            SOURCE, "items.tracked_in_lb", "info", "Items tracked in pounds",
            "Catch weight, per-lb and block items are counted in LB; everything else in cases.",
            row_count=len(by_weight), item_codes=by_weight["item_code"].tolist(),
        )
    )
    return issues


def _scope_issues(items: pd.DataFrame) -> list[DataIssue]:
    fresh = items[~items["is_frozen"]]
    return [
        DataIssue(
            SOURCE, "items.fresh_out_of_scope", "excluded", "Fresh items out of scope",
            "Fresh (day-boat) items are bought daily and Dana doesn't need help with them. "
            "Their stock, sales and POs are excluded.",
            row_count=len(fresh), item_codes=fresh["item_code"].tolist(),
        )
    ]


def flag_likely_inactive(
    items: pd.DataFrame,
    last_sale_dates: pd.Series,
    as_of: date,
    inactive_after_days: int,
) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Mark active frozen items with no invoiced sale in ``inactive_after_days`` as likely inactive.

    Dana: "Some items we just stopped buying." These are not recommended for
    reorder, but their stock still shows up on the "stuck with" list.
    ``last_sale_dates`` is indexed by item_code (values are ``date`` or NaT).
    """
    cutoff = as_of - timedelta(days=inactive_after_days)
    result = items.copy()
    result["last_sale_date"] = result["item_code"].map(last_sale_dates)
    candidates = (result["status"] == "active") & result["is_frozen"]
    no_recent = result["last_sale_date"].map(lambda d: d is None or pd.isna(d) or d < cutoff)
    result["likely_inactive"] = candidates & no_recent
    flagged = result[result["likely_inactive"]]
    details = ", ".join(
        f"{row.item_code} (last sale {row.last_sale_date if pd.notna(row.last_sale_date) else 'never'})"
        for row in flagged.itertuples()
    )
    issues = [
        DataIssue(
            "sales_lines.csv", "items.likely_inactive", "flagged", f"No sales in {inactive_after_days}+ days",
            f"Treated as likely inactive: not suggested for reorder, but any stock still counts as 'stuck with'. "
            f"{details}.",
            row_count=len(flagged), item_codes=flagged["item_code"].tolist(),
        )
    ]
    return result, issues
