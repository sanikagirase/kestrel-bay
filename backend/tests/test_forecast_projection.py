from datetime import date, timedelta

import pytest

from app.forecast.projection import (
    Booking,
    ItemContext,
    Lot,
    Supply,
    analyze_item,
    combine_demand,
    fifo_lots,
    harbor_cost,
    order_status,
    stockout_date,
)

AS_OF = date(2026, 11, 16)


def make_context(**overrides) -> ItemContext:
    """A simple case item: 100 cs on hand, 20 cs/week forecast, 14-day lead, 7-day safety."""
    values = dict(
        item_code="TEST",
        base_uom="CS",
        lbs_per_case=10.0,
        reorderable=True,
        not_reorderable_reason=None,
        lead_time_days=14,
        safety_days=7,
        sellable_lots=[Lot("NB", "L1", 100.0, date(2028, 1, 1), 50.0)],
        supplies=[],
        bookings=[],
        forecast=[(AS_OF + timedelta(weeks=i), 20.0) for i in range(26)],
        trend_multiplier=1.0,
        harbor_cost_per_pallet_month=25.0,
        cases_per_pallet=50.0,
    )
    values.update(overrides)
    return ItemContext(**values)


# --- projection math -----------------------------------------------------------


def test_projection_is_on_hand_plus_incoming_minus_demand() -> None:
    context = make_context(supplies=[Supply("po", "PO-1", 50.0, AS_OF + timedelta(days=15))])
    result = analyze_item(context, AS_OF)
    endings = [round(week.ending) for week in result.projection[:5]]
    assert endings == [80, 60, 90, 70, 50]


def test_manual_orders_flow_in_like_pos() -> None:
    context = make_context(supplies=[Supply("manual", "Manual #1", 40.0, AS_OF + timedelta(days=7))])
    assert analyze_item(context, AS_OF).projection[1].ending == pytest.approx(100 - 40 + 40)


def test_bookings_land_on_ship_week() -> None:
    context = make_context(bookings=[Booking(AS_OF + timedelta(days=9), 50.0, "G01")])
    projection = analyze_item(context, AS_OF).projection
    assert projection[1].booked == 50
    assert projection[1].consumption == 50  # bigger than the 20 cs forecast
    assert projection[0].consumption == 20


def test_combine_demand_modes() -> None:
    assert combine_demand(20, 50, consume_forecast=True) == 50
    assert combine_demand(20, 5, consume_forecast=True) == 20
    assert combine_demand(20, 5, consume_forecast=False) == 25


def test_trend_multiplier_scales_forecast() -> None:
    result = analyze_item(make_context(trend_multiplier=1.5), AS_OF)
    assert result.projection[0].forecast == 30


def test_count_adjustments_reduce_on_hand() -> None:
    lots = [Lot("NB", "L1", 100.0, date(2028, 1, 1), 50.0), Lot("NB", "ADJ-1", -6.0, None, None, True)]
    assert analyze_item(make_context(sellable_lots=lots), AS_OF).run_out.on_hand == 94


# --- run-out ---------------------------------------------------------------------


def test_stockout_date_interpolated_within_week() -> None:
    result = analyze_item(make_context(), AS_OF)
    # 100 cs / 20 per week: week 5 (Dec 14) starts with 20 and uses 20 -> out by the end of that week.
    assert result.run_out.stockout_date == date(2026, 12, 20)


def test_no_stockout_when_covered() -> None:
    lots = [Lot("NB", "L1", 10_000.0, date(2028, 1, 1), 50.0)]
    result = analyze_item(make_context(sellable_lots=lots), AS_OF)
    assert result.run_out.stockout_date is None
    assert result.run_out.status == "ok"


@pytest.mark.parametrize(
    ("stockout", "expected"),
    [
        (date(2026, 12, 6), "order_now"),   # before today + 14 + 7 = Dec 7
        (date(2026, 12, 7), "order_soon"),  # within the next two weeks
        (date(2026, 12, 20), "order_soon"),
        (date(2026, 12, 21), "ok"),
        (None, "ok"),
    ],
)
def test_order_status_thresholds(stockout, expected) -> None:
    assert order_status(stockout, 14, 7, AS_OF) == expected


def test_suggested_quantity_covers_lead_safety_and_cycle() -> None:
    # Horizon = 14 + 7 + 28 = 49 days = 7 weeks x 20 = 140; minus on hand 100 and incoming 0 = 40.
    result = analyze_item(make_context(), AS_OF)
    assert result.run_out.horizon_days == 49
    assert result.run_out.suggested_qty == 40
    with_po = analyze_item(make_context(supplies=[Supply("po", "PO-1", 30.0, AS_OF + timedelta(days=10))]), AS_OF)
    assert with_po.run_out.suggested_qty == 10


def test_suggested_quantity_rounds_up_and_shows_cases_for_lb_items() -> None:
    lots = [Lot("NB", "L1", 100.0, date(2028, 1, 1), 2.0)]
    forecast = [(AS_OF + timedelta(weeks=i), 20.3) for i in range(26)]
    result = analyze_item(make_context(base_uom="LB", lbs_per_case=16.5, sellable_lots=lots, forecast=forecast), AS_OF)
    assert result.run_out.suggested_qty == 43  # 142.1 - 100 = 42.1 -> 43
    assert result.run_out.suggested_cases_approx == 3


def test_gap_only_when_incoming_already_covers_the_window() -> None:
    lots = [Lot("NB", "L1", 10.0, date(2028, 1, 1), 50.0)]
    supplies = [Supply("po", "PO-9", 500.0, AS_OF + timedelta(days=14))]
    result = analyze_item(make_context(sellable_lots=lots, supplies=supplies), AS_OF)
    assert result.run_out.status == "order_now"
    assert result.run_out.suggested_qty == 0
    assert result.run_out.gap_only
    assert result.run_out.back_in_stock_date == AS_OF + timedelta(days=14)


def test_not_reorderable_items_never_say_order() -> None:
    lots = [Lot("NB", "L1", 5.0, date(2028, 1, 1), 50.0)]
    context = make_context(sellable_lots=lots, reorderable=False, not_reorderable_reason="likely inactive")
    assert analyze_item(context, AS_OF).run_out.status == "no_reorder"


def test_stockout_date_when_already_empty() -> None:
    result = analyze_item(make_context(sellable_lots=[]), AS_OF)
    assert stockout_date(result.projection) == AS_OF


# --- stuck with ----------------------------------------------------------------------


def test_lot_inside_six_month_line_is_fully_at_risk() -> None:
    lots = [Lot("HCS", "OLD", 300.0, AS_OF + timedelta(days=90), 60.0)]
    stuck = analyze_item(make_context(sellable_lots=lots), AS_OF).stuck
    assert stuck.lot_risks[0].reason == "inside_line"
    assert stuck.lot_risks[0].qty_at_risk == 300
    assert stuck.value_at_risk == pytest.approx(300 * 60)


def test_lot_that_crosses_line_before_it_sells_through() -> None:
    # Crosses the line in 4 weeks; 4 weeks x 20 = 80 sold first-in-first-out -> 120 left.
    lots = [Lot("NB", "L1", 200.0, AS_OF + timedelta(days=182 + 28), 10.0)]
    stuck = analyze_item(make_context(sellable_lots=lots), AS_OF).stuck
    risk = stuck.lot_risks[0]
    assert risk.reason == "will_cross"
    assert risk.qty_at_risk == pytest.approx(120)


def test_fifo_sells_oldest_lot_first() -> None:
    lots = [
        Lot("NB", "NEW", 100.0, AS_OF + timedelta(days=182 + 28), 10.0),
        Lot("NB", "OLD", 50.0, AS_OF + timedelta(days=182 + 21), 10.0),
    ]
    risks = {risk.lot_no: risk for risk in analyze_item(make_context(sellable_lots=lots), AS_OF).stuck.lot_risks}
    # OLD crosses after 3 weeks (60 sold): fully sold. NEW crosses after 4 weeks (80 sold): 150 - 80 = 70 left.
    assert risks["OLD"].qty_at_risk == 0
    assert risks["NEW"].qty_at_risk == pytest.approx(70)


def test_fifo_takes_adjustments_from_oldest_lot() -> None:
    lots = [Lot("NB", "B", 10.0, date(2028, 1, 1), 1.0), Lot("NB", "A", 5.0, date(2027, 1, 1), 1.0), Lot("NB", "ADJ", -7.0, None, None, True)]
    ordered = fifo_lots(lots)
    assert [(lot.lot_no, lot.qty) for lot in ordered] == [("A", 0.0), ("B", 8.0)]


def test_excess_cover() -> None:
    lots = [Lot("NB", "L1", 1000.0, date(2029, 1, 1), 10.0)]
    stuck = analyze_item(make_context(sellable_lots=lots), AS_OF).stuck
    # Limit = 2 + 1 + 12 = 15 weeks; 1000 / 20 = 50 weeks of cover; excess = 1000 - 15 x 20 = 700.
    assert stuck.cover_limit_weeks == pytest.approx(15)
    assert stuck.weeks_of_cover == pytest.approx(50)
    assert stuck.excess_qty == pytest.approx(700)
    assert stuck.is_stuck


def test_no_demand_means_all_excess() -> None:
    lots = [Lot("HCS", "L1", 140.0, date(2029, 1, 1), 26.69)]
    forecast = [(AS_OF + timedelta(weeks=i), 0.0) for i in range(26)]
    stuck = analyze_item(make_context(sellable_lots=lots, forecast=forecast), AS_OF).stuck
    assert stuck.excess_qty == 140
    assert stuck.harbor_qty == 140


def test_harbor_cost_by_pallet() -> None:
    context = make_context()
    assert harbor_cost(1050, context) == (21, 525.0)
    assert harbor_cost(1, context) == (1, 25.0)
    assert harbor_cost(0, context) == (0, 0.0)


def test_healthy_item_not_stuck() -> None:
    assert not analyze_item(make_context(), AS_OF).stuck.is_stuck
