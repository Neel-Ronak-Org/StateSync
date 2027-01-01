import type { ReactNode } from 'react'

import { formatMs } from '@/lib/format'

/** One numbered step of the Inspector. */
export function StepCard({ id, number, title, time, children }: {
  id: string
  number: number
  title: string
  time?: number
  children: ReactNode
}) {
  return (
    <section id={`inspect-${id}`} data-testid={`inspect-step-${id}`} className="scroll-mt-4 rounded-xl border bg-background">
      <header className="flex items-center gap-3 border-b px-4 py-2.5">
        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
          {number}
        </span>
        <h3 className="flex-1 text-sm font-semibold text-foreground">{title}</h3>
        {Boolean(time) && <span className="font-mono text-xs text-muted-foreground">{formatMs(time)}</span>}
      </header>
      <div className="space-y-4 p-4 text-sm">{children}</div>
    </section>
  )
}

export function Label({ children }: { children: ReactNode }) {
  return <h4 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">{children}</h4>
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted-foreground">{children}</p>
}

/** A bordered list line: a name that may be cut short, and a figure after it. */
export function Line({ name, children }: { name: string; children?: ReactNode }) {
  return (
    <li className="flex items-center justify-between gap-2 rounded border px-2 py-1">
      <span className="truncate" title={name}>{name}</span>
      {children && <span className="shrink-0 font-mono text-muted-foreground">{children}</span>}
    </li>
  )
}
