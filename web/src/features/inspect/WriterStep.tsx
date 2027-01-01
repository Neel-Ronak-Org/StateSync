import { Check } from 'lucide-react'

import type { Trace, Turn } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { costRows } from '@/features/inspect/inspect'
import { Label, Line, Note } from '@/features/inspect/StepCard'
import { formatMs, formatNumber, pageLabel } from '@/lib/format'

/** What the answer writer was given, what it cites, and whether its figures were found there. */
export function WriterStep({ reply }: { reply: Turn }) {
  const { trace } = reply
  const wrote = trace.model_calls.some((c) => c.role === 'answer')
  if (!wrote) return <Note>A fixed reply was given, with no model call: there was nothing to write an answer from.</Note>
  const read = trace.passages.slice(0, trace.search?.read)
  const { figures } = trace
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div>
        <Label>What it was given</Label>
        <ul className="space-y-1 text-xs">
          {reply.sql && <Line name={`The query's result: ${formatNumber(reply.row_count)} ${reply.row_count === 1 ? 'row' : 'rows'}`} />}
          {read.map((p, i) => <Line key={p.passage_id} name={`${i + 1}. ${pageLabel(p)}`} />)}
        </ul>
      </div>
      <div className="space-y-3">
        <div>
          <Label>Sources shown with the answer</Label>
          {reply.citations.length > 0 ? (
            <ul className="space-y-1 text-xs">
              {reply.citations.map((c) => (
                <li key={c.ref} className="flex items-center gap-1.5 rounded border px-2 py-1">
                  <Check className="size-3 shrink-0 text-primary" />
                  <span className="truncate">{c.number && `${c.number}. `}{c.kind === 'sql' ? 'The query above' : pageLabel(c)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Note>None.</Note>
          )}
        </div>
        {figures && figures.figures.length > 0 && (
          <div>
            <Label>Figures found in the data</Label>
            <p className="text-xs">
              <Badge variant={figures.unmatched.length === 0 ? 'secondary' : 'destructive'}>{figures.matched} of {figures.figures.length}</Badge>{' '}
              <span className="text-muted-foreground">
                {figures.unmatched.length === 0
                  ? 'figures in the answer match the result or a cited page.'
                  : `not found: ${figures.unmatched.join(', ')}`}
              </span>
            </p>
          </div>
        )}
      </div>
    </div>
  )
}

/** Every model that worked on the answer, with its time and tokens. */
export function CostTable({ trace }: { trace: Trace }) {
  const tokens = (n: number | undefined) => (n === undefined ? '—' : formatNumber(n))
  return (
    <div className="overflow-auto rounded-md border">
      <table data-testid="cost-table" className="w-full text-xs">
        <thead>
          <tr className="border-b bg-muted text-left">
            <th className="p-2 font-medium">Step</th>
            <th className="p-2 font-medium">Model</th>
            <th className="p-2 text-right font-medium">Tokens in</th>
            <th className="p-2 text-right font-medium">Tokens out</th>
            <th className="p-2 text-right font-medium">Time</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {costRows(trace).map((c, i) => (
            <tr key={i} className="border-b last:border-0">
              <td className="p-2 font-sans">{c.step}{c.failed && <span className="text-destructive"> (failed)</span>}</td>
              <td className="p-2 break-all">{c.by}</td>
              <td className="p-2 text-right">{tokens(c.tokensIn)}</td>
              <td className="p-2 text-right">{tokens(c.tokensOut)}</td>
              <td className="p-2 text-right">{formatMs(c.ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
