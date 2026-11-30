"""GET /api/dashboard: the Monday screen (what to order, what we're stuck with).

Walt: "One screen on Monday morning that tells us what we need to order and
what we're stuck with." Reads precomputed projections, so it stays fast.
"""

import math
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AS_OF_DATE, HARBOR_LOCATION, SNAPSHOT_DATE
from app.db import get_session
from app.forecast.explain import unit_label
from app.models import InventoryLot, Item, ItemProjection, Vendor
from app.schemas import (
    DashboardOut,
    DashboardSummary,
    FilterOptions,
    OrderRow,
    StuckRow,
    VendorRef,
    WriteOffRow,
)
from app.services.analysis import app_setting_values, parse_iso

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

ORDER_STATUSES = ("order_now", "order_soon")


def money_short(value: float) -> str:
    """$125k / $1.2M / $950."""
    if value >= 1_000_000:
        return f"${value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"${value / 1_000:.0f}k"
    return f"${value:,.0f}"


def vendor_ref(item: Item, vendors: dict[str, Vendor]) -> VendorRef:
    vendor = vendors.get(item.vendor_code or "")
    return VendorRef(code=item.vendor_code, name=vendor.vendor_name if vendor else None, country=vendor.country if vendor else None)


def matches_filters(item: Item, vendor: str | None, category: str | None, search: str | None) -> bool:
    if vendor and item.vendor_code != vendor:
        return False
    if category and item.category.lower() != category.lower():
        return False
    if search:
        needle = search.strip().lower()
        if needle not in item.item_code.lower() and needle not in item.description.lower():
            return False
    return True


def order_row(projection: ItemProjection, item: Item, vendors: dict[str, Vendor]) -> OrderRow:
    run_out = projection.payload["run_out"]
    gap_only = bool(run_out.get("gap_only"))
    parts: list[str] = projection.payload.get("order_reason_parts", [])
    detail_parts = parts if gap_only else parts[1:]
    return OrderRow(
        item_code=item.item_code,
        description=item.description,
        category=item.category,
        vendor=vendor_ref(item, vendors),
        unit=unit_label(item.base_uom),
        status=projection.order_status,
        gap_only=gap_only,
        stockout_date=projection.stockout_date,
        back_in_stock_date=parse_iso(run_out.get("back_in_stock_date")),
        order_by_date=projection.order_by_date,
        suggested_qty=projection.suggested_qty,
        suggested_cases_approx=projection.suggested_cases_approx,
        on_hand=projection.on_hand,
        hold_qty=projection.hold_qty,
        reason=projection.order_reason,
        reason_detail=" ".join(detail_parts),
        handled_label=projection.handled_label,
    )


def stuck_row(projection: ItemProjection, item: Item, vendors: dict[str, Vendor]) -> StuckRow:
    stuck = projection.payload["stuck"]
    lines = [parse_iso(risk["shelf_line_date"]) for risk in stuck["lot_risks"] if risk["qty_at_risk"] > 0]
    lines = [line for line in lines if line]
    return StuckRow(
        item_code=item.item_code,
        description=item.description,
        category=item.category,
        vendor=vendor_ref(item, vendors),
        unit=unit_label(item.base_uom),
        qty_at_risk=round(projection.qty_at_risk, 1),
        value_at_risk=round(projection.value_at_risk, 2),
        first_shelf_line_date=min(lines) if lines else None,
        weeks_of_cover=stuck["weeks_of_cover"],
        harbor_qty=stuck["harbor_qty"],
        harbor_pallets=stuck["harbor_pallets"],
        harbor_monthly_cost=projection.harbor_monthly_cost,
        reason=projection.stuck_reason,
        handled_label=projection.handled_label,
    )


def order_sort_key(row: OrderRow) -> tuple[int, int, int, date]:
    """Order now before soon; real reorders before expedite-only; unhandled first; earliest run-out first."""
    return (
        ORDER_STATUSES.index(row.status),
        1 if row.gap_only else 0,
        1 if row.handled_label else 0,
        row.stockout_date or date.max,
    )


def write_off_rows(
    session: Session,
    stock_class: str,
    items: dict[str, Item],
    harbor_rate: float,
    cases_per_pallet: float,
) -> list[WriteOffRow]:
    """Expired lots ("write off") or dead ZZ stock still costing storage at Harbor."""
    rows: list[WriteOffRow] = []
    for lot in session.scalars(select(InventoryLot).where(InventoryLot.stock_class == stock_class)):
        item = items.get(lot.item_code)
        qty = lot.qty_base or 0.0
        monthly = 0.0
        if lot.location == HARBOR_LOCATION and cases_per_pallet > 0:
            monthly = math.ceil(qty / cases_per_pallet) * harbor_rate
        rows.append(
            WriteOffRow(
                item_code=lot.item_code,
                description=item.description if item else lot.item_code,
                location=lot.location,
                lot_no=lot.lot_no,
                qty=qty,
                unit=unit_label(lot.base_uom),
                expiry_date=lot.expiry_date,
                value=lot.value or 0.0,
                harbor_monthly_cost=monthly,
            )
        )
    return sorted(rows, key=lambda row: -row.value)


def headline(order_now: int, by_category: dict[str, float]) -> str:
    """e.g. '5 to order now · $125k at risk in salmon'."""
    parts = [f"{order_now} to order now"]
    if by_category:
        category, value = max(by_category.items(), key=lambda pair: pair[1])
        parts.append(f"{money_short(value)} at risk in {category.lower()}")
    return " · ".join(parts)


@router.get("", response_model=DashboardOut)
def get_dashboard(
    vendor: str | None = Query(default=None, description="Vendor code, e.g. BXE"),
    category: str | None = Query(default=None, description="Category, e.g. Shrimp"),
    q: str | None = Query(default=None, description="Search item code or description"),
    session: Session = Depends(get_session),
) -> DashboardOut:
    items = {item.item_code: item for item in session.scalars(select(Item))}
    vendors = {vendor_row.vendor_code: vendor_row for vendor_row in session.scalars(select(Vendor))}
    projections = list(session.scalars(select(ItemProjection)))
    settings = app_setting_values(session)

    order_list: list[OrderRow] = []
    stuck_list: list[StuckRow] = []
    for projection in projections:
        item = items[projection.item_code]
        if not matches_filters(item, vendor, category, q):
            continue
        if projection.order_status in ORDER_STATUSES:
            order_list.append(order_row(projection, item, vendors))
        if projection.is_stuck:
            stuck_list.append(stuck_row(projection, item, vendors))
    order_list.sort(key=order_sort_key)
    stuck_list.sort(key=lambda row: -row.value_at_risk)

    expired = [
        row for row in write_off_rows(session, "expired", items, settings["harbor_cost_per_pallet_month"], settings["cases_per_pallet"])
        if matches_filters(items[row.item_code], vendor, category, q)
    ]
    dead = [
        row for row in write_off_rows(session, "dead", items, settings["harbor_cost_per_pallet_month"], settings["cases_per_pallet"])
        if matches_filters(items[row.item_code], vendor, category, q)
    ]

    by_category: dict[str, float] = defaultdict(float)
    for row in stuck_list:
        by_category[row.category] = round(by_category[row.category] + row.value_at_risk, 2)
    order_now = sum(1 for row in order_list if row.status == "order_now" and not row.gap_only)
    summary = DashboardSummary(
        order_now=order_now,
        order_soon=sum(1 for row in order_list if row.status == "order_soon" and not row.gap_only),
        expedite_only=sum(1 for row in order_list if row.gap_only),
        stuck_items=len(stuck_list),
        value_at_risk=round(sum(row.value_at_risk for row in stuck_list), 2),
        value_at_risk_by_category=dict(sorted(by_category.items(), key=lambda pair: -pair[1])),
        harbor_monthly_cost=sum(row.harbor_monthly_cost for row in stuck_list)
        + sum(row.harbor_monthly_cost for row in expired + dead),
        expired_value=round(sum(row.value for row in expired), 2),
        dead_stock_value=round(sum(row.value for row in dead), 2),
        headline=headline(order_now, by_category),
    )

    in_scope = [item for item in items.values() if item.is_frozen and item.status != "dead"]
    vendor_codes = sorted({item.vendor_code for item in in_scope if item.vendor_code})
    filters = FilterOptions(
        vendors=[
            VendorRef(code=code, name=vendors[code].vendor_name if code in vendors else None,
                      country=vendors[code].country if code in vendors else None)
            for code in vendor_codes
        ],
        categories=sorted({item.category for item in in_scope}),
    )
    return DashboardOut(
        as_of_date=AS_OF_DATE,
        snapshot_date=SNAPSHOT_DATE,
        summary=summary,
        order_list=order_list,
        stuck_list=stuck_list,
        expired_lots=expired,
        dead_stock=dead,
        filters=filters,
    )
