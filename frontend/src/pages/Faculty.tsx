import { useCallback, useEffect, useState } from 'react'
import { api, fmt, problems, type Json } from '../api'
import QuestionForm from '../components/QuestionForm'
import { Badge, Button, Card, Empty, Field, Input, Modal, Notice, Select, Spinner, Table, Textarea } from '../components/ui'

const useSubjects = () => { const [s, set] = useState<Json[]>([]); useEffect(() => { void api<Json[]>('/admin/subjects').then(set) }, []); return s }
const tone = (s: string) => s === 'approved' ? 'green' : s === 'rejected' ? 'red' : 'amber'

export function QuestionBank() {
  const subjects = useSubjects()
  const [items, setItems] = useState<Json[] | null>(null)
  const [filter, setFilter] = useState({ status: '', qtype: '' })
  const [edit, setEdit] = useState<Json | 'new' | null>(null)
  const [err, setErr] = useState<string[]>([])
  const load = useCallback(() => { const p = new URLSearchParams(Object.entries(filter).filter(([, v]) => v)); void api<Json>('/questions?' + p).then(r => setItems(r.items)) }, [filter])
  useEffect(load, [load])
  const review = async (id: string, action: string) => { setErr([]); try { await api(`/questions/${id}/review`, { body: { action } }); load() } catch (e) { setErr(problems(e)) } }
  const open = async (id: string) => setEdit(await api(`/questions/${id}`))
  return <div className="mx-auto max-w-6xl space-y-4 p-6">
    <div className="flex items-center justify-between"><h1 className="text-xl font-semibold">Question bank</h1><Button onClick={() => setEdit('new')} disabled={!subjects.length}>New question</Button></div>
    {!subjects.length && <Notice kind="info" items="No subjects exist yet. Ask an administrator to create subjects first." />}
    <div className="flex gap-3"><Select className="w-40" aria-label="Status" value={filter.status} onChange={e => setFilter(f => ({ ...f, status: e.target.value }))}><option value="">All statuses</option><option>draft</option><option>approved</option><option>rejected</option></Select>
      <Select className="w-44" aria-label="Type" value={filter.qtype} onChange={e => setFilter(f => ({ ...f, qtype: e.target.value }))}><option value="">All types</option><option value="mcq">MCQ</option><option value="multi_select">Multi-select</option><option value="short_answer">Short answer</option><option value="coding">Coding</option></Select></div>
    <Notice items={err} />
    <Card>{!items ? <Spinner /> : items.length === 0 ? <Empty>No questions match. Create one, or upload a paper in “AI builder”.</Empty> :
      <Table head={['Question', 'Type', 'Topic', 'Marks', 'Level', 'Status', '']}>{items.map(q => <tr key={q.id}>
        <td className="max-w-md truncate font-medium">{q.title}{q.confidence !== null && q.confidence !== undefined && <span className="ml-2 text-xs text-slate-500">AI {Math.round(q.confidence * 100)}%</span>}</td>
        <td>{q.qtype.replace('_', ' ')}</td><td>{q.topic}</td><td>{q.marks}</td><td>{q.difficulty}</td><td><Badge t={tone(q.status)}>{q.status}</Badge></td>
        <td className="whitespace-nowrap text-right"><Button variant="ghost" onClick={() => open(q.id)}>Edit</Button>
          {q.status !== 'approved' ? <Button variant="ghost" onClick={() => review(q.id, 'approve')}>Approve</Button> : <Button variant="ghost" onClick={() => review(q.id, 'reopen')}>Unapprove</Button>}
          {q.status === 'draft' && <Button variant="ghost" onClick={() => review(q.id, 'reject')}>Reject</Button>}</td></tr>)}</Table>}</Card>
    {edit && <Modal wide title={edit === 'new' ? 'New question' : 'Edit question'} onClose={() => setEdit(null)}><QuestionForm q={edit === 'new' ? undefined : edit} subjects={subjects} onCancel={() => setEdit(null)} onSaved={() => { setEdit(null); load() }} /></Modal>}
  </div>
}

export function AiBuilder() {
  const subjects = useSubjects()
  const [status, setStatus] = useState<Json | null>(null)
  const [jobs, setJobs] = useState<Json[]>([])
  const [form, setForm] = useState({ subject_id: '', mode: 'reconstruct' })
  const [file, setFile] = useState<File | null>(null)
  const [err, setErr] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<Json | null>(null)
  const [drafts, setDrafts] = useState<Json[]>([])
  const [edit, setEdit] = useState<Json | null>(null)
  const loadJobs = useCallback(() => api<Json[]>('/documents/jobs').then(setJobs), [])
  useEffect(() => { void api<Json>('/documents/ai-status').then(setStatus); void loadJobs(); const t = setInterval(loadJobs, 3000); return () => clearInterval(t) }, [loadJobs])
  const loadDrafts = useCallback(async (job: Json) => setDrafts(await Promise.all(job.question_ids.map((id: string) => api<Json>(`/questions/${id}`)))), [])
  useEffect(() => { if (open) void loadDrafts(open) }, [open, loadDrafts])
  const upload = async () => {
    if (!file) return; setBusy(true); setErr([])
    const fd = new FormData(); fd.append('file', file); fd.append('subject_id', form.subject_id || subjects[0]?.id); fd.append('mode', form.mode)
    try { await api('/documents', { form: fd }); setFile(null); await loadJobs() } catch (e) { setErr(problems(e)) }
    setBusy(false)
  }
  const act = async (id: string, action: string) => { setErr([]); try { await api(`/questions/${id}/review`, { body: { action } }); if (open) await loadDrafts(open); await loadJobs() } catch (e) { setErr(problems(e)) } }
  return <div className="mx-auto max-w-5xl space-y-4 p-6">
    <h1 className="text-xl font-semibold">AI question builder</h1>
    {status && !status.llm_configured && <Notice kind="info" items={status.note} />}
    <Card title="Upload a paper or study material">
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Subject"><Select value={form.subject_id || subjects[0]?.id || ''} onChange={e => setForm(f => ({ ...f, subject_id: e.target.value }))}>{subjects.map(s => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}</Select></Field>
        <Field label="Workflow" hint={form.mode === 'reconstruct' ? 'Recover the questions that are in the document. Missing answer keys stay missing.' : 'Write NEW questions from study material. Requires an AI provider.'}><Select value={form.mode} onChange={e => setForm(f => ({ ...f, mode: e.target.value }))}><option value="reconstruct">Reconstruct existing questions</option><option value="generate" disabled={!status?.llm_configured}>Generate new questions</option></Select></Field>
        <Field label="File (PDF or DOCX, max 15 MB)"><input type="file" accept=".pdf,.docx" onChange={e => setFile(e.target.files?.[0] ?? null)} className="text-sm" /></Field></div>
      <div className="mt-3"><Notice items={err} /><Button className="mt-2" disabled={!file || busy} onClick={upload}>{busy ? 'Uploading…' : 'Upload and extract'}</Button></div>
    </Card>
    <Card title="Extraction jobs">{jobs.length === 0 ? <Empty>No uploads yet.</Empty> : <Table head={['File', 'Workflow', 'Status', 'Drafts', '']}>{jobs.map(j => <tr key={j.id}><td>{j.filename}</td><td>{j.mode}{j.provider ? ` · ${j.provider}` : ''}</td>
      <td><Badge t={j.status === 'done' ? 'green' : j.status === 'failed' ? 'red' : 'amber'}>{j.status}</Badge>{j.error && <p className="mt-1 max-w-xs text-xs text-red-800">{j.error}</p>}{j.warnings?.map((w: string) => <p key={w} className="mt-1 max-w-xs text-xs text-amber-900">{w}</p>)}</td>
      <td>{j.counts.draft} draft · {j.counts.approved} approved · {j.counts.rejected} rejected</td><td>{j.status === 'done' && <Button variant="secondary" onClick={() => setOpen(j)}>Review</Button>}</td></tr>)}</Table>}</Card>
    {open && <Modal wide title={`Review: ${open.filename}`} onClose={() => { setOpen(null); void loadJobs() }}>
      <p className="mb-3 text-sm text-slate-600">Nothing here is available to exams until you approve it. Check every answer key against the original paper.</p><Notice items={err} />
      <ul className="mt-2 space-y-3">{drafts.map(d => <li key={d.id} className="rounded-md border border-slate-200 p-3">
        <div className="flex items-start justify-between gap-3"><div><p className="font-medium">{d.title}</p><p className="text-xs text-slate-500">{d.qtype.replace('_', ' ')} · {d.marks} marks · confidence {Math.round((d.confidence ?? 0) * 100)}%</p></div><Badge t={tone(d.status)}>{d.status}</Badge></div>
        {d.options.length > 0 && <ul className="mt-2 space-y-0.5 text-sm">{d.options.map((o: Json) => <li key={o.id} className={o.is_correct ? 'font-medium text-emerald-800' : ''}>{o.is_correct ? '✓' : '○'} {o.text}</li>)}</ul>}
        {d.extraction_notes?.map((n: string) => <p key={n} className="mt-1 text-xs text-amber-900">⚠ {n}</p>)}
        <div className="mt-2 flex gap-2"><Button variant="secondary" onClick={() => setEdit(d)}>Edit</Button><Button onClick={() => act(d.id, 'approve')} disabled={d.status === 'approved'}>Approve</Button><Button variant="ghost" onClick={() => act(d.id, 'reject')} disabled={d.status === 'rejected'}>Reject</Button></div></li>)}</ul>
      {edit && <Modal wide title="Edit draft" onClose={() => setEdit(null)}><QuestionForm q={edit} subjects={subjects} onCancel={() => setEdit(null)} onSaved={() => { setEdit(null); if (open) void loadDrafts(open) }} /></Modal>}
    </Modal>}
  </div>
}

export function FacultyExams() {
  const subjects = useSubjects()
  const [exams, setExams] = useState<Json[] | null>(null)
  const [create, setCreate] = useState(false)
  const [err, setErr] = useState<string[]>([])
  const load = useCallback(() => api<Json[]>('/exams').then(setExams), [])
  useEffect(() => { void load() }, [load])
  const publish = async (id: string) => { setErr([]); try { await api(`/exams/${id}/publish`, { method: 'POST' }); await load() } catch (e) { setErr(problems(e)) } }
  return <div className="mx-auto max-w-5xl space-y-4 p-6">
    <div className="flex items-center justify-between"><h1 className="text-xl font-semibold">Examinations</h1><Button onClick={() => setCreate(true)}>New examination</Button></div>
    <Notice items={err} />
    <Card>{!exams ? <Spinner /> : exams.length === 0 ? <Empty>No examinations yet.</Empty> : <Table head={['Title', 'Status', 'Batches', 'Students', '']}>{exams.map(e => <tr key={e.id}><td className="font-medium">{e.title}</td><td><Badge t={e.status === 'published' ? 'green' : 'amber'}>{e.status}</Badge></td>
      <td>{e.batches.map((b: Json) => <div key={b.id} className="text-xs">{b.name}: {fmt(b.start_at)} <Badge t="slate">{b.effective_status}</Badge></div>)}{e.batches.length === 0 && <span className="text-xs text-slate-500">Awaiting admin scheduling</span>}</td>
      <td>{e.batches.reduce((a: number, b: Json) => a + b.students, 0)}</td><td>{e.status === 'draft' && <Button variant="secondary" onClick={() => publish(e.id)}>Publish</Button>}</td></tr>)}</Table>}</Card>
    {create && <Modal wide title="New examination" onClose={() => setCreate(false)}><ExamForm subjects={subjects} onDone={() => { setCreate(false); void load() }} /></Modal>}
  </div>
}

function ExamForm({ subjects, onDone }: { subjects: Json[]; onDone: () => void }) {
  const [f, setF] = useState({ title: '', subject_id: subjects[0]?.id ?? '', semester_number: 3, duration_minutes: 90, late_entry_minutes: 10, grace_minutes: 0, instructions: '', shuffle_questions: true, shuffle_options: true, allow_back_navigation: true, track_focus_events: false })
  const [qs, setQs] = useState<Json[]>([])
  const [pools, setPools] = useState<{ name: string; pick_count: number; ids: string[] }[]>([{ name: 'Section A', pick_count: 1, ids: [] }])
  const [err, setErr] = useState<string[]>([])
  useEffect(() => { if (f.subject_id) void api<Json>(`/questions?subject_id=${f.subject_id}&status=approved&limit=500`).then(r => setQs(r.items)) }, [f.subject_id])
  const total = pools.reduce((a, p) => { const m = qs.find(q => p.ids.includes(q.id)); return a + p.pick_count * (m?.marks ?? 0) }, 0)
  const submit = async () => {
    setErr([])
    try { await api('/exams', { body: { ...f, pools: pools.map(p => ({ name: p.name, pick_count: p.pick_count, question_ids: p.ids })) } }); onDone() } catch (e) { setErr(problems(e)) }
  }
  return <div className="space-y-4">
    <Field label="Title"><Input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} /></Field>
    <div className="grid grid-cols-4 gap-3"><Field label="Subject"><Select value={f.subject_id} onChange={e => setF({ ...f, subject_id: e.target.value })}>{subjects.map(s => <option key={s.id} value={s.id}>{s.code}</option>)}</Select></Field>
      <Field label="Semester"><Input type="number" min={1} max={12} value={f.semester_number} onChange={e => setF({ ...f, semester_number: +e.target.value })} /></Field>
      <Field label="Duration (min)"><Input type="number" value={f.duration_minutes} onChange={e => setF({ ...f, duration_minutes: +e.target.value })} /></Field>
      <Field label="Late entry (min)"><Input type="number" value={f.late_entry_minutes} onChange={e => setF({ ...f, late_entry_minutes: +e.target.value })} /></Field></div>
    <Field label="Instructions for students"><Textarea rows={3} value={f.instructions} onChange={e => setF({ ...f, instructions: e.target.value })} /></Field>
    <div className="flex flex-wrap gap-5 text-sm">{([['shuffle_questions', 'Shuffle question order'], ['shuffle_options', 'Shuffle option order'], ['allow_back_navigation', 'Allow going back'], ['track_focus_events', 'Record tab-switch events (disclosed to students)']] as const).map(([k, l]) => <label key={k} className="flex items-center gap-1.5"><input type="checkbox" checked={f[k]} onChange={e => setF({ ...f, [k]: e.target.checked })} />{l}</label>)}</div>
    <div><div className="mb-1 flex items-center justify-between"><h3 className="text-sm font-semibold">Question pools <span className="font-normal text-slate-500">— each student gets “pick” questions from every pool. Use equal marks within a pool.</span></h3><Button variant="ghost" onClick={() => setPools(p => [...p, { name: `Section ${String.fromCharCode(65 + p.length)}`, pick_count: 1, ids: [] }])}>+ Pool</Button></div>
      {qs.length === 0 && <Notice kind="info" items="No approved questions for this subject yet." />}
      <div className="space-y-3">{pools.map((p, i) => <div key={i} className="rounded-md border border-slate-200 p-3"><div className="flex gap-3"><Input value={p.name} onChange={e => setPools(x => x.map((y, j) => j === i ? { ...y, name: e.target.value } : y))} /><div className="flex w-40 items-center gap-2 text-sm">Pick<Input type="number" min={1} value={p.pick_count} onChange={e => setPools(x => x.map((y, j) => j === i ? { ...y, pick_count: +e.target.value } : y))} /></div>{pools.length > 1 && <Button variant="ghost" onClick={() => setPools(x => x.filter((_, j) => j !== i))}>Remove</Button>}</div>
        <div className="mt-2 max-h-40 space-y-1 overflow-y-auto text-sm">{qs.map(q => <label key={q.id} className="flex items-center gap-2"><input type="checkbox" checked={p.ids.includes(q.id)} onChange={e => setPools(x => x.map((y, j) => j === i ? { ...y, ids: e.target.checked ? [...y.ids, q.id] : y.ids.filter(z => z !== q.id) } : y))} /><span className="truncate">{q.title}</span><span className="ml-auto shrink-0 text-xs text-slate-500">{q.qtype} · {q.difficulty} · {q.marks}m</span></label>)}</div></div>)}</div>
      <p className="mt-2 text-sm text-slate-600">Total marks per student (approx.): <b>{total}</b></p></div>
    <Notice items={err} /><div className="flex justify-end"><Button onClick={submit} disabled={!f.title || pools.some(p => !p.ids.length)}>Create (draft)</Button></div>
  </div>
}

export function Results() {
  const [exams, setExams] = useState<Json[]>([])
  const [sel, setSel] = useState('')
  const [res, setRes] = useState<Json | null>(null)
  const [review, setReview] = useState<Json | null>(null)
  const [err, setErr] = useState<string[]>([])
  useEffect(() => { void api<Json[]>('/exams').then(e => { setExams(e); if (e[0]) setSel(e[0].id) }) }, [])
  const load = useCallback(() => { if (sel) void api<Json>(`/exams/${sel}/results`).then(setRes) }, [sel])
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t) }, [load])
  const exportCsv = async () => { const r = await api<Response>(`/exams/${sel}/results.csv`, { raw: true }); const b = await r.blob(); const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = 'results.csv'; a.click() }
  const release = async (v: boolean) => { await api(`/exams/${sel}/release-results?release=${v}`, { method: 'POST' }); load() }
  return <div className="mx-auto max-w-5xl space-y-4 p-6">
    <div className="flex flex-wrap items-center justify-between gap-3"><h1 className="text-xl font-semibold">Results</h1>
      <div className="flex gap-2"><Select className="w-64" aria-label="Examination" value={sel} onChange={e => setSel(e.target.value)}>{exams.map(e => <option key={e.id} value={e.id}>{e.title}</option>)}</Select>
        <Button variant="secondary" onClick={exportCsv} disabled={!sel}>Export CSV</Button><Button variant="secondary" onClick={() => release(!res?.released)} disabled={!sel}>{res?.released ? 'Withdraw results' : 'Release to students'}</Button></div></div>
    <Notice items={err} />
    <Card>{!res ? <Spinner /> : res.items.length === 0 ? <Empty>No students enrolled.</Empty> : <Table head={['USN', 'Name', 'Status', 'Auto', 'Final', 'Max', '']}>{res.items.map((r: Json) => <tr key={r.enrollment_id}>
      <td className="font-mono">{r.usn}</td><td>{r.name}</td><td><Badge t={r.status === 'submitted' ? 'green' : r.status === 'expired' ? 'amber' : 'slate'}>{r.status}</Badge>{r.pending && <span className="ml-2 text-xs text-amber-800">grading…</span>}</td>
      <td>{r.auto_total ?? '—'}</td><td className="font-medium">{r.final_total ?? '—'}{r.final_total !== r.auto_total && r.final_total !== null && <span className="ml-1 text-xs text-indigo-800">edited</span>}</td><td>{r.max_total ?? '—'}</td>
      <td><Button variant="ghost" onClick={async () => { try { setReview({ id: r.enrollment_id, ...(await api<Json>(`/enrollments/${r.enrollment_id}/review`)) }) } catch (e) { setErr(problems(e)) } }}>Review</Button></td></tr>)}</Table>}</Card>
    {review && <ReviewModal data={review} onClose={() => { setReview(null); load() }} />}
  </div>
}

function ReviewModal({ data, onClose }: { data: Json; onClose: () => void }) {
  const [d, setD] = useState<Json>(data)
  const [marks, setMarks] = useState<Record<string, string>>({})
  const [reason, setReason] = useState<Record<string, string>>({})
  const [err, setErr] = useState<string[]>([])
  const override = async (a: Json) => {
    setErr([])
    try { await api(`/assignments/${a.assignment_id}/override`, { body: { new_marks: +marks[a.assignment_id], reason: reason[a.assignment_id] ?? '' } }); setD({ id: data.id, ...(await api<Json>(`/enrollments/${data.id}/review`)) }) } catch (e) { setErr(problems(e)) }
  }
  return <Modal wide title={`${d.student.usn} — ${d.student.name}`} onClose={onClose}>
    <p className="mb-3 text-xs text-slate-500">Paper seed (for audit reproduction): <span className="font-mono">{d.seed}</span></p><Notice items={err} />
    <div className="space-y-4">{d.questions.map((q: Json) => <div key={q.assignment_id} className="rounded-md border border-slate-200 p-3">
      <div className="flex justify-between gap-3"><p className="font-medium">{q.position}. {q.title}</p><p className="text-sm tabular-nums">auto {q.auto_marks ?? '…'} · <b>final {q.final_marks ?? '…'}</b> / {q.max}</p></div>
      {q.needs_review && <p className="mt-1 text-xs text-amber-900">⚠ Needs manual marking: {q.detail?.rule}</p>}
      {q.answer?.text !== undefined && <p className="mt-2 whitespace-pre-wrap rounded bg-slate-50 p-2 text-sm">{q.answer.text || <i>blank</i>}</p>}
      {q.answer?.code !== undefined && <pre className="mt-2 max-h-64 overflow-auto rounded bg-slate-900 p-3 text-xs text-slate-100">{q.answer.code}</pre>}
      {q.submissions.length > 0 && <p className="mt-1 text-xs text-slate-600">{q.submissions.length} submissions; last graded: {q.submissions.filter((s: Json) => s.kind === 'submit').slice(-1).map((s: Json) => `${s.passed}/${s.total} tests`)[0] ?? 'none'}</p>}
      {q.overrides.map((o: Json, i: number) => <p key={i} className="mt-1 text-xs text-indigo-900">Override {o.previous} → {o.new}: “{o.reason}” ({fmt(o.at)})</p>)}
      {q.auto_marks !== null && <div className="mt-2 flex items-end gap-2"><Field label="New marks"><Input className="w-24" type="number" min={0} max={q.max} step={0.5} value={marks[q.assignment_id] ?? ''} onChange={e => setMarks(m => ({ ...m, [q.assignment_id]: e.target.value }))} /></Field>
        <div className="flex-1"><Field label="Reason (required, recorded in audit log)"><Input value={reason[q.assignment_id] ?? ''} onChange={e => setReason(m => ({ ...m, [q.assignment_id]: e.target.value }))} /></Field></div>
        <Button variant="secondary" onClick={() => override(q)} disabled={!marks[q.assignment_id] || (reason[q.assignment_id] ?? '').length < 5}>Override</Button></div>}
    </div>)}</div></Modal>
}
