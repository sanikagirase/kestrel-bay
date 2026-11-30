// Thin fetch wrapper. The frontend only calls the API; all business logic lives in the backend.

const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? 'http://localhost:8000'
const PASSCODE_KEY = 'kestrel-passcode'

/** Fired when the API answers 401 so the app can ask for the shared passcode. */
export const LOCKED_EVENT = 'kestrel:locked'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function getPasscode(): string | null {
  try {
    return localStorage.getItem(PASSCODE_KEY)
  } catch {
    return null
  }
}

export function setPasscode(value: string): void {
  try {
    localStorage.setItem(PASSCODE_KEY, value)
  } catch {
    // Private mode: the passcode just won't be remembered.
  }
}

function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string }
      return (first.msg ?? fallback).replace(/^Value error, /, '')
    }
  }
  return fallback
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  const passcode = getPasscode()
  if (passcode) headers.set('X-Passcode', passcode)

  const response = await fetch(`${API_URL}${path}`, { ...init, headers })
  if (response.status === 204) return undefined as T
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, errorMessage(body, `Request failed (${response.status})`))
  }
  return body as T
}

export const json = (data: unknown): RequestInit['body'] => JSON.stringify(data)
