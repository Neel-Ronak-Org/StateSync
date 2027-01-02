import { useId, useRef, useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import { toast } from 'sonner'

import { api, ApiError } from '@/api/client'
import type { Citation, Turn } from '@/api/types'
import { VegaChart, type ChartView } from '@/charts/VegaChart'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { AnswerText } from '@/features/chat/AnswerText'
import { ResultTable } from '@/features/chat/ResultTable'
import { TurnActions } from '@/features/chat/TurnActions'
import { pageLabel } from '@/lib/format'
import type { ChatTurn, Progress } from '@/types/chat'

const STEP_LABEL: Record<string, string> = {
  question: 'Reading the question…',
  route: 'Choosing where to look…',
  split: 'Splitting the question in two…',
  database: 'Asking the database…',
  correct: 'Correcting the query…',
  documents: 'Searching the documents…',
  answer: 'Writing the answer…',
}

interface TurnItemProps {
  turn: ChatTurn
  /** Of the question being answered, when that is this one. */
  progress: Progress | null
  devMode: boolean
  onOpenDetails: (turn: ChatTurn) => void
  onOpenInspector: (turn: ChatTurn) => void
  onRetry: (turn: ChatTurn) => void
  onUpdateTurn: (id: string, updates: Partial<ChatTurn>) => void
}

/** A question, and below it the wait, the error or the answer. */
export function TurnItem({ turn, progress, devMode, onOpenDetails, onOpenInspector, onRetry, onUpdateTurn }: TurnItemProps) {
  const chartView = useRef<ChartView | null>(null)
  const [loadingRows, setLoadingRows] = useState(false)
  const { reply } = turn

  const loadAllRows = async (shown: Turn) => {
    setLoadingRows(true)
    try {
      const { rows } = await api.turnRows(shown.session_id, shown.turn_index)
      onUpdateTurn(turn.id, { reply: { ...shown, rows } })
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'The full result could not be loaded.')
    } finally {
      setLoadingRows(false)
    }
  }

  return (
    <div data-testid="turn" className="flex flex-col gap-3 py-2">
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-lg bg-muted px-3 py-2 text-sm leading-relaxed text-foreground">
          {turn.question}
        </div>
      </div>

      {turn.status === 'pending' && (
        <div className="flex flex-col gap-2 py-2">
          <span role="status" className="text-sm text-muted-foreground">{STEP_LABEL[progress?.step ?? ''] ?? 'Thinking…'}</span>
          {progress?.text ? (
            <AnswerText answer={progress.text} figures={undefined} />
          ) : (
            <>
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-4 w-1/2" />
            </>
          )}
        </div>
      )}

      {turn.status === 'error' && (
        <div className="space-y-2">
          <Alert variant="destructive">
            <AlertDescription className="text-xs">{turn.error || 'Something went wrong.'}</AlertDescription>
          </Alert>
          <Button variant="outline" size="sm" onClick={() => onRetry(turn)} className="text-xs">
            Retry
          </Button>
        </div>
      )}

      {turn.status === 'done' && reply && (
        <div className="space-y-3">
          <AnswerText answer={reply.answer} figures={reply.trace.figures?.figures} />
          <FiguresCheck reply={reply} />
          <HowIGotThis explanation={reply.trace.explanation} />

          {reply.trace.caveats.map((caveat) => (
            <p key={caveat} data-testid="answer-caveat" className="flex items-start gap-1.5 text-xs text-muted-foreground">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{caveat}</span>
            </p>
          ))}

          {(reply.chart || reply.rows.length > 0) && (
            <div className="space-y-4 rounded-lg border bg-card p-4">
              {reply.chart && (
                <VegaChart
                  spec={reply.chart}
                  height={260}
                  onView={(view) => {
                    chartView.current = view
                  }}
                  showProblems={devMode}
                />
              )}
              {reply.rows.length > 0 && (
                <ResultTable
                  rows={reply.rows}
                  columns={reply.columns}
                  rowCount={reply.row_count}
                  onLoadAllRows={() => void loadAllRows(reply)}
                  isLoading={loadingRows}
                />
              )}
            </div>
          )}

          <Sources citations={reply.citations} onOpenSql={() => onOpenDetails(turn)} />
          <TurnActions
            reply={reply}
            chartView={() => chartView.current}
            onOpenDetails={() => onOpenDetails(turn)}
            onOpenInspector={() => onOpenInspector(turn)}
          />
        </div>
      )}
    </div>
  )
}

/** Said only when every figure was found; one that was not is marked in the text and named in a caveat. */
function FiguresCheck({ reply }: { reply: Turn }) {
  const traced = reply.trace.figures
  if (!traced || traced.figures.length === 0 || traced.unmatched.length > 0) return null
  const count = traced.figures.length
  return (
    <p data-testid="figures-check" className="text-xs text-muted-foreground">
      {count === 1 ? 'The figure in this answer matches its source.' : `All ${count} figures in this answer match their source.`}
    </p>
  )
}

/** What the query did, in words (written by code, not by a model). */
function HowIGotThis({ explanation }: { explanation: string | null }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  if (!explanation) return null
  return (
    <div className="text-xs text-muted-foreground">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="font-medium underline-offset-2 hover:underline"
      >
        How I got this
      </button>
      {open && (
        <p id={id} data-testid="how-i-got-this" className="mt-1 leading-relaxed">
          {explanation}
        </p>
      )}
    </div>
  )
}

function Sources({ citations, onOpenSql }: { citations: Citation[]; onOpenSql: () => void }) {
  if (citations.length === 0) return null
  return (
    <div data-testid="citations" className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="font-medium text-muted-foreground">Sources:</span>
      {citations.map((c) =>
        c.kind === 'sql' ? (
          <button
            key={c.ref}
            type="button"
            onClick={onOpenSql}
            className="inline-flex items-center rounded-md border border-border px-2 py-0.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
          >
            SQL query
          </button>
        ) : (
          <Badge key={c.ref} variant="outline" className="text-xs font-normal">
            {pageLabel(c)}
          </Badge>
        ),
      )}
    </div>
  )
}
