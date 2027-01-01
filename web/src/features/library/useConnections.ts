import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/api/client'

const KEY = ['connections'] as const

/**
 * The connected databases. A password is never in here: adding a connection calls the API directly
 * (AddDatabaseDialog), so it never enters a cache.
 */
export function useConnections(enabled = true) {
  const queryClient = useQueryClient()
  const query = useQuery({ queryKey: KEY, queryFn: () => api.connections(), staleTime: 10_000, enabled })
  const refresh = useCallback(() => void queryClient.invalidateQueries({ queryKey: KEY }), [queryClient])
  return {
    connections: query.data?.connections ?? [],
    isLoading: query.isLoading,
    isError: query.isError,
    error: query.error,
    refetch: query.refetch,
    refresh,
  }
}
