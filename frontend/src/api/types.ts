// Mirrors backend/app/schemas.py. Dates are ISO strings (YYYY-MM-DD).

export type OrderStatus = 'order_now' | 'order_soon' | 'ok' | 'no_reorder'

export interface VendorRef {
  code: string | null
  name: string | null
  country: string | null
}

export interface OrderRow {
  item_code: string
  description: string
  category: string
  vendor: VendorRef
  unit: string
  status: OrderStatus
  gap_only: boolean
  stockout_date: string | null
  back_in_stock_date: string | null
  order_by_date: string | null
  suggested_qty: number
  suggested_cases_approx: number | null
  on_hand: number
  hold_qty: number
  reason: string
  reason_detail: string
  handled_label: string | null
}

export interface StuckRow {
  item_code: string
  description: string
  category: string
  vendor: VendorRef
  unit: string
  qty_at_risk: number
  value_at_risk: number
  first_shelf_line_date: string | null
  weeks_of_cover: number | null
  harbor_qty: number
  harbor_pallets: number
  harbor_monthly_cost: number
  reason: string
  handled_label: string | null
}

export interface WriteOffRow {
  item_code: string
  description: string
  location: string
  lot_no: string | null
  qty: number
  unit: string
  expiry_date: string | null
  value: number
  harbor_monthly_cost: number
}

export interface DashboardSummary {
  order_now: number
  order_soon: number
  expedite_only: number
  stuck_items: number
  value_at_risk: number
  value_at_risk_by_category: Record<string, number>
  harbor_monthly_cost: number
  expired_value: number
  dead_stock_value: number
  headline: string
}

export interface Dashboard {
  as_of_date: string
  snapshot_date: string
  summary: DashboardSummary
  order_list: OrderRow[]
  stuck_list: StuckRow[]
  expired_lots: WriteOffRow[]
  dead_stock: WriteOffRow[]
  filters: { vendors: VendorRef[]; categories: string[] }
}

export interface Lot {
  location: string
  lot_no: string | null
  qty: number
  original_qty: number
  original_uom: string
  expiry_date: string | null
  shelf_line_date: string | null
  days_to_shelf_line: number | null
  unit_cost: number | null
  value: number | null
  stock_class: string
  qty_at_risk: number
  risk_reason: string | null
}

export interface SalesWeek {
  week: string
  demand: number
  imputed: number | null
  is_stockout: boolean
  excluded: Record<string, number>
}

export interface ForecastWeek {
  week: string
  qty: number
  source_week: string
  lent_shifted: boolean
  source_imputed: boolean
}

export interface ProjectionWeek {
  week: string
  starting: number
  arrivals: number
  booked: number
  forecast: number
  consumption: number
  ending: number
}

export interface PurchaseOrder {
  po_no: string
  line_no: number
  vendor_code: string
  order_date: string | null
  expected_date: string | null
  estimated_eta: string | null
  eta_override: string | null
  eta_override_note: string | null
  effective_eta: string | null
  eta_basis: string | null
  remaining_qty: number
  qty_ordered: number
  qty_received: number
  original_uom: string
  unit: string
  is_past_due: boolean
  container_no: string | null
}

export interface OpenOrder {
  order_no: string
  line_no: number | null
  customer_name: string
  customer_type: string
  ship_date: string | null
  qty: number
}

export interface ManualOrder {
  id: number
  item_code: string
  kind: 'order' | 'snooze'
  qty: number | null
  vendor_code: string | null
  eta: string | null
  snooze_until: string | null
  note: string | null
}

export interface ItemDetail {
  as_of_date: string
  snapshot_date: string
  item: {
    item_code: string
    description: string
    category: string
    pack_size: string | null
    unit: string
    base_uom: string
    lbs_per_case: number | null
    vendor: VendorRef
    status: string
    likely_inactive: boolean
    last_sale_date: string | null
    source_codes: string
  }
  order: {
    status: OrderStatus
    gap_only: boolean
    stockout_date: string | null
    back_in_stock_date: string | null
    order_by_date: string | null
    order_arrives_if_placed_today: string | null
    suggested_qty: number
    suggested_cases_approx: number | null
    reason_parts: string[]
    handled_label: string | null
    lead_time_days: number | null
    safety_days: number
    not_reorderable_reason: string | null
  }
  stuck: {
    is_stuck: boolean
    qty_at_risk: number
    value_at_risk: number
    weeks_of_cover: number | null
    cover_limit_weeks: number
    excess_qty: number
    harbor_qty: number
    harbor_pallets: number
    harbor_monthly_cost: number
    reasons: string[]
  }
  stock: {
    sellable_total: number
    sellable: Lot[]
    adjustments: Lot[]
    on_hold: Lot[]
    damaged: Lot[]
    expired: Lot[]
  }
  weekly_sales: SalesWeek[]
  forecast: ForecastWeek[]
  forecast_note: string | null
  normal_week: number | null
  imputed_weeks: { week: string; value: number; category_index: number }[]
  trend: {
    multiplier: number
    recent_total: number
    last_year_total: number
    overlap_weeks: number
    ratio: number | null
    note: string
  }
  projection: ProjectionWeek[]
  incoming_pos: PurchaseOrder[]
  open_orders: OpenOrder[]
  manual_orders: ManualOrder[]
  breakdown: { label: string; value: string; detail: string }[]
}

export interface ManualOrderInput {
  kind: 'order' | 'snooze'
  qty?: number | null
  vendor_code?: string | null
  eta?: string | null
  snooze_until?: string | null
  note?: string | null
}

export interface VendorSetting {
  vendor_code: string
  vendor_name: string
  country: string | null
  system_lead_time_raw: string | null
  system_lead_time_days: number | null
  lead_time_days: number | null
  safety_days: number
  is_reorder_vendor: boolean
  note: string | null
}

export interface Settings {
  vendors: VendorSetting[]
  app: { key: string; value: number; label: string; description: string | null }[]
  items: {
    item_code: string
    description: string
    category: string
    trend_multiplier: number
    recent_total: number | null
    last_year_total: number | null
    overlap_weeks: number | null
  }[]
  pack_size_review: { item_code: string; description: string; pack_size: string | null; status: string; note: string }[]
  recomputed_items: number
}

export interface SettingsPatch {
  vendors?: { vendor_code: string; lead_time_days?: number | null; safety_days?: number }[]
  app?: Record<string, number>
  items?: { item_code: string; trend_multiplier: number }[]
}

export interface DataIssue {
  id: number
  source: string
  code: string
  kind: 'question' | 'excluded' | 'merged' | 'converted' | 'flagged' | 'info'
  title: string
  detail: string
  row_count: number
  quantity: number | null
  quantity_uom: string | null
  item_codes: string[]
  question_for_dana: string | null
}

export interface DataIssues {
  as_of_date: string
  snapshot_date: string
  counts_by_kind: Record<string, number>
  rows_by_kind: Record<string, number>
  questions_for_dana: string[]
  issues: DataIssue[]
}
