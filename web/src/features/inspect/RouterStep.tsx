import type { Turn } from '@/api/types'
import { routeProbabilities } from '@/features/inspect/inspect'
import { Label, Line, Note } from '@/features/inspect/StepCard'
import { formatNumber } from '@/lib/format'
import { cn } from '@/lib/utils'

/** What the router read, and how sure it was of each source. */
export function RouterStep({ reply }: { reply: Turn }) {
  const { router, database_part: databasePart, documents_part: documentsPart } = reply.trace
  const options = routeProbabilities(reply.trace)
  const split = reply.route === 'hybrid' && databasePart !== documentsPart
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label>Decision</Label>
          {options.length > 0 ? (
            <div data-testid="route-probabilities" className="space-y-1.5">
              {options.map(({ option, label, p }, i) => (
                <div key={option} className="flex items-center gap-2 text-xs">
                  <span className={cn('w-32 shrink-0', i === 0 ? 'font-semibold text-foreground' : 'text-muted-foreground')}>{label}</span>
                  <div className="h-3 flex-1 overflow-hidden rounded bg-muted">
                    <div className={cn('h-full rounded', i === 0 ? 'bg-primary' : 'bg-muted-foreground/40')} style={{ width: `${Math.round(p * 100)}%` }} />
                  </div>
                  <span className="w-10 shrink-0 text-right font-mono">{p.toFixed(2)}</span>
                </div>
              ))}
              <Note>One multiple-choice question to Jev, a small model that answers with probabilities. The highest is the route.</Note>
            </div>
          ) : (
            <Note>Jev could not be reached{router.unavailable ? ` (${router.unavailable})` : ''}, so both sources were searched.</Note>
          )}
          {reply.standalone !== reply.question && (
            <p className="mt-3 text-xs"><span className="text-muted-foreground">Read as:</span> {reply.standalone}</p>
          )}
          {split && (
            <div className="mt-3 space-y-1 text-xs" data-testid="split">
              <Label>The question was split</Label>
              <p><span className="text-muted-foreground">Database part:</span> {databasePart}</p>
              <p><span className="text-muted-foreground">Documents part:</span> {documentsPart}</p>
            </div>
          )}
        </div>
        <div>
          <Label>Best-matching documents it was shown</Label>
          {router.documents?.length ? (
            <ul className="space-y-1 text-xs">
              {router.documents.map((d) => <Line key={d.title} name={d.title}>{d.score.toFixed(3)}</Line>)}
            </ul>
          ) : (
            <Note>No documents matched.</Note>
          )}
        </div>
      </div>
      {router.card && (
        <details className="rounded-md border">
          <summary className="cursor-pointer px-3 py-2 text-xs font-medium">
            Description of the database it was shown ({formatNumber(router.card.length)} characters: tables, columns and what the rows cover)
          </summary>
          <pre data-testid="database-card" className="max-h-64 overflow-auto whitespace-pre-wrap border-t bg-muted p-3 font-mono text-[11px] leading-relaxed">{router.card}</pre>
        </details>
      )}
    </>
  )
}
