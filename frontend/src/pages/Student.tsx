import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, fmt, type Json } from '../api'
import { Badge, Button, Card, Empty, Notice, Spinner } from '../components/ui'
import ExamRoom from './ExamRoom'

const STATE: Record<string, { label: string; tone: 'green' | 'amber' | 'red' | 'slate' | 'blue' }> = {
  not_open: { label: 'Scheduled', tone: 'slate' }, open: { label: 'Open now', tone: 'green' }, in_progress: { label: 'In progress', tone: 'blue' },
  paused: { label: 'Paused', tone: 'amber' }, submitted: { label: 'Submitted', tone: 'green' }, expired: { label: 'Time over', tone: 'slate' }, closed: { label: 'Closed', tone: 'red' },
}

export function StudentHome() {
  const [rows, setRows] = useState<Json[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    const load = () => api<Json[]>('/student/exams').then(setRows).catch(e => setErr(e.message))
    load(); const t = setInterval(load, 20000); return () => clearInterval(t)
  }, [])
  return <div className="mx-auto max-w-3xl space-y-4 p-6">
    <h1 className="text-xl font-semibold">My examinations</h1>
    <Notice items={err} />
    {!rows ? <Spinner /> : rows.length === 0 ? <Empty>No examinations have been scheduled for you yet.</Empty> :
      <ul className="space-y-3">{rows.map(r => { const s = STATE[r.state] ?? STATE.closed; return <li key={r.enrollment_id}>
        <Card><div className="flex flex-wrap items-center justify-between gap-3">
          <div><p className="font-medium">{r.title}</p><p className="mt-0.5 text-sm text-slate-600">{fmt(r.start_at)} · {r.duration_minutes} min · {r.laboratory}{r.seat_no ? ` · Seat ${r.seat_no}` : ''}</p></div>
          <div className="flex items-center gap-3"><Badge t={s.tone}>{s.label}</Badge><Link to={`/exam/${r.enrollment_id}`} className="rounded-md bg-indigo-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-900">{r.state === 'in_progress' || r.state === 'open' ? 'Enter' : 'Details'}</Link></div>
        </div></Card></li> })}</ul>}
  </div>
}

export function ExamGate() {
  const { eid = '' } = useParams()
  const nav = useNavigate()
  const [info, setInfo] = useState<Json | null>(null)
  const [paper, setPaper] = useState<Json | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [result, setResult] = useState<Json | null>(null)

  const load = useCallback(async () => {
    try {
      const i = await api<Json>(`/student/exams/${eid}`)
      setInfo(i)
      if (i.state === 'in_progress') setPaper(await api<Json>(`/student/exams/${eid}/paper`))
      else setPaper(null)
      if (i.state === 'submitted' || i.state === 'expired') { setResult(await api<Json>(`/student/exams/${eid}/receipt`).catch(() => null)) }
    } catch (e) { setErr((e as Error).message) }
  }, [eid])
  useEffect(() => { void load(); const t = setInterval(() => { if (!paper) void load() }, 5000); return () => clearInterval(t) }, [load, paper])

  const start = async () => {
    setErr(null)
    try { await api(`/student/exams/${eid}/start`, { method: 'POST' }); await load() }
    catch (e) { setErr(e instanceof ApiError ? e.message : (e as Error).message) }
  }
  if (err && !info) return <div className="p-6"><Notice items={err} /></div>
  if (!info) return <Spinner />
  if (paper) return <ExamRoom enrollmentId={eid} paper={paper} onFinished={() => { setPaper(null); void load() }} />
  const s = STATE[info.state] ?? STATE.closed
  return <div className="mx-auto max-w-2xl space-y-4 p-6">
    <Link to="/" className="text-sm text-indigo-800 hover:underline">← My examinations</Link>
    <Card title={info.title} action={<Badge t={s.tone}>{s.label}</Badge>}>
      <dl className="grid grid-cols-2 gap-3 text-sm"><div><dt className="text-slate-500">Starts</dt><dd>{fmt(info.start_at)}</dd></div><div><dt className="text-slate-500">Duration</dt><dd>{info.duration_minutes} minutes</dd></div>
        <div><dt className="text-slate-500">Location</dt><dd>{info.laboratory}</dd></div><div><dt className="text-slate-500">Questions</dt><dd>{info.question_count}</dd></div></dl>
      {info.instructions && <div className="mt-4"><h3 className="text-sm font-semibold">Instructions</h3><p className="mt-1 whitespace-pre-wrap text-sm text-slate-700">{info.instructions}</p></div>}
      <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-slate-600">
        <li>Your answers are saved automatically. Look for “All changes saved to server” before you leave.</li>
        <li>If your connection drops, keep working: your answers stay on this computer and sync when you reconnect.</li>
        <li>The timer is controlled by the server, not your computer’s clock.</li>
        {info.track_focus_events && <li><b>This exam records when you switch away from the exam tab.</b> Faculty review this only as supporting information.</li>}
      </ul>
      <div className="mt-5"><Notice items={err} />
        {info.state === 'open' && <Button onClick={start} className="mt-2">Start examination</Button>}
        {info.state === 'not_open' && <p className="text-sm text-slate-600">This examination has not opened yet. This page will update automatically.</p>}
        {info.state === 'paused' && <p className="text-sm text-amber-800">The session is paused by the invigilator. Please wait.</p>}
        {info.state === 'closed' && <p className="text-sm text-red-800">The entry window has closed. Please contact your invigilator.</p>}
        {(info.state === 'submitted' || info.state === 'expired') && <div className="rounded-md border border-emerald-200 bg-emerald-50 p-4 text-sm" data-testid="receipt">
          <p className="font-semibold text-emerald-900">{info.state === 'submitted' ? 'Submission confirmed' : 'Time is over — your saved answers were submitted'}</p>
          <p className="mt-1">Receipt number: <span className="font-mono font-semibold">{info.receipt ?? result?.receipt}</span></p>
          {result && <p>Answered {result.answered} of {result.total_questions} questions · {fmt(result.submitted_at)}</p>}
          <p className="mt-2 text-slate-600">Keep this receipt number as proof of submission. Marks appear here when released by your faculty.</p>
          <Button variant="secondary" className="mt-3" onClick={() => nav(`/result/${eid}`)}>View result</Button></div>}
      </div>
    </Card>
  </div>
}

export function ResultPage() {
  const { eid = '' } = useParams()
  const [r, setR] = useState<Json | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api<Json>(`/student/exams/${eid}/result`).then(setR).catch(e => setErr(e.message)) }, [eid])
  return <div className="mx-auto max-w-2xl space-y-4 p-6"><Link to={`/exam/${eid}`} className="text-sm text-indigo-800 hover:underline">← Back</Link>
    <Notice items={err} />{!r && !err && <Spinner />}
    {r && <Card title={r.title}><p className="text-2xl font-semibold">{r.total} <span className="text-base font-normal text-slate-500">/ {r.max}</span></p>
      <table className="mt-4 w-full text-sm"><tbody>{r.questions.map((q: Json) => <tr key={q.position} className="border-t border-slate-100"><td className="py-2">{q.position}. {q.title}</td><td className="py-2 text-right tabular-nums">{q.awarded} / {q.max}</td></tr>)}</tbody></table></Card>}</div>
}
