import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, post, refreshAccessToken, setAccessToken, setSessionExpiredHandler } from './api'
import { primaryRole, type Role } from './nav'

export interface Me {
  id: string; email: string; full_name: string; tenant_id: string | null
  roles: { clinic_id: string | null; role: string }[]; permissions: string[]
}

interface AuthState {
  me: Me | null
  role: Role | null
  loading: boolean
  can: (perm: string) => boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  adoptToken: (token: string) => Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)

  const loadMe = useCallback(async () => setMe(await api<Me>('/auth/me')), [])

  useEffect(() => {
    setSessionExpiredHandler(() => { setAccessToken(null); setMe(null) })
    refreshAccessToken()
      .then((ok) => (ok ? loadMe() : undefined))
      .catch(() => setMe(null))
      .finally(() => setLoading(false))
  }, [loadMe])

  const value = useMemo<AuthState>(() => ({
    me,
    role: me ? primaryRole(me.roles.map((r) => r.role)) : null,
    loading,
    can: (perm) => !!me?.permissions.includes(perm),
    login: async (email, password) => {
      const t = await post<{ access_token: string }>('/auth/login', { email, password })
      setAccessToken(t.access_token)
      await loadMe()
    },
    adoptToken: async (token) => {
      setAccessToken(token)
      await loadMe()
    },
    logout: async () => {
      await post('/auth/logout').catch(() => undefined)
      setAccessToken(null)
      setMe(null)
    },
  }), [me, loading, loadMe])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth(): AuthState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth must be used within AuthProvider')
  return v
}
