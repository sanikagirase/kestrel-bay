import { useIsFetching } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import type { OrderStatus, VendorRef } from '../api/types'

export function Card({ title, subtitle, actions, children, className = '' }: {
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`rounded-xl border border-line bg-surface ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div>
            {title && <h2 className="text-base font-semibold">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-sm text-ink-2">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

type Tone = 'critical' | 'warning' | 'good' | 'info' | 'neutral'

const TONE_CLASSES: Record<Tone, string> = {
  critical: 'bg-critical-soft text-critical',
  warning: 'bg-warning-soft text-warning',
  good: 'bg-good-soft text-good',
  info: 'bg-info-soft text-info',
  neutral: 'bg-neutral-soft text-ink-2',
}

const ICONS: Record<Tone, ReactNode> = {
  critical: <path d="M8 1.5 15 14H1L8 1.5Zm-.75 5v3.5h1.5V6.5h-1.5Zm0 4.75V12.5h1.5v-1.25h-1.5Z" />,
  warning: <path d="M8 1a7 7 0 1 1 0 14A7 7 0 0 1 8 1Zm-.75 3v4.6l3.2 1.9.75-1.3-2.45-1.45V4h-1.5Z" />,
  good: <path d="M8 1a7 7 0 1 1 0 14A7 7 0 0 1 8 1Zm3.1 4.4L7 9.5 4.9 7.4 3.8 8.5 7 11.7l5.2-5.2-1.1-1.1Z" />,
  info: <path d="M8 1a7 7 0 1 1 0 14A7 7 0 0 1 8 1Zm-.75 6v5h1.5V7h-1.5Zm0-3v1.5h1.5V4h-1.5Z" />,
  neutral: <path d="M8 1a7 7 0 1 1 0 14A7 7 0 0 1 8 1ZM4 7.25v1.5h8v-1.5H4Z" />,
}

export function Chip({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ${TONE_CLASSES[tone]}`}>
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3.5 w-3.5 fill-current">
        {ICONS[tone]}
      </svg>
      {children}
    </span>
  )
}

export function StatusChip({ status, gapOnly = false }: { status: OrderStatus; gapOnly?: boolean }) {
  if (gapOnly) return <Chip tone="info">Expedite</Chip>
  switch (status) {
    case 'order_now':
      return <Chip tone="critical">Order now</Chip>
    case 'order_soon':
      return <Chip tone="warning">Order soon</Chip>
    case 'ok':
      return <Chip tone="good">OK</Chip>
    default:
      return <Chip tone="neutral">Not reordered</Chip>
  }
}

export function HandledBadge({ label }: { label: string | null }) {
  if (!label) return null
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-xs font-medium text-ink-2">
      <span aria-hidden="true">✓</span> Handled: {label}
    </span>
  )
}

export function VendorTag({ vendor }: { vendor: VendorRef }) {
  if (!vendor.code) return null
  return (
    <span className="whitespace-nowrap text-xs text-ink-2" title={vendor.name ?? undefined}>
      {vendor.country ?? vendor.code}
      <span className="sr-only"> vendor</span> · {vendor.name ?? vendor.code}
    </span>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 p-6 text-sm text-ink-2">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-accent" aria-hidden="true" />
      {label}
    </div>
  )
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-4" aria-hidden="true">
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="h-14 animate-pulse rounded-lg bg-surface-2" />
      ))}
    </div>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <p className="mt-1 text-sm text-ink-2">{children}</p>}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div role="alert" className="m-4 rounded-lg border border-line bg-critical-soft p-4 text-sm">
      <p className="font-semibold text-critical">Couldn't load this.</p>
      <p className="mt-1 text-ink">{message === 'Failed to fetch' ? "Can't reach the server. Check your connection." : message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-3 rounded-md bg-accent px-3 py-1.5 font-medium text-accent-ink">
          Try again
        </button>
      )}
    </div>
  )
}

/** Free hosting sleeps when idle; tell Dana why the first load is slow instead of leaving her guessing. */
export function WakingUpNotice() {
  const fetching = useIsFetching() > 0
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!fetching) return
    const timer = window.setTimeout(() => setSlow(true), 2500)
    return () => {
      window.clearTimeout(timer)
      setSlow(false)
    }
  }, [fetching])
  if (!fetching || !slow) return null
  return (
    <div role="status" className="fixed inset-x-0 bottom-4 z-50 mx-auto w-fit max-w-[calc(100%-2rem)] rounded-full border border-line bg-surface px-4 py-2 text-sm shadow-lg">
      <span className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-line border-t-accent align-[-2px]" aria-hidden="true" />
      Waking up the server… this can take up to a minute the first time.
    </div>
  )
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<string | undefined>(() => document.documentElement.dataset.theme)
  const prefersDark = typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches
  const isDark = theme ? theme === 'dark' : prefersDark

  function toggle() {
    const next = isDark ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try {
      localStorage.setItem('theme', next)
    } catch {
      // Not remembered in private mode; fine.
    }
    setTheme(next)
  }

  return (
    <button
      type="button"
      onClick={toggle}
      className="rounded-md border border-line px-2.5 py-1.5 text-sm text-ink-2 hover:text-ink"
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
    >
      {isDark ? '☀︎ Light' : '☾ Dark'}
    </button>
  )
}

export function PasscodeGate({ onSubmit }: { onSubmit: (passcode: string) => void }) {
  const [value, setValue] = useState('')
  return (
    <div className="mx-auto mt-24 max-w-sm px-4">
      <Card title="Enter passcode">
        <form
          className="space-y-3 p-4"
          onSubmit={(event) => {
            event.preventDefault()
            onSubmit(value)
          }}
        >
          <label className="block text-sm">
            <span className="text-ink-2">Shared passcode</span>
            <input
              type="password"
              value={value}
              onChange={(event) => setValue(event.target.value)}
              className="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2"
              autoFocus
            />
          </label>
          <button type="submit" className="w-full rounded-md bg-accent px-3 py-2 font-medium text-accent-ink">
            Continue
          </button>
        </form>
      </Card>
    </div>
  )
}

export const inputClass =
  'rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-2 focus:border-accent'
