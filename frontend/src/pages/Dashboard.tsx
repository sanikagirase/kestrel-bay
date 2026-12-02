import { useDeferredValue, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useDashboard } from '../api/hooks'
import type { Dashboard as DashboardData, OrderRow, StuckRow, WriteOffRow } from '../api/types'
import {
  BoxIcon,
  Card,
  CartIcon,
  Chip,
  CountPill,
  STRIPE,
  type Tone,
  EmptyState,
  ErrorState,
  HandledBadge,
  SkeletonRows,
  StatusChip,
  VendorTag,
  inputClass,
} from '../components/ui'
import { money, moneyShort, qty, shortDate, weekdayDate, weekdayShort } from '../format'

export default function Dashboard() {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('q') ?? '')
  const deferredSearch = useDeferredValue(search)
  const vendor = params.get('vendor') ?? ''
  const category = params.get('category') ?? ''

  useEffect(() => {
    const next = new URLSearchParams(params)
    if (deferredSearch) next.set('q', deferredSearch)
    else next.delete('q')
    if (next.toString() !== params.toString()) setParams(next, { replace: true })
  }, [deferredSearch, params, setParams])

  const { data, error, isPending, isFetching, refetch } = useDashboard({ vendor, category, q: deferredSearch })

  function setFilter(key: 'vendor' | 'category', value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  const filtered = Boolean(vendor || category || search)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h1 className="text-xl font-semibold sm:text-2xl">What to order, what we're stuck with</h1>
        {data && (
          <p className="text-sm text-ink-2">
            As of {weekdayShort(data.snapshot_date)} snapshot · {weekdayDate(data.as_of_date)}
          </p>
        )}
      </div>

      {error && !data ? <ErrorState error={error} onRetry={() => refetch()} /> : null}
      {data ? <SummaryStrip data={data} /> : isPending ? <div className="h-20 animate-pulse rounded-xl bg-surface-2" /> : null}

      <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center" role="search">
        <label className="col-span-2 min-w-0 sm:flex-1 sm:basis-56">
          <span className="sr-only">Search items</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search item or code, e.g. 16/20 or SHR-1620"
            className={`${inputClass} w-full`}
          />
        </label>
        <label>
          <span className="sr-only">Vendor</span>
          <select value={vendor} onChange={(event) => setFilter('vendor', event.target.value)} className={`${inputClass} w-full`}>
            <option value="">All vendors</option>
            {data?.filters.vendors.map((option) => (
              <option key={option.code} value={option.code ?? ''}>
                {option.country} · {option.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="sr-only">Category</span>
          <select value={category} onChange={(event) => setFilter('category', event.target.value)} className={`${inputClass} w-full`}>
            <option value="">All categories</option>
            {data?.filters.categories.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </label>
        {filtered && (
          <button
            type="button"
            className="px-2 py-2 text-sm text-accent underline"
            onClick={() => {
              setSearch('')
              setParams(new URLSearchParams(), { replace: true })
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {/* If the first load failed, show only the error: empty lists would wrongly say "nothing to order". */}
      {error && !data ? null : (
      <>
      {data && (
        <nav aria-label="Jump to" className="flex gap-2 text-sm lg:hidden">
          <a href="#order" className="flex-1 rounded-lg border border-line border-l-4 border-l-critical bg-critical-soft px-3 py-2 text-center font-semibold text-critical">
            Order ({data.order_list.length})
          </a>
          <a href="#stuck" className="flex-1 rounded-lg border border-line border-l-4 border-l-warning bg-warning-soft px-3 py-2 text-center font-semibold text-warning">
            Stuck with ({data.stuck_list.length})
          </a>
        </nav>
      )}

      <div className={`grid items-start gap-4 lg:grid-cols-2 ${isFetching && data ? 'opacity-70 transition-opacity' : ''}`}>
        <Card
          className="scroll-mt-4"
          tone="critical"
          icon={CartIcon}
          title={<span id="order">Order now / soon{data ? <CountPill tone="critical">{data.order_list.length}</CountPill> : null}</span>}
          subtitle="Runs out before a new order could get here (real lead times, stock on order counted)."
        >
          {isPending ? <SkeletonRows /> : <OrderList rows={data?.order_list ?? []} filtered={filtered} />}
        </Card>
        <div className="space-y-4">
          <Card
            tone="warning"
            icon={BoxIcon}
            title={<span id="stuck" className="scroll-mt-4">Stuck with{data ? <CountPill tone="warning">{data.stuck_list.length}</CountPill> : null}</span>}
            subtitle="Inside the 6-month line, will be by the time it sells, or way more than we need."
          >
            {isPending ? <SkeletonRows /> : <StuckList rows={data?.stuck_list ?? []} filtered={filtered} asOf={data?.as_of_date ?? ''} />}
          </Card>
          {data && (data.expired_lots.length > 0 || data.dead_stock.length > 0) && <WriteOffs data={data} />}
        </div>
      </div>
      </>
      )}
    </div>
  )
}

function SummaryStrip({ data }: { data: DashboardData }) {
  const { summary } = data
  const tiles: { label: string; value: string; tone?: string }[] = [
    { label: 'to order now', value: String(summary.order_now), tone: summary.order_now ? 'text-critical' : undefined },
    { label: 'order soon', value: String(summary.order_soon) },
    { label: 'to expedite', value: String(summary.expedite_only) },
    { label: `at risk · ${summary.stuck_items} items`, value: moneyShort(summary.value_at_risk) },
    { label: 'per month at Harbor', value: moneyShort(summary.harbor_monthly_cost) },
  ]
  return (
    <section aria-label="Summary" className="rounded-xl border border-line bg-surface p-3 sm:p-4">
      <p className="text-base font-medium">{summary.headline}</p>
      <dl className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-5 sm:gap-3">
        {tiles.map((tile) => (
          <div key={tile.label} className="rounded-lg bg-surface-2 px-2.5 py-1.5 sm:px-3 sm:py-2">
            <dt className="text-xs text-ink-2">{tile.label}</dt>
            <dd className={`text-lg font-semibold sm:text-2xl ${tile.tone ?? ''}`}>{tile.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function orderTone(row: OrderRow): Tone {
  if (row.gap_only) return 'info'
  if (row.status === 'order_now') return 'critical'
  if (row.status === 'order_soon') return 'warning'
  return 'neutral'
}

function stuckTone(row: StuckRow, asOf: string): Tone {
  if (row.first_shelf_line_date && row.first_shelf_line_date <= asOf) return 'critical'
  return 'warning'
}

function OrderList({ rows, filtered }: { rows: OrderRow[]; filtered: boolean }) {
  if (rows.length === 0) {
    return (
      <EmptyState title={filtered ? 'Nothing matches these filters' : 'Nothing to order this week'}>
        {filtered ? 'Try clearing the filters.' : 'Every item is covered through its lead time plus safety stock.'}
      </EmptyState>
    )
  }
  return (
    <ul className="divide-y divide-line">
      {rows.map((row) => (
        <li key={row.item_code}>
          <Link to={`/item/${encodeURIComponent(row.item_code)}`} className={`block border-l-4 px-4 py-3 hover:bg-surface-2 ${STRIPE[orderTone(row)]}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-medium leading-snug">{row.description}</p>
                <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-ink-2">
                  <span className="font-mono">{row.item_code}</span>
                  <VendorTag vendor={row.vendor} />
                </p>
              </div>
              <div className="shrink-0 text-right">
                <StatusChip status={row.status} gapOnly={row.gap_only} />
                <p className="mt-1 text-sm font-semibold">Out ~{shortDate(row.stockout_date)}</p>
              </div>
            </div>
            {row.reason_detail && <p className="mt-2 text-sm text-ink-2">{row.reason_detail}</p>}
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
              {!row.gap_only && (
                <span className="rounded-md bg-surface-2 px-2 py-0.5">
                  Suggest <strong>{qty(row.suggested_qty, row.unit)}</strong>
                  {row.suggested_cases_approx ? ` (~${qty(row.suggested_cases_approx)} cs)` : ''}
                </span>
              )}
              <span className="text-ink-2">On hand {qty(row.on_hand, row.unit)}</span>
              <HandledBadge label={row.handled_label} />
            </div>
          </Link>
        </li>
      ))}
    </ul>
  )
}

function StuckList({ rows, filtered, asOf }: { rows: StuckRow[]; filtered: boolean; asOf: string }) {
  if (rows.length === 0) {
    return (
      <EmptyState title={filtered ? 'Nothing matches these filters' : 'Nothing stuck'}>
        {filtered ? 'Try clearing the filters.' : 'No short-dated lots or excess stock right now.'}
      </EmptyState>
    )
  }
  return (
    <ul className="divide-y divide-line">
      {rows.map((row) => (
        <li key={row.item_code}>
          <Link to={`/item/${encodeURIComponent(row.item_code)}`} className={`block border-l-4 px-4 py-3 hover:bg-surface-2 ${STRIPE[stuckTone(row, asOf)]}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-medium leading-snug">{row.description}</p>
                <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-ink-2">
                  <span className="font-mono">{row.item_code}</span>
                  <VendorTag vendor={row.vendor} />
                </p>
              </div>
              <div className="shrink-0 text-right">
                <p className="text-lg font-semibold">{money(row.value_at_risk)}</p>
                <p className="text-xs text-ink-2">{qty(row.qty_at_risk, row.unit)} at risk</p>
              </div>
            </div>
            <p className="mt-2 text-sm text-ink-2">{row.reason}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {row.first_shelf_line_date && (
                <Chip tone="warning">
                  {row.first_shelf_line_date <= asOf ? 'Inside 6-month line' : `Hits 6-month line ${shortDate(row.first_shelf_line_date)}`}
                </Chip>
              )}
              {row.harbor_monthly_cost > 0 && <Chip tone="info">Harbor ~{money(row.harbor_monthly_cost)}/mo</Chip>}
              <HandledBadge label={row.handled_label} />
            </div>
          </Link>
        </li>
      ))}
    </ul>
  )
}

function WriteOffTable({ rows, caption }: { rows: WriteOffRow[]; caption: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="px-4 pb-1 pt-3 text-left text-sm font-medium">{caption}</caption>
        <thead className="text-left text-xs text-ink-2">
          <tr>
            <th className="px-4 py-1 font-medium">Item</th>
            <th className="px-2 py-1 font-medium">Where</th>
            <th className="px-2 py-1 text-right font-medium">Qty</th>
            <th className="px-2 py-1 font-medium">Expired</th>
            <th className="px-4 py-1 text-right font-medium">Value</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((row) => (
            <tr key={`${row.item_code}-${row.lot_no}`} className="border-t border-line">
              <td className="px-4 py-1.5">
                {row.description}
                <span className="block font-mono text-xs text-ink-2">{row.lot_no}</span>
              </td>
              <td className="px-2 py-1.5">
                {row.location}
                {row.harbor_monthly_cost > 0 && <span className="block text-xs text-ink-2">{money(row.harbor_monthly_cost)}/mo</span>}
              </td>
              <td className="px-2 py-1.5 text-right">{qty(row.qty, row.unit)}</td>
              <td className="px-2 py-1.5">{shortDate(row.expiry_date)}</td>
              <td className="px-4 py-1.5 text-right">{money(row.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function WriteOffs({ data }: { data: DashboardData }) {
  const { summary } = data
  return (
    <Card>
      <details>
        <summary className="cursor-pointer px-4 py-3 text-sm">
          <span className="font-semibold">Write-offs</span>
          <span className="text-ink-2">
            {' '}
            · expired {money(summary.expired_value)} · dead ZZ stock at Harbor {money(summary.dead_stock_value)}
          </span>
        </summary>
        <div className="pb-3">
          {data.expired_lots.length > 0 && <WriteOffTable rows={data.expired_lots} caption="Expired – write off" />}
          {data.dead_stock.length > 0 && <WriteOffTable rows={data.dead_stock} caption="Dead stock still at Harbor (old ZZ items)" />}
        </div>
      </details>
    </Card>
  )
}
