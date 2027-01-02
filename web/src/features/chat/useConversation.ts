import { useCallback, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api, ApiError } from '@/api/client'
import type { Turn } from '@/api/types'
import { KEYS, readJson, readStored, writeJson, writeStored } from '@/lib/storage'
import type { ChatTurn, Progress } from '@/types/chat'

const ROWS_KEPT = 200 // rows per answer kept across a reload, to stay inside the browser's storage limit

interface UseConversationOptions {
  workspaceId: string | null
  /** A past conversation was opened; it belongs to this workspace. */
  onWorkspaceChange: (workspaceId: string) => void
}

function storedSessionId(): string {
  const stored = readStored(KEYS.session, 'session')
  if (stored) return stored
  const id = crypto.randomUUID()
  writeStored(KEYS.session, id, 'session')
  return id
}

function keepThread(turns: ChatTurn[]): void {
  const kept = turns.map((t) =>
    t.reply ? { ...t, reply: { ...t.reply, rows: t.reply.rows.slice(0, ROWS_KEPT) } } : t,
  )
  writeJson(KEYS.thread, kept, 'session')
}

const answered = (reply: Turn): ChatTurn => ({
  id: `turn-${reply.session_id}-${reply.turn_index}`,
  question: reply.question,
  status: 'done',
  reply,
})

/** The conversation as it was before a reload. An answer that was still being written is not waited for any more. */
function storedThread(): ChatTurn[] {
  return readJson<ChatTurn[]>(KEYS.thread, [], 'session').map((t) =>
    t.status === 'pending'
      ? { ...t, status: 'error', error: 'The page was reloaded before the answer came. Reopen the conversation to see it.' }
      : t,
  )
}

/** The conversation on the screen. It survives a reload; past ones are reopened from the server. */
export function useConversation({ workspaceId, onWorkspaceChange }: UseConversationOptions) {
  const queryClient = useQueryClient()
  const [sessionId, setSessionId] = useState<string>(storedSessionId)
  const [turns, setTurnsState] = useState<ChatTurn[]>(storedThread)
  /** Set while a question is being answered. Not part of the turn: it changes with every word. */
  const [progress, setProgress] = useState<Progress | null>(null)

  const setTurns = useCallback((change: (turns: ChatTurn[]) => ChatTurn[]) => {
    setTurnsState((previous) => {
      const next = change(previous)
      keepThread(next)
      return next
    })
  }, [])

  const updateTurn = useCallback(
    (id: string, updates: Partial<ChatTurn>) =>
      setTurns((previous) => previous.map((t) => (t.id === id ? { ...t, ...updates } : t))),
    [setTurns],
  )

  const show = useCallback(
    (id: string, next: ChatTurn[]) => {
      writeStored(KEYS.session, id, 'session')
      setSessionId(id)
      setTurns(() => next)
    },
    [setTurns],
  )

  const newChat = useCallback(() => show(crypto.randomUUID(), []), [show])

  const ask = useCallback(
    async (id: string, question: string) => {
      if (!workspaceId) {
        updateTurn(id, { status: 'error', error: 'Create a workspace first: a question is asked about its data.' })
        return
      }
      setProgress({ step: 'question', text: '' })
      try {
        const reply = await api.ask({ question, session_id: sessionId, workspace_id: workspaceId }, (news) =>
          setProgress((p) => ('step' in news ? { step: news.step, text: '' } : { step: 'answer', text: (p?.text ?? '') + news.text })),
        )
        updateTurn(id, { status: 'done', error: null, reply })
        void queryClient.invalidateQueries({ queryKey: ['conversations'] })
      } catch (err) {
        const error = err instanceof ApiError ? err.message : 'Something went wrong. Try again shortly.'
        updateTurn(id, { status: 'error', error })
      } finally {
        setProgress(null)
      }
    },
    [queryClient, sessionId, updateTurn, workspaceId],
  )

  const send = useCallback(
    async (question: string) => {
      const id = `asked-${Date.now()}`
      setTurns((previous) => [...previous, { id, question, status: 'pending', reply: null }])
      await ask(id, question)
    },
    [ask, setTurns],
  )

  const retry = useCallback(
    async (failed: ChatTurn) => {
      updateTurn(failed.id, { status: 'pending', error: null })
      await ask(failed.id, failed.question)
    },
    [ask, updateTurn],
  )

  const open = useCallback(
    async (id: string) => {
      try {
        const { turns: saved } = await api.conversation(id)
        show(id, saved.map(answered))
        const belongsTo = saved[0]?.workspace_id
        if (belongsTo) onWorkspaceChange(belongsTo)
      } catch (err) {
        toast.error(err instanceof ApiError ? err.message : 'The conversation could not be opened.')
      }
    },
    [onWorkspaceChange, show],
  )

  return { turns, sessionId, progress, send, retry, newChat, open, updateTurn }
}
