import { useState } from 'react'
import { useOverrideEta } from '../api/hooks'
import type { PurchaseOrder } from '../api/types'
import { qty, shortDate } from '../format'
import { Chip, EmptyState, inputClass } from './ui'

function EtaEditor({ po, asOfDate }: { po: PurchaseOrder; asOfDate: string }) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(po.effective_eta ?? '')
  const mutation = useOverrideEta()

  if (!editing) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">~{shortDate(po.effective_eta)}</span>
        <button type="button" className="text-xs text-accent underline" onClick={() => setEditing(true)}>
          Change
        </button>
        {po.eta_override && (
          <button
            type="button"
            className="text-xs text-ink-2 underline"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ poNo: po.po_no, lineNo: po.line_no, eta: null })}
          >
            Use our estimate
          </button>
        )}
      </div>
    )
  }
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        mutation.mutate({ poNo: po.po_no, lineNo: po.line_no, eta: value }, { onSuccess: () => setEditing(false) })
      }}
    >
      <label>
        <span className="sr-only">New ETA for {po.po_no}</span>
        <input type="date" required min={asOfDate} value={value} onChange={(event) => setValue(event.target.value)} className={`${inputClass} py-1`} />
      </label>
      <button type="submit" disabled={mutation.isPending} className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-accent-ink">
        {mutation.isPending ? 'Saving…' : 'Save'}
      </button>
      <button type="button" className="text-xs text-ink-2" onClick={() => setEditing(false)}>
        Cancel
      </button>
      {mutation.error && <span className="text-xs text-critical">{mutation.error.message}</span>}
    </form>
  )
}

export function PoTable({ pos, asOfDate }: { pos: PurchaseOrder[]; asOfDate: string }) {
  if (pos.length === 0) return <EmptyState title="Nothing on order">No open purchase orders for this item.</EmptyState>
  return (
    <ul className="divide-y divide-line">
      {pos.map((po) => (
        <li key={`${po.po_no}-${po.line_no}`} className="grid gap-2 px-4 py-3 text-sm sm:grid-cols-[1fr_auto]">
          <div>
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-mono font-medium">{po.po_no}</span>
              <span className="tabular">{qty(po.remaining_qty, po.unit)} still coming</span>
              {po.is_past_due && <Chip tone="warning">Past due – still on the water</Chip>}
              {po.eta_override && <Chip tone="info">Your date</Chip>}
            </p>
            <p className="mt-1 text-xs text-ink-2">
              Ordered {shortDate(po.order_date)} · vendor said {shortDate(po.expected_date)} · our estimate {shortDate(po.estimated_eta)}
              {po.qty_received > 0 && ` · ${qty(po.qty_received)} of ${qty(po.qty_ordered)} already received`}
              {po.original_uom.toUpperCase() !== (po.unit === 'cs' ? 'CS' : 'LB') && ` · ordered in ${po.original_uom}`}
            </p>
            <p className="mt-0.5 text-xs text-ink-2">{po.eta_override_note ?? po.eta_basis}</p>
          </div>
          <div className="sm:text-right">
            <p className="text-xs text-ink-2">Arrives</p>
            <EtaEditor po={po} asOfDate={asOfDate} />
          </div>
        </li>
      ))}
    </ul>
  )
}
