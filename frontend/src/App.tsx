import { useState, type FormEvent, type ReactNode } from 'react'
import { BrowserRouter, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { api, ApiError } from './api'
import { AuthProvider, useAuth } from './auth'
import { Button, Field, Input, Notice, Spinner } from './components/ui'
import { AdminExams, AdminHome, Audit, Setup, Students } from './pages/Admin'
import { AiBuilder, FacultyExams, QuestionBank, Results } from './pages/Faculty'
import Login from './pages/Login'
import { ExamGate, ResultPage, StudentHome } from './pages/Student'

const NAV: Record<string, [string, string][]> = {
  admin: [['/', 'Live'], ['/exams', 'Schedule'], ['/students', 'Students'], ['/setup', 'Setup'], ['/audit', 'Audit log']],
  faculty: [['/', 'Question bank'], ['/ai', 'AI builder'], ['/exams', 'Examinations'], ['/results', 'Results']],
  student: [['/', 'My examinations']],
}

function ChangePassword() {
  const { reload } = useAuth()
  const [cur, setCur] = useState(''); const [pw, setPw] = useState(''); const [err, setErr] = useState<string | null>(null)
  const go = async (e: FormEvent) => { e.preventDefault(); try { await api('/auth/change-password', { body: { current_password: cur, new_password: pw } }); window.location.reload() } catch (x) { setErr(x instanceof ApiError ? (Array.isArray(x.detail) ? 'Password must be at least 10 characters.' : x.message) : 'Failed'); void reload }}
  return <main className="flex min-h-full items-center justify-center p-6"><form onSubmit={go} className="w-full max-w-sm space-y-4 rounded-lg border border-slate-200 bg-white p-5"><h1 className="text-lg font-semibold">Choose a new password</h1><p className="text-sm text-slate-600">Your account uses a temporary password. Set your own (at least 10 characters) to continue.</p>
    <Field label="Temporary password"><Input type="password" value={cur} onChange={e => setCur(e.target.value)} /></Field><Field label="New password"><Input type="password" value={pw} onChange={e => setPw(e.target.value)} minLength={10} /></Field><Notice items={err} /><Button type="submit" className="w-full">Change password</Button></form></main>
}

function Shell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth()
  if (!user) return null
  return <div className="flex h-full flex-col">
    <header className="flex items-center gap-6 border-b border-slate-200 bg-white px-5 py-2.5"><span className="font-semibold tracking-tight">Orqo</span>
      <nav className="flex gap-1" aria-label="Main">{NAV[user.role].map(([to, label]) => <NavLink key={to} to={to} end className={({ isActive }) => `rounded-md px-3 py-1.5 text-sm ${isActive ? 'bg-indigo-50 font-medium text-indigo-900' : 'text-slate-600 hover:bg-slate-100'}`}>{label}</NavLink>)}</nav>
      <div className="ml-auto flex items-center gap-3 text-sm text-slate-600"><span>{user.full_name} · {user.role}</span><Button variant="ghost" onClick={logout}>Sign out</Button></div></header>
    <div className="min-h-0 flex-1 overflow-y-auto">{children}</div></div>
}

function Routed() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (!user) return <Login />
  if (user.must_change_password) return <ChangePassword />
  const r = user.role
  return <Routes>
    <Route path="/exam/:eid" element={r === 'student' ? <ExamGate /> : <Navigate to="/" />} />
    <Route path="*" element={<Shell><Routes>
      {r === 'admin' && <><Route path="/" element={<AdminHome />} /><Route path="/exams" element={<AdminExams />} /><Route path="/students" element={<Students />} /><Route path="/setup" element={<Setup />} /><Route path="/audit" element={<Audit />} /></>}
      {r === 'faculty' && <><Route path="/" element={<QuestionBank />} /><Route path="/ai" element={<AiBuilder />} /><Route path="/exams" element={<FacultyExams />} /><Route path="/results" element={<Results />} /></>}
      {r === 'student' && <><Route path="/" element={<StudentHome />} /><Route path="/result/:eid" element={<ResultPage />} /></>}
      <Route path="*" element={<Navigate to="/" />} /></Routes></Shell>} /></Routes>
}

export default function App() { return <BrowserRouter><AuthProvider><Routed /></AuthProvider></BrowserRouter> }
