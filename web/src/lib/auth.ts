/**
 * Whether someone is signed in, as far as the browser knows.
 *
 * The session itself is an HttpOnly cookie that scripts cannot read. This only remembers that there was one, so a
 * reload shows the app and not the sign-in screen; the server decides, and its 401 fires AUTH_EXPIRED_EVENT.
 */

import { KEYS, readStored, writeStored } from '@/lib/storage'

export const AUTH_EXPIRED_EVENT = 'statesync:auth-expired'

export function isSignedIn(): boolean {
  return Boolean(readStored(KEYS.signedIn))
}

export function markSignedIn(): void {
  writeStored(KEYS.signedIn, 'yes')
}

export function clearSignedIn(): void {
  writeStored(KEYS.signedIn, null)
}

export function announceAuthExpired(): void {
  window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT))
}
