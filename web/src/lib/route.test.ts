import { describe, expect, it } from 'vitest'

import { hashFor, routeFromHash } from './route'

describe('routes', () => {
  it('knows the library', () => {
    expect(routeFromHash('#/library')).toBe('library')
    expect(routeFromHash('#/library/databases')).toBe('library')
    expect(hashFor('library')).toBe('#/library')
  })
  it('knows a workspace', () => {
    expect(routeFromHash('#/workspaces/ws-1')).toBe('workspaces')
  })
  it('opens on Ask, and so do links to pages that no longer exist', () => {
    expect(routeFromHash('')).toBe('ask')
    expect(routeFromHash('#/chat')).toBe('ask')
    expect(routeFromHash('#/dashboards')).toBe('ask')
  })
})
