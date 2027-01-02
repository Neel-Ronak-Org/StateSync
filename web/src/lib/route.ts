/**
 * Hash routes (web/DESIGN.md §4): #/ask (the home), #/workspaces[/id] and #/library[/databases]
 * (shown as "Data sources"). Anything else, such as an old link to a dashboard, opens Ask.
 */

export type AppRoute = 'ask' | 'workspaces' | 'library'

export function routeFromHash(hash: string): AppRoute {
  const path = hash.replace(/^#\/?/, '').split('/')[0]
  if (path === 'workspaces') return 'workspaces'
  if (path === 'library') return 'library'
  return 'ask'
}

export function workspaceIdFromHash(hash: string): string | null {
  const parts = hash.replace(/^#\/?/, '').split('/')
  if (parts[0] === 'workspaces' && parts[1]) {
    return parts[1]
  }
  return null
}

export function hashFor(route: AppRoute, workspaceId?: string): string {
  if (route === 'workspaces' && workspaceId) {
    return `#/workspaces/${workspaceId}`
  }
  return `#/${route}`
}

export function workspaceHash(workspaceId: string): string {
  return `#/workspaces/${workspaceId}`
}
