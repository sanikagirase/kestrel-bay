"""Pydantic v2 request/response schemas.

Quantities are in the item's own unit (``unit``: "cs" or "lb"), as Dana counts them.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Health / data issues ------------------------------------------------------


class HealthOut(ApiModel):
    status: str
    as_of_date: date
    database: str


class DataIssueOut(ApiModel):
    id: int
    source: str
    code: str
    kind: str
    title: str
    detail: str
    row_count: int
    quantity: float | None
    quantity_uom: str | None
    item_codes: list[str]
    question_for_dana: str | None


class DataIssueSummary(ApiModel):
    as_of_date: date
    snapshot_date: date
    counts_by_kind: dict[str, int]
    rows_by_kind: dict[str, int]
    questions_for_dana: list[str]
    issues: list[DataIssueOut]


# --- Dashboard -----------------------------------------------------------------

OrderStatus = Literal["order_now", "order_soon", "ok", "no_reorder"]


class VendorRef(ApiModel):
    code: str | None
    name: str | None
    country: str | None


class OrderRow(ApiModel):
    item_code: str
    description: str
    category: str
    vendor: VendorRef
    unit: str
    status: OrderStatus
    gap_only: bool
    stockout_date: date | None
    back_in_stock_date: date | None
    order_by_date: date | None
    suggested_qty: float
    suggested_cases_approx: float | None
    on_hand: float
    hold_qty: float
    reason: str
    reason_detail: str
    """The reason without its opening 'Out ~date.' sentence (the row already shows the date)."""
    handled_label: str | None


class StuckRow(ApiModel):
    item_code: str
    description: str
    category: str
    vendor: VendorRef
    unit: str
    qty_at_risk: float
    value_at_risk: float
    first_shelf_line_date: date | None
    weeks_of_cover: float | None
    harbor_qty: float
    harbor_pallets: int
    harbor_monthly_cost: float
    reason: str
    handled_label: str | None


class WriteOffRow(ApiModel):
    item_code: str
    description: str
    location: str
    lot_no: str | None
    qty: float
    unit: str
    expiry_date: date | None
    value: float
    harbor_monthly_cost: float


class DashboardSummary(ApiModel):
    order_now: int
    order_soon: int
    expedite_only: int
    stuck_items: int
    value_at_risk: float
    value_at_risk_by_category: dict[str, float]
    harbor_monthly_cost: float
    expired_value: float
    dead_stock_value: float
    headline: str


class FilterOptions(ApiModel):
    vendors: list[VendorRef]
    categories: list[str]


class DashboardOut(ApiModel):
    as_of_date: date
    snapshot_date: date
    summary: DashboardSummary
    order_list: list[OrderRow]
    stuck_list: list[StuckRow]
    expired_lots: list[WriteOffRow]
    dead_stock: list[WriteOffRow]
    filters: FilterOptions


# --- Item detail ---------------------------------------------------------------


class ItemInfo(ApiModel):
    item_code: str
    description: str
    category: str
    pack_size: str | None
    unit: str
    base_uom: str
    lbs_per_case: float | None
    vendor: VendorRef
    status: str
    likely_inactive: bool
    last_sale_date: date | None
    source_codes: str


class LotOut(ApiModel):
    location: str
    lot_no: str | None
    qty: float
    """In the item's unit."""
    original_qty: float
    original_uom: str
    expiry_date: date | None
    shelf_line_date: date | None
    days_to_shelf_line: int | None
    unit_cost: float | None
    value: float | None
    stock_class: str
    qty_at_risk: float = 0.0
    risk_reason: str | None = None


class StockOut(ApiModel):
    sellable_total: float
    sellable: list[LotOut]
    adjustments: list[LotOut]
    on_hold: list[LotOut]
    damaged: list[LotOut]
    expired: list[LotOut]


class SalesWeekOut(ApiModel):
    week: date
    demand: float
    imputed: float | None
    is_stockout: bool
    excluded: dict[str, float]
    """Excluded quantity that week by reason: sample, credit, transfer, outlier, cancelled."""


class ForecastWeekOut(ApiModel):
    week: date
    qty: float
    source_week: date
    lent_shifted: bool
    source_imputed: bool


class ProjectionWeekOut(ApiModel):
    week: date
    starting: float
    arrivals: float
    booked: float
    forecast: float
    consumption: float
    ending: float


class PurchaseOrderOut(ApiModel):
    po_no: str
    line_no: int
    vendor_code: str
    order_date: date | None
    expected_date: date | None
    estimated_eta: date | None
    eta_override: date | None
    eta_override_note: str | None
    effective_eta: date | None
    eta_basis: str | None
    remaining_qty: float
    qty_ordered: float
    qty_received: float
    original_uom: str
    unit: str
    is_past_due: bool
    container_no: str | None


class OpenOrderOut(ApiModel):
    order_no: str
    line_no: int | None
    customer_name: str
    customer_type: str
    ship_date: date | None
    qty: float


class ManualOrderOut(ApiModel):
    id: int
    item_code: str
    kind: Literal["order", "snooze"]
    qty: float | None
    vendor_code: str | None
    eta: date | None
    snooze_until: date | None
    note: str | None


class StuckOut(ApiModel):
    is_stuck: bool
    qty_at_risk: float
    value_at_risk: float
    weeks_of_cover: float | None
    cover_limit_weeks: float
    excess_qty: float
    harbor_qty: float
    harbor_pallets: int
    harbor_monthly_cost: float
    reasons: list[str]


class BreakdownLine(ApiModel):
    label: str
    value: str
    detail: str


class TrendOut(ApiModel):
    multiplier: float
    recent_total: float
    last_year_total: float
    overlap_weeks: int
    ratio: float | None
    note: str


class ImputedWeekOut(ApiModel):
    week: date
    value: float
    category_index: float


class OrderStatusOut(ApiModel):
    status: OrderStatus
    gap_only: bool
    stockout_date: date | None
    back_in_stock_date: date | None
    order_by_date: date | None
    order_arrives_if_placed_today: date | None
    suggested_qty: float
    suggested_cases_approx: float | None
    reason_parts: list[str]
    handled_label: str | None
    lead_time_days: int | None
    safety_days: int
    not_reorderable_reason: str | None


class ItemDetailOut(ApiModel):
    as_of_date: date
    snapshot_date: date
    item: ItemInfo
    order: OrderStatusOut
    stuck: StuckOut
    stock: StockOut
    weekly_sales: list[SalesWeekOut]
    forecast: list[ForecastWeekOut]
    forecast_note: str | None
    normal_week: float | None
    imputed_weeks: list[ImputedWeekOut]
    trend: TrendOut
    projection: list[ProjectionWeekOut]
    incoming_pos: list[PurchaseOrderOut]
    open_orders: list[OpenOrderOut]
    manual_orders: list[ManualOrderOut]
    breakdown: list[BreakdownLine]


# --- Writes --------------------------------------------------------------------


class ManualOrderIn(BaseModel):
    """An order Dana placed that isn't in BlueTide yet, or a snooze."""

    kind: Literal["order", "snooze"]
    qty: float | None = Field(default=None, gt=0)
    vendor_code: str | None = None
    eta: date | None = None
    snooze_until: date | None = None
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_fields_for_kind(self) -> "ManualOrderIn":
        if self.kind == "order" and (self.qty is None or self.eta is None):
            raise ValueError("An order needs a quantity and an ETA.")
        if self.kind == "snooze" and self.snooze_until is None:
            raise ValueError("A snooze needs a 'snooze until' date.")
        return self


class ManualOrderPatch(BaseModel):
    qty: float | None = Field(default=None, gt=0)
    vendor_code: str | None = None
    eta: date | None = None
    snooze_until: date | None = None
    note: str | None = Field(default=None, max_length=500)


class EtaOverrideIn(BaseModel):
    line_no: int = 1
    eta: date | None = None
    """None removes Dana's override and goes back to our estimate."""
    note: str | None = Field(default=None, max_length=500)


# --- Settings ------------------------------------------------------------------


class VendorSettingOut(ApiModel):
    vendor_code: str
    vendor_name: str
    country: str | None
    system_lead_time_raw: str | None
    system_lead_time_days: int | None
    lead_time_days: int | None
    safety_days: int
    is_reorder_vendor: bool
    note: str | None


class AppSettingOut(ApiModel):
    key: str
    value: float
    label: str
    description: str | None


class ItemTrendOut(ApiModel):
    item_code: str
    description: str
    category: str
    trend_multiplier: float
    recent_total: float | None
    last_year_total: float | None
    overlap_weeks: int | None


class PackSizeReviewOut(ApiModel):
    item_code: str
    description: str
    pack_size: str | None
    status: str
    note: str


class SettingsOut(ApiModel):
    vendors: list[VendorSettingOut]
    app: list[AppSettingOut]
    items: list[ItemTrendOut]
    pack_size_review: list[PackSizeReviewOut]
    recomputed_items: int = 0


class VendorSettingPatch(BaseModel):
    vendor_code: str
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    safety_days: int | None = Field(default=None, ge=0, le=180)


class ItemTrendPatch(BaseModel):
    item_code: str
    trend_multiplier: float = Field(gt=0, le=5)


class SettingsPatch(BaseModel):
    vendors: list[VendorSettingPatch] = []
    app: dict[str, float] = {}
    items: list[ItemTrendPatch] = []
