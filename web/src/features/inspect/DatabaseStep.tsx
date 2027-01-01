import { useQuery } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'

import { api } from '@/api/client'
import type { Turn } from '@/api/types'
import { Skeleton } from '@/components/ui/skeleton'
import { tablesUsed } from '@/features/inspect/inspect'
import { SchemaDiagram } from '@/features/inspect/SchemaDiagram'
import { Label, Note } from '@/features/inspect/StepCard'
import { formatNumber } from '@/lib/format'

const SAFEGUARDS = ['Checked: one SELECT, known functions only', 'Read-only transaction, rolled back', 'Read-only database login']

function Sql({ sql }: { sql: string }) {
  return <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{sql}</pre>
}

function WhereItReads({ workspaceId, sql }: { workspaceId: string; sql: string | null }) {
  const { data, isLoading } = useQuery({
    queryKey: ['workspace-tables', workspaceId],
    queryFn: () => api.workspaceTables(workspaceId),
    staleTime: 5 * 60 * 1000,
  })
  if (isLoading) return <Skeleton className="h-40 w-full" />
  if (!data) return <Note>The database's tables could not be read.</Note>
  const used = tablesUsed(sql, data)
  return (
    <>
      <SchemaDiagram graph={data} highlighted={used} />
      <p className="mt-1.5 text-xs text-muted-foreground">
        {used.length > 0
          ? `Highlighted: the ${used.length === 1 ? 'table' : 'tables'} this query read (${used.join(', ')}).`
          : 'No table of this database appears in the query.'}
      </p>
    </>
  )
}

/** The query: where it reads, what the model saw first, what failed, what ran and what came back. */
export function DatabaseStep({ reply }: { reply: Turn }) {
  const { samples, failures, explanation, verified } = reply.trace
  return (
    <>
      {reply.workspace_id && (
        <div>
          <Label>Where the query sits in the database</Label>
          <WhereItReads workspaceId={reply.workspace_id} sql={reply.sql} />
        </div>
      )}
      {samples.length > 0 && (
        <div>
          <Label>Rows the model was shown after its first query failed</Label>
          <ul className="space-y-1 text-xs">
            {samples.map((s) => (
              <li key={s.table} className="rounded border px-2 py-1">
                <span className="font-mono">{s.table}</span>
                <span className="text-muted-foreground"> · {s.rows.length} sample rows · columns {Object.keys(s.rows[0] ?? {}).join(', ')}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {failures.length > 0 && (
        <div>
          <Label>Attempts that failed, and why</Label>
          <ul className="space-y-2">
            {failures.map((f, i) => (
              <li key={i} data-testid="failed-attempt" className="rounded-md border border-destructive/40 p-2 text-xs">
                <p className="font-medium text-destructive">Attempt {i + 1}: {f.category.replaceAll('_', ' ')}</p>
                <p className="mt-0.5 text-muted-foreground">{f.message}</p>
                {f.sql && <div className="mt-1.5"><Sql sql={f.sql} /></div>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <Label>
          Query that ran
          {reply.sql && failures.length > 0 && ` (attempt ${failures.length + 1})`}
          {verified && ' (an approved answer: no model wrote it this time)'}
        </Label>
        {reply.sql ? <Sql sql={reply.sql} /> : <Note>No query gave an answer.</Note>}
        {explanation && <p className="mt-2 text-xs"><span className="text-muted-foreground">In plain words:</span> {explanation}</p>}
      </div>
      {reply.sql && (
        <div className="flex flex-wrap gap-2 text-xs">
          {SAFEGUARDS.map((s) => (
            <span key={s} className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5">
              <ShieldCheck className="size-3 text-primary" />
              {s}
            </span>
          ))}
        </div>
      )}
      {reply.rows.length > 0 && (
        <div>
          <Label>Result ({formatNumber(reply.row_count)} {reply.row_count === 1 ? 'row' : 'rows'})</Label>
          <div className="overflow-auto rounded-md border">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-muted text-left">
                  {reply.columns.map((c) => <th key={c} className="p-2 font-medium">{c}</th>)}
                </tr>
              </thead>
              <tbody className="font-mono">
                {reply.rows.slice(0, 8).map((r, i) => (
                  <tr key={i} className="border-b last:border-0">
                    {reply.columns.map((c) => <td key={c} className="p-2">{String(r[c] ?? '')}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  )
}
