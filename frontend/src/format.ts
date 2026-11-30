// Display formatting only (no business rules).

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function parts(iso: string): { year: number; month: number; day: number } {
  const [year, month, day] = iso.split('-').map(Number)
  return { year, month, day }
}

/** "Dec 21" */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return '-'
  const { month, day } = parts(iso)
  return `${MONTHS[month - 1]} ${day}`
}

/** "Dec 21, 2026" */
export function longDate(iso: string | null | undefined): string {
  if (!iso) return '-'
  const { year } = parts(iso)
  return `${shortDate(iso)}, ${year}`
}

/** "Mon Nov 16, 2026" */
export function weekdayDate(iso: string): string {
  const { year, month, day } = parts(iso)
  const weekday = WEEKDAYS[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
  return `${weekday} ${MONTHS[month - 1]} ${day}, ${year}`
}

/** "Sun Nov 15" */
export function weekdayShort(iso: string): string {
  const { year, month, day } = parts(iso)
  const weekday = WEEKDAYS[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
  return `${weekday} ${MONTHS[month - 1]} ${day}`
}

export function qty(value: number | null | undefined, unit?: string): string {
  if (value === null || value === undefined) return '-'
  const text = Math.round(value).toLocaleString('en-US')
  return unit ? `${text} ${unit}` : text
}

export function money(value: number | null | undefined): string {
  if (value === null || value === undefined) return '-'
  return `$${Math.round(value).toLocaleString('en-US')}`
}

/** "$125k" */
export function moneyShort(value: number): string {
  if (value >= 1_000_000) return `$${(value / 1_000_000).toFixed(1)}M`
  if (value >= 1_000) return `$${Math.round(value / 1_000)}k`
  return `$${Math.round(value)}`
}
