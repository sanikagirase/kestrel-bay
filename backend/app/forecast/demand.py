"""Weekly demand history, stockout imputation and the 26-week seasonal forecast.

Pure pandas: no FastAPI or database imports. Weeks always start on Monday.

Method (documented in README):
1. Weekly demand = real demand lines only (see ``app.cleaning.sales``), by ship week.
2. Stockout weeks (an every-week seller drops to ~zero and then recovers) are
   censored demand, not zero demand. They are imputed from the item's normal
   week x how much its category sold that week relative to normal.
3. Forecast week W = last year's same calendar week (W - 52 weeks), smoothed with
   a 3-week centered average. For Lent items, last year's Lent is lined up with
   next year's Lent (2027 starts ~1 week earlier).
4. Trend multiplier defaults to 1.0: with one year of data there are only ~2
   overlapping weeks to compare, which is not enough to trust a YoY trend.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from app.config import (
    FORECAST_WEEKS,
    HOLIDAY_WINDOW,
    IMPUTATION_WINDOW_WEEKS,
    LENT_CATEGORIES,
    LENT_SEASONS,
    SMOOTHING_WINDOW_WEEKS,
    STOCKOUT_LOW_FRACTION,
    STOCKOUT_MAX_RUN_WEEKS,
    STOCKOUT_MIN_SELLING_SHARE,
    TREND_COMPARISON_WEEKS,
)

ONE_WEEK = timedelta(days=7)
ONE_YEAR_OF_WEEKS = timedelta(weeks=52)


@dataclass
class ImputedWeek:
    week: date
    value: float
    category_index: float


@dataclass
class TrendInfo:
    """Information only: recent weeks vs the same weeks last year (not applied)."""

    recent_total: float
    last_year_total: float
    overlap_weeks: int
    ratio: float | None


@dataclass
class ItemForecast:
    item_code: str
    history: pd.DataFrame
    """Columns: week, demand (actual), imputed (value or NaN), is_stockout, used (actual or imputed), smoothed."""
    forecast: pd.DataFrame
    """Columns: week, qty, source_week, lent_shifted. Base forecast before the trend multiplier."""
    imputed_weeks: list[ImputedWeek] = field(default_factory=list)
    normal_week: float | None = None
    trend: TrendInfo | None = None
    note: str | None = None


# --- Weeks ---------------------------------------------------------------------


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def history_weeks(first_sale: date, as_of: date) -> list[date]:
    """Full weeks of history: first Monday on/after the first sale to the last week before today.

    The export starts on Saturday Nov 1 2025, so that partial week is dropped.
    """
    first_monday = monday_of(first_sale)
    if first_monday < first_sale:
        first_monday += ONE_WEEK
    last_monday = monday_of(as_of) - ONE_WEEK
    weeks: list[date] = []
    week = first_monday
    while week <= last_monday:
        weeks.append(week)
        week += ONE_WEEK
    return weeks


def forecast_weeks(as_of: date, count: int = FORECAST_WEEKS) -> list[date]:
    start = monday_of(as_of)
    return [start + ONE_WEEK * offset for offset in range(count)]


def weekly_demand_matrix(sales: pd.DataFrame, item_codes: list[str], as_of: date) -> pd.DataFrame:
    """Weeks x items table of real demand (in each item's base unit).

    ``sales`` is the cleaned sales table; only ``is_demand`` lines count.
    """
    demand = sales[sales["is_demand"]]
    weeks = history_weeks(min(demand["ship_date"]), as_of)
    matrix = demand.pivot_table(index="week_start", columns="item_code", values="qty_base", aggfunc="sum")
    matrix = matrix.reindex(index=weeks, columns=item_codes).fillna(0.0).astype(float)
    matrix.index.name = "week"
    return matrix


def is_holiday_week(week: date) -> bool:
    """True if the week starts inside the holiday window (Nov 16 - Jan 17)."""
    (start_month, start_day), (end_month, end_day) = HOLIDAY_WINDOW
    month_day = (week.month, week.day)
    return month_day >= (start_month, start_day) or month_day <= (end_month, end_day)


# --- Stockouts -----------------------------------------------------------------


def detect_stockout_weeks(
    weekly: pd.Series,
    min_selling_share: float = STOCKOUT_MIN_SELLING_SHARE,
    low_fraction: float = STOCKOUT_LOW_FRACTION,
    max_run_weeks: int = STOCKOUT_MAX_RUN_WEEKS,
) -> list[date]:
    """Weeks where an item that normally sells every week sold (almost) nothing.

    Dana: "Last December we ran out of 16/20 shrimp ten days before Christmas."
    SHR-1620 sold 0 cs from mid-December to early January after 60-115 cs/week.
    That's censored demand: customers wanted it and we had none.

    A run of low weeks counts only if:
    - the item sold in at least ``min_selling_share`` of weeks,
    - each week is <= ``low_fraction`` x the item's median selling week,
    - sales resume afterwards (a gap that never ends is a discontinued item, e.g.
      PAN-1012, not a stockout), and the run has sales before it,
    - the run is at most ``max_run_weeks`` long.
    """
    if weekly.empty:
        return []
    selling = weekly[weekly > 0]
    if len(selling) / len(weekly) < min_selling_share:
        return []
    threshold = low_fraction * float(selling.median())
    is_low = (weekly <= threshold).tolist()
    weeks = list(weekly.index)

    stockouts: list[date] = []
    position = 0
    while position < len(weeks):
        if not is_low[position]:
            position += 1
            continue
        run_end = position
        while run_end + 1 < len(weeks) and is_low[run_end + 1]:
            run_end += 1
        has_sales_before = position > 0
        has_sales_after = run_end + 1 < len(weeks)
        run_length = run_end - position + 1
        if has_sales_before and has_sales_after and run_length <= max_run_weeks:
            stockouts.extend(weeks[position: run_end + 1])
        position = run_end + 1
    return stockouts


def normal_week(weekly: pd.Series, run: list[date], excluded: set[date], window_weeks: int) -> float:
    """Median demand in non-holiday weeks within ``window_weeks`` of the stockout run."""
    window_start = min(run) - ONE_WEEK * window_weeks
    window_end = max(run) + ONE_WEEK * window_weeks
    reference = [
        week for week in weekly.index
        if window_start <= week <= window_end and week not in excluded and not is_holiday_week(week)
    ]
    if not reference:
        return float(weekly[weekly > 0].median())
    return float(weekly[reference].median())


def category_index(
    matrix: pd.DataFrame,
    peers: list[str],
    week: date,
    peer_normals: dict[str, float],
) -> float:
    """How much the category sold in ``week`` relative to normal, from the other items in it.

    E.g. 1.5 means the other shrimp items sold 50% more than their normal week
    (holiday uplift); 0.55 means the post-Christmas lull.
    """
    usable = [peer for peer in peers if peer_normals.get(peer, 0) > 0]
    if not usable:
        return 1.0
    actual = float(matrix.loc[week, usable].sum())
    normal = sum(peer_normals[peer] for peer in usable)
    return actual / normal if normal > 0 else 1.0


def impute_stockouts(
    matrix: pd.DataFrame,
    categories: dict[str, str],
    stockouts: dict[str, list[date]],
) -> tuple[pd.DataFrame, dict[str, list[ImputedWeek]], dict[str, float]]:
    """Replace stockout weeks with what the item would likely have sold.

    imputed = item's normal week (surrounding non-holiday weeks) x category index
    for that week (other items in the same category, vs their own normal week).
    Returns the filled matrix, the imputed weeks per item and each item's normal week.
    """
    filled = matrix.copy()
    details: dict[str, list[ImputedWeek]] = {}
    normals: dict[str, float] = {}
    stocked_out_weeks = {item: set(weeks) for item, weeks in stockouts.items()}

    for item_code, weeks in stockouts.items():
        if not weeks:
            continue
        excluded = stocked_out_weeks[item_code]
        item_normal = normal_week(matrix[item_code], weeks, excluded, IMPUTATION_WINDOW_WEEKS)
        normals[item_code] = item_normal
        peers = [
            code for code, category in categories.items()
            if category == categories[item_code] and code != item_code and code in matrix.columns
        ]
        peer_normals = {
            peer: normal_week(matrix[peer], weeks, stocked_out_weeks.get(peer, set()), IMPUTATION_WINDOW_WEEKS)
            for peer in peers
        }
        item_details: list[ImputedWeek] = []
        for week in weeks:
            peers_selling = [peer for peer in peers if week not in stocked_out_weeks.get(peer, set())]
            index = category_index(matrix, peers_selling, week, peer_normals)
            value = item_normal * index
            filled.loc[week, item_code] = value
            item_details.append(ImputedWeek(week=week, value=value, category_index=index))
        details[item_code] = item_details
    return filled, details, normals


# --- Forecast ------------------------------------------------------------------


def lent_shift(category: str, target_week: date) -> timedelta | None:
    """How far back to look for a Lent week, if ``target_week`` is in next Lent's window.

    Last year's Lent weeks are lined up with this year's: Lent 2026 began Feb 18,
    Lent 2027 begins Feb 10, so 2027 Lent weeks map to 51 weeks earlier, not 52.
    The window runs from the week before Ash Wednesday to the week after Easter.
    """
    if category not in LENT_CATEGORIES:
        return None
    this_year = LENT_SEASONS.get(target_week.year)
    last_year = LENT_SEASONS.get(target_week.year - 1)
    if not this_year or not last_year:
        return None
    window_start = monday_of(this_year[0]) - ONE_WEEK
    window_end = monday_of(this_year[1]) + ONE_WEEK
    if not window_start <= target_week <= window_end:
        return None
    return monday_of(this_year[0]) - monday_of(last_year[0])


def source_week(category: str, target_week: date) -> tuple[date, bool]:
    """Which history week a forecast week copies, and whether the Lent shift applied."""
    shift = lent_shift(category, target_week)
    if shift is not None:
        return target_week - shift, True
    return target_week - ONE_YEAR_OF_WEEKS, False


def smooth(weekly: pd.Series, window: int = SMOOTHING_WINDOW_WEEKS) -> pd.Series:
    """Centered moving average (edges average whatever weeks exist)."""
    return weekly.rolling(window, center=True, min_periods=1).mean()


def seasonal_forecast(smoothed: pd.Series, category: str, as_of: date, weeks: int = FORECAST_WEEKS) -> pd.DataFrame:
    """Forecast = smoothed demand in the same calendar week last year.

    Dana: "right now last month's sales is October, which is slow, and December
    won't be." Copying last year's calendar weeks carries December and Lent forward.
    If a source week is missing, fall back to the average of the last 8 weeks.
    """
    fallback = float(smoothed.tail(TREND_COMPARISON_WEEKS).mean()) if len(smoothed) else 0.0
    rows = []
    for week in forecast_weeks(as_of, weeks):
        source, shifted = source_week(category, week)
        qty = float(smoothed[source]) if source in smoothed.index else fallback
        rows.append({"week": week, "qty": max(qty, 0.0), "source_week": source, "lent_shifted": shifted})
    return pd.DataFrame(rows)


def trend_info(weekly: pd.Series, as_of: date, weeks: int = TREND_COMPARISON_WEEKS) -> TrendInfo:
    """Last ``weeks`` weeks vs the same weeks a year earlier, where both exist.

    With data starting Nov 2025, only ~2 weeks overlap, so this is shown for
    information and never applied automatically.
    """
    recent_weeks = [monday_of(as_of) - ONE_WEEK * offset for offset in range(1, weeks + 1)]
    pairs = [
        (week, week - ONE_YEAR_OF_WEEKS) for week in recent_weeks
        if week in weekly.index and (week - ONE_YEAR_OF_WEEKS) in weekly.index
    ]
    recent = float(sum(weekly[week] for week, _ in pairs))
    last_year = float(sum(weekly[prior] for _, prior in pairs))
    ratio = recent / last_year if last_year > 0 else None
    return TrendInfo(recent_total=recent, last_year_total=last_year, overlap_weeks=len(pairs), ratio=ratio)


def forecast_items(sales: pd.DataFrame, items: pd.DataFrame, as_of: date) -> dict[str, ItemForecast]:
    """Build the history (with imputed stockouts) and base forecast for every frozen, non-dead item.

    Likely-inactive items (no sales in 90+ days) get a zero forecast: repeating
    last year's sales for an item nobody buys any more would hide dead stock.
    """
    scope = items[items["is_frozen"] & (items["status"] != "dead")]
    codes = scope["item_code"].tolist()
    categories = dict(zip(scope["item_code"], scope["category"]))
    matrix = weekly_demand_matrix(sales, codes, as_of)

    stockouts = {code: detect_stockout_weeks(matrix[code]) for code in codes}
    filled, imputed, normals = impute_stockouts(matrix, categories, stockouts)

    results: dict[str, ItemForecast] = {}
    for row in scope.itertuples():
        code = row.item_code
        used = filled[code]
        smoothed = smooth(used)
        stockout_set = set(stockouts[code])
        imputed_by_week = {week.week: week.value for week in imputed.get(code, [])}
        history = pd.DataFrame(
            {
                "week": list(matrix.index),
                "demand": matrix[code].tolist(),
                "imputed": [imputed_by_week.get(week) for week in matrix.index],
                "is_stockout": [week in stockout_set for week in matrix.index],
                "used": used.tolist(),
                "smoothed": smoothed.tolist(),
            }
        )
        forecast = seasonal_forecast(smoothed, row.category, as_of)
        note = None
        if bool(row.likely_inactive):
            forecast["qty"] = 0.0
            note = "No sales in 90+ days: treated as inactive, so no future demand is assumed."
        results[code] = ItemForecast(
            item_code=code,
            history=history,
            forecast=forecast,
            imputed_weeks=imputed.get(code, []),
            normal_week=normals.get(code),
            trend=trend_info(matrix[code], as_of),
            note=note,
        )
    return results
