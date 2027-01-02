/**
 * The only place a chart is drawn. What came from the model or the data stays data:
 * - check.ts runs first, and a chart it refuses never reaches Vega.
 * - Vega's expressions run in vega-interpreter. Its default compiler builds functions from text, which the page's
 *   content policy forbids (nginx.conf).
 * - Tooltips are off: vega-embed's tooltip handler writes HTML.
 */

import { useEffect, useRef, useState } from 'react'
import embed, { type Result } from 'vega-embed'
import { expressionInterpreter } from 'vega-interpreter'

import type { ChartSpec } from '@/api/types'
import { problemsIn, readyToDraw } from '@/charts/check'
import { vegaConfig } from '@/charts/theme'
import { useTheme } from '@/components/theme-provider'
import { cn } from '@/lib/utils'

/** The chart as drawn, which can be saved as a picture. */
export type ChartView = Result['view']

interface VegaChartProps {
  spec: ChartSpec
  height: number
  /** Receives the chart once it is drawn, and null when it is gone. */
  onView: (view: ChartView | null) => void
  /** Say what was wrong with a chart that is not shown (developer mode). */
  showProblems: boolean
}

/** Why no chart is shown: refused before it was drawn, or Vega could not draw it. */
interface Problem {
  kind: 'refused' | 'failed'
  details: string[]
}

const MIN_WIDTH = 100
const GUTTER = 8

export function VegaChart({ spec, height, onView, showProblems }: VegaChartProps) {
  const frameRef = useRef<HTMLDivElement>(null)
  const hostRef = useRef<HTMLDivElement>(null)
  const { resolvedTheme } = useTheme()
  const [width, setWidth] = useState(0)
  const [problem, setProblem] = useState<Problem | null>(null)
  // In a ref, so that a parent's inline callback does not draw the chart again on every render.
  const onViewRef = useRef(onView)
  useEffect(() => {
    onViewRef.current = onView
  }, [onView])

  // Track the frame width; re-embedding on resize keeps the chart sharp.
  useEffect(() => {
    const frame = frameRef.current
    if (!frame) return
    let raf = 0
    const observer = new ResizeObserver((entries) => {
      const next = Math.floor(entries[0]?.contentRect.width ?? 0)
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(() => setWidth((prev) => (Math.abs(prev - next) > 2 ? next : prev)))
    })
    observer.observe(frame)
    return () => {
      cancelAnimationFrame(raf)
      observer.disconnect()
    }
  }, [])

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const problems = problemsIn(spec)
    if (problems.length > 0) {
      host.replaceChildren() // an earlier chart must not stay in the page, even hidden
      setProblem({ kind: 'refused', details: problems })
      onViewRef.current(null)
      return
    }
    if (width < MIN_WIDTH) return

    let cancelled = false
    let result: Result | null = null
    embed(host, readyToDraw(spec, width - GUTTER, height) as never, {
      renderer: 'canvas',
      actions: false,
      tooltip: false,
      config: vegaConfig() as never,
      ast: true,
      expr: expressionInterpreter,
    })
      .then((r) => {
        if (cancelled) {
          r.finalize()
          return
        }
        result = r
        setProblem(null)
        onViewRef.current(r.view)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        host.replaceChildren()
        setProblem({ kind: 'failed', details: [err instanceof Error ? err.message : String(err)] })
        onViewRef.current(null)
      })

    return () => {
      cancelled = true
      result?.finalize()
      onViewRef.current(null)
    }
    // resolvedTheme: a compiled view keeps its config, so a theme change re-embeds.
  }, [spec, width, height, resolvedTheme])

  return (
    <div ref={frameRef} className="w-full">
      {problem ? (
        <div role="note" className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          {problem.kind === 'refused'
            ? 'The chart is not shown: it did not pass the safety check. The answer above is unaffected.'
            : 'The chart could not be drawn. The answer above is unaffected.'}
          {showProblems && (
            <ul className="mt-1 list-disc pl-4 font-mono">
              {problem.details.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
      <div ref={hostRef} className={cn(problem && 'hidden')} data-testid="vega-chart" />
    </div>
  )
}
