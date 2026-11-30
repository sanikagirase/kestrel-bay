import { useState, type FormEvent } from 'react'
import { useCreateManualOrder, useDeleteManualOrder, useUpdateManualOrder } from '../api/hooks'
import type { ManualOrder } from '../api/types'
import { qty, shortDate } from '../format'
import { Card, inputClass } from './ui'

type Kind = 'order' | 'snooze'

interface FormState {
  kind: Kind
  qty: string
  eta: string
  snoozeUntil: string
  note: string
}

const EMPTY: FormState = { kind: 'order', qty: '', eta: '', snoozeUntil: '', note: '' }

function toForm(entry: ManualOrder): FormState {
  return {
    kind: entry.kind,
    qty: entry.qty ? String(entry.qty) : '',
    eta: entry.eta ?? '',
    snoozeUntil: entry.snooze_until ?? '',
    note: entry.note ?? '',
  }
}

export function HandledPanel({ itemCode, unit, vendorCode, entries, asOfDate }: {
  itemCode: string
  unit: string
  vendorCode: string | null
  entries: ManualOrder[]
  asOfDate: string
}) {
  const [form, setForm] = useState<FormState>(EMPTY)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [open, setOpen] = useState(false)
  const create = useCreateManualOrder(itemCode)
  const update = useUpdateManualOrder(itemCode)
  const remove = useDeleteManualOrder(itemCode)
  const saving = create.isPending || update.isPending
  const error = create.error ?? update.error ?? remove.error

  function reset() {
    setForm(EMPTY)
    setEditingId(null)
    setOpen(false)
    create.reset()
    update.reset()
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const payload =
      form.kind === 'order'
        ? { kind: form.kind, qty: Number(form.qty), eta: form.eta || null, vendor_code: vendorCode, note: form.note || null }
        : { kind: form.kind, snooze_until: form.snoozeUntil || null, note: form.note || null }
    const options = { onSuccess: reset }
    if (editingId === null) create.mutate(payload, options)
    else update.mutate({ id: editingId, ...payload }, options)
  }

  return (
    <Card
      title="I've handled this"
      subtitle="Ordered by phone and it's not in BlueTide yet? Log it here and the projection updates right away."
    >
      <div className="space-y-3 p-4">
        {entries.length > 0 && (
          <ul className="space-y-2">
            {entries.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-surface-2 px-3 py-2 text-sm">
                <div>
                  <p className="font-medium">
                    {entry.kind === 'order'
                      ? `Ordered ${qty(entry.qty, unit)}, arriving ~${shortDate(entry.eta)}`
                      : `Snoozed until ${shortDate(entry.snooze_until)}`}
                  </p>
                  {entry.note && <p className="text-ink-2">{entry.note}</p>}
                </div>
                <div className="flex gap-1">
                  <button
                    type="button"
                    className="rounded-md px-2 py-1 text-accent hover:bg-surface"
                    onClick={() => {
                      setForm(toForm(entry))
                      setEditingId(entry.id)
                      setOpen(true)
                    }}
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    className="rounded-md px-2 py-1 text-critical hover:bg-surface"
                    disabled={remove.isPending}
                    onClick={() => {
                      if (window.confirm('Remove this entry? The projection will go back to ignoring it.')) remove.mutate(entry.id)
                    }}
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        {!open ? (
          <button type="button" onClick={() => setOpen(true)} className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-accent-ink">
            + Log an order or snooze
          </button>
        ) : (
          <form onSubmit={submit} className="space-y-3 rounded-lg border border-line p-3">
            <fieldset className="flex gap-1 rounded-lg bg-surface-2 p-1 text-sm" disabled={editingId !== null}>
              <legend className="sr-only">What did you do?</legend>
              {(['order', 'snooze'] as Kind[]).map((kind) => (
                <label
                  key={kind}
                  className={`flex-1 cursor-pointer rounded-md px-3 py-1.5 text-center font-medium ${form.kind === kind ? 'bg-surface shadow-sm' : 'text-ink-2'}`}
                >
                  <input
                    type="radio"
                    name="kind"
                    value={kind}
                    checked={form.kind === kind}
                    onChange={() => setForm({ ...form, kind })}
                    className="sr-only"
                  />
                  {kind === 'order' ? 'I placed an order' : 'Snooze this alert'}
                </label>
              ))}
            </fieldset>

            {form.kind === 'order' ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-sm">
                  <span className="text-ink-2">Quantity ({unit})</span>
                  <input type="number" min="1" step="any" required value={form.qty}
                    onChange={(event) => setForm({ ...form, qty: event.target.value })} className={`${inputClass} mt-1 w-full`} />
                </label>
                <label className="text-sm">
                  <span className="text-ink-2">Expected arrival</span>
                  <input type="date" required min={asOfDate} value={form.eta}
                    onChange={(event) => setForm({ ...form, eta: event.target.value })} className={`${inputClass} mt-1 w-full`} />
                </label>
              </div>
            ) : (
              <label className="block text-sm">
                <span className="text-ink-2">Snooze until</span>
                <input type="date" required min={asOfDate} value={form.snoozeUntil}
                  onChange={(event) => setForm({ ...form, snoozeUntil: event.target.value })} className={`${inputClass} mt-1 w-full sm:w-56`} />
              </label>
            )}
            <label className="block text-sm">
              <span className="text-ink-2">Note (optional)</span>
              <input type="text" maxLength={500} value={form.note} placeholder="e.g. Called Bien Xanh Tuesday, confirmation pending"
                onChange={(event) => setForm({ ...form, note: event.target.value })} className={`${inputClass} mt-1 w-full`} />
            </label>
            {error && <p role="alert" className="text-sm text-critical">{error.message}</p>}
            <div className="flex gap-2">
              <button type="submit" disabled={saving} className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-accent-ink disabled:opacity-60">
                {saving ? 'Saving…' : editingId === null ? 'Save' : 'Save changes'}
              </button>
              <button type="button" onClick={reset} className="rounded-md px-3 py-2 text-sm text-ink-2 hover:text-ink">
                Cancel
              </button>
            </div>
          </form>
        )}
      </div>
    </Card>
  )
}
