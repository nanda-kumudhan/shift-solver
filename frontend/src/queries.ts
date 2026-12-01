import { QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api/client'

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnWindowFocus: false, staleTime: 1000 },
      mutations: { retry: false },
    },
  })
}
export function useWorkspace(id: string) {
  const period = useQuery({ queryKey: ['period', id], queryFn: () => api.period(id) })
  const active = useQuery({ queryKey: ['active', id], queryFn: () => api.active(id) })
  const history = useQuery({ queryKey: ['history', id], queryFn: () => api.history(id) })
  return { period, active, history }
}
export function useRefresh() {
  const client = useQueryClient()
  return () => client.invalidateQueries()
}
