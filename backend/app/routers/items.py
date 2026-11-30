"""GET /api/items/{code}: the "show me why" page.

Dana: "If it says I'm out in three weeks, I want to click in and see what I
have, what I'm selling and what's coming."
"""

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cleaning.common import normalize_item_code
from app.config import AS_OF_DATE, SHELF_LIFE_LINE_DAYS, SNAPSHOT_DATE
from app.db import get_session
from app.forecast.explain import unit_label
from app.models import (
    InventoryLot,
    Item,
    ItemForecastRecord,
    ItemProjection,
    ManualOrder,
    PoEtaOverride,
    PurchaseOrderLine,
    SalesLine,
    Vendor,
)
from app.schemas import (
    BreakdownLine,
    ForecastWeekOut,
    ImputedWeekOut,
    ItemDetailOut,
    ItemInfo,
    LotOut,
    ManualOrderOut,
    OpenOrderOut,
    OrderStatusOut,
    ProjectionWeekOut,
    PurchaseOrderOut,
    SalesWeekOut,
    StockOut,
    StuckOut,
    TrendOut,
    VendorRef,
)
from app.services.analysis import effective_po_eta, parse_iso

router = APIRouter(prefix="/api/items", tags=["items"])

CHART_WEEKS = 52
CHART_EXCLUSIONS = ("sample", "credit", "transfer", "outlier", "cancelled")
TREND_NOTE = (
    "Data covers one year, so only ~2 weeks overlap with last year: not enough for a reliable trend. "
    "Shown for information; the multiplier stays at 1.0 unless you change it."
)


def get_item_or_404(session: Session, code: str) -> Item:
    item = session.get(Item, normalize_item_code(code))
    if item is None:
        raise HTTPException(status_code=404, detail=f"Item {code} not found")
    return item


def lot_out(lot: InventoryLot, risks: dict[tuple[str, str | None], dict]) -> LotOut:
    line = lot.expiry_date - timedelta(days=SHELF_LIFE_LINE_DAYS) if lot.expiry_date else None
    risk = risks.get((lot.location, lot.lot_no), {})
    return LotOut(
        location=lot.location,
        lot_no=lot.lot_no,
        qty=lot.qty_base or 0.0,
        original_qty=lot.qty,
        original_uom=lot.uom,
        expiry_date=lot.expiry_date,
        shelf_line_date=line,
        days_to_shelf_line=(line - AS_OF_DATE).days if line else None,
        unit_cost=lot.unit_cost_base,
        value=lot.value,
        stock_class=lot.stock_class,
        qty_at_risk=risk.get("qty_at_risk", 0.0),
        risk_reason=risk.get("reason") if risk.get("reason") != "none" else None,
    )


def stock_section(lots: list[InventoryLot], risks: dict[tuple[str, str | None], dict]) -> StockOut:
    """Sellable lots by location, with hold / damaged / expired / adjustments shown separately."""
    groups: dict[str, list[LotOut]] = defaultdict(list)
    for lot in sorted(lots, key=lambda lot: (lot.expiry_date or date.max, lot.location)):
        groups[lot.stock_class].append(lot_out(lot, risks))
    return StockOut(
        sellable_total=sum(lot.qty_base or 0.0 for lot in lots if lot.is_sellable),
        sellable=groups["sellable"],
        adjustments=groups["adjustment"],
        on_hold=groups["hold"],
        damaged=groups["damaged"],
        expired=groups["expired"],
    )


def weekly_sales(session: Session, item_code: str, history: list[dict]) -> list[SalesWeekOut]:
    """Last 52 weeks: real demand, imputed stockout weeks and excluded lines by reason."""
    recent = history[-CHART_WEEKS:]
    first_week = date.fromisoformat(recent[0]["week"]) if recent else AS_OF_DATE
    excluded: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    query = select(SalesLine).where(
        SalesLine.item_code == item_code,
        SalesLine.exclusion_reason.in_(CHART_EXCLUSIONS),
        SalesLine.week_start >= first_week,
    )
    for line in session.scalars(query):
        excluded[line.week_start][line.exclusion_reason] += abs(line.qty_base or 0.0)
    weeks: list[SalesWeekOut] = []
    for row in recent:
        week = date.fromisoformat(row["week"])
        weeks.append(
            SalesWeekOut(
                week=week,
                demand=row["demand"],
                imputed=row["imputed"],
                is_stockout=row["is_stockout"],
                excluded=dict(excluded.get(week, {})),
            )
        )
    return weeks


def forecast_section(record: ItemForecastRecord, trend: float) -> list[ForecastWeekOut]:
    imputed_weeks = {row["week"] for row in record.history if row["is_stockout"]}
    return [
        ForecastWeekOut(
            week=date.fromisoformat(row["week"]),
            qty=row["qty"] * trend,
            source_week=date.fromisoformat(row["source_week"]),
            lent_shifted=row["lent_shifted"],
            source_imputed=row["source_week"] in imputed_weeks,
        )
        for row in record.forecast
    ]


def purchase_orders(session: Session, item: Item) -> list[PurchaseOrderOut]:
    overrides = {(row.po_no, row.line_no): row for row in session.scalars(select(PoEtaOverride))}
    query = select(PurchaseOrderLine).where(PurchaseOrderLine.item_code == item.item_code, PurchaseOrderLine.is_open)
    rows: list[PurchaseOrderOut] = []
    for line in session.scalars(query.order_by(PurchaseOrderLine.order_date)):
        override = overrides.get((line.po_no, line.line_no))
        rows.append(
            PurchaseOrderOut(
                po_no=line.po_no,
                line_no=line.line_no,
                vendor_code=line.vendor_code,
                order_date=line.order_date,
                expected_date=line.expected_date,
                estimated_eta=line.estimated_eta,
                eta_override=override.eta if override else None,
                eta_override_note=override.note if override else None,
                effective_eta=effective_po_eta(line, override),
                eta_basis="Your date." if override else line.eta_basis,
                remaining_qty=line.remaining_base,
                qty_ordered=line.qty_ordered,
                qty_received=line.qty_received,
                original_uom=line.uom,
                unit=unit_label(item.base_uom),
                is_past_due=line.is_past_due,
                container_no=line.container_no,
            )
        )
    return rows


def open_orders(session: Session, item_code: str) -> list[OpenOrderOut]:
    query = (
        select(SalesLine)
        .where(SalesLine.item_code == item_code, SalesLine.exclusion_reason == "open_order")
        .order_by(SalesLine.ship_date)
    )
    return [
        OpenOrderOut(
            order_no=line.order_no, line_no=line.line_no, customer_name=line.customer_name,
            customer_type=line.customer_type, ship_date=line.ship_date, qty=line.qty_base or 0.0,
        )
        for line in session.scalars(query)
    ]


@router.get("/{code}", response_model=ItemDetailOut)
def get_item(code: str, session: Session = Depends(get_session)) -> ItemDetailOut:
    item = get_item_or_404(session, code)
    projection = session.get(ItemProjection, item.item_code)
    record = session.get(ItemForecastRecord, item.item_code)
    if projection is None or record is None:
        raise HTTPException(status_code=404, detail=f"{item.item_code} is out of scope (fresh or dead item)")
    vendor = session.get(Vendor, item.vendor_code) if item.vendor_code else None
    payload = projection.payload
    run_out, stuck = payload["run_out"], payload["stuck"]
    risks = {(risk["location"], risk["lot_no"]): risk for risk in stuck["lot_risks"]}
    lots = list(session.scalars(select(InventoryLot).where(InventoryLot.item_code == item.item_code)))
    manual = session.scalars(select(ManualOrder).where(ManualOrder.item_code == item.item_code).order_by(ManualOrder.id))
    trend = record.trend or {}

    return ItemDetailOut(
        as_of_date=AS_OF_DATE,
        snapshot_date=SNAPSHOT_DATE,
        item=ItemInfo(
            item_code=item.item_code,
            description=item.description,
            category=item.category,
            pack_size=item.pack_size,
            unit=unit_label(item.base_uom),
            base_uom=item.base_uom,
            lbs_per_case=item.lbs_per_case,
            vendor=VendorRef(code=item.vendor_code, name=vendor.vendor_name if vendor else None, country=vendor.country if vendor else None),
            status=item.status,
            likely_inactive=item.likely_inactive,
            last_sale_date=item.last_sale_date,
            source_codes=item.source_codes,
        ),
        order=OrderStatusOut(
            status=projection.order_status,
            gap_only=run_out["gap_only"],
            stockout_date=projection.stockout_date,
            back_in_stock_date=parse_iso(run_out["back_in_stock_date"]),
            order_by_date=projection.order_by_date,
            order_arrives_if_placed_today=parse_iso(run_out["order_arrives_if_placed_today"]),
            suggested_qty=projection.suggested_qty,
            suggested_cases_approx=projection.suggested_cases_approx,
            reason_parts=payload["order_reason_parts"],
            handled_label=projection.handled_label,
            lead_time_days=payload["lead_time_days"],
            safety_days=payload["safety_days"],
            not_reorderable_reason=payload["not_reorderable_reason"],
        ),
        stuck=StuckOut(
            is_stuck=stuck["is_stuck"],
            qty_at_risk=stuck["qty_at_risk"],
            value_at_risk=stuck["value_at_risk"],
            weeks_of_cover=stuck["weeks_of_cover"],
            cover_limit_weeks=stuck["cover_limit_weeks"],
            excess_qty=stuck["excess_qty"],
            harbor_qty=stuck["harbor_qty"],
            harbor_pallets=stuck["harbor_pallets"],
            harbor_monthly_cost=stuck["harbor_monthly_cost"],
            reasons=stuck["reasons"],
        ),
        stock=stock_section(lots, risks),
        weekly_sales=weekly_sales(session, item.item_code, record.history),
        forecast=forecast_section(record, payload["trend_multiplier"]),
        forecast_note=record.note,
        normal_week=record.normal_week,
        imputed_weeks=[ImputedWeekOut(**week) for week in record.imputed_weeks],
        trend=TrendOut(
            multiplier=payload["trend_multiplier"],
            recent_total=trend.get("recent_total", 0.0),
            last_year_total=trend.get("last_year_total", 0.0),
            overlap_weeks=trend.get("overlap_weeks", 0),
            ratio=trend.get("ratio"),
            note=TREND_NOTE,
        ),
        projection=[ProjectionWeekOut(**week) for week in payload["projection"]],
        incoming_pos=purchase_orders(session, item),
        open_orders=open_orders(session, item.item_code),
        manual_orders=[ManualOrderOut.model_validate(entry) for entry in manual],
        breakdown=[BreakdownLine(**line) for line in payload["breakdown"]],
    )
