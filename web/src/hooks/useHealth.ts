import { useQuery } from '@tanstack/react-query'

import { api } from '@/api/client'

/** Whether the backend answers, asked every 30 seconds so that a stopped server shows before the next question. */
export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => api.health(),
    refetchInterval: 30_000,
    staleTime: 15_000,
    retry: false,
  })
}
