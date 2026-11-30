import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, json } from './client'
import type {
  Dashboard,
  DataIssues,
  ItemDetail,
  ManualOrder,
  ManualOrderInput,
  PurchaseOrder,
  Settings,
  SettingsPatch,
} from './types'

export interface DashboardFilters {
  vendor?: string
  category?: string
  q?: string
}

export function useDashboard(filters: DashboardFilters) {
  const params = new URLSearchParams()
  if (filters.vendor) params.set('vendor', filters.vendor)
  if (filters.category) params.set('category', filters.category)
  if (filters.q) params.set('q', filters.q)
  const query = params.toString()
  return useQuery({
    queryKey: ['dashboard', filters],
    queryFn: () => api<Dashboard>(`/api/dashboard${query ? `?${query}` : ''}`),
    placeholderData: keepPreviousData,
  })
}

export function useItem(code: string) {
  return useQuery({
    queryKey: ['item', code],
    queryFn: () => api<ItemDetail>(`/api/items/${encodeURIComponent(code)}`),
  })
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api<Settings>('/api/settings') })
}

export function useDataIssues() {
  return useQuery({ queryKey: ['data-issues'], queryFn: () => api<DataIssues>('/api/data-issues') })
}

/** Any write changes projections, so refresh everything derived from them. */
function useInvalidateAll() {
  const client = useQueryClient()
  return () => client.invalidateQueries()
}

export function useCreateManualOrder(code: string) {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (input: ManualOrderInput) =>
      api<ManualOrder>(`/api/items/${encodeURIComponent(code)}/manual-orders`, { method: 'POST', body: json(input) }),
    onSuccess: invalidate,
  })
}

export function useUpdateManualOrder(code: string) {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ id, ...input }: Partial<ManualOrderInput> & { id: number }) =>
      api<ManualOrder>(`/api/items/${encodeURIComponent(code)}/manual-orders/${id}`, { method: 'PATCH', body: json(input) }),
    onSuccess: invalidate,
  })
}

export function useDeleteManualOrder(code: string) {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (id: number) =>
      api<void>(`/api/items/${encodeURIComponent(code)}/manual-orders/${id}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  })
}

export function useOverrideEta() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ poNo, lineNo, eta, note }: { poNo: string; lineNo: number; eta: string | null; note?: string }) =>
      api<PurchaseOrder>(`/api/purchase-orders/${encodeURIComponent(poNo)}/eta`, {
        method: 'PATCH',
        body: json({ line_no: lineNo, eta, note }),
      }),
    onSuccess: invalidate,
  })
}

export function useUpdateSettings() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (patch: SettingsPatch) => api<Settings>('/api/settings', { method: 'PATCH', body: json(patch) }),
    onSuccess: invalidate,
  })
}
