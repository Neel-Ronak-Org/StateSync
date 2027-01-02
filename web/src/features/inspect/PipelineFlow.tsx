import { ChevronRight, Database, FileSearch, ListOrdered, PenLine, Split } from 'lucide-react'

import type { Turn } from '@/api/types'
import type { StepId } from '@/features/inspect/inspect'
import { formatMs, ROUTE_LABEL } from '@/lib/format'
import { cn } from '@/lib/utils'

interface PipelineFlowProps {
  reply: Turn
  /** The steps that ran (inspect.stepsOf), and how long each took. */
  steps: StepId[]
  times: Partial<Record<StepId, number>>
  onSelect: (step: StepId) => void
}

function Node({
  id, title, subtitle, icon: Icon, active, time, onSelect,
}: {
  id: StepId
  title: string
  subtitle: string
  icon: typeof Database
  active: boolean
  time?: number
  onSelect: (step: StepId) => void
}) {
  return (
    <button
      type="button"
      data-testid={`flow-node-${id}`}
      data-active={active}
      disabled={!active}
      onClick={() => onSelect(id)}
      className={cn(
        'flex min-w-0 flex-1 items-center gap-2 rounded-lg border px-3 py-2 text-left transition-colors',
        active
          ? 'border-primary/50 bg-primary/10 hover:bg-primary/15 cursor-pointer'
          : 'border-dashed bg-transparent opacity-45',
      )}
    >
      <Icon className={cn('size-4 shrink-0', active ? 'text-primary' : 'text-muted-foreground')} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-xs font-medium text-foreground">{title}</span>
        <span className="block truncate text-[11px] text-muted-foreground">{active ? subtitle : 'not used'}</span>
      </span>
      {active && time != null && (
        <span className="shrink-0 font-mono text-[11px] text-muted-foreground">{formatMs(time)}</span>
      )}
    </button>
  )
}

function Arrow({ active }: { active: boolean }) {
  return <ChevronRight className={cn('size-4 shrink-0', active ? 'text-primary' : 'text-muted-foreground/40')} />
}

/** The pipeline as a diagram: the router, the database lane and the documents lane, then the answer writer. */
export function PipelineFlow({ reply, steps, times, onSelect }: PipelineFlowProps) {
  const node = (id: StepId, title: string, subtitle: string, icon: typeof Database) => (
    <Node id={id} title={title} subtitle={subtitle} icon={icon} active={steps.includes(id)} time={times[id]} onSelect={onSelect} />
  )
  const wrote = reply.trace.model_calls.some((c) => c.role === 'answer')

  return (
    <div data-testid="pipeline-flow" className="rounded-xl border bg-muted/30 p-3">
      <div className="mb-2 flex items-center gap-2 text-xs text-muted-foreground">
        <Split className="size-3.5" />
        <span>
          Route taken: <span className="font-medium text-foreground">{ROUTE_LABEL[reply.route]}</span>. Click a step to jump to it.
        </span>
      </div>
      <div className="flex items-center gap-2">
        <div className="w-44 shrink-0">
          {node('router', 'Router', reply.trace.router.probabilities ? 'one question to Jev' : 'Jev not reached', Split)}
        </div>
        <Arrow active />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          {node('database', 'Database', 'write, check and run SQL', Database)}
          <div className="flex items-center gap-2">
            {node('search', 'Documents search', 'two rounds', FileSearch)}
            <Arrow active={steps.includes('order')} />
            {node('order', 'Re-ranking', 'Jev', ListOrdered)}
          </div>
        </div>
        <Arrow active />
        <div className="w-44 shrink-0">{node('writer', 'Answer writer', wrote ? 'one model call' : 'fixed reply, no model', PenLine)}</div>
      </div>
    </div>
  )
}
