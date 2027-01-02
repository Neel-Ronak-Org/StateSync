import { Fragment, useState } from 'react'
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight } from 'lucide-react'

import type { Passage, SearchTrace } from '@/api/types'
import { documentsOf, movedIn, rankRows } from '@/features/inspect/inspect'
import { Label, Line, Note } from '@/features/inspect/StepCard'
import { pageLabel } from '@/lib/format'
import { cn } from '@/lib/utils'

interface DocumentStepProps {
  search: SearchTrace
  passages: Passage[]
}

/** Two rounds of search: first which documents, then which passages inside them. */
export function SearchStep({ search, passages }: DocumentStepProps) {
  return (
    <>
      <p className="text-xs"><span className="text-muted-foreground">Searched for:</span> {search.text}</p>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label>Round 1: the closest {search.first_round.length} passages in all the workspace's documents</Label>
          <ol data-testid="first-round" className="space-y-1 text-xs">
            {search.first_round.map((p) => <Line key={p.passage_id} name={pageLabel(p)}>{p.score.toFixed(3)}</Line>)}
          </ol>
        </div>
        <div>
          <Label>Round 2: {passages.length} passages inside those documents</Label>
          <ul className="space-y-1 text-xs">
            {documentsOf(passages).map((d) => (
              <Line key={d.document_id} name={d.title}>{`${d.passages} ${d.passages === 1 ? 'passage' : 'passages'}`}</Line>
            ))}
          </ul>
        </div>
      </div>
      <Note>
        Round 1 compares passages with the question by meaning, to pick the documents. Round 2 searches inside only those, by
        meaning and by the words they share with the question, so a table or a rare name is found too.
      </Note>
    </>
  )
}

function Moved({ places }: { places: number }) {
  if (places === 0) return '·'
  const Arrow = places > 0 ? ArrowUp : ArrowDown
  return (
    <span className={cn('inline-flex items-center gap-0.5', places > 0 && 'text-emerald-600 dark:text-emerald-400')}>
      <Arrow className="size-3" />
      {Math.abs(places)}
    </span>
  )
}

/** Each passage found, in the order Jev put them, with the line below which nothing was read. */
export function OrderStep({ search, passages }: DocumentStepProps) {
  const [open, setOpen] = useState<string | null>(null)
  const rows = rankRows(passages, search.read)
  const gained = movedIn(rows, search.read)
  return (
    <>
      <Note>
        For each passage Jev answers “does this contain the information needed to answer the question?”, and they are sorted by
        that probability. The answer writer reads the first {search.read}; Jev moved{' '}
        <span className="font-medium text-foreground">{gained}</span> {gained === 1 ? 'passage' : 'passages'} into them. Click a
        row to read the passage.
      </Note>
      <div className="overflow-auto rounded-md border">
        <table data-testid="rank-table" className="w-full text-xs">
          <thead>
            <tr className="border-b bg-muted text-left">
              <th className="w-10 p-2 font-medium">Place</th>
              <th className="p-2 font-medium">Passage</th>
              <th className="w-28 p-2 text-right font-medium">Found at</th>
              <th className="w-24 p-2 text-right font-medium">Jev</th>
              <th className="w-16 p-2 text-right font-medium">Moved</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ passage, place, read, moved }, i) => {
              const isOpen = open === passage.passage_id
              const Chevron = isOpen ? ChevronDown : ChevronRight
              return (
                <Fragment key={passage.passage_id}>
                  {i === search.read && (
                    <tr>
                      <td colSpan={5} className="border-y border-dashed border-primary/60 bg-primary/5 px-2 py-1 text-[11px] text-primary">
                        Below this line: found, but not read by the answer writer
                      </td>
                    </tr>
                  )}
                  <tr
                    data-testid="rank-row"
                    data-read={read}
                    onClick={() => setOpen(isOpen ? null : passage.passage_id)}
                    className={cn('cursor-pointer border-b last:border-0 hover:bg-muted/60', !read && 'text-muted-foreground')}
                  >
                    <td className="p-2 font-mono font-semibold">{place}</td>
                    <td className="p-2">
                      <span className="flex items-center gap-1">
                        <Chevron className="size-3 shrink-0" />
                        <span className="truncate" title={pageLabel(passage)}>{pageLabel(passage)}</span>
                      </span>
                    </td>
                    <td className="p-2 text-right font-mono">
                      #{passage.rank_searched}{' '}
                      <span className="text-muted-foreground">({passage.by_words ? 'words' : passage.score.toFixed(2)})</span>
                    </td>
                    <td className="p-2 text-right font-mono">{passage.relevance === null ? 'no reply' : passage.relevance.toFixed(2)}</td>
                    <td className="p-2 text-right font-mono text-muted-foreground"><Moved places={moved} /></td>
                  </tr>
                  {isOpen && (
                    <tr>
                      <td colSpan={5} className="border-b bg-muted/40 p-3">
                        <pre className="max-h-56 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed">{passage.content}</pre>
                      </td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
