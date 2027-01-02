import type { ReactNode } from 'react'

import type { Figure } from '@/api/types'
import { answerBlocks } from '@/features/chat/answerBlocks'
import { figureCursor, figureSource, type Segment } from '@/features/chat/figures'

/** Text with each figure marked: dotted when it was found in the data, red when it was not. The model's **bold** is
 * shown as bold; with an unpaired marker the text is shown as written. */
function marked(segments: (chunk: string) => Segment[], chunk: string): ReactNode[] {
  const parseBold = (chunk.split('**').length - 1) % 2 === 0
  let bold = false
  const out: ReactNode[] = []
  segments(chunk).forEach((seg, i) => {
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
export function AnswerText({ answer, figures }: { answer: string; figures: Figure[] | undefined }) {
  const segments = figureCursor(figures)
  const items = (list: string[]) => list.map((item, i) => <li key={i}>{marked(segments, item)}</li>)
  return (
    <div data-testid="answer-text" className="space-y-3 text-sm leading-6 text-foreground">
      {answerBlocks(answer).map((block, i) => {
        if (block.kind === 'p') return <p key={i}>{marked(segments, block.text)}</p>
        if (block.kind === 'ul') return <ul key={i} className="list-disc space-y-1 pl-5">{items(block.items)}</ul>
        return <ol key={i} className="list-decimal space-y-1 pl-5">{items(block.items)}</ol>
      })}
    </div>
  )
}
