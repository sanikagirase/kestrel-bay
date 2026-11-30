from datetime import date, timedelta

import pandas as pd
import pytest

from app.config import AS_OF_DATE
from app.forecast.demand import (
    category_index,
    detect_stockout_weeks,
    forecast_items,
    history_weeks,
    is_holiday_week,
    smooth,
    source_week,
)


@pytest.fixture(scope="module")
def forecasts(cleaned):
    return forecast_items(cleaned.sales, cleaned.items, AS_OF_DATE)


def weekly(values: list[float], start: date = date(2026, 1, 5)) -> pd.Series:
    return pd.Series(values, index=[start + timedelta(weeks=i) for i in range(len(values))], dtype=float)


# --- weeks ----------------------------------------------------------------------


def test_history_weeks_are_full_weeks_up_to_last_week() -> None:
    weeks = history_weeks(date(2025, 11, 1), AS_OF_DATE)
    assert weeks[0] == date(2025, 11, 3)  # Nov 1 2025 is a Saturday: partial week dropped
    assert weeks[-1] == date(2026, 11, 9)
    assert all(week.weekday() == 0 for week in weeks)


def test_holiday_window() -> None:
    assert is_holiday_week(date(2025, 12, 15))
    assert is_holiday_week(date(2026, 1, 12))
    assert not is_holiday_week(date(2026, 1, 19))
    assert not is_holiday_week(date(2025, 11, 10))


# --- stockouts ------------------------------------------------------------------


STEADY = [50, 55, 60, 52, 58, 49, 51, 57, 53, 50]


def test_detects_zero_run_with_sales_resuming() -> None:
    series = weekly(STEADY + [0, 0, 0] + STEADY)
    assert detect_stockout_weeks(series) == list(series.index[10:13])


def test_near_zero_counts_as_stockout() -> None:
    series = weekly(STEADY + [3, 0] + STEADY)
    assert detect_stockout_weeks(series) == list(series.index[10:12])


def test_occasional_seller_is_not_checked() -> None:
    series = weekly([50, 55, 60, 0, 0, 0, 48, 52, 50])  # sells in only 6 of 9 weeks
    assert detect_stockout_weeks(series) == []


def test_gap_that_never_ends_is_not_a_stockout() -> None:
    series = weekly([9, 8, 9, 7, 0, 0, 0, 0, 0, 0])
    assert detect_stockout_weeks(series) == []


def test_sporadic_seller_has_no_stockouts() -> None:
    series = weekly([10, 0, 0, 12, 0, 0, 9, 0, 0, 11])
    assert detect_stockout_weeks(series) == []


def test_only_shr_1620_has_stockouts_in_the_data(forecasts) -> None:
    with_stockouts = {code: f.imputed_weeks for code, f in forecasts.items() if f.imputed_weeks}
    assert set(with_stockouts) == {"SHR-1620"}
    weeks = [week.week for week in with_stockouts["SHR-1620"]]
    assert weeks == [date(2025, 12, 15), date(2025, 12, 22), date(2025, 12, 29)]


def test_category_index() -> None:
    matrix = pd.DataFrame({"A": [100.0], "B": [50.0]}, index=[date(2025, 12, 15)])
    assert category_index(matrix, ["A", "B"], date(2025, 12, 15), {"A": 50.0, "B": 25.0}) == pytest.approx(2.0)
    assert category_index(matrix, [], date(2025, 12, 15), {}) == 1.0


def test_shr_1620_stockout_imputed_at_holiday_level(forecasts) -> None:
    shr = forecasts["SHR-1620"]
    imputed = {week.week: week for week in shr.imputed_weeks}
    assert shr.normal_week == pytest.approx(57, abs=5)
    # Week of Dec 15: other shrimp sold ~2x normal, so the imputed week is ~holiday level, not zero.
    assert imputed[date(2025, 12, 15)].category_index > 1.5
    assert imputed[date(2025, 12, 15)].value > 90
    # After Christmas the category dips; imputation follows it rather than a flat uplift.
    assert imputed[date(2025, 12, 29)].category_index < 1.0
    assert all(week.value > 0 for week in shr.imputed_weeks)


def test_shr_1620_december_forecast_is_holiday_level_not_zero(forecasts) -> None:
    forecast = forecasts["SHR-1620"].forecast
    december = forecast[[week.month == 12 for week in forecast["week"]]]
    october_level = forecasts["SHR-1620"].history.tail(6)["demand"].mean()
    assert (december["qty"] > 30).all()
    assert december.head(3)["qty"].mean() > 1.3 * october_level
    first_half = december[[week.day <= 14 for week in december["week"]]]
    assert first_half["qty"].max() > 100


# --- forecast mechanics ------------------------------------------------------------


def test_smoothing_is_centered_three_week_average() -> None:
    smoothed = smooth(weekly([0, 30, 60, 30, 0]))
    assert smoothed.tolist() == pytest.approx([15, 30, 40, 30, 15])


def test_forecast_uses_same_calendar_week_last_year(forecasts) -> None:
    forecast = forecasts["SHR-1620"].forecast
    assert forecast.iloc[0]["week"] == date(2026, 11, 16)
    assert forecast.iloc[0]["source_week"] == date(2025, 11, 17)
    assert len(forecast) == 26


def test_lent_weeks_shift_one_week_earlier_for_whitefish() -> None:
    # Lent 2027 starts Feb 10 (week of Feb 8); Lent 2026 started Feb 18 (week of Feb 16).
    assert source_week("Groundfish", date(2027, 2, 8)) == (date(2026, 2, 16), True)
    assert source_week("Groundfish", date(2027, 3, 22)) == (date(2026, 3, 30), True)
    assert source_week("Groundfish", date(2027, 5, 3)) == (date(2026, 5, 4), False)
    assert source_week("Shrimp", date(2027, 2, 8)) == (date(2026, 2, 9), False)


def test_whitefish_forecast_peaks_in_lent_2027(forecasts) -> None:
    forecast = forecasts["COD-FIL"].forecast.set_index("week")["qty"]
    lent = forecast[[date(2027, 2, 15) <= week <= date(2027, 3, 22) for week in forecast.index]]
    january = forecast[[week.month == 1 for week in forecast.index]]
    assert lent.mean() > 1.7 * january.mean()


def test_likely_inactive_items_forecast_zero(forecasts) -> None:
    for code in ("PAN-1012", "SHR-6170", "TIL-FIL"):
        assert (forecasts[code].forecast["qty"] == 0).all()
        assert forecasts[code].note


def test_trend_info_has_only_two_overlapping_weeks(forecasts) -> None:
    trend = forecasts["SHR-1620"].trend
    assert trend.overlap_weeks == 2
    assert trend.ratio == pytest.approx(117 / 114)


def test_cruise_order_not_in_history(forecasts) -> None:
    history = forecasts["SHR-1620"].history.set_index("week")
    assert history.loc[date(2026, 4, 13), "demand"] < 100
