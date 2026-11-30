"""Plain-English reasons and the "How this was calculated" breakdown.

Dana: "If it says I'm out in three weeks, I want to click in and see what I
have, what I'm selling and what's coming." Every number shown in a reason comes
straight from the projection; nothing is recomputed here.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from app.config import LENT_CATEGORIES, OPEN_ORDERS_CONSUME_FORECAST
from app.forecast.projection import ItemContext, ItemResult, Supply

SEASONAL_JUMP = 1.3
"""Mention seasonality when the peak forecast week is 30%+ above recent weekly sales."""
BOOKED_SHARE_OF_STOCK = 0.75
"""Mention total bookings when they are 75%+ of sellable stock (e.g. CRAB-SNW5)."""
BIG_BOOKING_FACTOR = 1.0
"""Mention a single booking when it alone is bigger than the forecast for its week."""


@dataclass(frozen=True)
class ExplainFacts:
    """Context for wording that isn't part of the projection maths."""

    vendor_name: str | None
    country: str | None
    system_lead_time_days: int | None
    category: str
    hold_qty: float
    recent_weekly_avg: float
    past_due_references: frozenset[str]
    supply_etas_original: dict[str, date | None]


def unit_label(base_uom: str) -> str:
    return "lb" if base_uom == "LB" else "cs"


def short_date(day: date) -> str:
    return f"{day:%b} {day.day}"


def number(qty: float) -> str:
    return f"{qty:,.0f}"


def lead_time_label(context: ItemContext, facts: ExplainFacts) -> str:
    """'Vietnam 12 wks'."""
    weeks = (context.lead_time_days or 0) / 7
    place = facts.country or facts.vendor_name or "vendor"
    return f"{place} {weeks:.0f} wks"


def next_supply_sentence(context: ItemContext, facts: ExplainFacts, unit: str) -> str:
    if not context.supplies:
        return "Nothing on order."
    first: Supply = min(context.supplies, key=lambda supply: supply.eta)
    if first.source == "manual":
        return f"Your order of {number(first.qty)} {unit} lands ~{short_date(first.eta)}."
    if first.reference in facts.past_due_references:
        original = facts.supply_etas_original.get(first.reference)
        was = f" (vendor said {short_date(original)})" if original else ""
        return f"{first.reference} is past due{was}, still on the water: now ~{short_date(first.eta)}."
    return f"Next PO arrives ~{short_date(first.eta)} ({lead_time_label(context, facts)})."


def bookings_sentence(context: ItemContext, result: ItemResult, unit: str) -> str | None:
    if not context.bookings:
        return None
    total = sum(booking.qty for booking in context.bookings)
    on_hand = result.run_out.on_hand
    if on_hand > 0 and total >= BOOKED_SHARE_OF_STOCK * on_hand:
        return f"{number(total)} {unit} already booked vs {number(on_hand)} on hand."
    forecast_by_week = {row.week: row.forecast for row in result.projection}
    biggest = max(context.bookings, key=lambda booking: booking.qty)
    week = biggest.ship_date - timedelta(days=biggest.ship_date.weekday())
    if biggest.qty >= BIG_BOOKING_FACTOR * forecast_by_week.get(week, 0.0):
        return f"{number(biggest.qty)} {unit} booked for {short_date(biggest.ship_date)}."
    return None


def seasonal_sentence(context: ItemContext, result: ItemResult, facts: ExplainFacts, unit: str) -> str | None:
    """Call out the holiday / Lent bump when it is coming within the order window."""
    horizon_days = (context.lead_time_days or 28) + context.safety_days
    horizon_end = result.projection[0].week + timedelta(days=horizon_days)
    window = [row for row in result.projection if row.week < horizon_end]
    if not window or facts.recent_weekly_avg <= 0:
        return None
    peak = max(window, key=lambda row: row.forecast)
    if peak.forecast < SEASONAL_JUMP * facts.recent_weekly_avg:
        return None
    if peak.week.month in (11, 12, 1):
        label = "Holiday demand"
    elif peak.week.month in (2, 3, 4) and facts.category in LENT_CATEGORIES:
        label = "Lent demand"
    else:
        label = "Seasonal demand"
    return (
        f"{label} peaks ~{number(peak.forecast)} {unit}/wk (week of {short_date(peak.week)}) "
        f"vs ~{number(facts.recent_weekly_avg)} now."
    )


def order_reason_parts(context: ItemContext, result: ItemResult, facts: ExplainFacts) -> list[str]:
    """Sentences explaining the order status, most important first."""
    unit = unit_label(context.base_uom)
    run_out = result.run_out
    parts: list[str] = []
    if run_out.status == "no_reorder":
        parts.append(f"Not suggested for reorder: {context.not_reorderable_reason}.")
    elif run_out.gap_only and run_out.stockout_date:
        back = f" until ~{short_date(run_out.back_in_stock_date)}" if run_out.back_in_stock_date else ""
        parts.append(
            f"Out ~{short_date(run_out.stockout_date)}{back}. Stock already on order covers the order window, "
            "so no new order is needed; ask the vendor to expedite."
        )
    elif run_out.stockout_date:
        parts.append(f"Out ~{short_date(run_out.stockout_date)}.")
    else:
        parts.append(f"Covered for the next {len(result.projection)} weeks.")

    if run_out.status != "no_reorder":
        parts.append(next_supply_sentence(context, facts, unit))
    booking = bookings_sentence(context, result, unit)
    if booking:
        parts.append(booking)
    seasonal = seasonal_sentence(context, result, facts, unit)
    if seasonal and run_out.status != "no_reorder":
        parts.append(seasonal)
    arrives = run_out.order_arrives_if_placed_today
    too_late = run_out.stockout_date and arrives and arrives > run_out.stockout_date
    if run_out.status == "order_now" and not run_out.gap_only and too_late:
        parts.append(f"An order placed today lands ~{short_date(arrives)}, after the run-out.")
    if facts.hold_qty > 0:
        parts.append(f"{number(facts.hold_qty)} {unit} on hold not counted.")
    return parts


def order_reason(context: ItemContext, result: ItemResult, facts: ExplainFacts) -> str:
    return " ".join(order_reason_parts(context, result, facts))


def stuck_reason(result: ItemResult) -> str:
    return " ".join(result.stuck.reasons)


def calculation_breakdown(context: ItemContext, result: ItemResult, facts: ExplainFacts) -> list[dict[str, str]]:
    """Every number in the run-out and order formula, in plain language."""
    unit = unit_label(context.base_uom)
    run_out = result.run_out
    lines: list[dict[str, str]] = []

    def add(label: str, value: str, detail: str = "") -> None:
        lines.append({"label": label, "value": value, "detail": detail})

    by_location: dict[str, float] = {}
    adjustments = 0.0
    for lot in context.sellable_lots:
        if lot.is_adjustment:
            adjustments += lot.qty
        else:
            by_location[lot.location] = by_location.get(lot.location, 0.0) + lot.qty
    split = ", ".join(f"{location} {number(qty)}" for location, qty in sorted(by_location.items()))
    if adjustments:
        split += f", count adjustments {number(adjustments)}"
    add("Sellable on hand", f"{number(run_out.on_hand)} {unit}", f"NB, PVD and Harbor pooled ({split}). Hold, damaged, expired not counted.")
    if facts.hold_qty:
        add("On QA hold (not counted)", f"{number(facts.hold_qty)} {unit}", "May come back if it passes QA.")

    po_supplies = [s for s in context.supplies if s.source == "po"]
    manual_supplies = [s for s in context.supplies if s.source == "manual"]
    add(
        "Incoming POs",
        f"{number(sum(s.qty for s in po_supplies))} {unit}",
        "; ".join(f"{s.reference} {number(s.qty)} ~{short_date(s.eta)}" for s in sorted(po_supplies, key=lambda s: s.eta))
        or "None open.",
    )
    if manual_supplies:
        add(
            "Your orders (not in BlueTide yet)",
            f"{number(sum(s.qty for s in manual_supplies))} {unit}",
            "; ".join(f"{number(s.qty)} ~{short_date(s.eta)}" for s in manual_supplies),
        )
    add(
        "Open customer orders",
        f"{number(sum(b.qty for b in context.bookings))} {unit}",
        "Booked, not shipped; subtracted on their ship date.",
    )
    total_forecast = sum(row.forecast for row in result.projection)
    trend = f" x trend {context.trend_multiplier:g}" if context.trend_multiplier != 1 else ""
    add(
        f"Forecast, next {len(result.projection)} weeks",
        f"{number(total_forecast)} {unit}",
        f"Same weeks last year, 3-week smoothed{trend}. Recent sales ~{number(facts.recent_weekly_avg)} {unit}/wk.",
    )
    add(
        "How bookings and forecast combine",
        "larger of the two" if OPEN_ORDERS_CONSUME_FORECAST else "added together",
        "Each week uses the larger of forecast and booked orders, so booked orders aren't counted twice."
        if OPEN_ORDERS_CONSUME_FORECAST
        else "Each week subtracts forecast plus booked orders.",
    )
    if run_out.status == "no_reorder":
        add("Reorder", "not suggested", context.not_reorderable_reason or "")
        return lines

    system = f" (BlueTide says {facts.system_lead_time_days})" if facts.system_lead_time_days not in (None, context.lead_time_days) else ""
    add("Lead time", f"{context.lead_time_days} days", f"{facts.vendor_name or ''}{system}.")
    add("Safety stock", f"{context.safety_days} days", "Extra cover because ships slip.")
    add(
        "Run-out date",
        short_date(run_out.stockout_date) if run_out.stockout_date else "not within 26 weeks",
        "First week the projected stock reaches zero.",
    )
    if run_out.order_arrives_if_placed_today:
        must_cover = run_out.order_arrives_if_placed_today + timedelta(days=context.safety_days)
        add(
            "Order status",
            run_out.status.replace("_", " "),
            f"Order now if we run out before {short_date(must_cover)} (today + lead time + safety); "
            "order soon if within 2 weeks after that.",
        )
    add(
        "Suggested order",
        f"{number(run_out.suggested_qty)} {unit}"
        + (f" (~{number(run_out.suggested_cases_approx)} cs)" if run_out.suggested_cases_approx else ""),
        f"Demand over {run_out.horizon_days} days (lead + safety + 4-week cycle) {number(run_out.horizon_demand)} "
        f"- (on hand + incoming in that window) {number(run_out.supply_in_horizon)}, rounded up.",
    )
    return lines
