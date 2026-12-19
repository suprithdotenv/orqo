import { useState, type FormEvent } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { Button, Field, Input, Notice } from '../components/ui'

export default function Login() {
  const { login } = useAuth()
  const [email, setEmail] = useState(''); const [password, setPassword] = useState('')
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false)
  const [forgot, setForgot] = useState(false); const [msg, setMsg] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null)
    try { await login(email.trim(), password) } catch (x) { setErr(x instanceof ApiError ? x.message : 'Cannot reach the server. Check your connection.') }
    setBusy(false)
  }
  const sendReset = async (e: FormEvent) => { e.preventDefault(); await api('/auth/forgot-password', { body: { email } }); setMsg('If that account exists, reset instructions have been sent to your college email.') }
  return <main className="flex min-h-full items-center justify-center p-6">
    <div className="w-full max-w-sm">
      <h1 className="text-2xl font-semibold tracking-tight">Orqo</h1><p className="mb-6 text-sm text-slate-600">Practical examination platform</p>
      {!forgot ? <form onSubmit={submit} className="space-y-4 rounded-lg border border-slate-200 bg-white p-5">
        <Field label="College email"><Input type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} /></Field>
        <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></Field>
        <Notice items={err} /><Button type="submit" className="w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
        <button type="button" className="w-full text-center text-sm text-indigo-800 hover:underline" onClick={() => setForgot(true)}>Forgot password?</button>
      </form> : <form onSubmit={sendReset} className="space-y-4 rounded-lg border border-slate-200 bg-white p-5">
        <Field label="College email"><Input type="email" required value={email} onChange={e => setEmail(e.target.value)} /></Field>
        <Notice kind="ok" items={msg} /><Button type="submit" className="w-full">Send reset instructions</Button>
        <button type="button" className="w-full text-center text-sm text-indigo-800 hover:underline" onClick={() => setForgot(false)}>Back to sign in</button></form>}
    </div></main>
}
