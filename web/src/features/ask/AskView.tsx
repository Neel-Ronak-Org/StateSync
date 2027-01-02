import type { ReactNode } from 'react'

import type { ConversationSummary, Workspace } from '@/api/types'
import { ConversationList } from '@/features/ask/ConversationList'
import { ChatView } from '@/features/chat/ChatView'
import type { useConversation } from '@/features/chat/useConversation'

interface AskViewProps {
  conversation: ReturnType<typeof useConversation>
  conversations: ConversationSummary[]
  conversationsLoading: boolean
  onOpen: (sessionId: string) => void
  onDelete: (sessionId: string) => Promise<void>
  workspaces: Workspace[]
  /** The one questions are asked in. */
  workspace: Workspace | null
  devMode: boolean
  picker: ReactNode
}

/** Ask: conversations on the left, the chat on the right. */
export function AskView({
  conversation,
  conversations,
  conversationsLoading,
  onOpen,
  onDelete,
  workspaces,
  workspace,
  devMode,
  picker,
}: AskViewProps) {
  return (
    <div className="flex h-full min-h-0 flex-1 overflow-hidden">
      <ConversationList
        conversations={conversations}
        isLoading={conversationsLoading}
        workspaces={workspaces}
        activeSessionId={conversation.sessionId}
        onOpen={onOpen}
        onNewChat={conversation.newChat}
        onDelete={onDelete}
      />
      <ChatView
        turns={conversation.turns}
        onSend={conversation.send}
        onRetry={conversation.retry}
        onUpdateTurn={conversation.updateTurn}
        isPending={conversation.isPending}
        workspace={workspace}
        devMode={devMode}
        headerExtra={picker}
      />
    </div>
  )
}
