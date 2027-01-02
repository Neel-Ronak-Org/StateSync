import { Fragment, type ReactNode } from 'react'

import type { Citation, Figure } from '@/api/types'
import { answerBlocks } from '@/features/chat/answerBlocks'
import { figureCursor, figureSource, type Segment } from '@/features/chat/figures'
import { pageLabel } from '@/lib/format'

interface AnswerTextProps {
  answer: string
  figures?: Figure[]
  /** Those the numbers in the text refer to; none yet while the answer is being written. */
  citations?: Citation[]
  onOpenSource?: (source: Citation) => void
}

const SOURCE_NUMBER = /\s?\[(\d{1,2})\]/

/** Text with each figure marked: dotted when it was found in the data, red when it was not. The model's **bold** is
 * shown as bold; with an unpaired marker the text is shown as written. */
function marked(segments: (chunk: string) => Segment[], chunk: string, source: (number: number) => ReactNode): ReactNode[] {
  const parseBold = (chunk.split('**').length - 1) % 2 === 0
  let bold = false
  const out: ReactNode[] = []
  const pieces = chunk.split(SOURCE_NUMBER)      // text, number, text, number, …, text
  const all = pieces.flatMap<number | Segment>((piece, i) => (i % 2 ? [Number(piece)] : segments(piece)))
  all.forEach((seg, i) => {
    if (typeof seg === 'number') {
      out.push(<Fragment key={i}>{source(seg)}</Fragment>)
      return
    }
    const parts = parseBold ? seg.text.split('**') : [seg.text]
    parts.forEach((part, j) => {
      if (j > 0) bold = !bold
      if (!part) return
      const key = `${i}-${j}`
      const node = seg.figure ? (
        <span
          key={key}
          data-testid="figure"
          data-matched={String(seg.figure.matched)}
          title={figureSource(seg.figure)}
          className={
            seg.figure.matched
              ? 'underline decoration-dotted decoration-muted-foreground/60 underline-offset-2'
              : 'rounded-sm bg-destructive/10 px-0.5 text-destructive underline decoration-dotted underline-offset-2'
          }
        >
          {part}
        </span>
      ) : (
        <span key={key}>{part}</span>
      )
      out.push(bold ? <strong key={key} className="font-semibold">{node}</strong> : node)
    })
  })
  return out
}

/** The answer in paragraphs and lists, never as HTML. */
export function AnswerText({ answer, figures, citations = [], onOpenSource }: AnswerTextProps) {
  const segments = figureCursor(figures)
  const source = (number: number) => {
    const cited = citations.find((c) => c.number === number)
    const name = cited?.kind === 'passage' ? pageLabel(cited) : 'SQL query'
    return (
      <button
        type="button"
        data-testid="source-number"
        disabled={!cited}
        title={cited && name}
        aria-label={cited && `Source ${number}: ${name}`}
        onClick={() => cited && onOpenSource?.(cited)}
        className="ml-1 rounded bg-muted px-1 align-[0.15em] font-mono text-[10px] leading-4 text-foreground/80 enabled:hover:text-foreground"
      >
        {number}
      </button>
    )
  }
  const text = (chunk: string) => marked(segments, chunk, source)
  const items = (list: string[]) => list.map((item, i) => <li key={i}>{text(item)}</li>)
  return (
    <div data-testid="answer-text" className="space-y-3 text-sm leading-6 text-foreground">
      {answerBlocks(answer).map((block, i) => {
        if (block.kind === 'p') return <p key={i}>{text(block.text)}</p>
        if (block.kind === 'ul') return <ul key={i} className="list-disc space-y-1 pl-5">{items(block.items)}</ul>
        return <ol key={i} className="list-decimal space-y-1 pl-5">{items(block.items)}</ol>
      })}
    </div>
  )
}
