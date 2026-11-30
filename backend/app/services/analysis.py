"""Glue between the database and the pure forecast/projection code.

- ``store_forecasts``: save the output of ``forecast_items`` (seed time).
- ``recompute_projections``: load inputs for some or all items, run
  ``analyze_item`` and upsert ``item_projections``. Called by the seed script and
  after every write (manual order, PO ETA, setting).
"""

import dataclasses
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.cleaning.purchase_orders import estimate_eta
from app.config import AS_OF_DATE, DEFAULT_CASES_PER_PALLET, DEFAULT_HARBOR_COST_PER_PALLET_MONTH, HOLD_LOCATION
from app.forecast.demand import ItemForecast
from app.forecast.explain import ExplainFacts, calculation_breakdown, order_reason_parts, stuck_reason
from app.forecast.projection import Booking, ItemContext, ItemResult, Lot, Supply, analyze_item
from app.models import (
    AppSetting,
    InventoryLot,
    Item,
    ItemForecastRecord,
    ItemProjection,
    ItemSetting,
    ManualOrder,
    PoEtaOverride,
    PurchaseOrderLine,
    SalesLine,
    Vendor,
    VendorSetting,
)

RECENT_WEEKS = 8


# --- JSON helpers ---------------------------------------------------------------


def json_safe(value: Any) -> Any:
    """Dates to ISO strings, dataclasses to dicts, floats rounded for storage."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return json_safe(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float):
        return None if value != value else round(value, 3)
    return value


def parse_iso(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


# --- Forecast storage ----------------------------------------------------------


def forecast_record(forecast: ItemForecast) -> dict[str, Any]:
    history = [
        {
            "week": row.week,
            "demand": row.demand,
            "imputed": None if row.imputed is None or row.imputed != row.imputed else row.imputed,
            "is_stockout": bool(row.is_stockout),
            "used": row.used,
            "smoothed": row.smoothed,
        }
        for row in forecast.history.itertuples()
    ]
    weeks = [
        {"week": row.week, "qty": row.qty, "source_week": row.source_week, "lent_shifted": bool(row.lent_shifted)}
        for row in forecast.forecast.itertuples()
    ]
    return {
        "item_code": forecast.item_code,
        "history": json_safe(history),
        "forecast": json_safe(weeks),
        "imputed_weeks": json_safe(forecast.imputed_weeks),
        "normal_week": forecast.normal_week,
        "trend": json_safe(forecast.trend),
        "note": forecast.note,
    }


def store_forecasts(session: Session, forecasts: dict[str, ItemForecast]) -> None:
    session.execute(delete(ItemForecastRecord))
    for forecast in forecasts.values():
        session.add(ItemForecastRecord(**forecast_record(forecast)))
    session.flush()


# --- Settings ------------------------------------------------------------------


def app_setting_values(session: Session) -> dict[str, float]:
    values = {row.key: row.value for row in session.scalars(select(AppSetting))}
    values.setdefault("harbor_cost_per_pallet_month", DEFAULT_HARBOR_COST_PER_PALLET_MONTH)
    values.setdefault("cases_per_pallet", DEFAULT_CASES_PER_PALLET)
    return values


def effective_po_eta(line: PurchaseOrderLine, override: PoEtaOverride | None) -> date | None:
    """Dana's override wins over our re-estimate."""
    return override.eta if override else line.estimated_eta


def reestimate_po_etas(session: Session, vendor_code: str) -> None:
    """Recompute ETAs for a vendor's open PO lines after its lead time changed."""
    setting = session.get(VendorSetting, vendor_code)
    lead = setting.lead_time_days if setting else None
    lines = session.scalars(
        select(PurchaseOrderLine).where(PurchaseOrderLine.vendor_code == vendor_code, PurchaseOrderLine.is_open)
    )
    for line in lines:
        estimate = estimate_eta(line.vendor_code, line.order_date, line.expected_date, lead, line.is_past_due, AS_OF_DATE)
        line.estimated_eta = estimate.eta
        line.eta_basis = estimate.basis


# --- Inputs --------------------------------------------------------------------


def not_reorderable_reason(item: Item, vendor_setting: VendorSetting | None) -> str | None:
    """Why an item should never get an "order now", or None if it can be reordered."""
    if item.status == "discontinued":
        return "discontinued in BlueTide"
    if item.likely_inactive:
        last = f"since {item.last_sale_date:%b} {item.last_sale_date.day}" if item.last_sale_date else "in the last year"
        return f"no sales {last} (likely inactive)"
    if vendor_setting is None or not vendor_setting.is_reorder_vendor:
        return f"vendor {item.vendor_code} is not a reorder source"
    if vendor_setting.lead_time_days is None:
        return f"no lead time set for {item.vendor_code}"
    return None


def handled_label(manual_orders: list[ManualOrder]) -> str | None:
    """Badge text for "I've handled this" entries, e.g. 'Ordered 300 cs ~Jan 3'."""
    labels: list[str] = []
    for entry in manual_orders:
        if entry.kind == "order" and entry.qty and entry.eta:
            labels.append(f"Ordered {entry.qty:,.0f} ~{entry.eta:%b} {entry.eta.day}")
        elif entry.kind == "snooze" and entry.snooze_until and entry.snooze_until >= AS_OF_DATE:
            labels.append(f"Snoozed until {entry.snooze_until:%b} {entry.snooze_until.day}")
    return "; ".join(labels) or None


def recent_weekly_average(history: list[dict[str, Any]], weeks: int = RECENT_WEEKS) -> float:
    recent = history[-weeks:]
    return sum(row["demand"] for row in recent) / len(recent) if recent else 0.0


def item_scope_query(item_codes: list[str] | None):
    query = select(Item).where(Item.is_frozen, Item.status != "dead")
    if item_codes is not None:
        query = query.where(Item.item_code.in_(item_codes))
    return query


def build_inputs(session: Session, item_codes: list[str] | None = None) -> dict[str, tuple[ItemContext, ExplainFacts, dict[str, Any]]]:
    """Load everything ``analyze_item`` needs for each item, in a handful of queries."""
    items = list(session.scalars(item_scope_query(item_codes)))
    codes = [item.item_code for item in items]
    vendors = {vendor.vendor_code: vendor for vendor in session.scalars(select(Vendor))}
    vendor_settings = {row.vendor_code: row for row in session.scalars(select(VendorSetting))}
    trends = {row.item_code: row.trend_multiplier for row in session.scalars(select(ItemSetting))}
    app_settings = app_setting_values(session)
    forecasts = {row.item_code: row for row in session.scalars(select(ItemForecastRecord).where(ItemForecastRecord.item_code.in_(codes)))}

    lots_by_item: dict[str, list[InventoryLot]] = defaultdict(list)
    for lot in session.scalars(select(InventoryLot).where(InventoryLot.item_code.in_(codes))):
        lots_by_item[lot.item_code].append(lot)

    overrides = {(row.po_no, row.line_no): row for row in session.scalars(select(PoEtaOverride))}
    pos_by_item: dict[str, list[PurchaseOrderLine]] = defaultdict(list)
    po_query = select(PurchaseOrderLine).where(PurchaseOrderLine.item_code.in_(codes), PurchaseOrderLine.is_open)
    for line in session.scalars(po_query):
        pos_by_item[line.item_code].append(line)

    bookings_by_item: dict[str, list[SalesLine]] = defaultdict(list)
    booking_query = select(SalesLine).where(SalesLine.item_code.in_(codes), SalesLine.exclusion_reason == "open_order")
    for line in session.scalars(booking_query):
        bookings_by_item[line.item_code].append(line)

    manual_by_item: dict[str, list[ManualOrder]] = defaultdict(list)
    for entry in session.scalars(select(ManualOrder).where(ManualOrder.item_code.in_(codes)).order_by(ManualOrder.id)):
        manual_by_item[entry.item_code].append(entry)

    inputs: dict[str, tuple[ItemContext, ExplainFacts, dict[str, Any]]] = {}
    for item in items:
        record = forecasts.get(item.item_code)
        if record is None:
            continue
        vendor_setting = vendor_settings.get(item.vendor_code or "")
        vendor = vendors.get(item.vendor_code or "")
        item_lots = lots_by_item[item.item_code]
        sellable = [
            Lot(lot.location, lot.lot_no, lot.qty_base or 0.0, lot.expiry_date, lot.unit_cost_base, lot.is_adjustment)
            for lot in item_lots if lot.is_sellable
        ]
        hold_qty = sum(lot.qty_base or 0.0 for lot in item_lots if lot.location == HOLD_LOCATION)

        supplies: list[Supply] = []
        past_due: set[str] = set()
        original_etas: dict[str, date | None] = {}
        for line in pos_by_item[item.item_code]:
            eta = effective_po_eta(line, overrides.get((line.po_no, line.line_no)))
            if eta is None or line.remaining_base <= 0:
                continue
            supplies.append(Supply("po", line.po_no, line.remaining_base, eta))
            original_etas[line.po_no] = line.expected_date
            if line.is_past_due:
                past_due.add(line.po_no)
        manual_entries = manual_by_item[item.item_code]
        for entry in manual_entries:
            if entry.kind == "order" and entry.qty and entry.eta:
                supplies.append(Supply("manual", f"Manual #{entry.id}", entry.qty, entry.eta))

        bookings = [
            Booking(line.ship_date, line.qty_base or 0.0, line.customer_name)
            for line in bookings_by_item[item.item_code] if line.ship_date
        ]
        reason = not_reorderable_reason(item, vendor_setting)
        context = ItemContext(
            item_code=item.item_code,
            base_uom=item.base_uom,
            lbs_per_case=item.lbs_per_case,
            reorderable=reason is None,
            not_reorderable_reason=reason,
            lead_time_days=vendor_setting.lead_time_days if vendor_setting else None,
            safety_days=vendor_setting.safety_days if vendor_setting else 0,
            sellable_lots=sellable,
            supplies=supplies,
            bookings=bookings,
            forecast=[(date.fromisoformat(row["week"]), float(row["qty"])) for row in record.forecast],
            trend_multiplier=trends.get(item.item_code, 1.0),
            harbor_cost_per_pallet_month=app_settings["harbor_cost_per_pallet_month"],
            cases_per_pallet=app_settings["cases_per_pallet"],
        )
        facts = ExplainFacts(
            vendor_name=vendor.vendor_name if vendor else None,
            country=vendor.country if vendor else None,
            system_lead_time_days=vendor.system_lead_time_days if vendor else None,
            category=item.category,
            hold_qty=hold_qty,
            recent_weekly_avg=recent_weekly_average(record.history),
            past_due_references=frozenset(past_due),
            supply_etas_original=original_etas,
        )
        extras = {"handled_label": handled_label(manual_entries)}
        inputs[item.item_code] = (context, facts, extras)
    return inputs


# --- Recompute -----------------------------------------------------------------


def projection_payload(context: ItemContext, result: ItemResult, facts: ExplainFacts) -> dict[str, Any]:
    return json_safe(
        {
            "projection": result.projection,
            "run_out": result.run_out,
            "stuck": result.stuck,
            "order_reason_parts": order_reason_parts(context, result, facts),
            "breakdown": calculation_breakdown(context, result, facts),
            "lead_time_days": context.lead_time_days,
            "safety_days": context.safety_days,
            "trend_multiplier": context.trend_multiplier,
            "recent_weekly_avg": facts.recent_weekly_avg,
            "not_reorderable_reason": context.not_reorderable_reason,
        }
    )


def recompute_projections(session: Session, item_codes: list[str] | None = None) -> int:
    """Recompute and store projections for ``item_codes`` (all in-scope items if None).

    Returns how many items were recomputed. The caller commits.
    """
    inputs = build_inputs(session, item_codes)
    if item_codes is None:
        session.execute(delete(ItemProjection))
    for code, (context, facts, extras) in inputs.items():
        result = analyze_item(context, AS_OF_DATE)
        values = {
            "order_status": result.run_out.status,
            "stockout_date": result.run_out.stockout_date,
            "order_by_date": result.run_out.order_by_date,
            "suggested_qty": result.run_out.suggested_qty,
            "suggested_cases_approx": result.run_out.suggested_cases_approx,
            "on_hand": result.run_out.on_hand,
            "hold_qty": facts.hold_qty,
            "order_reason": " ".join(order_reason_parts(context, result, facts)),
            "is_stuck": result.stuck.is_stuck,
            "qty_at_risk": result.stuck.qty_at_risk,
            "value_at_risk": result.stuck.value_at_risk,
            "harbor_monthly_cost": result.stuck.harbor_monthly_cost,
            "stuck_reason": stuck_reason(result),
            "handled_label": extras["handled_label"],
            "payload": projection_payload(context, result, facts),
        }
        existing = session.get(ItemProjection, code)
        if existing is None:
            session.add(ItemProjection(item_code=code, **values))
        else:
            for key, value in values.items():
                setattr(existing, key, value)
    session.flush()
    return len(inputs)


def item_codes_for_vendor(session: Session, vendor_code: str) -> list[str]:
    return list(session.scalars(select(Item.item_code).where(Item.vendor_code == vendor_code)))
