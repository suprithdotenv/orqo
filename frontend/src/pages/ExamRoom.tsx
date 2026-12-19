import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import CodeMirror from '@uiw/react-codemirror'
import { cpp } from '@codemirror/lang-cpp'
import { java } from '@codemirror/lang-java'
import { python } from '@codemirror/lang-python'
import { api, ApiError, type Json } from '../api'
import { AnswerSync, ClosedError, type SaveStatus } from '../lib/autosave'
import { Badge, Button, Modal, Notice, Select, Spinner, Textarea } from '../components/ui'

type Q = Json
const LANG_EXT = { c: cpp(), cpp: cpp(), java: java(), python: python() } as const
const LANG_NAME: Record<string, string> = { c: 'C', cpp: 'C++', python: 'Python', java: 'Java' }
const STARTER: Record<string, string> = {
  c: '#include <stdio.h>\n\nint main(void) {\n    \n    return 0;\n}\n',
  cpp: '#include <iostream>\nusing namespace std;\n\nint main() {\n    \n    return 0;\n}\n',
  python: '# read input with input()\n',
  java: 'import java.util.*;\n\npublic class Main {   // keep the class name "Main"\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n    }\n}\n',
}
const STATUS_TEXT: Record<SaveStatus, { text: string; tone: 'green' | 'amber' | 'red' | 'slate' }> = {
  idle: { text: 'No changes yet', tone: 'slate' }, saving: { text: 'Saving…', tone: 'amber' },
  local: { text: 'Saved on this computer — syncing…', tone: 'amber' }, server: { text: 'All changes saved to server', tone: 'green' },
  interrupted: { text: 'Connection interrupted — your work is safe on this computer', tone: 'red' },
  reconnecting: { text: 'Reconnecting…', tone: 'amber' }, closed: { text: 'Examination closed', tone: 'slate' },
}

function useCountdown(initial: number | null, anchor: number) {
  const [now, setNow] = useState(performance.now())
  useEffect(() => { const t = setInterval(() => setNow(performance.now()), 500); return () => clearInterval(t) }, [])
  if (initial === null) return null
  return Math.max(0, Math.floor(initial - (now - anchor) / 1000))
}
const hms = (s: number) => `${String(Math.floor(s / 3600)).padStart(2, '0')}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`

export default function ExamRoom({ enrollmentId, paper, onFinished }: { enrollmentId: string; paper: Json; onFinished: () => void }) {
  const qs: Q[] = paper.questions
  const [idx, setIdx] = useState(0)
  const [remaining, setRemaining] = useState<number | null>(paper.remaining_seconds)
  const [anchor, setAnchor] = useState(performance.now())
  const [paused, setPaused] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [submitErr, setSubmitErr] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [ready, setReady] = useState(false)
  const [, force] = useState(0)

  const sync = useMemo(() => new AnswerSync(enrollmentId, async items => {
    try {
      const r = await api<Json>(`/student/exams/${enrollmentId}/answers`, { method: 'PUT', body: { items } })
      setRemaining(r.remaining_seconds); setAnchor(performance.now())
      return r
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) throw new ClosedError(e.message)
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 429 && e.status !== 408) throw new ClosedError(e.message)
      throw e
    }
  }), [enrollmentId])
  const status = useSyncExternalStore(f => sync.subscribe(f), () => sync.status)
  useEffect(() => sync.subscribe(() => force(n => n + 1)), [sync])

  useEffect(() => { void sync.hydrate(qs.map(q => ({ assignment_id: q.assignment_id, client_rev: q.client_rev, answer: q.answer, visited: q.visited, marked_for_review: q.marked_for_review }))).then(() => setReady(true)) ; return () => sync.dispose() }, [sync]) // eslint-disable-line react-hooks/exhaustive-deps

  // heartbeat: server is the only clock that matters
  useEffect(() => {
    const beat = async () => {
      try {
        const h = await api<Json>(`/student/exams/${enrollmentId}/heartbeat`, { method: 'POST' })
        setRemaining(h.remaining_seconds); setAnchor(performance.now()); setPaused(h.state === 'paused')
        if (h.state === 'submitted' || h.state === 'expired') { await sync.flush(); onFinished() }
        else sync.retryNow()
      } catch { /* offline: keep working locally */ }
    }
    const t = setInterval(beat, 15000)
    const online = () => { sync.retryNow(); void beat() }
    window.addEventListener('online', online)
    return () => { clearInterval(t); window.removeEventListener('online', online) }
  }, [enrollmentId, sync, onFinished])

  // local countdown for display only; when it hits 0 ask the server what really happened
  const left = useCountdown(remaining, anchor)
  const askedRef = useRef(false)
  useEffect(() => {
    if (left === 0 && !askedRef.current && !paused) {
      askedRef.current = true
      void (async () => { await sync.flush(); try { const h = await api<Json>(`/student/exams/${enrollmentId}/heartbeat`, { method: 'POST' }); if (h.state !== 'in_progress') onFinished(); else { setRemaining(h.remaining_seconds); setAnchor(performance.now()); askedRef.current = false } } catch { askedRef.current = false } })()
    }
  }, [left, paused, enrollmentId, sync, onFinished])

  const q = qs[idx]
  const evq = useRef<Json[]>([])
  const track = useCallback((type: string, extra: Json = {}) => {
    evq.current.push({ type, ...extra })
    if (evq.current.length >= 5) { const events = evq.current.splice(0); void api(`/student/exams/${enrollmentId}/events`, { method: 'POST', body: { events } }).catch(() => {}) }
  }, [enrollmentId])
  useEffect(() => { if (!ready) return; void sync.setFlags(q.assignment_id, { visited: true }); track('question_view', { assignment_id: q.assignment_id }) }, [idx, ready]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!paper.track_focus_events) return
    const f = () => document.hidden && track('focus_lost')
    document.addEventListener('visibilitychange', f)
    return () => document.removeEventListener('visibilitychange', f)
  }, [paper.track_focus_events, track])

  const state = (i: number) => {
    const id = qs[i].assignment_id
    const fl = sync.flags(id)
    if (fl.marked) return 'review'
    if (sync.isAnswered(id)) return 'answered'
    if (fl.visited || i === idx) return 'visited'
    return 'new'
  }
  const counts = qs.reduce((a, _, i) => { const s = state(i); a[s] = (a[s] ?? 0) + 1; return a }, {} as Record<string, number>)

  const submit = async () => {
    setSubmitting(true); setSubmitErr(null)
    try {
      await sync.flush()
      if (sync.pending().length) { setSubmitErr('Some answers have not reached the server yet. Check your connection and try again — nothing has been lost.'); setSubmitting(false); return }
      await api(`/student/exams/${enrollmentId}/submit`, { body: { confirm: true } })
      onFinished()
    } catch (e) { setSubmitErr((e as Error).message); setSubmitting(false) }
  }

  if (!ready) return <Spinner label="Restoring your answers…" />
  const st = STATUS_TEXT[status]
  const palette: Record<string, string> = {
    new: 'bg-white text-slate-600 border-slate-300', visited: 'bg-amber-50 text-amber-900 border-amber-300',
    answered: 'bg-emerald-600 text-white border-emerald-700', review: 'bg-indigo-700 text-white border-indigo-800',
  }
  return (
    <div className="flex h-full flex-col bg-white">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-slate-200 px-4 py-2">
        <h1 className="mr-auto truncate text-sm font-semibold">{paper.title}</h1>
        <span role="status" aria-live="polite" className="flex items-center gap-2 text-xs"><Badge t={st.tone}>{st.text}</Badge></span>
        <span className={`font-mono text-lg tabular-nums ${left !== null && left < 300 ? 'text-red-700' : ''}`} aria-label="Time remaining">{left === null ? '--:--:--' : hms(left)}</span>
        <Button onClick={() => setConfirm(true)}>Submit examination</Button>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav aria-label="Questions" className="w-44 shrink-0 overflow-y-auto border-r border-slate-200 p-3">
          <div className="grid grid-cols-4 gap-1.5">
            {qs.map((x, i) => <button key={x.assignment_id} onClick={() => (paper.allow_back_navigation || i >= idx) && setIdx(i)} disabled={!paper.allow_back_navigation && i < idx}
              aria-label={`Question ${i + 1}, ${state(i)}`} aria-current={i === idx} className={`h-8 rounded border text-sm font-medium ${palette[state(i)]} ${i === idx ? 'ring-2 ring-indigo-600 ring-offset-1' : ''} disabled:opacity-40`}>{i + 1}</button>)}
          </div>
          <dl className="mt-4 space-y-1 text-xs text-slate-600">
            <div className="flex justify-between"><dt>Answered</dt><dd>{counts.answered ?? 0}</dd></div>
            <div className="flex justify-between"><dt>Marked for review</dt><dd>{counts.review ?? 0}</dd></div>
            <div className="flex justify-between"><dt>Visited, unanswered</dt><dd>{counts.visited ?? 0}</dd></div>
            <div className="flex justify-between"><dt>Not visited</dt><dd>{counts.new ?? 0}</dd></div>
          </dl>
        </nav>
        <main className="min-w-0 flex-1 overflow-y-auto">
          <QuestionView key={q.assignment_id} q={q} n={idx + 1} total={qs.length} sync={sync} enrollmentId={enrollmentId}
            marked={sync.flags(q.assignment_id).marked} onMark={() => void sync.setFlags(q.assignment_id, { marked: !sync.flags(q.assignment_id).marked })}
            onPrev={() => setIdx(i => Math.max(0, i - 1))} onNext={() => setIdx(i => Math.min(qs.length - 1, i + 1))} canBack={paper.allow_back_navigation && idx > 0} canNext={idx < qs.length - 1} />
        </main>
      </div>
      {paused && <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/80 p-6 text-center text-white" role="alertdialog" aria-label="Paused"><div><p className="text-xl font-semibold">Examination paused</p><p className="mt-2 text-sm text-slate-200">The invigilator has paused this session. Your timer is stopped and your work is saved. Please wait.</p></div></div>}
      {confirm && <Modal title="Submit examination?" onClose={() => !submitting && setConfirm(false)}>
        <div className="space-y-3 text-sm">
          <p>You answered <b>{counts.answered ?? 0}</b> of <b>{qs.length}</b> questions.{(counts.review ?? 0) > 0 && <> <b>{counts.review}</b> are marked for review.</>}</p>
          {qs.length - (counts.answered ?? 0) > 0 && <Notice kind="info" items={`${qs.length - (counts.answered ?? 0)} question(s) are unanswered.`} />}
          <p className="text-slate-600">You cannot change your answers after submitting. For coding questions, your latest saved code is the one that is marked.</p>
          <Notice items={submitErr} />
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(false)} disabled={submitting}>Keep working</Button><Button onClick={submit} disabled={submitting}>{submitting ? 'Submitting…' : 'Yes, submit'}</Button></div>
        </div>
      </Modal>}
    </div>
  )
}

function QuestionView({ q, n, total, sync, enrollmentId, marked, onMark, onPrev, onNext, canBack, canNext }: { q: Q; n: number; total: number; sync: AnswerSync; enrollmentId: string; marked: boolean; onMark: () => void; onPrev: () => void; onNext: () => void; canBack: boolean; canNext: boolean }) {
  const [, rerender] = useState(0)
  const ans = (sync.getAnswer(q.assignment_id) ?? {}) as Json
  const save = (a: Json) => { void sync.setAnswer(q.assignment_id, a); rerender(x => x + 1) }
  return (
    <div className="mx-auto flex h-full max-w-5xl flex-col p-5">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <h2 className="text-base font-semibold">Question {n} <span className="font-normal text-slate-500">of {total}</span></h2>
        <span className="text-sm text-slate-600">{q.marks} {q.marks === 1 ? 'mark' : 'marks'}</span>
      </div>
      <p className="text-lg font-medium leading-snug">{q.title}</p>
      {q.description && q.description !== q.title && <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{q.description}</p>}
      <div className="mt-5 min-h-0 flex-1">
        {q.qtype === 'mcq' && <fieldset><legend className="sr-only">Choose one</legend><div className="space-y-2">{q.options.map((o: Json) => (
          <label key={o.id} className={`flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5 text-sm ${ans.selected?.[0] === o.id ? 'border-indigo-600 bg-indigo-50' : 'border-slate-300 hover:bg-slate-50'}`}>
            <input type="radio" name={q.assignment_id} className="mt-0.5" checked={ans.selected?.[0] === o.id} onChange={() => save({ selected: [o.id] })} /><span>{o.text}</span></label>))}</div></fieldset>}
        {q.qtype === 'multi_select' && <fieldset><legend className="mb-2 text-sm text-slate-600">Select all that apply</legend><div className="space-y-2">{q.options.map((o: Json) => {
          const sel: string[] = ans.selected ?? []
          return <label key={o.id} className={`flex cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5 text-sm ${sel.includes(o.id) ? 'border-indigo-600 bg-indigo-50' : 'border-slate-300 hover:bg-slate-50'}`}>
            <input type="checkbox" className="mt-0.5" checked={sel.includes(o.id)} onChange={() => save({ selected: sel.includes(o.id) ? sel.filter(x => x !== o.id) : [...sel, o.id] })} /><span>{o.text}</span></label>
        })}</div></fieldset>}
        {q.qtype === 'short_answer' && <Textarea aria-label="Your answer" rows={6} value={ans.text ?? ''} onChange={e => save({ text: e.target.value })} placeholder="Type your answer" />}
        {q.qtype === 'coding' && <CodingPane q={q} ans={ans} save={save} enrollmentId={enrollmentId} />}
      </div>
      <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
        <Button variant="secondary" onClick={onPrev} disabled={!canBack}>← Previous</Button>
        <Button variant={marked ? 'primary' : 'secondary'} onClick={onMark} aria-pressed={marked}>{marked ? '★ Marked for review' : '☆ Mark for review'}</Button>
        <Button variant="secondary" onClick={onNext} disabled={!canNext}>Next →</Button>
      </div>
    </div>
  )
}

function CodingPane({ q, ans, save, enrollmentId }: { q: Q; ans: Json; save: (a: Json) => void; enrollmentId: string }) {
  const langs: string[] = q.languages
  const language: string = ans.language && langs.includes(ans.language) ? ans.language : langs[0]
  const code: string = ans.code ?? q.starter_code?.[language] ?? STARTER[language] ?? ''
  const [stdin, setStdin] = useState(q.sample_cases?.[0]?.stdin ?? '')
  const [out, setOut] = useState<Json>(null)
  const [busy, setBusy] = useState<null | 'run' | 'submit'>(null)
  const [err, setErr] = useState<string | null>(null)
  const [history, setHistory] = useState<Json[]>([])
  useEffect(() => { void api<Json[]>(`/student/exams/${enrollmentId}/code/submissions?assignment_id=${q.assignment_id}`).then(setHistory).catch(() => {}) }, [enrollmentId, q.assignment_id])
  const run = async (kind: 'run' | 'submit') => {
    setBusy(kind); setErr(null); setOut(null)
    try {
      save({ code, language })
      let sub = await api<Json>(`/student/exams/${enrollmentId}/code/${kind}`, { body: { assignment_id: q.assignment_id, language, source: code, stdin } })
      for (let i = 0; i < 120 && (sub.status === 'queued' || sub.status === 'running'); i++) {
        await new Promise(r => setTimeout(r, 700))
        sub = await api<Json>(`/student/exams/${enrollmentId}/code/submissions/${sub.id}`)
      }
      setOut(sub)
      setHistory(await api<Json[]>(`/student/exams/${enrollmentId}/code/submissions?assignment_id=${q.assignment_id}`))
    } catch (e) { setErr(e instanceof ApiError && e.status === 503 ? 'Code execution is busy right now. Your code is saved — try again in a moment.' : (e as Error).message) }
    setBusy(null)
  }
  return (
    <div className="grid h-full min-h-[22rem] grid-rows-[auto_minmax(14rem,1fr)_auto] gap-2">
      <div className="flex items-center gap-2">
        <label className="text-sm text-slate-600" htmlFor="lang">Language</label>
        <Select id="lang" className="w-36" value={language} onChange={e => save({ code: STARTER[e.target.value] ?? '', language: e.target.value })}>{langs.map(l => <option key={l} value={l}>{LANG_NAME[l]}</option>)}</Select>
        <span className="ml-auto text-xs text-slate-500">{language === 'java' ? 'Public class must be named Main. ' : ''}Input via stdin, output via stdout.</span>
      </div>
      <div className="min-h-0 overflow-hidden rounded-md border border-slate-300" aria-label="Code editor">
        <CodeMirror value={code} height="100%" style={{ height: '100%' }} extensions={[LANG_EXT[language as keyof typeof LANG_EXT]]} onChange={v => save({ code: v, language })} basicSetup={{ lineNumbers: true, autocompletion: true, foldGutter: false }} />
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <label htmlFor="stdin" className="text-xs font-medium text-slate-600">Custom input (stdin)</label>
          <Textarea id="stdin" rows={3} className="font-mono" value={stdin} onChange={e => setStdin(e.target.value)} />
          <div className="mt-2 flex gap-2"><Button variant="secondary" disabled={!!busy} onClick={() => run('run')}>{busy === 'run' ? 'Running…' : '▶ Run'}</Button><Button disabled={!!busy} onClick={() => run('submit')}>{busy === 'submit' ? 'Evaluating…' : 'Submit solution'}</Button></div>
          <Notice items={err} />
        </div>
        <div className="min-h-24 rounded-md border border-slate-200 bg-slate-50 p-3 font-mono text-xs" aria-live="polite" aria-label="Output">
          {!out && !busy && <span className="font-sans text-slate-500">Run your program to see output. “Submit solution” grades it against hidden tests.</span>}
          {busy && <span className="font-sans text-slate-500">Waiting for the execution service…</span>}
          {out?.status === 'error' && <span className="font-sans text-red-800">{out.message ?? 'Execution failed.'} Your code is saved.</span>}
          {out?.status === 'done' && out.compile_ok === false && <><p className="font-sans font-semibold text-red-800">Compilation failed</p><pre className="whitespace-pre-wrap">{out.compile_output}</pre></>}
          {out?.status === 'done' && out.compile_ok !== false && out.kind === 'run' && <>
            {out.stdout !== null && out.stdout !== undefined && <><p className="font-sans font-semibold">Output</p><pre className="whitespace-pre-wrap">{out.stdout}</pre></>}
            {out.stderr && <pre className="whitespace-pre-wrap text-red-800">{out.stderr}</pre>}
            {(out.sample_results ?? []).map((r: Json) => <p key={r.index} className="mt-1 font-sans">Sample {r.index}: <b className={r.verdict === 'passed' ? 'text-emerald-700' : 'text-red-700'}>{r.verdict.replace(/_/g, ' ')}</b></p>)}</>}
          {out?.status === 'done' && out.compile_ok !== false && out.kind === 'submit' && <>
            <p className="font-sans text-sm"><b>{out.passed}</b> of <b>{out.total}</b> tests passed</p>
            <div className="mt-1 flex flex-wrap gap-1 font-sans">{(out.case_verdicts ?? []).map((c: Json) => <Badge key={c.index} t={c.verdict === 'passed' ? 'green' : 'red'}>#{c.index} {c.verdict.replace(/_/g, ' ')}</Badge>)}</div>
            <p className="mt-2 font-sans text-slate-600">Hidden test details are not shown. You can improve and submit again; the latest saved code is marked.</p></>}
        </div>
      </div>
      {history.length > 0 && <details className="text-xs text-slate-600"><summary className="cursor-pointer">Submission history ({history.length})</summary>
        <ul className="mt-1 space-y-0.5">{history.map(h => <li key={h.id}>{new Date(h.created_at).toLocaleTimeString()} — {h.kind} · {LANG_NAME[h.language]} · {h.status === 'done' ? (h.kind === 'submit' ? `${h.passed}/${h.total} passed` : 'ran') : h.status}</li>)}</ul></details>}
    </div>
  )
}
