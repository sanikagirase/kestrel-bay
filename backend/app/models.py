"""ORM models.

Three groups of tables:

1. ``raw_*``: the BlueTide exports exactly as received (every column as text),
   so any number in the app can be traced back to the source row.
2. Cleaned tables (items, vendors, inventory_lots, sales_lines,
   purchase_order_lines, data_issues): rebuilt by ``python -m scripts.seed``.
3. Things Dana edits (vendor_settings, app_settings, item_settings,
   manual_orders, po_eta_overrides): never wiped by a reseed.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# --- 1. Raw exports ------------------------------------------------------------


class RawItem(Base):
    __tablename__ = "raw_items"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_code: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    storage: Mapped[str | None] = mapped_column(Text)
    pack_size: Mapped[str | None] = mapped_column(Text)
    sell_uom: Mapped[str | None] = mapped_column(Text)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    shelf_life_months: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    upc: Mapped[str | None] = mapped_column(Text)
    default_bin: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[str | None] = mapped_column(Text)


class RawInventoryOnHand(Base):
    __tablename__ = "raw_inventory_on_hand"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_date: Mapped[str | None] = mapped_column(Text)
    item_code: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    lot_no: Mapped[str | None] = mapped_column(Text)
    qty: Mapped[str | None] = mapped_column(Text)
    uom: Mapped[str | None] = mapped_column(Text)
    pack_date: Mapped[str | None] = mapped_column(Text)
    expiry_date: Mapped[str | None] = mapped_column(Text)
    received_date: Mapped[str | None] = mapped_column(Text)
    unit_cost: Mapped[str | None] = mapped_column(Text)
    vendor_lot_ref: Mapped[str | None] = mapped_column(Text)


class RawSalesLine(Base):
    __tablename__ = "raw_sales_lines"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_no: Mapped[str | None] = mapped_column(Text)
    line_no: Mapped[str | None] = mapped_column(Text)
    order_date: Mapped[str | None] = mapped_column(Text)
    ship_date: Mapped[str | None] = mapped_column(Text)
    customer_code: Mapped[str | None] = mapped_column(Text)
    customer_name: Mapped[str | None] = mapped_column(Text)
    item_code: Mapped[str | None] = mapped_column(Text)
    item_description: Mapped[str | None] = mapped_column(Text)
    qty: Mapped[str | None] = mapped_column(Text)
    uom: Mapped[str | None] = mapped_column(Text)
    unit_price: Mapped[str | None] = mapped_column(Text)
    ext_price: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    salesperson: Mapped[str | None] = mapped_column(Text)


class RawPurchaseOrder(Base):
    __tablename__ = "raw_purchase_orders"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    po_no: Mapped[str | None] = mapped_column(Text)
    line_no: Mapped[str | None] = mapped_column(Text)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    item_code: Mapped[str | None] = mapped_column(Text)
    order_date: Mapped[str | None] = mapped_column(Text)
    expected_date: Mapped[str | None] = mapped_column(Text)
    qty_ordered: Mapped[str | None] = mapped_column(Text)
    qty_received: Mapped[str | None] = mapped_column(Text)
    uom: Mapped[str | None] = mapped_column(Text)
    unit_cost: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    incoterms: Mapped[str | None] = mapped_column(Text)
    container_no: Mapped[str | None] = mapped_column(Text)
    buyer: Mapped[str | None] = mapped_column(Text)


class RawVendor(Base):
    __tablename__ = "raw_vendors"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    vendor_name: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    lead_time_days: Mapped[str | None] = mapped_column(Text)
    payment_terms: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)


class RawCustomer(Base):
    __tablename__ = "raw_customers"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_code: Mapped[str | None] = mapped_column(Text)
    customer_name: Mapped[str | None] = mapped_column(Text)
    customer_type: Mapped[str | None] = mapped_column(Text)
    salesperson: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    credit_limit: Mapped[str | None] = mapped_column(Text)
    payment_terms: Mapped[str | None] = mapped_column(Text)
    delivery_route: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[str | None] = mapped_column(Text)


class RawPriceList(Base):
    """Marco's price list. Out of scope for v1; stored raw only."""

    __tablename__ = "raw_price_list"

    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_code: Mapped[str | None] = mapped_column(Text)
    price_tier: Mapped[str | None] = mapped_column(Text)
    price: Mapped[str | None] = mapped_column(Text)
    uom: Mapped[str | None] = mapped_column(Text)
    effective_from: Mapped[str | None] = mapped_column(Text)
    effective_to: Mapped[str | None] = mapped_column(Text)


RAW_MODELS: dict[str, type[Base]] = {
    "items": RawItem,
    "inventory": RawInventoryOnHand,
    "sales": RawSalesLine,
    "purchase_orders": RawPurchaseOrder,
    "vendors": RawVendor,
    "customers": RawCustomer,
    "price_list": RawPriceList,
}
"""Raw table per key of ``app.cleaning.pipeline.RAW_FILES``."""


# --- 2. Cleaned tables ---------------------------------------------------------


class Item(Base):
    __tablename__ = "items"

    item_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    storage: Mapped[str] = mapped_column(String(20))
    pack_size: Mapped[str | None] = mapped_column(Text)
    sell_uom: Mapped[str] = mapped_column(String(4))
    base_uom: Mapped[str] = mapped_column(String(4))
    lbs_per_case: Mapped[float | None] = mapped_column(Float)
    pack_size_parsed: Mapped[bool] = mapped_column(Boolean)
    vendor_code: Mapped[str | None] = mapped_column(String(10))
    shelf_life_months: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))
    raw_status: Mapped[str | None] = mapped_column(Text)
    upc: Mapped[str | None] = mapped_column(Text)
    default_bin: Mapped[str | None] = mapped_column(Text)
    created_date: Mapped[date | None] = mapped_column(Date)
    is_frozen: Mapped[bool] = mapped_column(Boolean)
    likely_inactive: Mapped[bool] = mapped_column(Boolean)
    last_sale_date: Mapped[date | None] = mapped_column(Date)
    source_codes: Mapped[str] = mapped_column(Text)


class Vendor(Base):
    __tablename__ = "vendors"

    vendor_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    system_lead_time_raw: Mapped[str | None] = mapped_column(Text)
    system_lead_time_days: Mapped[int | None] = mapped_column(Integer)
    payment_terms: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(Text)
    is_reorder_vendor: Mapped[bool] = mapped_column(Boolean)


class InventoryLot(Base):
    __tablename__ = "inventory_lots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_code: Mapped[str] = mapped_column(String(40), index=True)
    location: Mapped[str] = mapped_column(String(20))
    lot_no: Mapped[str | None] = mapped_column(Text)
    qty: Mapped[float] = mapped_column(Float)
    uom: Mapped[str] = mapped_column(String(4))
    qty_base: Mapped[float | None] = mapped_column(Float)
    base_uom: Mapped[str] = mapped_column(String(4))
    unit_cost: Mapped[float | None] = mapped_column(Float)
    unit_cost_base: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    pack_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    received_date: Mapped[date | None] = mapped_column(Date)
    vendor_lot_ref: Mapped[str | None] = mapped_column(Text)
    is_adjustment: Mapped[bool] = mapped_column(Boolean)
    stock_class: Mapped[str] = mapped_column(String(20))
    """sellable | adjustment | hold | damaged | expired | dead | fresh | unknown_location"""
    is_sellable: Mapped[bool] = mapped_column(Boolean)
    snapshot_date: Mapped[date] = mapped_column(Date)


class SalesLine(Base):
    __tablename__ = "sales_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_no: Mapped[str] = mapped_column(String(20))
    line_no: Mapped[int | None] = mapped_column(Integer)
    order_date: Mapped[date | None] = mapped_column(Date)
    ship_date: Mapped[date | None] = mapped_column(Date)
    week_start: Mapped[date | None] = mapped_column(Date)
    customer_code: Mapped[str] = mapped_column(String(20))
    customer_name: Mapped[str] = mapped_column(Text)
    customer_type: Mapped[str] = mapped_column(String(20))
    item_code: Mapped[str] = mapped_column(String(40), index=True)
    qty: Mapped[float] = mapped_column(Float)
    uom: Mapped[str] = mapped_column(String(4))
    qty_base: Mapped[float | None] = mapped_column(Float)
    unit_price: Mapped[float | None] = mapped_column(Float)
    ext_price: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))
    salesperson: Mapped[str | None] = mapped_column(Text)
    exclusion_reason: Mapped[str | None] = mapped_column(String(20))
    """None = real demand; otherwise cancelled | open_order | credit | sample | transfer | out_of_scope | outlier"""
    is_demand: Mapped[bool] = mapped_column(Boolean)


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (UniqueConstraint("po_no", "line_no", name="uq_po_line"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    po_no: Mapped[str] = mapped_column(String(20))
    line_no: Mapped[int] = mapped_column(Integer)
    vendor_code: Mapped[str] = mapped_column(String(10))
    item_code: Mapped[str] = mapped_column(String(40), index=True)
    order_date: Mapped[date | None] = mapped_column(Date)
    expected_date: Mapped[date | None] = mapped_column(Date)
    qty_ordered: Mapped[float] = mapped_column(Float)
    qty_received: Mapped[float] = mapped_column(Float)
    uom: Mapped[str] = mapped_column(String(4))
    base_uom: Mapped[str | None] = mapped_column(String(4))
    qty_ordered_base: Mapped[float | None] = mapped_column(Float)
    qty_received_base: Mapped[float | None] = mapped_column(Float)
    remaining_base: Mapped[float] = mapped_column(Float)
    unit_cost: Mapped[float | None] = mapped_column(Float)
    unit_cost_base: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))
    incoterms: Mapped[str | None] = mapped_column(Text)
    container_no: Mapped[str | None] = mapped_column(Text)
    is_open: Mapped[bool] = mapped_column(Boolean)
    is_past_due: Mapped[bool] = mapped_column(Boolean)
    estimated_eta: Mapped[date | None] = mapped_column(Date)
    eta_basis: Mapped[str | None] = mapped_column(Text)
    in_scope: Mapped[bool] = mapped_column(Boolean)


class DataIssueRecord(Base):
    __tablename__ = "data_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(40))
    code: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    row_count: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[float | None] = mapped_column(Float)
    quantity_uom: Mapped[str | None] = mapped_column(String(10))
    item_codes: Mapped[list[str]] = mapped_column(JSON)
    question_for_dana: Mapped[str | None] = mapped_column(Text)


# --- 3. Things Dana edits (survive a reseed) -----------------------------------


class VendorSetting(Base):
    """Lead time and safety stock actually used for each vendor (editable)."""

    __tablename__ = "vendor_settings"

    vendor_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    safety_days: Mapped[int] = mapped_column(Integer)
    is_reorder_vendor: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AppSetting(Base):
    """Single-value assumptions such as Harbor's pallet rate."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ItemSetting(Base):
    """Per-item overrides. Trend defaults to 1.0 (no reliable YoY trend with one year of data)."""

    __tablename__ = "item_settings"

    item_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    trend_multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ManualOrder(Base):
    """Dana's "I've handled this": an order not yet in BlueTide, or a snooze.

    Dana: "when I order from a vendor by phone, the PO doesn't go into BlueTide
    until we get their confirmation, which can take a week."
    """

    __tablename__ = "manual_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_code: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    """'order' (adds incoming stock on ``eta``) or 'snooze' (hides the alert until ``snooze_until``)."""
    qty: Mapped[float | None] = mapped_column(Float)
    vendor_code: Mapped[str | None] = mapped_column(String(10))
    eta: Mapped[date | None] = mapped_column(Date)
    snooze_until: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PoEtaOverride(Base):
    """Dana's own ETA for a PO line (wins over our re-estimate)."""

    __tablename__ = "po_eta_overrides"

    po_no: Mapped[str] = mapped_column(String(20), primary_key=True)
    line_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    eta: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# --- 4. Precomputed results ------------------------------------------------------


class ItemForecastRecord(Base):
    """Weekly history (with imputed stockout weeks) and the base 26-week forecast.

    Computed by the seed script. Sales history never changes at runtime, so this
    is only rebuilt on reseed; the trend multiplier is applied at projection time.
    """

    __tablename__ = "item_forecasts"

    item_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    forecast: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    imputed_weeks: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    normal_week: Mapped[float | None] = mapped_column(Float)
    trend: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ItemProjection(Base):
    """Stored result of the projection for one item; read by the dashboard.

    Rebuilt for the affected items whenever Dana changes a manual order, PO ETA or setting.
    """

    __tablename__ = "item_projections"

    item_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    order_status: Mapped[str] = mapped_column(String(20), index=True)
    stockout_date: Mapped[date | None] = mapped_column(Date)
    order_by_date: Mapped[date | None] = mapped_column(Date)
    suggested_qty: Mapped[float] = mapped_column(Float)
    suggested_cases_approx: Mapped[float | None] = mapped_column(Float)
    on_hand: Mapped[float] = mapped_column(Float)
    hold_qty: Mapped[float] = mapped_column(Float)
    order_reason: Mapped[str] = mapped_column(Text)
    is_stuck: Mapped[bool] = mapped_column(Boolean, index=True)
    qty_at_risk: Mapped[float] = mapped_column(Float)
    value_at_risk: Mapped[float] = mapped_column(Float)
    harbor_monthly_cost: Mapped[float] = mapped_column(Float)
    stuck_reason: Mapped[str] = mapped_column(Text)
    handled_label: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


def model_columns(model: type[Base]) -> list[str]:
    """Column names of a model, in declaration order."""
    return [column.key for column in model.__table__.columns]


def as_dict(instance: Base) -> dict[str, Any]:
    return {key: getattr(instance, key) for key in model_columns(type(instance))}
