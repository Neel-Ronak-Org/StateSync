import { useState, type ReactNode } from 'react'
import { Download, MoreHorizontal, PanelRight, ThumbsDown, ThumbsUp, Workflow } from 'lucide-react'
import { toast } from 'sonner'

import { api, ApiError } from '@/api/client'
import type { Turn } from '@/api/types'
import type { ChartView } from '@/charts/VegaChart'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { copyToClipboard } from '@/lib/clipboard'
import { downloadCsv, downloadUrl } from '@/lib/csv'
import { ROUTE_LABEL } from '@/lib/format'

const VERIFIED = {
  label: 'Verified',
  className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-500 font-normal text-xs',
  hint: 'Answered with a query approved for this workspace.',
}
const NEW_QUERY = {
  label: 'New query',
  className: 'font-normal text-xs text-muted-foreground',
  hint: 'Written by the model for this question. Check the SQL under "How I got this"; a thumbs-up approves it.',
}

function Action({ label, hint, onClick, disabled, children }: {
  label: string
  hint: string
  onClick: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label={label} disabled={disabled} onClick={onClick}>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{hint}</TooltipContent>
    </Tooltip>
  )
}

async function copy(text: string, what: string) {
  if (await copyToClipboard(text)) toast.success(`${what} copied to clipboard`)
  else toast.error('Copy failed. Select the text and copy it manually.')
}

interface TurnActionsProps {
  reply: Turn
  /** The chart as drawn, to save it as a picture. */
  chartView: () => ChartView | null
  onOpenDetails: () => void
  onOpenInspector: () => void
}

/** The line under an answer: where it came from and how long it took, then what can be done with it. */
export function TurnActions({ reply, chartView, onOpenDetails, onOpenInspector }: TurnActionsProps) {
  const [rated, setRated] = useState(false)
  const { sql, workspace_id: workspaceId } = reply
  const verified = reply.trace.verified
  const chip = verified ? VERIFIED : NEW_QUERY
  const filename = `statesync-${reply.turn_index}`

  const rate = async (correct: boolean) => {
    if (!workspaceId || !sql) return
    try {
      // The completed question is what a later question is compared with.
      if (correct) {
        await api.addExample(workspaceId, { question: reply.standalone, sql })
        toast.success('Saved as an approved answer for this workspace')
      } else if (verified) {
        await api.removeExample(workspaceId, reply.standalone)
        toast.success('Removed the approved answer; the next time it will be worked out again')
      }
      setRated(true)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not save your rating.')
    }
  }

  const savePicture = async () => {
    try {
      const url = await chartView()?.toImageURL('png')
      if (url) downloadUrl(url, `${filename}.png`)
    } catch {
      toast.error('The chart could not be saved as a picture.')
    }
  }

  const saveJson = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(reply, null, 2)], { type: 'application/json' }))
    downloadUrl(url, `${filename}.json`)
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
      <div className="flex items-center gap-2">
        {sql && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Badge data-testid="query-chip" data-verified={String(verified)} variant="outline" className={chip.className}>
                {chip.label}
              </Badge>
            </TooltipTrigger>
            <TooltipContent>{chip.hint}</TooltipContent>
          </Tooltip>
        )}
        {reply.route !== 'neither' && <span>{ROUTE_LABEL[reply.route]}</span>}
        <span>{(reply.latency_ms / 1000).toFixed(1)} s</span>
      </div>

      <div className="flex items-center gap-1">
        {/* Only a pure database answer can be approved: in a two-source answer the SQL covers part of the question. */}
        {sql && workspaceId && reply.route === 'sql' && (
          <>
            <Action label="Mark answer correct" hint="Correct: approve this answer for the workspace" disabled={rated}
              onClick={() => void rate(true)}>
              <ThumbsUp className="size-4" />
            </Action>
            {verified && (
              <Action label="Mark answer wrong" hint="Wrong: remove this approved answer" disabled={rated}
                onClick={() => void rate(false)}>
                <ThumbsDown className="size-4" />
              </Action>
            )}
          </>
        )}
        <Action label="Details" hint="Details" onClick={onOpenDetails}>
          <PanelRight className="size-4" />
        </Action>
        <Action label="Inspect pipeline" hint="Inspect: how this answer was produced" onClick={onOpenInspector}>
          <Workflow className="size-4" />
        </Action>
        {reply.rows.length > 0 && (
          <Action label="Download CSV" hint="Download CSV" onClick={() => downloadCsv(reply.columns, reply.rows, filename)}>
            <Download className="size-4" />
          </Action>
        )}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label="More actions">
              <MoreHorizontal className="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={saveJson}>Download JSON</DropdownMenuItem>
            {reply.chart && <DropdownMenuItem onClick={() => void savePicture()}>Download PNG</DropdownMenuItem>}
            {sql && <DropdownMenuItem onClick={() => void copy(sql, 'SQL')}>Copy SQL</DropdownMenuItem>}
            <DropdownMenuItem onClick={() => void copy(reply.answer, 'Answer')}>Copy answer</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  )
}
