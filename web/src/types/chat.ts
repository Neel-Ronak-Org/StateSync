import type { Turn } from '@/api/types'

/** A question on the screen, answered or not. */
export interface ChatTurn {
  id: string
  question: string
  status: 'pending' | 'done' | 'error'
  /** Set once it is answered. */
  reply: Turn | null
  error?: string | null
}
