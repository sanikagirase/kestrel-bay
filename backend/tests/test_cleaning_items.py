from datetime import date

import pandas as pd
import pytest

from app.cleaning.items import PackSize, normalize_category, normalize_status, parse_pack_size
from tests.conftest import issue_by_code

# Every distinct pack size in items.csv, with the pounds per case we expect.
PACK_SIZE_CASES: list[tuple[str, float | None, bool]] = [
    ("10 lb cs", 10.0, False),
    ("10lb cs", 10.0, False),
    ("10 LB CS", 10.0, False),
    ("10#", 10.0, False),
    ("10 lb", 10.0, False),
    ("10lb", 10.0, False),
    ("15lb", 15.0, False),
    ("15 lb case", 15.0, False),
    ("15 lb cs", 15.0, False),
    ("20 lb cs", 20.0, False),
    ("30 lb cs", 30.0, False),
    ("30lb", 30.0, False),
    ("5 lb cs", 5.0, False),
    ("5kg", 11.023, False),
    ("6x2.2lb", 13.2, False),
    ("4x2.5lb", 10.0, False),
    ("6x1lb", 6.0, False),
    ("6x2lb", 12.0, False),
    ("5x2lb", 10.0, False),
    ("5 x 2 lb", 10.0, False),
    ("5x2#", 10.0, False),
    ("10x2lb", 20.0, False),
    ("10/2#", 20.0, False),
    ("4x3lb", 12.0, False),
    ("16.5 lb block", 16.5, True),
    ("catch wt", None, True),
    ("per lb", None, True),
]


@pytest.mark.parametrize(("text", "lbs", "tracked_in_lb"), PACK_SIZE_CASES)
def test_parse_pack_size(text: str, lbs: float | None, tracked_in_lb: bool) -> None:
    result = parse_pack_size(text)
    assert result.parsed
    assert result.tracked_in_lb == tracked_in_lb
    if lbs is None:
        assert result.lbs_per_case is None
    else:
        assert result.lbs_per_case == pytest.approx(lbs, abs=0.001)


def test_every_pack_size_in_the_export_is_covered(raw_frames) -> None:
    distinct = {value for value in raw_frames["items"]["pack_size"] if value.strip()}
    assert distinct == {text for text, _, _ in PACK_SIZE_CASES}


@pytest.mark.parametrize("text", ["", "   ", None, "a box", "lots"])
def test_unparseable_pack_size_is_never_zero(text: str | None) -> None:
    assert parse_pack_size(text) == PackSize(None, False, False)


@pytest.mark.parametrize(
    ("raw", "code", "expected"),
    [
        ("Active", "SHR-1620", "active"),
        ("A", "PAN-1012", "active"),
        ("active", "SHR-3140C", "active"),
        ("", "LOB-MEAT", "active"),
        (None, "LOB-MEAT", "active"),
        ("DISC", "X-1", "discontinued"),
        ("Discontinued", "X-1", "discontinued"),
        ("Active", "ZZ-SCL-0002", "dead"),
        ("DISC", "ZZ-SHR-0001", "dead"),
    ],
)
def test_normalize_status(raw: str | None, code: str, expected: str) -> None:
    assert normalize_status(raw, code) == expected


@pytest.mark.parametrize(("raw", "expected"), [("groundfish", "Groundfish"), ("SALMON", "Salmon"), ("SHRIMP", "Shrimp"), ("shrimp", "Shrimp")])
def test_normalize_category(raw: str, expected: str) -> None:
    assert normalize_category(raw) == expected


def test_duplicate_codes_merge_into_one_item(cleaned) -> None:
    items = cleaned.items.set_index("item_code")
    assert items.index.is_unique
    for code in ("COD-LOIN", "SAL-POR6", "SHR-1620"):
        assert code in items.index
    assert not any(code != code.strip().upper() for code in items.index)


def test_merge_prefers_row_with_shelf_life_status_and_upc(cleaned) -> None:
    items = cleaned.items.set_index("item_code")
    assert items.loc["COD-LOIN", "description"] == "COD LOIN 8-10OZ IQF"
    assert items.loc["COD-LOIN", "shelf_life_months"] == 18
    assert items.loc["SHR-1620", "upc"] == "030931011872"
    assert items.loc["SAL-POR6", "raw_status"] == "Active"


def test_zz_items_are_dead_even_if_active(cleaned) -> None:
    items = cleaned.items.set_index("item_code")
    assert items.loc["ZZ-SCL-0002", "status"] == "dead"
    assert (items[items.index.str.startswith("ZZ")]["status"] == "dead").all()


def test_fresh_items_are_out_of_scope(cleaned) -> None:
    items = cleaned.items
    fresh = items[~items["is_frozen"]]
    assert set(fresh["item_code"]) == {"FR-COD", "FR-FLK", "FR-HAD", "FR-HAL", "FR-SCAL", "FR-SWD"}
    assert set(fresh["vendor_code"]) == {"BBD"}


def test_weight_tracked_items_use_lb(cleaned) -> None:
    items = cleaned.items.set_index("item_code")
    for code in ("POL-BLK", "SAL-SIDE", "SAL-SIDE-SK"):
        assert items.loc[code, "base_uom"] == "LB"
    assert items.loc["SHR-1620", "base_uom"] == "CS"
    assert items.loc["CAL-RING", "lbs_per_case"] == pytest.approx(13.2)


def test_categories_are_normalized(cleaned) -> None:
    categories = set(cleaned.items["category"])
    assert "SHRIMP" not in categories and "groundfish" not in categories and "SALMON" not in categories
    assert {"Shrimp", "Groundfish", "Salmon"} <= categories


def test_likely_inactive_items(cleaned) -> None:
    inactive = set(cleaned.items.loc[cleaned.items["likely_inactive"], "item_code"])
    assert inactive == {"PAN-1012", "SHR-6170", "TIL-FIL"}
    last_sale = cleaned.items.set_index("item_code")["last_sale_date"]
    assert last_sale["PAN-1012"] < date(2026, 3, 1)


def test_unparsed_pack_sizes_are_reported(cleaned) -> None:
    issue = issue_by_code(cleaned, "items.pack_size_unparsed")
    assert all(code.startswith("ZZ") for code in issue.item_codes)
    assert not pd.isna(issue.row_count)
