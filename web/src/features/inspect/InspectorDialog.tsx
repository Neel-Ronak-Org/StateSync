import type { ReactNode } from 'react'

import type { Turn } from '@/api/types'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DatabaseStep } from '@/features/inspect/DatabaseStep'
import { OrderStep, SearchStep } from '@/features/inspect/DocumentSteps'
import { costRows, stepsOf, stepTimes, type StepId } from '@/features/inspect/inspect'
import { PipelineFlow } from '@/features/inspect/PipelineFlow'
import { RouterStep } from '@/features/inspect/RouterStep'
import { StepCard } from '@/features/inspect/StepCard'
import { CostTable, WriterStep } from '@/features/inspect/WriterStep'
import { formatMs } from '@/lib/format'

const TITLES: Record<StepId, string> = {
  router: 'Router: which source should answer?',
  database: 'Database: write, check and run the query',
  search: 'Documents: find the right documents, then the right passages',
  order: 'Re-ranking: which passages does the writer read?',
  writer: 'Answer writer',
}

interface InspectorDialogProps {
  reply: Turn | null
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** How one answer was produced, step by step, from the trace the server sent with it. */
export function InspectorDialog({ reply, open, onOpenChange }: InspectorDialogProps) {
  if (!reply) return null
  const { trace } = reply
  const steps = stepsOf(reply)
  const times = stepTimes(trace)
  const body: Record<StepId, ReactNode> = {
    router: <RouterStep reply={reply} />,
    database: <DatabaseStep reply={reply} />,
    search: trace.search && <SearchStep search={trace.search} passages={trace.passages} />,
    order: trace.search && <OrderStep search={trace.search} passages={trace.passages} />,
    writer: <WriterStep reply={reply} />,
  }
  const jump = (id: StepId) =>
    document.getElementById(`inspect-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        data-testid="inspector"
        className="flex h-[92vh] w-[96vw] max-w-[96vw] flex-col gap-0 overflow-hidden p-0 sm:max-w-[min(1240px,96vw)]"
      >
        <DialogHeader className="border-b px-5 py-3">
          <DialogTitle className="text-base">Pipeline Inspector</DialogTitle>
          <DialogDescription className="truncate text-xs" title={reply.question}>
            How this answer was produced: “{reply.question}” · {formatMs(reply.latency_ms)} in total
          </DialogDescription>
        </DialogHeader>
        <div className="flex-1 space-y-4 overflow-y-auto bg-muted/20 p-5">
          <PipelineFlow reply={reply} steps={steps} times={times} onSelect={jump} />
          {steps.map((id, i) => (
            <StepCard key={id} id={id} number={i + 1} title={TITLES[id]} time={times[id]}>
              {body[id]}
            </StepCard>
          ))}
          {costRows(trace).length > 0 && (
            <StepCard id="cost" number={steps.length + 1} title="Every model that worked on it">
              <CostTable trace={trace} />
            </StepCard>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
