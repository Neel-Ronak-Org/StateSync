import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { copyToClipboard } from '@/lib/clipboard'
import { formatMs, formatNumber, pageLabel, ROUTE_LABEL } from '@/lib/format'
import type { ModelCall, Turn } from '@/api/types'

interface DetailsSheetProps {
  reply: Turn | null
  open: boolean
  onOpenChange: (open: boolean) => void
  devMode: boolean
}

export function DetailsSheet({ reply, open, onOpenChange, devMode }: DetailsSheetProps) {
  const [copiedSql, setCopiedSql] = useState(false)

  if (!reply) return null

  const handleCopySql = async () => {
    if (!reply.sql) return
    const ok = await copyToClipboard(reply.sql)
    if (ok) {
      setCopiedSql(true)
      toast.success('SQL copied to clipboard')
      setTimeout(() => setCopiedSql(false), 2000)
    } else {
      toast.error('Copy failed. Select the text and copy it manually.')
    }
  }

  const calls = reply.trace.model_calls
  const total = (pick: (c: ModelCall) => number | undefined) => calls.reduce((sum, c) => sum + (pick(c) ?? 0), 0)
  const tokensIn = formatNumber(total((c) => c.tokens_in))
  const tokensOut = formatNumber(total((c) => c.tokens_out))
  const facts = [
    ['Answered from', ROUTE_LABEL[reply.route]],
    ['Time', formatMs(reply.latency_ms)],
    ['Model calls', String(calls.length)],
    ['Tokens in / out', `${tokensIn} / ${tokensOut}`],
  ]

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="sm:max-w-lg overflow-y-auto">
        <SheetHeader className="pb-2">
          <SheetTitle>Answer details</SheetTitle>
          <SheetDescription className="text-xs">
            Where the answer came from and what it took.
          </SheetDescription>
        </SheetHeader>

        <div className="space-y-6 px-4 pb-6">
          <div className="grid grid-cols-2 gap-2 text-xs">
            {facts.map(([name, value]) => (
              <div key={name} className="rounded-md border p-2">
                <span className="block text-muted-foreground">{name}</span>
                <span className="font-medium text-foreground">{value}</span>
              </div>
            ))}
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium text-foreground">SQL</h3>
              {reply.sql && (
                <Button
                  variant="ghost"
                  size="xs"
                  onClick={handleCopySql}
                  className="h-6 gap-1 text-xs"
                >
                  {copiedSql ? <Check className="size-3" /> : <Copy className="size-3" />}
                  <span>{copiedSql ? 'Copied' : 'Copy'}</span>
                </Button>
              )}
            </div>
            {reply.sql ? (
              <pre className="font-mono text-xs bg-muted rounded-md p-3 overflow-auto max-h-60 whitespace-pre-wrap leading-relaxed">
                {reply.sql}
              </pre>
            ) : (
              <p className="text-xs text-muted-foreground">No SQL was run for this answer.</p>
            )}
          </div>

          {devMode && reply.chart && (
            <div className="space-y-2">
              <h3 className="text-sm font-medium text-foreground">Chart spec</h3>
              <pre className="max-h-72 overflow-auto rounded-md bg-muted p-3 font-mono text-xs">
                {JSON.stringify(reply.chart, null, 2).slice(0, 4000)}
              </pre>
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-sm font-medium text-foreground">Sources</h3>
            {reply.citations.length > 0 ? (
              <div className="space-y-1.5">
                {reply.citations.map((c, idx) => (
                  <p key={idx} className="rounded-md border p-2 text-xs break-words text-foreground">
                    {c.number && `${c.number}. `}
                    {c.kind === 'sql' ? 'The query above' : pageLabel(c)}
                  </p>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">No citations for this answer.</p>
            )}
          </div>

          {devMode && calls.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-sm font-medium text-foreground">Model calls</h3>
              <div className="overflow-x-auto rounded-md border">
                <table data-testid="model-calls" className="w-full text-xs">
                  <thead className="text-muted-foreground">
                    <tr className="border-b text-left">
                      <th className="p-2 font-medium">Step</th>
                      <th className="p-2 font-medium">Model</th>
                      <th className="p-2 text-right font-medium">In</th>
                      <th className="p-2 text-right font-medium">Out</th>
                      <th className="p-2 text-right font-medium">Time</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono">
                    {calls.map((c, idx) => (
                      <tr key={idx} data-testid="model-call" className="border-b">
                        <td className="p-2">{c.role}</td>
                        <td className="p-2 break-all">{c.model}</td>
                        {c.error ? (
                          <td colSpan={2} className="p-2 text-right text-destructive">
                            failed: {c.error}
                          </td>
                        ) : (
                          <>
                            <td className="p-2 text-right">{formatNumber(c.tokens_in ?? 0)}</td>
                            <td className="p-2 text-right">{formatNumber(c.tokens_out ?? 0)}</td>
                          </>
                        )}
                        <td className="p-2 text-right">{formatMs(c.ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot className="font-mono font-medium">
                    <tr data-testid="model-calls-total">
                      <td className="p-2" colSpan={2}>Total</td>
                      <td className="p-2 text-right">{tokensIn}</td>
                      <td className="p-2 text-right">{tokensOut}</td>
                      <td className="p-2 text-right">{formatMs(total((c) => c.ms))}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </div>
          )}

          {devMode && (
            <div className="space-y-2">
              <h3 className="text-sm font-medium text-foreground">Trace</h3>
              <pre data-testid="trace" className="max-h-96 overflow-auto rounded-md bg-muted p-3 font-mono text-xs">
                {JSON.stringify(reply.trace, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}
