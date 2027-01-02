import { useState, type FormEvent } from 'react'
import { Loader2 } from 'lucide-react'

import { api, ApiError } from '@/api/client'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Brand } from '@/features/shell/Brand'
import { clearSignedIn, markSignedIn } from '@/lib/auth'

interface SignInCardProps {
  onSuccess: () => void
  sessionExpiredMessage?: string | null
}

export function SignInCard({ onSuccess, sessionExpiredMessage }: SignInCardProps) {
  const [password, setPassword] = useState('')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!password) return

    setIsSubmitting(true)
    setErrorMessage(null)

    try {
      await api.signIn(password) // the server answers with an HttpOnly cookie; the password is not kept
      markSignedIn()
      setPassword('')
      onSuccess()
    } catch (err) {
      clearSignedIn()
      setErrorMessage(err instanceof ApiError ? err.message : 'Signing in failed. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const alertMessage = errorMessage || sessionExpiredMessage

  return (
    <div className="flex min-h-screen w-full items-center justify-center p-4 bg-background">
      <Card className="w-full max-w-sm border shadow-xs">
        <CardHeader className="space-y-2 pb-4">
          <Brand className="mb-2" />
          <h1 className="text-lg font-semibold tracking-tight">Sign in to StateSync</h1>
          <CardDescription className="text-xs text-muted-foreground">
            Use the password your administrator gave you.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {alertMessage && (
              <Alert variant="destructive">
                <AlertDescription className="text-xs">{alertMessage}</AlertDescription>
              </Alert>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="password" className="text-xs font-medium">
                Password
              </Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={isSubmitting}
                required
                className="h-8 text-sm"
              />
            </div>

            <Button type="submit" className="w-full h-8 text-sm" disabled={isSubmitting || !password}>
              {isSubmitting ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" />
                  <span>Signing in…</span>
                </>
              ) : (
                'Sign in'
              )}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
