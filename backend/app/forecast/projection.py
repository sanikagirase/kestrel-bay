"""Weekly stock projection, run-out, suggested order quantity and "stuck with" analysis.

Pure Python/pandas: callers pass plain dataclasses in and get dataclasses back.

Projection (one row per week from AS_OF_DATE):
    sellable on hand
  + incoming POs (on their ETA)            Dana: "I have to check open POs or I'll double order."
  + Dana's manual orders (on her date)     Dana: "I want to be able to tell it 'I've handled this one.'"
  - demand: forecast and open customer orders (on ship date), combined per
            ``OPEN_ORDERS_CONSUME_FORECAST``.  Dana: "That stock is already spoken for."
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.config import (
    CATCH_WEIGHT_LBS_PER_CASE,
    EXCESS_COVER_EXTRA_WEEKS,
    FORECAST_WEEKS,
    HARBOR_LOCATION,
    OPEN_ORDERS_CONSUME_FORECAST,
    ORDER_CYCLE_WEEKS,
    ORDER_SOON_WINDOW_DAYS,
    SHELF_LIFE_LINE_DAYS,
)

ONE_WEEK = timedelta(days=7)
OrderStatus = Literal["order_now", "order_soon", "ok", "no_reorder"]


# --- Inputs ----------------------------------------------------------------------


@dataclass(frozen=True)
class Lot:
    location: str
    lot_no: str | None
    qty: float
    expiry_date: date | None
    unit_cost: float | None
    is_adjustment: bool = False


@dataclass(frozen=True)
class Supply:
    """Stock arriving: an open PO line or one of Dana's manual orders."""

    source: Literal["po", "manual"]
    reference: str
    qty: float
    eta: date


@dataclass(frozen=True)
class Booking:
    """An open customer order (booked, not shipped)."""

    ship_date: date
    qty: float
    customer: str


@dataclass(frozen=True)
class ItemContext:
    """Everything the projection needs for one item, already in the item's base unit."""

    item_code: str
    base_uom: str
    lbs_per_case: float | None
    reorderable: bool
    not_reorderable_reason: str | None
    lead_time_days: int | None
    safety_days: int
    sellable_lots: list[Lot]
    supplies: list[Supply]
    bookings: list[Booking]
    forecast: list[tuple[date, float]]
    """(week start, base forecast) for the next 26 weeks, before the trend multiplier."""
    trend_multiplier: float = 1.0
    harbor_cost_per_pallet_month: float = 0.0
    cases_per_pallet: float = 50.0


# --- Outputs ---------------------------------------------------------------------


@dataclass
class ProjectionWeek:
    week: date
    starting: float
    arrivals: float
    booked: float
    forecast: float
    consumption: float
    ending: float


@dataclass
class RunOut:
    status: OrderStatus
    stockout_date: date | None
    back_in_stock_date: date | None
    """When the projection turns positive again after the stockout (an arrival), if within 26 weeks."""
    gap_only: bool
    """Runs out, but stock already on order covers the order window: expedite, don't reorder."""
    order_arrives_if_placed_today: date | None
    order_by_date: date | None
    """Last day to order so it lands before the stockout plus safety stock."""
    suggested_qty: float
    suggested_cases_approx: float | None
    horizon_days: int
    horizon_demand: float
    supply_in_horizon: float
    on_hand: float


@dataclass
class LotRisk:
    location: str
    lot_no: str | None
    qty: float
    expiry_date: date | None
    shelf_line_date: date | None
    days_to_shelf_line: int | None
    qty_at_risk: float
    value_at_risk: float
    reason: Literal["inside_line", "will_cross", "none"]


@dataclass
class StuckResult:
    is_stuck: bool
    qty_at_risk: float
    value_at_risk: float
    lot_risks: list[LotRisk]
    weeks_of_cover: float | None
    cover_limit_weeks: float
    excess_qty: float
    excess_value: float
    harbor_qty: float
    harbor_pallets: int
    harbor_monthly_cost: float
    reasons: list[str] = field(default_factory=list)


@dataclass
class ItemResult:
    projection: list[ProjectionWeek]
    run_out: RunOut
    stuck: StuckResult


# --- Projection --------------------------------------------------------------------


def week_index(day: date, first_week: date, weeks: int) -> int:
    """Which projection week a date lands in; anything already past lands in week 0."""
    offset = (day - first_week).days // 7
    return min(max(offset, 0), weeks - 1)


def combine_demand(forecast: float, booked: float, consume_forecast: bool = OPEN_ORDERS_CONSUME_FORECAST) -> float:
    """Stock used in a week.

    consume_forecast=True: max(forecast, booked). Booked orders are part of the
    demand the forecast predicts, so they "consume" the forecast; a booking
    bigger than the forecast still counts in full.
    consume_forecast=False: forecast + booked.
    """
    if consume_forecast:
        return max(forecast, booked)
    return forecast + booked


def on_hand_total(lots: list[Lot]) -> float:
    """Sellable stock, including (negative) count adjustments."""
    return sum(lot.qty for lot in lots)


def project_weeks(context: ItemContext, as_of: date) -> list[ProjectionWeek]:
    """Week-by-week stock level.

    Arrivals count from the start of their week and bookings on their ship
    week; a weekly grid is as precise as a weekly forecast allows.
    """
    weeks = len(context.forecast)
    first_week = context.forecast[0][0]
    arrivals = [0.0] * weeks
    booked = [0.0] * weeks
    for supply in context.supplies:
        arrivals[week_index(supply.eta, first_week, weeks)] += supply.qty
    for booking in context.bookings:
        booked[week_index(booking.ship_date, first_week, weeks)] += booking.qty

    rows: list[ProjectionWeek] = []
    level = on_hand_total(context.sellable_lots)
    for index, (week, base_forecast) in enumerate(context.forecast):
        forecast = base_forecast * context.trend_multiplier
        consumption = combine_demand(forecast, booked[index])
        ending = level + arrivals[index] - consumption
        rows.append(
            ProjectionWeek(
                week=week, starting=level, arrivals=arrivals[index], booked=booked[index],
                forecast=forecast, consumption=consumption, ending=ending,
            )
        )
        level = ending
    return rows


def stockout_date(projection: list[ProjectionWeek]) -> date | None:
    """First day stock hits zero, interpolated inside the first week that ends at or below zero."""
    for row in projection:
        if row.ending > 0:
            continue
        available = row.starting + row.arrivals
        if available <= 0 or row.consumption <= 0:
            return row.week
        days_in = math.floor(7 * available / row.consumption)
        return row.week + timedelta(days=min(days_in, 6))
    return None


def back_in_stock_date(projection: list[ProjectionWeek], stockout: date | None, supplies: list[Supply]) -> date | None:
    """When stock comes back after the run-out: the ETA of the arrival that turns the projection positive.

    The projection is weekly (arrivals count from the start of their week), so
    the date shown is the real ETA, not the week start.
    """
    if stockout is None:
        return None
    for row in projection:
        if row.week > stockout and row.arrivals > 0 and row.ending > 0:
            week_end = row.week + ONE_WEEK
            etas = [supply.eta for supply in supplies if row.week <= supply.eta < week_end]
            return min(etas) if etas else row.week
    return None


def demand_through(projection: list[ProjectionWeek], start: date, days: int) -> float:
    """Consumption from ``start`` for ``days`` days, prorating the last partial week."""
    end = start + timedelta(days=days)
    total = 0.0
    for row in projection:
        week_end = row.week + ONE_WEEK
        overlap_start = max(row.week, start)
        overlap_end = min(week_end, end)
        overlap_days = (overlap_end - overlap_start).days
        if overlap_days > 0:
            total += row.consumption * overlap_days / 7
    return total


def order_status(
    stockout: date | None,
    lead_time_days: int,
    safety_days: int,
    as_of: date,
) -> OrderStatus:
    """Order now if we run out before an order placed today could land plus safety stock.

    Dana: "On imports I like about two weeks of extra stock on top, because ships
    slip." "Order soon" gives two more weeks of warning.
    """
    if stockout is None:
        return "ok"
    must_cover_until = as_of + timedelta(days=lead_time_days + safety_days)
    if stockout < must_cover_until:
        return "order_now"
    if stockout < must_cover_until + timedelta(days=ORDER_SOON_WINDOW_DAYS):
        return "order_soon"
    return "ok"


def suggested_quantity(
    projection: list[ProjectionWeek],
    context: ItemContext,
    on_hand: float,
    horizon_days: int,
    as_of: date,
) -> tuple[float, float, float]:
    """How much to order now. Returns (suggested, horizon demand, supply within horizon).

    suggested = demand over (lead time + safety + 4-week cycle)
                - (on hand + incoming within that window)
    Booked customer orders are inside "demand" (see ``combine_demand``), which is
    the same as "- open orders" on the supply side. Rounded up to whole units.
    """
    horizon_demand = demand_through(projection, as_of, horizon_days)
    horizon_end = as_of + timedelta(days=horizon_days)
    incoming = sum(supply.qty for supply in context.supplies if supply.eta < horizon_end)
    shortfall = horizon_demand - (on_hand + incoming)
    return float(max(math.ceil(shortfall), 0)), horizon_demand, on_hand + incoming


def run_out(projection: list[ProjectionWeek], context: ItemContext, as_of: date) -> RunOut:
    on_hand = on_hand_total(context.sellable_lots)
    stockout = stockout_date(projection)
    back_in_stock = back_in_stock_date(projection, stockout, context.supplies)
    if not context.reorderable or context.lead_time_days is None:
        return RunOut(
            status="no_reorder", stockout_date=stockout, back_in_stock_date=back_in_stock, gap_only=False,
            order_arrives_if_placed_today=None,
            order_by_date=None, suggested_qty=0.0, suggested_cases_approx=None, horizon_days=0,
            horizon_demand=0.0, supply_in_horizon=0.0, on_hand=on_hand,
        )
    lead, safety = context.lead_time_days, context.safety_days
    horizon_days = lead + safety + ORDER_CYCLE_WEEKS * 7
    suggested, horizon_demand, supply = suggested_quantity(projection, context, on_hand, horizon_days, as_of)
    status = order_status(stockout, lead, safety, as_of)
    order_by = stockout - timedelta(days=lead + safety) if stockout else None
    cases_approx = None
    if context.base_uom == "LB" and context.lbs_per_case:
        cases_approx = math.ceil(suggested / context.lbs_per_case)
    return RunOut(
        status=status,
        stockout_date=stockout,
        back_in_stock_date=back_in_stock,
        gap_only=status in ("order_now", "order_soon") and suggested == 0,
        order_arrives_if_placed_today=as_of + timedelta(days=lead),
        order_by_date=order_by,
        suggested_qty=suggested,
        suggested_cases_approx=cases_approx,
        horizon_days=horizon_days,
        horizon_demand=horizon_demand,
        supply_in_horizon=supply,
        on_hand=on_hand,
    )


# --- Stuck with ----------------------------------------------------------------------


def shelf_line_date(expiry: date | None) -> date | None:
    """The day a lot drops inside six months of shelf life.

    Dana: "nobody will take it with less than six months left. Once a lot is
    inside six months, I'm discounting it or dumping it."
    """
    return expiry - timedelta(days=SHELF_LIFE_LINE_DAYS) if expiry else None


def fifo_lots(lots: list[Lot]) -> list[Lot]:
    """Real lots oldest-expiry first, with count adjustments taken off the oldest lots."""
    real = sorted((lot for lot in lots if not lot.is_adjustment), key=lambda lot: lot.expiry_date or date.max)
    adjustment = sum(lot.qty for lot in lots if lot.is_adjustment)
    adjusted: list[Lot] = []
    for lot in real:
        take = min(lot.qty, -adjustment) if adjustment < 0 else 0.0
        adjustment += take
        adjusted.append(Lot(lot.location, lot.lot_no, lot.qty - take, lot.expiry_date, lot.unit_cost))
    return adjusted


def lot_risks(lots: list[Lot], projection: list[ProjectionWeek], as_of: date) -> list[LotRisk]:
    """For each lot, how much will still be here when it crosses the 6-month line.

    Simulates selling oldest-expiry first (FIFO). A lot already inside the line is
    fully at risk; a lot crossing later is at risk for whatever demand hasn't
    used up by then. Lots crossing after the forecast horizon are not at risk yet.
    """
    horizon_end = projection[-1].week + ONE_WEEK if projection else as_of
    risks: list[LotRisk] = []
    used_before = 0.0
    for lot in fifo_lots(lots):
        line = shelf_line_date(lot.expiry_date)
        cumulative_end = used_before + lot.qty
        if line is None or line >= horizon_end:
            qty_at_risk, reason = 0.0, "none"
        elif line <= as_of:
            qty_at_risk, reason = lot.qty, "inside_line"
        else:
            sold_by_line = demand_through(projection, as_of, (line - as_of).days)
            qty_at_risk = min(max(cumulative_end - max(sold_by_line, used_before), 0.0), lot.qty)
            reason = "will_cross" if qty_at_risk > 0.5 else "none"
        risks.append(
            LotRisk(
                location=lot.location, lot_no=lot.lot_no, qty=lot.qty, expiry_date=lot.expiry_date,
                shelf_line_date=line, days_to_shelf_line=(line - as_of).days if line else None,
                qty_at_risk=qty_at_risk, value_at_risk=qty_at_risk * (lot.unit_cost or 0.0), reason=reason,
            )
        )
        used_before = cumulative_end
    return risks


def to_cases(qty: float, base_uom: str, lbs_per_case: float | None) -> float:
    """Cases, for pallet counts. Catch-weight items have no case weight, so we assume one."""
    if base_uom == "LB":
        return qty / (lbs_per_case or CATCH_WEIGHT_LBS_PER_CASE)
    return qty


def harbor_cost(cases: float, context: ItemContext) -> tuple[int, float]:
    """Pallets and monthly storage cost at Harbor Cold Storage.

    Walt: "overflow goes to Harbor Cold Storage, and they charge by the pallet
    every month. Long stock sitting at Harbor is the worst case."
    """
    if cases <= 0 or context.cases_per_pallet <= 0:
        return 0, 0.0
    pallets = math.ceil(cases / context.cases_per_pallet)
    return pallets, pallets * context.harbor_cost_per_pallet_month


def stuck_with(projection: list[ProjectionWeek], context: ItemContext, as_of: date) -> StuckResult:
    """What Dana is sitting on: short-dated lots, lots that will go short-dated, and excess cover."""
    lots = context.sellable_lots
    on_hand = max(on_hand_total(lots), 0.0)
    risks = lot_risks(lots, projection, as_of)
    expiry_qty = sum(risk.qty_at_risk for risk in risks)
    expiry_value = sum(risk.value_at_risk for risk in risks)

    weekly_demand = sum(row.consumption for row in projection) / len(projection) if projection else 0.0
    lead_weeks = (context.lead_time_days or 0) / 7
    cover_limit = lead_weeks + context.safety_days / 7 + EXCESS_COVER_EXTRA_WEEKS
    weeks_of_cover = on_hand / weekly_demand if weekly_demand > 0 else None
    excess_qty = 0.0
    if on_hand > 0 and (weeks_of_cover is None or weeks_of_cover > cover_limit):
        excess_qty = on_hand - cover_limit * weekly_demand
    real_lots = [lot for lot in lots if not lot.is_adjustment and lot.qty > 0]
    total_qty = sum(lot.qty for lot in real_lots)
    average_cost = sum(lot.qty * (lot.unit_cost or 0.0) for lot in real_lots) / total_qty if total_qty else 0.0
    excess_value = excess_qty * average_cost

    reasons: list[str] = []
    unit = context.base_uom.lower() if context.base_uom == "LB" else "cs"
    inside = [risk for risk in risks if risk.reason == "inside_line"]
    crossing = [risk for risk in risks if risk.reason == "will_cross"]
    if inside:
        reasons.append(f"{sum(r.qty_at_risk for r in inside):,.0f} {unit} already inside the 6-month line: discount or move now.")
    if crossing:
        first = min(crossing, key=lambda r: r.shelf_line_date or date.max)
        reasons.append(
            f"~{sum(r.qty_at_risk for r in crossing):,.0f} {unit} will still be here when it crosses the 6-month "
            f"line (first on {first.shelf_line_date:%b} {first.shelf_line_date.day})."
        )
    if excess_qty > 0:
        if weeks_of_cover is None:
            reasons.append("No expected demand: all of it is excess.")
        else:
            reasons.append(f"{weeks_of_cover:.0f} weeks of cover (more than {cover_limit:.0f}).")

    at_risk_lot_keys = {(r.location, r.lot_no) for r in risks if r.qty_at_risk > 0}
    harbor_lots = [
        lot for lot in real_lots
        if lot.location == HARBOR_LOCATION and (excess_qty > 0 or (lot.location, lot.lot_no) in at_risk_lot_keys)
    ]
    harbor_qty = sum(lot.qty for lot in harbor_lots)
    pallets, monthly = harbor_cost(to_cases(harbor_qty, context.base_uom, context.lbs_per_case), context)
    if harbor_qty > 0:
        reasons.append(f"{harbor_qty:,.0f} {unit} at Harbor (~{pallets} pallets, ~${monthly:,.0f}/month).")

    qty_at_risk = max(expiry_qty, excess_qty)
    value_at_risk = max(expiry_value, excess_value)
    return StuckResult(
        is_stuck=qty_at_risk > 0.5,
        qty_at_risk=qty_at_risk,
        value_at_risk=value_at_risk,
        lot_risks=risks,
        weeks_of_cover=weeks_of_cover,
        cover_limit_weeks=cover_limit,
        excess_qty=excess_qty,
        excess_value=excess_value,
        harbor_qty=harbor_qty,
        harbor_pallets=pallets,
        harbor_monthly_cost=monthly,
        reasons=reasons,
    )


def analyze_item(context: ItemContext, as_of: date) -> ItemResult:
    """Run the projection, run-out and stuck-with analysis for one item."""
    if not context.forecast:
        raise ValueError(f"{context.item_code} has no forecast weeks (expected {FORECAST_WEEKS})")
    projection = project_weeks(context, as_of)
    return ItemResult(projection=projection, run_out=run_out(projection, context, as_of), stuck=stuck_with(projection, context, as_of))
