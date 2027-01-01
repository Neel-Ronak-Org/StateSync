import type { Citation, Turn } from '@/api/types'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { pageLabel } from '@/lib/format'

/** What the answer rests on, numbered as in its text. A page opens to what was read of it. */
export function Sources({ citations, onOpen }: { citations: Citation[]; onOpen: (source: Citation) => void }) {
  if (citations.length === 0) return null
  return (
    <div data-testid="citations" className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="font-medium text-muted-foreground">Sources:</span>
      {citations.map((c) => (
        <button
          key={c.ref}
          type="button"
          onClick={() => onOpen(c)}
          className="inline-flex items-center gap-1.5 rounded-md border border-border px-2 py-0.5 text-foreground transition-colors hover:bg-muted"
        >
          {c.number && <span className="font-mono text-muted-foreground">{c.number}</span>}
          {c.kind === 'sql' ? 'SQL query' : pageLabel(c)}
        </button>
      ))}
    </div>
  )
}

/** The text of a cited page, as the answer writer read it. */
export function PageText({ page, reply, onClose }: { page: Citation | null; reply: Turn; onClose: () => void }) {
  if (page?.kind !== 'passage') return null
  const cited = reply.trace.passages.find((p) => p.passage_id === page.ref)
  const read = reply.trace.passages
    .slice(0, reply.trace.search?.read)
    .filter((p) => p.document_id === cited?.document_id && p.page === page.page)
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{pageLabel(page)}</DialogTitle>
          <DialogDescription className="text-xs">
            {read.length === 1 ? 'The passage' : `The ${read.length} passages`} of this page that the answer was written from.
          </DialogDescription>
        </DialogHeader>
        <div data-testid="page-text" className="max-h-[60vh] space-y-3 overflow-auto">
          {read.map((p) => (
            <p key={p.passage_id} className="rounded-md bg-muted p-3 text-xs leading-relaxed whitespace-pre-wrap">{p.content}</p>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}
