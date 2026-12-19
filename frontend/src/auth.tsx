import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, hasRefreshToken, refreshOnce, setLogoutHandler, setTokens } from './api'

export type User = { id: string; email: string; full_name: string; role: 'admin' | 'faculty' | 'student'; must_change_password: boolean }
type Ctx = { user: User | null; loading: boolean; login: (e: string, p: string) => Promise<User>; logout: () => Promise<void>; reload: () => Promise<void> }
const C = createContext<Ctx>(null as never)
export const useAuth = () => useContext(C)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const reload = async () => { setUser(await api<User>('/auth/me')) }
  useEffect(() => {
    setLogoutHandler(() => setUser(null))
    ;(async () => {
      if (hasRefreshToken() && (await refreshOnce())) { try { await reload() } catch { /* not signed in */ } }
      setLoading(false)
    })()
  }, [])
  const login = async (email: string, password: string) => {
    const t = await api<{ access_token: string; refresh_token: string }>('/auth/login', { body: { email, password } })
    setTokens(t.access_token, t.refresh_token)
    const u = await api<User>('/auth/me')
    setUser(u)
    return u
  }
  const logout = async () => { try { await api('/auth/logout', { method: 'POST' }) } catch { /* ignore */ } setTokens(null, null); setUser(null) }
  return <C.Provider value={{ user, loading, login, logout, reload }}>{children}</C.Provider>
}
