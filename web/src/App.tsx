import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { toast } from 'sonner'

import { api, ApiError } from '@/api/client'
import type { Workspace } from '@/api/types'
import { AskView } from '@/features/ask/AskView'
import { SignInCard } from '@/features/auth/SignInCard'
import { useConversation } from '@/features/chat/useConversation'
import { LibraryView } from '@/features/library/LibraryView'
import { AppShell } from '@/features/shell/AppShell'
import { WorkspacePicker } from '@/features/shell/WorkspacePicker'
import { useWorkspaces } from '@/features/workspaces/useWorkspaces'
import { WorkspaceDetail } from '@/features/workspaces/WorkspaceDetail'
import { WorkspacesView } from '@/features/workspaces/WorkspacesView'
import { AUTH_EXPIRED_EVENT, clearSignedIn, isSignedIn } from '@/lib/auth'
import { hashFor, routeFromHash, workspaceIdFromHash, type AppRoute } from '@/lib/route'
import { KEYS, readStored, writeStored } from '@/lib/storage'

function getStoredDevMode(): boolean {
  return readStored(KEYS.devMode) === 'true'
}

export default function App() {
  const queryClient = useQueryClient()
  const [signedIn, setSignedIn] = useState<boolean>(isSignedIn)
  const [sessionExpiredMessage, setSessionExpiredMessage] = useState<string | null>(null)

  const [hash, setHash] = useState(() => window.location.hash)
  const [route, setRoute] = useState<AppRoute>(() => routeFromHash(window.location.hash))
  const [devMode, setDevModeState] = useState<boolean>(getStoredDevMode)

  useEffect(() => {
    const onHashChange = () => {
      setHash(window.location.hash)
      setRoute(routeFromHash(window.location.hash))
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  const currentWorkspaceId = useMemo(() => {
    if (route !== 'workspaces') return null
    return workspaceIdFromHash(hash)
  }, [route, hash])

  const navigate = useCallback((next: AppRoute) => {
    window.location.hash = hashFor(next)
    setRoute(next)
    setHash(hashFor(next))
  }, [])

  useEffect(() => {
    const handleAuthExpired = () => {
      clearSignedIn()
      setSignedIn(false)
      setSessionExpiredMessage('Your session has ended. Please sign in again.')
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handleAuthExpired)
  }, [])

  const {
    workspaces,
    createWorkspace,
    deleteWorkspace,
    isLoading: workspacesLoading,
    isLoaded: workspacesLoaded,
  } = useWorkspaces(signedIn)

  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(() =>
    readStored(KEYS.workspace),
  )

  const activeWorkspace = useMemo(
    () => workspaces.find((w) => w.workspace_id === activeWorkspaceId) ?? null,
    [workspaces, activeWorkspaceId],
  )

  // Every question is asked in a workspace. The stored one is restored if it still exists (only once the
  // list has been read: a failed fetch is not a deletion); otherwise the first one is chosen.
  useEffect(() => {
    if (!workspacesLoaded) return
    if (activeWorkspaceId && activeWorkspace) return
    const next = workspaces[0]?.workspace_id ?? null
    setActiveWorkspaceId(next)
    writeStored(KEYS.workspace, next)
  }, [workspacesLoaded, activeWorkspaceId, activeWorkspace, workspaces])

  // A past conversation belongs to a workspace: opening it goes there.
  const showWorkspace = useCallback((id: string) => {
    setActiveWorkspaceId(id)
    writeStored(KEYS.workspace, id)
  }, [])

  const conversation = useConversation({ workspaceId: activeWorkspace?.workspace_id ?? null, onWorkspaceChange: showWorkspace })

  const conversationsQuery = useQuery({
    queryKey: ['conversations'],
    queryFn: () => api.conversations(),
    enabled: signedIn,
  })

  const handleSelectWorkspace = (wsId: string) => {
    const ws = workspaces.find((w) => w.workspace_id === wsId)
    if (!ws) return
    if (wsId === activeWorkspaceId) return
    showWorkspace(wsId)
    conversation.newChat()
    if (route === 'ask') toast.info(`Switched to ${ws.name}. Started a new conversation.`)
  }

  const handleAskInWorkspace = (wsId: string) => {
    const ws = workspaces.find((w) => w.workspace_id === wsId)
    showWorkspace(wsId)
    conversation.newChat()
    if (ws) toast.info(`Switched to ${ws.name}. Started a new conversation.`)
    navigate('ask')
  }

  const handleDeleteWorkspace = async (wsId: string) => {
    await deleteWorkspace(wsId)
    if (wsId === activeWorkspaceId) {
      setActiveWorkspaceId(null)
      writeStored(KEYS.workspace, null)
    }
  }

  const handleWorkspaceCreated = (newWs: Workspace) => {
    window.location.hash = `#/workspaces/${newWs.workspace_id}`
  }

  const handleToggleDevMode = (enabled: boolean) => {
    setDevModeState(enabled)
    writeStored(KEYS.devMode, enabled ? 'true' : 'false')
  }

  const handleSignOut = () => {
    // The server clears the cookie; signed out here either way.
    void api.signOut().catch(() => undefined)
    clearSignedIn()
    setSignedIn(false)
    setSessionExpiredMessage(null)
  }

  const handleOpenConversation = async (selectedId: string) => {
    await conversation.open(selectedId)
    if (route !== 'ask') navigate('ask')
  }

  const handleDeleteConversation = async (sessionId: string) => {
    try {
      await api.deleteConversation(sessionId)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'The conversation could not be deleted.')
      throw err
    }
    if (sessionId === conversation.sessionId) conversation.newChat()
    await queryClient.invalidateQueries({ queryKey: ['conversations'] })
    toast.success('Conversation deleted')
  }

  if (!signedIn) {
    return (
      <SignInCard
        onSuccess={() => {
          setSignedIn(true)
          setSessionExpiredMessage(null)
          queryClient.invalidateQueries()
        }}
        sessionExpiredMessage={sessionExpiredMessage}
      />
    )
  }

  const picker = (
    <WorkspacePicker
      workspaces={workspaces}
      activeWorkspaceId={activeWorkspace?.workspace_id ?? null}
      onSelectWorkspace={handleSelectWorkspace}
    />
  )

  return (
    <MotionConfig reducedMotion="user">
      <AppShell
        route={route}
        onNavigate={navigate}
        devMode={devMode}
        onToggleDevMode={handleToggleDevMode}
        onSignOut={handleSignOut}
      >
        {route === 'ask' && (
          <AskView
            conversation={conversation}
            conversations={conversationsQuery.data?.conversations ?? []}
            conversationsLoading={conversationsQuery.isLoading}
            onOpen={(id) => void handleOpenConversation(id)}
            onDelete={handleDeleteConversation}
            workspaces={workspaces}
            workspace={activeWorkspace}
            devMode={devMode}
            picker={picker}
          />
        )}
        {route === 'library' && <LibraryView />}
        {route === 'workspaces' &&
          (currentWorkspaceId ? (
            <WorkspaceDetail
              key={currentWorkspaceId}
              workspaceId={currentWorkspaceId}
              onAskInWorkspace={handleAskInWorkspace}
              onDeleteWorkspace={handleDeleteWorkspace}
            />
          ) : (
            <WorkspacesView
              workspaces={workspaces}
              isLoading={workspacesLoading}
              onCreateWorkspace={createWorkspace}
              onCreated={handleWorkspaceCreated}
            />
          ))}
      </AppShell>
    </MotionConfig>
  )
}
