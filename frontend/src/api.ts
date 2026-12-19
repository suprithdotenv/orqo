// Thin API client. Access token lives in memory; the refresh token in localStorage so an exam survives a browser restart.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any

export class ApiError extends Error {
  status: number
  detail: Json
  constructor(status: number, detail: Json) {
    super(typeof detail === 'string' ? detail : detail?.message ?? `HTTP ${status}`)
    this.status = status
    this.detail = detail
  }
  get code(): string | undefined {
    return typeof this.detail === 'object' ? this.detail?.code : undefined
  }
}

let access: string | null = null
const RT = 'orqo.refresh'
let refreshing: Promise<boolean> | null = null
let onLogout: () => void = () => {}
export const setLogoutHandler = (f: () => void) => { onLogout = f }
export const hasRefreshToken = () => !!localStorage.getItem(RT)

export function setTokens(a: string | null, r?: string | null) {
  access = a
  if (r === null) localStorage.removeItem(RT)
  else if (r) localStorage.setItem(RT, r)
}

async function doRefresh(): Promise<boolean> {
  const rt = localStorage.getItem(RT)
  if (!rt) return false
  try {
    const res = await fetch('/api/auth/refresh', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh_token: rt }) })
    if (!res.ok) return false
    const d = await res.json()
    setTokens(d.access_token, d.refresh_token)
    return true
  } catch { return false }
}
export function refreshOnce() { return (refreshing ??= doRefresh().finally(() => { refreshing = null })) }

export async function api<T = Json>(path: string, opts: { method?: string; body?: Json; form?: FormData; raw?: boolean } = {}): Promise<T> {
  const go = () => fetch('/api' + path, {
    method: opts.method ?? (opts.body || opts.form ? 'POST' : 'GET'),
    headers: { ...(access ? { Authorization: `Bearer ${access}` } : {}), ...(opts.body ? { 'Content-Type': 'application/json' } : {}) },
    body: opts.form ?? (opts.body ? JSON.stringify(opts.body) : undefined),
  })
  let res = await go()
  if (res.status === 401 && !path.startsWith('/auth/login')) {
    if (await refreshOnce()) res = await go()
    else { setTokens(null, null); onLogout() }
  }
  if (opts.raw) return res as unknown as T
  if (res.status === 204) return undefined as T
  const text = await res.text()
  let data: Json = text
  try { data = text ? JSON.parse(text) : null } catch { /* keep text */ }
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data)
  return data as T
}

export const fmt = (iso?: string | null) => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—'
export function problems(e: unknown): string[] {
  if (e instanceof ApiError) {
    const d = e.detail
    if (Array.isArray(d)) return d.map((x: Json) => `${(x.loc ?? []).slice(1).join('.')}: ${x.msg}`)
    if (d?.problems) return [d.message, ...d.problems]
    if (d?.conflicts) return [d.message, ...d.conflicts.map((c: Json) => c.type === 'lab' ? `Lab busy: ${c.examination ?? c.detail}` : `Student ${c.usn}: ${c.examination}`)]
    return [e.message]
  }
  return [(e as Error).message ?? 'Unexpected error']
}
