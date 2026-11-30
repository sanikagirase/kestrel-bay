from datetime import date

import pandas as pd
import pytest

from app.cleaning.common import convert_to_base_uom, normalize_item_code, parse_iso_or_us_date


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("COD-LOIN ", "COD-LOIN"),
        ("Sal-Por6", "SAL-POR6"),
        ("shr-1620 ", "SHR-1620"),
        ("  SHR-1620", "SHR-1620"),
        ("SHR-1620", "SHR-1620"),
        (None, ""),
    ],
)
def test_normalize_item_code(raw: str | None, expected: str) -> None:
    assert normalize_item_code(raw) == expected


def test_parse_mixed_dates_explicitly() -> None:
    parsed = parse_iso_or_us_date(pd.Series(["2026-03-04", "03/04/2026", "12/01/2025", "", "garbage"]))
    assert parsed.dt.date.tolist()[:3] == [date(2026, 3, 4), date(2026, 3, 4), date(2025, 12, 1)]
    assert parsed.iloc[3:].isna().all()


def test_us_date_is_month_first_not_day_first() -> None:
    parsed = parse_iso_or_us_date(pd.Series(["04/03/2026"]))
    assert parsed.dt.date.iloc[0] == date(2026, 4, 3)


@pytest.mark.parametrize(
    ("qty", "from_uom", "base_uom", "lbs_per_case", "expected"),
    [
        (132, "LB", "CS", 13.2, 10.0),
        (220, "LB", "CS", 10.0, 22.0),
        (3, "CS", "LB", 16.5, 49.5),
        (5, "CS", "CS", None, 5),
        (100, "LB", "CS", None, None),
    ],
)
def test_convert_to_base_uom(qty, from_uom, base_uom, lbs_per_case, expected) -> None:
    assert convert_to_base_uom(qty, from_uom, base_uom, lbs_per_case) == expected
