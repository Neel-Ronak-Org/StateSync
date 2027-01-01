import type { Workspace } from '@/api/types'
import { Button } from '@/components/ui/button'

/** Offered when the workspace has no questions of its own. */
const GENERAL_QUESTIONS = [
  'Which tables does this database hold, and what do they describe?',
  'What do the documents in this workspace cover?',
]

interface EmptyStateProps {
  workspace: Workspace | null
  onSelectSuggestion: (question: string) => void
}

export function EmptyState({ workspace, onSelectSuggestion }: EmptyStateProps) {
  if (!workspace) {
    return (
      <p className="py-8 text-sm text-muted-foreground">
        Create a <a href="#/workspaces" className="text-primary underline-offset-4 hover:underline">workspace</a> first:
        a question is asked about its database and its documents.
      </p>
    )
  }
  const questions = workspace.suggestions.length ? workspace.suggestions : GENERAL_QUESTIONS
  return (
    <div className="flex flex-col items-start gap-4 py-8">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Ask about your data</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Questions are answered from the database and the documents of{' '}
          <strong className="font-semibold text-foreground">{workspace.name}</strong>.
        </p>
      </div>
      <div className="mt-2 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
        {questions.map((question) => (
          <Button
            key={question}
            variant="outline"
            onClick={() => onSelectSuggestion(question)}
            className="h-auto w-full justify-start px-3 py-2.5 text-left text-xs leading-snug font-normal whitespace-normal"
          >
            {question}
          </Button>
        ))}
      </div>
    </div>
  )
}
