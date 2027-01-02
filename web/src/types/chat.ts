import type { Turn } from '@/api/types'

/** How far the question being answered has come. */
export interface Progress {
  /** The step that is running, by the backend's name for it. */
  step: string
  /** The answer as far as it is written. */
  text: string
}

/** A question on the screen, answered or not. */
export interface ChatTurn {
  id: string
  question: string
  status: 'pending' | 'done' | 'error'
  /** Set once it is answered. */
  reply: Turn | null
  error?: string | null
}
