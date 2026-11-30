import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useDataIssues, useSettings, useUpdateSettings } from '../api/hooks'
import type { DataIssue, Settings as SettingsData, VendorSetting } from '../api/types'
import { Card, Chip, ErrorState, SkeletonRows, inputClass } from '../components/ui'
import { qty } from '../format'

export default function Settings() {
  const settings = useSettings()
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold sm:text-2xl">Settings</h1>
        <p className="mt-1 text-sm text-ink-2">
          What you know that BlueTide doesn't. Changes update the Monday screen right away.
        </p>
      </div>
      {settings.error && <ErrorState error={settings.error} onRetry={() => settings.refetch()} />}
      {settings.isPending ? (
        <Card title="Lead times & safety stock"><SkeletonRows rows={5} /></Card>
      ) : settings.data ? (
        <>
          <VendorCard data={settings.data} />
          <div className="grid gap-4 lg:grid-cols-2">
            <HarborCard data={settings.data} />
            <PackSizeCard data={settings.data} />
          </div>
          <TrendCard data={settings.data} />
        </>
      ) : null}
      <DataIssuesCard />
    </div>
  )
}

function SavedNote({ count }: { count: number | null }) {
  if (count === null) return null
  return (
    <span role="status" className="text-xs text-good">
      ✓ Saved · {count} item{count === 1 ? '' : 's'} recalculated
    </span>
  )
}

function VendorRow({ vendor, onSaved }: { vendor: VendorSetting; onSaved: (count: number) => void }) {
  const [lead, setLead] = useState(vendor.lead_time_days?.toString() ?? '')
  const [safety, setSafety] = useState(vendor.safety_days.toString())
  const mutation = useUpdateSettings()
  const changed = lead !== (vendor.lead_time_days?.toString() ?? '') || safety !== vendor.safety_days.toString()
  const systemDiffers = vendor.system_lead_time_days !== vendor.lead_time_days

  return (
    <tr className="border-t border-line align-top">
      <td className="px-4 py-2.5">
        <p className="font-medium">{vendor.vendor_name}</p>
        <p className="text-xs text-ink-2">{vendor.vendor_code} · {vendor.country}</p>
      </td>
      <td className="px-2 py-2.5 tabular">
        {vendor.system_lead_time_raw ?? <span className="text-ink-2">blank</span>}
        {vendor.system_lead_time_raw && vendor.system_lead_time_days !== null && !/^\d+$/.test(vendor.system_lead_time_raw) && (
          <span className="block text-xs text-ink-2">= {vendor.system_lead_time_days} days</span>
        )}
      </td>
      <td className="px-2 py-2.5">
        <label>
          <span className="sr-only">Lead time days for {vendor.vendor_name}</span>
          <input type="number" min="0" max="365" value={lead} onChange={(event) => setLead(event.target.value)} className={`${inputClass} w-20 py-1`} />
        </label>
        {systemDiffers && vendor.lead_time_days !== null && <span className="mt-1 block text-xs text-warning">differs from BlueTide</span>}
      </td>
      <td className="px-2 py-2.5">
        <label>
          <span className="sr-only">Safety stock days for {vendor.vendor_name}</span>
          <input type="number" min="0" max="180" value={safety} onChange={(event) => setSafety(event.target.value)} className={`${inputClass} w-20 py-1`} />
        </label>
      </td>
      <td className="px-2 py-2.5 text-xs text-ink-2">{vendor.note}</td>
      <td className="px-4 py-2.5">
        {changed && (
          <button
            type="button"
            disabled={mutation.isPending}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-accent-ink"
            onClick={() =>
              mutation.mutate(
                { vendors: [{ vendor_code: vendor.vendor_code, lead_time_days: lead === '' ? null : Number(lead), safety_days: Number(safety) }] },
                { onSuccess: (result) => onSaved(result.recomputed_items) },
              )
            }
          >
            {mutation.isPending ? 'Saving…' : 'Save'}
          </button>
        )}
        {mutation.error && <p className="text-xs text-critical">{mutation.error.message}</p>}
      </td>
    </tr>
  )
}

function VendorCard({ data }: { data: SettingsData }) {
  const [saved, setSaved] = useState<number | null>(null)
  const suppliers = data.vendors.filter((vendor) => vendor.is_reorder_vendor)
  const others = data.vendors.filter((vendor) => !vendor.is_reorder_vendor)
  return (
    <Card
      title="Lead times & safety stock"
      subtitle="Door-to-door days we actually use, next to what BlueTide says. Changing a lead time also re-dates that vendor's open POs."
      actions={<SavedNote count={saved} />}
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[44rem] text-sm">
          <thead className="text-left text-xs text-ink-2">
            <tr>
              <th className="px-4 py-2 font-medium">Vendor</th>
              <th className="px-2 py-2 font-medium">BlueTide says</th>
              <th className="px-2 py-2 font-medium">We use (days)</th>
              <th className="px-2 py-2 font-medium">Safety (days)</th>
              <th className="px-2 py-2 font-medium">Why</th>
              <th className="px-4 py-2" />
            </tr>
          </thead>
          <tbody>
            {suppliers.map((vendor) => (
              <VendorRow key={vendor.vendor_code} vendor={vendor} onSaved={setSaved} />
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-line px-4 py-3 text-xs text-ink-2">
        Never suggested for reorder: {others.map((vendor) => `${vendor.vendor_code}: ${vendor.note}`).join(' · ')}
      </p>
    </Card>
  )
}

function HarborCard({ data }: { data: SettingsData }) {
  const [values, setValues] = useState(() => Object.fromEntries(data.app.map((setting) => [setting.key, String(setting.value)])))
  const [saved, setSaved] = useState<number | null>(null)
  const mutation = useUpdateSettings()
  const changed = data.app.some((setting) => values[setting.key] !== String(setting.value))
  return (
    <Card title="Harbor Cold Storage" subtitle="Used to estimate what stuck stock costs each month at Harbor. Placeholder numbers until confirmed." actions={<SavedNote count={saved} />}>
      <form
        className="space-y-3 p-4"
        onSubmit={(event) => {
          event.preventDefault()
          const app = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, Number(value)]))
          mutation.mutate({ app }, { onSuccess: (result) => setSaved(result.recomputed_items) })
        }}
      >
        {data.app.map((setting) => (
          <label key={setting.key} className="block text-sm">
            <span className="font-medium">{setting.label}</span>
            <input
              type="number"
              min="0.01"
              step="any"
              required
              value={values[setting.key]}
              onChange={(event) => setValues({ ...values, [setting.key]: event.target.value })}
              className={`${inputClass} mt-1 block w-32`}
            />
            {setting.description && <span className="mt-1 block text-xs text-ink-2">{setting.description}</span>}
          </label>
        ))}
        {mutation.error && <p className="text-sm text-critical">{mutation.error.message}</p>}
        <button type="submit" disabled={!changed || mutation.isPending} className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-accent-ink disabled:opacity-50">
          {mutation.isPending ? 'Saving…' : 'Save'}
        </button>
      </form>
    </Card>
  )
}

function PackSizeCard({ data }: { data: SettingsData }) {
  return (
    <Card title="Pack sizes to review" subtitle="Pack sizes we couldn't read. Without one we can't convert between cases and pounds (we never guess zero).">
      {data.pack_size_review.length === 0 ? (
        <p className="p-4 text-sm text-ink-2">All pack sizes were readable.</p>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {data.pack_size_review.map((item) => (
            <li key={item.item_code} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
              <span>
                {item.description} <span className="font-mono text-xs text-ink-2">{item.item_code}</span>
              </span>
              <span className="text-xs text-ink-2">
                “{item.pack_size ?? 'blank'}” · {item.note}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function TrendRow({ item, onSaved }: { item: SettingsData['items'][number]; onSaved: (count: number) => void }) {
  const [value, setValue] = useState(String(item.trend_multiplier))
  const mutation = useUpdateSettings()
  const changed = value !== String(item.trend_multiplier)
  return (
    <tr className="border-t border-line">
      <td className="px-4 py-2">
        <Link to={`/item/${encodeURIComponent(item.item_code)}`} className="hover:underline">{item.description}</Link>
        <span className="block font-mono text-xs text-ink-2">{item.item_code}</span>
      </td>
      <td className="px-2 py-2 tabular text-ink-2">
        {item.overlap_weeks ? `${qty(item.recent_total)} vs ${qty(item.last_year_total)}` : '-'}
      </td>
      <td className="px-2 py-2">
        <label>
          <span className="sr-only">Trend multiplier for {item.description}</span>
          <input type="number" min="0.1" max="5" step="0.05" value={value} onChange={(event) => setValue(event.target.value)} className={`${inputClass} w-20 py-1`} />
        </label>
      </td>
      <td className="px-4 py-2">
        {changed && (
          <button
            type="button"
            disabled={mutation.isPending}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-accent-ink"
            onClick={() => mutation.mutate({ items: [{ item_code: item.item_code, trend_multiplier: Number(value) }] }, { onSuccess: (result) => onSaved(result.recomputed_items) })}
          >
            Save
          </button>
        )}
        {mutation.error && <p className="text-xs text-critical">{mutation.error.message}</p>}
      </td>
    </tr>
  )
}

function TrendCard({ data }: { data: SettingsData }) {
  const [saved, setSaved] = useState<number | null>(null)
  return (
    <Card title="Trend multipliers" subtitle="We only have one year of sales, so there's no reliable year-over-year trend. Everything starts at 1.0. Raise it if you know an item is growing (1.1 = 10% more than last year)." actions={<SavedNote count={saved} />}>
      <details>
        <summary className="cursor-pointer px-4 py-3 text-sm text-accent">Show {data.items.length} items</summary>
        <div className="max-h-[28rem] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-left text-xs text-ink-2">
              <tr>
                <th className="px-4 py-2 font-medium">Item</th>
                <th className="px-2 py-2 font-medium">Last 2 wks vs same wks last year</th>
                <th className="px-2 py-2 font-medium">Multiplier</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <TrendRow key={item.item_code} item={item} onSaved={setSaved} />
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Card>
  )
}

const KIND_LABELS: Record<DataIssue['kind'], { label: string; tone: 'critical' | 'warning' | 'good' | 'info' | 'neutral' }> = {
  question: { label: 'Question', tone: 'info' },
  excluded: { label: 'Excluded', tone: 'warning' },
  merged: { label: 'Merged', tone: 'neutral' },
  converted: { label: 'Converted', tone: 'neutral' },
  flagged: { label: 'Flagged', tone: 'warning' },
  info: { label: 'Note', tone: 'neutral' },
}

function DataIssuesCard() {
  const { data, error, isPending, refetch } = useDataIssues()
  return (
    <Card
      title="Data issues"
      subtitle="Everything we dropped, merged or converted from the BlueTide exports, with counts. Nothing is thrown away silently."
    >
      {isPending && <SkeletonRows rows={3} />}
      {error && <ErrorState error={error} onRetry={() => refetch()} />}
      {data && (
        <>
          {data.questions_for_dana.length > 0 && (
            <div className="border-b border-line bg-info-soft px-4 py-3">
              <p className="text-sm font-semibold text-info">Questions to confirm</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
                {data.questions_for_dana.map((question) => (
                  <li key={question}>{question}</li>
                ))}
              </ul>
            </div>
          )}
          <ul className="divide-y divide-line">
            {data.issues
              .filter((issue) => issue.kind !== 'question')
              .map((issue) => (
                <li key={issue.id}>
                  <details className="group px-4 py-2.5">
                    <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 text-sm">
                      <Chip tone={KIND_LABELS[issue.kind].tone}>{KIND_LABELS[issue.kind].label}</Chip>
                      <span className="font-medium">{issue.title}</span>
                      <span className="tabular text-ink-2">
                        {issue.row_count.toLocaleString('en-US')} row{issue.row_count === 1 ? '' : 's'}
                        {issue.quantity !== null && ` · ${qty(issue.quantity)} units`}
                      </span>
                      <span className="ml-auto text-xs text-ink-2">{issue.source}</span>
                    </summary>
                    <p className="mt-2 text-sm text-ink-2">{issue.detail}</p>
                    {issue.item_codes.length > 0 && issue.item_codes.length <= 12 && (
                      <p className="mt-1 text-xs text-ink-2">Items: {issue.item_codes.join(', ')}</p>
                    )}
                  </details>
                </li>
              ))}
          </ul>
        </>
      )}
    </Card>
  )
}
