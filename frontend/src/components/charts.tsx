import { useState, type ReactNode } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { ForecastWeek, ProjectionWeek, SalesWeek } from '../api/types'
import { qty, shortDate } from '../format'

// Series colors come from CSS tokens (validated reference palette); text always uses ink tokens.
const SERIES_1 = 'var(--series-1)'
const SERIES_2 = 'var(--series-2)'
const MUTED = 'var(--series-muted)'
const GRID = 'var(--grid)'
const AXIS = 'var(--axis)'

const EXCLUSION_LABELS: Record<string, string> = {
  sample: '$0 samples',
  credit: 'Credits / returns',
  transfer: 'Transfers to PVD',
  outlier: 'One-off (cruise) order',
  cancelled: 'Cancelled',
}

function LegendItem({ color, label, faded = false }: { color: string; label: string; faded?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-2">
      <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: color, opacity: faded ? 0.45 : 1 }} aria-hidden="true" />
      {label}
    </span>
  )
}

function TooltipBox({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-w-44 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-semibold text-ink">{title}</p>
      <div className="space-y-0.5 text-ink-2">{children}</div>
    </div>
  )
}

function TooltipRow({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <p className="flex items-center justify-between gap-4">
      <span className="inline-flex items-center gap-1.5">
        {color && <span className="inline-block h-2 w-2 rounded-sm" style={{ background: color }} aria-hidden="true" />}
        {label}
      </span>
      <span className="tabular font-medium text-ink">{value}</span>
    </p>
  )
}

function TableToggle({ children }: { children: ReactNode }) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs text-ink-2 hover:text-ink">View as table</summary>
      <div className="mt-2 max-h-72 overflow-auto rounded-md border border-line">{children}</div>
    </details>
  )
}

const tableClass = 'w-full text-xs tabular [&_td]:px-2 [&_td]:py-1 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_th]:font-medium [&_th]:text-ink-2 [&_tr]:border-b [&_tr]:border-line'

const axisProps = {
  tickLine: false,
  axisLine: { stroke: AXIS },
  tick: { fontSize: 11 },
} as const

// --- Weekly sales ------------------------------------------------------------------

interface SalesDatum {
  week: string
  demand: number
  imputed: number
  excludedTotal: number
  excluded: Record<string, number>
  isStockout: boolean
}

export function SalesChart({ weeks, unit }: { weeks: SalesWeek[]; unit: string }) {
  const [showExcluded, setShowExcluded] = useState(false)
  const data: SalesDatum[] = weeks.map((week) => ({
    week: week.week,
    demand: week.demand,
    imputed: week.imputed ?? 0,
    excluded: week.excluded,
    excludedTotal: Object.values(week.excluded).reduce((sum, value) => sum + value, 0),
    isStockout: week.is_stockout,
  }))
  const anyImputed = data.some((datum) => datum.imputed > 0)
  const anyExcluded = data.some((datum) => datum.excludedTotal > 0)

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-3">
          <LegendItem color={SERIES_1} label="Real demand" />
          {anyImputed && <LegendItem color={SERIES_2} label="Stockout week (estimated demand)" />}
          {showExcluded && <LegendItem color={MUTED} label="Excluded lines (not demand)" />}
        </div>
        {anyExcluded && (
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-ink-2">
            <input type="checkbox" checked={showExcluded} onChange={(event) => setShowExcluded(event.target.checked)} />
            Show excluded lines
          </label>
        )}
      </div>
      <ResponsiveContainer width="100%" height={230}>
        <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -12 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="week" {...axisProps} tickFormatter={shortDate} minTickGap={24} />
          <YAxis {...axisProps} axisLine={false} width={44} />
          <Tooltip
            cursor={{ fill: 'var(--surface-2)' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const datum = payload[0].payload as SalesDatum
              return (
                <TooltipBox title={`Week of ${shortDate(datum.week)}`}>
                  <TooltipRow label="Real demand" value={qty(datum.demand, unit)} color={SERIES_1} />
                  {datum.isStockout && (
                    <TooltipRow label="Ran out: estimated demand" value={qty(datum.imputed, unit)} color={SERIES_2} />
                  )}
                  {Object.entries(datum.excluded).map(([reason, value]) => (
                    <TooltipRow key={reason} label={`Excluded: ${EXCLUSION_LABELS[reason] ?? reason}`} value={qty(value, unit)} />
                  ))}
                </TooltipBox>
              )
            }}
          />
          <Bar dataKey="demand" stackId="demand" fill={SERIES_1} radius={[0, 0, 0, 0]} isAnimationActive={false} />
          <Bar dataKey="imputed" stackId="demand" fill={SERIES_2} radius={[3, 3, 0, 0]} isAnimationActive={false} />
          {showExcluded && <Bar dataKey="excludedTotal" fill={MUTED} radius={[3, 3, 0, 0]} isAnimationActive={false} />}
        </BarChart>
      </ResponsiveContainer>
      <TableToggle>
        <table className={tableClass}>
          <thead>
            <tr>
              <th>Week of</th>
              <th>Real demand</th>
              <th>Estimated (stockout)</th>
              <th>Excluded</th>
            </tr>
          </thead>
          <tbody>
            {data.map((datum) => (
              <tr key={datum.week}>
                <td>{shortDate(datum.week)}</td>
                <td>{qty(datum.demand)}</td>
                <td>{datum.isStockout ? qty(datum.imputed) : ''}</td>
                <td>
                  {Object.entries(datum.excluded)
                    .map(([reason, value]) => `${EXCLUSION_LABELS[reason] ?? reason} ${qty(value)}`)
                    .join(', ')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableToggle>
    </div>
  )
}

// --- Forecast ------------------------------------------------------------------

export function ForecastChart({ weeks, booked, unit }: { weeks: ForecastWeek[]; booked: Record<string, number>; unit: string }) {
  // Weeks with no bookings get null so only real bookings draw a dot (no sawtooth to zero).
  const data = weeks.map((week) => ({ ...week, booked: booked[week.week] ? booked[week.week] : null }))
  const anyImputed = data.some((week) => week.source_imputed)
  const anyLent = data.some((week) => week.lent_shifted)
  const anyBooked = data.some((week) => week.booked !== null)
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-3">
        <LegendItem color={SERIES_2} label="Forecast demand" />
        {anyImputed && <LegendItem color={SERIES_2} faded label="Based on an estimated stockout week" />}
        {anyBooked && <LegendItem color={SERIES_1} label="Already booked (open orders)" />}
      </div>
      <ResponsiveContainer width="100%" height={210}>
        <ComposedChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: -12 }} barCategoryGap={3}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="week" {...axisProps} tickFormatter={shortDate} minTickGap={24} />
          <YAxis {...axisProps} axisLine={false} width={44} />
          <Tooltip
            cursor={{ fill: 'var(--surface-2)' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const week = payload[0].payload as (typeof data)[number]
              return (
                <TooltipBox title={`Week of ${shortDate(week.week)}`}>
                  <TooltipRow label="Forecast" value={qty(week.qty, unit)} color={SERIES_2} />
                  {week.booked !== null && <TooltipRow label="Booked" value={qty(week.booked, unit)} color={SERIES_1} />}
                  <p className="pt-1">Copies week of {shortDate(week.source_week)} last year{week.lent_shifted ? ' (lined up with Lent)' : ''}.</p>
                  {week.source_imputed && <p>That week we were out of stock, so its demand is estimated.</p>}
                </TooltipBox>
              )
            }}
          />
          <Bar dataKey="qty" fill={SERIES_2} radius={[3, 3, 0, 0]} isAnimationActive={false}>
            {data.map((week) => (
              <Cell key={week.week} fillOpacity={week.source_imputed ? 0.45 : 1} />
            ))}
          </Bar>
          {anyBooked && (
            <Line dataKey="booked" stroke="none" connectNulls={false} dot={{ r: 5, fill: SERIES_1, stroke: 'var(--surface)', strokeWidth: 2 }} activeDot={false} isAnimationActive={false} />
          )}
        </ComposedChart>
      </ResponsiveContainer>
      {anyLent && <p className="mt-1 text-xs text-ink-2">Lent weeks are lined up with Lent 2027 (starts Feb 10, a week earlier than 2026).</p>}
      <TableToggle>
        <table className={tableClass}>
          <thead>
            <tr>
              <th>Week of</th>
              <th>Forecast</th>
              <th>Booked</th>
              <th>Based on</th>
            </tr>
          </thead>
          <tbody>
            {data.map((week) => (
              <tr key={week.week}>
                <td>{shortDate(week.week)}</td>
                <td>{qty(week.qty)}</td>
                <td>{week.booked !== null ? qty(week.booked) : ''}</td>
                <td>
                  {shortDate(week.source_week)} last year{week.lent_shifted ? ' (Lent)' : ''}
                  {week.source_imputed ? ' (estimated)' : ''}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableToggle>
    </div>
  )
}

// --- Projection ------------------------------------------------------------------

function weekContaining(weeks: string[], iso: string | null): string | null {
  if (!iso) return null
  let match: string | null = null
  for (const week of weeks) {
    if (week <= iso) match = week
  }
  return match
}

export function ProjectionChart({ weeks, unit, orderLandsDate, stockoutDate }: {
  weeks: ProjectionWeek[]
  unit: string
  orderLandsDate: string | null
  stockoutDate: string | null
}) {
  const labels = weeks.map((week) => week.week)
  const landsWeek = weekContaining(labels, orderLandsDate)
  const minimum = Math.min(0, ...weeks.map((week) => week.ending))
  const data = weeks.map((week) => ({ ...week, level: week.ending }))
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-3">
        <LegendItem color={SERIES_1} label={`Projected stock at end of week (${unit})`} />
        {landsWeek && (
          <span className="inline-flex items-center gap-1.5 text-xs text-ink-2">
            <span className="inline-block h-3 w-0.5 bg-ink" aria-hidden="true" /> An order placed today lands ~{shortDate(orderLandsDate)}
          </span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={230}>
        <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -6 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="week" {...axisProps} tickFormatter={shortDate} minTickGap={24} />
          <YAxis {...axisProps} axisLine={false} width={50} domain={[minimum < 0 ? 'auto' : 0, 'auto']} />
          {minimum < 0 && (
            <ReferenceArea y1={minimum} y2={0} fill="var(--critical-soft)" fillOpacity={0.8} ifOverflow="extendDomain"
              label={{ value: 'Short', position: 'insideBottomLeft', fill: 'var(--critical)', fontSize: 11 }} />
          )}
          <ReferenceLine y={0} stroke={AXIS} />
          {landsWeek && <ReferenceLine x={landsWeek} stroke="var(--ink)" strokeWidth={1.5} />}
          <Tooltip
            cursor={{ stroke: AXIS }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const week = payload[0].payload as ProjectionWeek
              return (
                <TooltipBox title={`Week of ${shortDate(week.week)}`}>
                  <TooltipRow label="Start of week" value={qty(week.starting, unit)} />
                  {week.arrivals > 0 && <TooltipRow label="+ Arriving" value={qty(week.arrivals, unit)} />}
                  <TooltipRow label="− Used (forecast or booked, larger)" value={qty(week.consumption, unit)} />
                  <TooltipRow label="End of week" value={qty(week.ending, unit)} color={SERIES_1} />
                </TooltipBox>
              )
            }}
          />
          <Line
            dataKey="level"
            type="linear"
            stroke={SERIES_1}
            strokeWidth={2}
            dot={(props) => {
              const { cx, cy, payload, index } = props as { cx: number; cy: number; payload: ProjectionWeek; index: number }
              if (!payload.arrivals) return <g key={index} />
              return <circle key={index} cx={cx} cy={cy} r={4} fill={SERIES_1} stroke="var(--surface)" strokeWidth={2} />
            }}
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
      <p className="mt-1 text-xs text-ink-2">
        {weeks.some((week) => week.arrivals > 0) ? 'Dots mark weeks when stock arrives. ' : ''}
        {stockoutDate ? `Runs out ~${shortDate(stockoutDate)}.` : "Doesn't run out in the next 26 weeks."}
      </p>
      <TableToggle>
        <table className={tableClass}>
          <thead>
            <tr>
              <th>Week of</th>
              <th>Start</th>
              <th>Arriving</th>
              <th>Booked</th>
              <th>Forecast</th>
              <th>Used</th>
              <th>End</th>
            </tr>
          </thead>
          <tbody>
            {weeks.map((week) => (
              <tr key={week.week}>
                <td>{shortDate(week.week)}</td>
                <td>{qty(week.starting)}</td>
                <td>{week.arrivals ? qty(week.arrivals) : ''}</td>
                <td>{week.booked ? qty(week.booked) : ''}</td>
                <td>{qty(week.forecast)}</td>
                <td>{qty(week.consumption)}</td>
                <td className={week.ending <= 0 ? 'font-semibold text-critical' : ''}>{qty(week.ending)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableToggle>
    </div>
  )
}
