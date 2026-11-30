import { Link, useParams } from 'react-router-dom'
import { useItem } from '../api/hooks'
import type { ItemDetail as ItemData, Lot } from '../api/types'
import { ForecastChart, ProjectionChart, SalesChart } from '../components/charts'
import { HandledPanel } from '../components/HandledPanel'
import { PoTable } from '../components/PoTable'
import { Card, Chip, EmptyState, ErrorState, HandledBadge, Spinner, StatusChip, VendorTag } from '../components/ui'
import { longDate, money, qty, shortDate } from '../format'

export default function ItemDetail() {
  const { code = '' } = useParams()
  const { data, error, isPending, refetch } = useItem(code)

  return (
    <div className="space-y-4">
      <Link to="/" className="inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
        <span aria-hidden="true">←</span> Back to Monday
      </Link>
      {isPending && <Spinner label={`Loading ${code}…`} />}
      {error && <ErrorState error={error} onRetry={() => refetch()} />}
      {data && <ItemBody data={data} />}
    </div>
  )
}

function ItemBody({ data }: { data: ItemData }) {
  const { item, order, stuck } = data
  const bookedByWeek = Object.fromEntries(data.projection.map((week) => [week.week, week.booked]))

  return (
    <>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold sm:text-2xl">{item.description}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
            <span className="font-mono">{item.item_code}</span>
            <VendorTag vendor={item.vendor} />
            {item.pack_size && <span>Pack: {item.pack_size}</span>}
            <span>{item.category}</span>
          </p>
          {item.source_codes.includes('|') && (
            <p className="mt-1 text-xs text-ink-2">Also appears in BlueTide as: {item.source_codes.split(' | ').map((c) => `"${c}"`).join(', ')}</p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusChip status={order.status} gapOnly={order.gap_only} />
          {stuck.is_stuck && <Chip tone="warning">Stuck with</Chip>}
          <HandledBadge label={order.handled_label} />
        </div>
      </header>

      <AnswerBox data={data} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="What we're selling" subtitle="Real demand per week, last 52 weeks. Samples, credits, transfers and the cruise order are left out.">
          <div className="p-4">
            <SalesChart weeks={data.weekly_sales} unit={item.unit} />
            {data.imputed_weeks.length > 0 && (
              <p className="mt-2 rounded-md bg-surface-2 p-2 text-xs text-ink-2">
                We ran out in {data.imputed_weeks.map((week) => shortDate(week.week)).join(', ')} last year, so those zeros
                aren't real demand. They're estimated from a normal week (~{qty(data.normal_week, item.unit)}) times how much the
                rest of {item.category.toLowerCase()} sold that week.
              </p>
            )}
          </div>
        </Card>
        <Card title="What we expect to sell" subtitle="Next 26 weeks: the same weeks last year, smoothed over 3 weeks.">
          <div className="p-4">
            <ForecastChart weeks={data.forecast} booked={bookedByWeek} unit={item.unit} />
            {data.forecast_note && <p className="mt-2 text-xs text-ink-2">{data.forecast_note}</p>}
          </div>
        </Card>
      </div>

      <Card title="Where stock is heading" subtitle="Sellable stock + what's coming − what we'll sell, week by week.">
        <div className="p-4">
          <ProjectionChart
            weeks={data.projection}
            unit={item.unit}
            orderLandsDate={order.order_arrives_if_placed_today}
            stockoutDate={order.stockout_date}
          />
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="What's coming" subtitle="Open purchase orders. Dates are often wrong in BlueTide, so you can change them.">
          <PoTable pos={data.incoming_pos} asOfDate={data.as_of_date} />
        </Card>
        <HandledPanel
          itemCode={item.item_code}
          unit={item.unit}
          vendorCode={item.vendor.code}
          entries={data.manual_orders}
          asOfDate={data.as_of_date}
        />
      </div>

      <StockCard data={data} />

      <div className="grid gap-4 lg:grid-cols-2">
        <OpenOrdersCard data={data} />
        <Card title="How this was calculated" subtitle="Every number behind the answer above.">
          <dl className="divide-y divide-line">
            {data.breakdown.map((line) => (
              <div key={line.label} className="grid gap-1 px-4 py-2.5 sm:grid-cols-[11rem_1fr]">
                <dt className="text-sm text-ink-2">{line.label}</dt>
                <dd className="text-sm">
                  <span className="font-semibold">{line.value}</span>
                  {line.detail && <span className="block text-xs text-ink-2">{line.detail}</span>}
                </dd>
              </div>
            ))}
            <div className="px-4 py-2.5 text-xs text-ink-2">{data.trend.note} Last 2 weeks vs same weeks last year: {qty(data.trend.recent_total)} vs {qty(data.trend.last_year_total)}.</div>
          </dl>
        </Card>
      </div>
    </>
  )
}

function AnswerBox({ data }: { data: ItemData }) {
  const { item, order, stuck } = data
  const facts: { label: string; value: string; hint?: string }[] = [
    { label: 'Sellable now', value: qty(data.stock.sellable_total, item.unit), hint: 'NB + PVD + Harbor' },
    {
      label: 'Runs out',
      value: order.stockout_date ? `~${shortDate(order.stockout_date)}` : 'Not in 26 wks',
      hint: order.back_in_stock_date ? `back ~${shortDate(order.back_in_stock_date)}` : undefined,
    },
  ]
  if (order.status !== 'no_reorder') {
    facts.push({
      label: 'Order placed today lands',
      value: `~${shortDate(order.order_arrives_if_placed_today)}`,
      hint: `${order.lead_time_days} days + ${order.safety_days} safety`,
    })
    facts.push({
      label: 'Suggested order',
      value: order.gap_only ? 'None – expedite' : qty(order.suggested_qty, item.unit),
      hint: order.suggested_cases_approx ? `~${qty(order.suggested_cases_approx)} cs` : undefined,
    })
  }
  if (stuck.is_stuck) facts.push({ label: 'Value at risk', value: money(stuck.value_at_risk), hint: stuck.harbor_monthly_cost ? `Harbor ~${money(stuck.harbor_monthly_cost)}/mo` : undefined })

  return (
    <section aria-label="The answer" className="rounded-xl border border-line bg-surface p-4">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
        {facts.map((fact) => (
          <div key={fact.label} className="rounded-lg bg-surface-2 px-3 py-2">
            <dt className="text-xs text-ink-2">{fact.label}</dt>
            <dd className="text-lg font-semibold sm:text-xl">{fact.value}</dd>
            {fact.hint && <dd className="text-xs text-ink-2">{fact.hint}</dd>}
          </div>
        ))}
      </dl>
      <ul className="mt-3 space-y-1 text-sm">
        {order.reason_parts.map((part) => (
          <li key={part} className="flex gap-2">
            <span aria-hidden="true" className="text-ink-2">•</span>
            {part}
          </li>
        ))}
        {stuck.reasons.map((reason) => (
          <li key={reason} className="flex gap-2">
            <span aria-hidden="true" className="text-ink-2">•</span>
            {reason}
          </li>
        ))}
      </ul>
    </section>
  )
}

const RISK_LABELS: Record<string, string> = {
  inside_line: 'Inside 6-month line',
  will_cross: 'Will cross before it sells',
}

function LotTable({ lots, unit, showRisk = true }: { lots: Lot[]; unit: string; showRisk?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[36rem] text-sm">
        <thead className="text-left text-xs text-ink-2">
          <tr>
            <th className="px-4 py-1.5 font-medium">Where</th>
            <th className="px-2 py-1.5 font-medium">Lot</th>
            <th className="px-2 py-1.5 text-right font-medium">Qty</th>
            <th className="px-2 py-1.5 font-medium">Expires</th>
            <th className="px-2 py-1.5 font-medium">6-month line</th>
            <th className="px-4 py-1.5 text-right font-medium">Value</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {lots.map((lot) => (
            <tr key={`${lot.location}-${lot.lot_no}`} className="border-t border-line">
              <td className="px-4 py-2">{lot.location === 'HCS' ? 'Harbor (HCS)' : lot.location}</td>
              <td className="px-2 py-2 font-mono text-xs">{lot.lot_no}</td>
              <td className="px-2 py-2 text-right">
                {qty(lot.qty, unit)}
                {lot.original_uom.toUpperCase() !== (unit === 'cs' ? 'CS' : 'LB') && (
                  <span className="block text-xs text-ink-2">received as {qty(lot.original_qty)} {lot.original_uom}</span>
                )}
              </td>
              <td className="px-2 py-2">{longDate(lot.expiry_date)}</td>
              <td className="px-2 py-2">
                {lot.days_to_shelf_line === null ? '-' : lot.days_to_shelf_line <= 0 ? 'Already inside' : `in ${lot.days_to_shelf_line} days`}
                {showRisk && lot.risk_reason && (
                  <span className="mt-0.5 block">
                    <Chip tone="warning">{RISK_LABELS[lot.risk_reason]}: {qty(lot.qty_at_risk)}</Chip>
                  </span>
                )}
              </td>
              <td className="px-4 py-2 text-right">{money(lot.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function StockCard({ data }: { data: ItemData }) {
  const { stock, item } = data
  const groups: { title: string; note: string; lots: Lot[] }[] = [
    { title: 'On hold (QA-HOLD)', note: 'Not counted. May come back if it passes QA.', lots: stock.on_hold },
    { title: 'Count adjustments', note: 'Cycle-count corrections with no lot; subtracted from sellable stock.', lots: stock.adjustments },
    { title: 'Expired – write off', note: 'Past its expiry date; not counted.', lots: stock.expired },
    { title: 'Damaged', note: 'Not counted.', lots: stock.damaged },
  ]
  return (
    <Card title="What we have" subtitle={`Sellable stock by lot, oldest first: ${qty(stock.sellable_total, item.unit)} in total.`}>
      {stock.sellable.length ? <LotTable lots={stock.sellable} unit={item.unit} /> : <EmptyState title="No sellable stock" />}
      {groups
        .filter((group) => group.lots.length > 0)
        .map((group) => (
          <div key={group.title} className="border-t border-line pt-3">
            <p className="px-4 text-sm font-medium">
              {group.title} <span className="font-normal text-ink-2">· {group.note}</span>
            </p>
            <LotTable lots={group.lots} unit={item.unit} showRisk={false} />
          </div>
        ))}
    </Card>
  )
}

function OpenOrdersCard({ data }: { data: ItemData }) {
  const total = data.open_orders.reduce((sum, order) => sum + order.qty, 0)
  return (
    <Card title="Already spoken for" subtitle={`Open customer orders, booked but not shipped${total ? `: ${qty(total, data.item.unit)}` : ''}.`}>
      {data.open_orders.length === 0 ? (
        <EmptyState title="No open customer orders" />
      ) : (
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-left text-xs text-ink-2">
              <tr>
                <th className="px-4 py-1.5 font-medium">Ships</th>
                <th className="px-2 py-1.5 font-medium">Customer</th>
                <th className="px-4 py-1.5 text-right font-medium">Qty</th>
              </tr>
            </thead>
            <tbody className="tabular">
              {data.open_orders.map((order) => (
                <tr key={`${order.order_no}-${order.line_no}`} className="border-t border-line">
                  <td className="px-4 py-1.5">{shortDate(order.ship_date)}</td>
                  <td className="px-2 py-1.5">
                    {order.customer_name}
                    <span className="block text-xs text-ink-2">{order.order_no}</span>
                  </td>
                  <td className="px-4 py-1.5 text-right">{qty(order.qty, data.item.unit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
