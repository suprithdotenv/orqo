import { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmt, problems, type Json } from '../api'
import { Badge, Button, Card, Empty, Field, Input, Modal, Notice, Select, Spinner, Table } from '../components/ui'

const isoLocal = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
const toISO = (local: string) => new Date(local).toISOString()

/** Live monitoring over Server-Sent Events (fetch stream so the Authorization header can be sent); polls if the stream breaks. */
function useMonitor() {
  const [snap, setSnap] = useState<Json | null>(null)
  const [live, setLive] = useState(false)
  useEffect(() => {
    let stop = false; let poll: ReturnType<typeof setInterval> | null = null
    const ctrl = new AbortController()
    const startPoll = () => { if (!poll) poll = setInterval(() => api<Json>('/monitor/overview').then(setSnap).catch(() => {}), 4000) }
    ;(async () => {
      try {
        const res = await api<Response>('/monitor/stream', { raw: true })
        if (!res.ok || !res.body) throw new Error('no stream')
        setLive(true)
        const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ''
        while (!stop) {
          const { done, value } = await reader.read(); if (done) break
          buf += dec.decode(value, { stream: true })
          let i; while ((i = buf.indexOf('\n\n')) >= 0) { const chunk = buf.slice(0, i); buf = buf.slice(i + 2); if (chunk.startsWith('data: ')) setSnap(JSON.parse(chunk.slice(6))) }
        }
      } catch { /* fall through to polling */ }
      setLive(false); if (!stop) { void api<Json>('/monitor/overview').then(setSnap).catch(() => {}); startPoll() }
    })()
    return () => { stop = true; ctrl.abort(); if (poll) clearInterval(poll) }
  }, [])
  return { snap, live }
}

export function AdminHome() {
  const { snap, live } = useMonitor()
  const [detail, setDetail] = useState<Json | null>(null)
  const [err, setErr] = useState<string[]>([])
  const act = async (id: string, a: string) => { setErr([]); try { await api(`/batches/${id}/${a}`, { method: 'POST' }) } catch (e) { setErr(problems(e)) } }
  const tone = (s: string) => s === 'active' ? 'green' : s === 'paused' ? 'amber' : 'slate'
  return <div className="mx-auto max-w-6xl space-y-4 p-6">
    <div className="flex items-center justify-between"><h1 className="text-xl font-semibold">Live examinations</h1><span className="text-xs text-slate-500">{live ? '● live' : '○ polling'}</span></div>
    <Notice items={err} />
    {!snap ? <Spinner /> : <>
      <div className="grid gap-3 sm:grid-cols-3">
        <Card><p className="text-xs text-slate-500">Code execution queue</p><p className="text-2xl font-semibold tabular-nums">{snap.execution_queue.queued}<span className="ml-2 text-sm font-normal text-slate-500">waiting</span> · {snap.execution_queue.running}<span className="ml-1 text-sm font-normal text-slate-500">running</span></p></Card>
        <Card><p className="text-xs text-slate-500">Students connected now</p><p className="text-2xl font-semibold tabular-nums">{snap.batches.reduce((a: number, b: Json) => a + b.connected, 0)}</p></Card>
        <Card><p className="text-xs text-slate-500">Disconnected (in progress)</p><p className="text-2xl font-semibold tabular-nums text-amber-800">{snap.batches.reduce((a: number, b: Json) => a + b.disconnected, 0)}</p></Card></div>
      <Card title="Batches">{snap.batches.length === 0 ? <Empty>No scheduled or active batches.</Empty> :
        <Table head={['Examination', 'Batch', 'Status', 'Window', 'Not started', 'Connected', 'Disconnected', 'Submitted', '']}>{snap.batches.map((b: Json) => <tr key={b.batch_id}>
          <td className="font-medium">{b.title}</td><td>{b.batch}</td><td><Badge t={tone(b.status)}>{b.status}</Badge></td><td className="whitespace-nowrap text-xs">{fmt(b.start_at)}</td>
          <td>{b.not_started}</td><td>{b.connected}</td><td className={b.disconnected ? 'font-medium text-amber-800' : ''}>{b.disconnected}</td><td>{b.submitted + b.expired}/{b.total}</td>
          <td className="whitespace-nowrap text-right"><Button variant="ghost" onClick={() => setDetail(b)}>Students</Button>
            {b.status === 'scheduled' && <Button variant="ghost" onClick={() => act(b.batch_id, 'start')}>Start now</Button>}
            {b.status === 'active' && <Button variant="ghost" onClick={() => act(b.batch_id, 'pause')}>Pause</Button>}
            {b.status === 'paused' && <Button variant="ghost" onClick={() => act(b.batch_id, 'resume')}>Resume</Button>}
            {(b.status === 'active' || b.status === 'paused') && <Button variant="ghost" className="text-red-700" onClick={() => confirm('Terminate this batch? Every student who has started will be finalised immediately.') && act(b.batch_id, 'terminate')}>Terminate</Button>}</td></tr>)}</Table>}</Card>
      <Card title="Recent administrative actions">{snap.recent_actions.length === 0 ? <Empty>Nothing yet.</Empty> : <ul className="divide-y divide-slate-100 text-sm">{snap.recent_actions.map((a: Json, i: number) => <li key={i} className="flex justify-between py-1.5"><span>{a.action.replace(/_/g, ' ')} <span className="text-slate-500">· {a.entity_type}</span></span><span className="text-xs text-slate-500">{fmt(a.at)}</span></li>)}</ul>}</Card></>}
    {detail && <StudentsModal batch={detail} onClose={() => setDetail(null)} />}
  </div>
}

function StudentsModal({ batch, onClose }: { batch: Json; onClose: () => void }) {
  const [rows, setRows] = useState<Json[] | null>(null)
  const [ext, setExt] = useState<Json | null>(null)
  const [min, setMin] = useState(10); const [reason, setReason] = useState('')
  const [err, setErr] = useState<string[]>([])
  const load = useCallback(() => api<Json[]>(`/monitor/exams/${batch.exam_id}/students`).then(r => setRows(r.filter(x => x.batch === batch.batch))), [batch])
  useEffect(() => { void load(); const t = setInterval(load, 4000); return () => clearInterval(t) }, [load])
  const extend = async () => { setErr([]); try { await api(`/enrollments/${ext!.enrollment_id}/extend`, { body: { seconds: min * 60, reason } }); setExt(null); setReason(''); void load() } catch (e) { setErr(problems(e)) } }
  return <Modal wide title={`${batch.title} — ${batch.batch}`} onClose={onClose}>
    {!rows ? <Spinner /> : <Table head={['USN', 'Name', 'State', 'Link', 'Extra time', '']}>{rows.map(r => <tr key={r.enrollment_id}><td className="font-mono">{r.usn}</td><td>{r.name}</td><td>{r.state.replace('_', ' ')}</td>
      <td>{r.status === 'started' ? (r.connected ? <Badge t="green">connected</Badge> : <Badge t="red">disconnected</Badge>) : '—'}</td><td>{r.extra_time_seconds ? `+${r.extra_time_seconds / 60} min` : ''}</td>
      <td>{(r.status === 'started' || r.status === 'assigned') && <Button variant="ghost" onClick={() => setExt(r)}>Add time</Button>}</td></tr>)}</Table>}
    {ext && <Modal title={`Add time — ${ext.usn}`} onClose={() => setExt(null)}><div className="space-y-3"><Field label="Minutes"><Input type="number" min={1} max={180} value={min} onChange={e => setMin(+e.target.value)} /></Field><Field label="Reason (recorded in the audit log)"><Input value={reason} onChange={e => setReason(e.target.value)} /></Field><Notice items={err} /><div className="flex justify-end"><Button onClick={extend} disabled={reason.length < 3}>Grant time</Button></div></div></Modal>}
  </Modal>
}

export function Setup() {
  const [depts, setDepts] = useState<Json[]>([]); const [subs, setSubs] = useState<Json[]>([]); const [labs, setLabs] = useState<Json[]>([]); const [fac, setFac] = useState<Json[]>([])
  const [err, setErr] = useState<string[]>([]); const [note, setNote] = useState<string | null>(null)
  const load = useCallback(async () => { setDepts(await api('/admin/departments')); setSubs(await api('/admin/subjects')); setLabs(await api('/admin/laboratories')); setFac(await api('/admin/faculty')) }, [])
  useEffect(() => { void load() }, [load])
  const [d, setD] = useState({ code: '', name: '' }); const [s, setS] = useState({ department_id: '', code: '', name: '', semester_number: 3 })
  const [l, setL] = useState({ name: '', capacity: 100 }); const [f, setF] = useState({ email: '', full_name: '', department_id: '' })
  const run = async (fn: () => Promise<unknown>, after?: () => void) => { setErr([]); setNote(null); try { await fn(); after?.(); await load() } catch (e) { setErr(problems(e)) } }
  return <div className="mx-auto max-w-5xl space-y-4 p-6"><h1 className="text-xl font-semibold">Institution setup</h1><Notice items={err} /><Notice kind="ok" items={note} />
    <div className="grid gap-4 md:grid-cols-2">
      <Card title="Departments"><ul className="mb-3 text-sm">{depts.map(x => <li key={x.id}>{x.code} — {x.name}</li>)}{!depts.length && <li className="text-slate-500">None yet</li>}</ul>
        <div className="flex gap-2"><Input placeholder="Code (CSE)" value={d.code} onChange={e => setD({ ...d, code: e.target.value })} className="w-28" /><Input placeholder="Name" value={d.name} onChange={e => setD({ ...d, name: e.target.value })} /><Button onClick={() => run(() => api('/admin/departments', { body: d }), () => setD({ code: '', name: '' }))} disabled={!d.code || !d.name}>Add</Button></div></Card>
      <Card title="Laboratories"><ul className="mb-3 text-sm">{labs.map(x => <li key={x.id}>{x.name} — {x.capacity} computers</li>)}{!labs.length && <li className="text-slate-500">None yet</li>}</ul>
        <div className="flex gap-2"><Input placeholder="Name" value={l.name} onChange={e => setL({ ...l, name: e.target.value })} /><Input type="number" min={1} className="w-24" aria-label="Capacity" value={l.capacity} onChange={e => setL({ ...l, capacity: +e.target.value })} /><Button onClick={() => run(() => api('/admin/laboratories', { body: l }), () => setL({ name: '', capacity: 100 }))} disabled={!l.name}>Add</Button></div></Card>
      <Card title="Subjects"><ul className="mb-3 max-h-40 overflow-y-auto text-sm">{subs.map(x => <li key={x.id}>{x.code} — {x.name}</li>)}{!subs.length && <li className="text-slate-500">None yet</li>}</ul>
        <div className="grid grid-cols-2 gap-2"><Select aria-label="Department" value={s.department_id} onChange={e => setS({ ...s, department_id: e.target.value })}><option value="">Department…</option>{depts.map(x => <option key={x.id} value={x.id}>{x.code}</option>)}</Select><Input placeholder="Code" value={s.code} onChange={e => setS({ ...s, code: e.target.value })} /><Input placeholder="Name" value={s.name} onChange={e => setS({ ...s, name: e.target.value })} /><Button onClick={() => run(() => api('/admin/subjects', { body: s }), () => setS({ ...s, code: '', name: '' }))} disabled={!s.department_id || !s.code || !s.name}>Add subject</Button></div></Card>
      <Card title="Faculty accounts"><ul className="mb-3 max-h-40 overflow-y-auto text-sm">{fac.map(x => <li key={x.id}>{x.full_name} <span className="text-slate-500">{x.email}</span></li>)}{!fac.length && <li className="text-slate-500">None yet</li>}</ul>
        <div className="grid grid-cols-2 gap-2"><Input placeholder="Full name" value={f.full_name} onChange={e => setF({ ...f, full_name: e.target.value })} /><Input type="email" placeholder="Email" value={f.email} onChange={e => setF({ ...f, email: e.target.value })} /><Select aria-label="Faculty department" value={f.department_id} onChange={e => setF({ ...f, department_id: e.target.value })}><option value="">Department…</option>{depts.map(x => <option key={x.id} value={x.id}>{x.code}</option>)}</Select>
          <Button onClick={() => run(async () => { const r = await api<Json>('/admin/faculty', { body: f }); setNote(`Created ${r.email}. Temporary password (shown once): ${r.temporary_password}`) }, () => setF({ email: '', full_name: '', department_id: '' }))} disabled={!f.email || !f.full_name || !f.department_id}>Create faculty</Button></div></Card></div></div>
}

export function Students() {
  const [file, setFile] = useState<File | null>(null); const [prev, setPrev] = useState<Json | null>(null); const [done, setDone] = useState<Json | null>(null)
  const [err, setErr] = useState<string[]>([]); const [list, setList] = useState<Json | null>(null); const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const loadList = useCallback(() => api<Json>('/admin/students?limit=100').then(setList), [])
  useEffect(() => { void loadList() }, [loadList])
  const post = async (path: string) => { const fd = new FormData(); fd.append('file', file!); return api<Json>(path, { form: fd }) }
  const preview = async () => { setErr([]); setDone(null); setBusy(true); try { setPrev(await post('/admin/students/import/preview')) } catch (e) { setErr(problems(e)) } setBusy(false) }
  const commit = async () => { setErr([]); setBusy(true); try { setDone(await post(`/admin/students/import/commit?skip_invalid=${prev!.invalid > 0}`)); setPrev(null); setFile(null); if (ref.current) ref.current.value = ''; void loadList() } catch (e) { setErr(problems(e)) } setBusy(false) }
  const download = () => { const t = 'usn,email,temporary_password\n' + done!.credentials.map((c: Json) => `${c.usn},${c.email},${c.temporary_password}`).join('\n'); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([t], { type: 'text/csv' })); a.download = 'student-credentials.csv'; a.click() }
  return <div className="mx-auto max-w-5xl space-y-4 p-6"><h1 className="text-xl font-semibold">Students</h1>
    <Card title="Import from CSV" action={<span className="text-xs text-slate-500">Columns: usn, full_name, email, department_code, semester[, section]</span>}>
      <div className="flex items-center gap-3"><input ref={ref} type="file" accept=".csv" onChange={e => { setFile(e.target.files?.[0] ?? null); setPrev(null) }} className="text-sm" /><Button variant="secondary" disabled={!file || busy} onClick={preview}>Preview</Button></div>
      <div className="mt-3 space-y-3"><Notice items={err} />
        {prev && <><p className="text-sm"><b>{prev.valid}</b> valid · <b className={prev.invalid ? 'text-red-700' : ''}>{prev.invalid}</b> with problems · nothing has been saved yet</p>
          {prev.invalid > 0 && <div className="max-h-52 overflow-y-auto rounded border border-slate-200"><Table head={['Line', 'USN', 'Problems']}>{prev.rows.filter((r: Json) => r.errors.length).map((r: Json) => <tr key={r.line}><td>{r.line}</td><td className="font-mono">{r.usn}</td><td className="text-red-800">{r.errors.join('; ')}</td></tr>)}</Table></div>}
          <Button onClick={commit} disabled={busy || prev.valid === 0}>{prev.invalid ? `Import ${prev.valid} valid rows, skip ${prev.invalid}` : `Import ${prev.valid} students`}</Button></>}
        {done && <Notice kind="ok" items={`Created ${done.created} accounts (${done.skipped} skipped). Temporary passwords are shown only now.`} />}{done && <Button variant="secondary" onClick={download}>Download credentials CSV</Button>}</div></Card>
    <Card title={`Enrolled students${list ? ` (${list.total})` : ''}`}>{!list ? <Spinner /> : list.items.length === 0 ? <Empty>No students yet. Import a CSV above.</Empty> : <Table head={['USN', 'Name', 'Email', 'Sem', 'Section']}>{list.items.map((s: Json) => <tr key={s.id}><td className="font-mono">{s.usn}</td><td>{s.full_name}</td><td>{s.email}</td><td>{s.semester}</td><td>{s.section ?? ''}</td></tr>)}</Table>}</Card></div>
}

export function AdminExams() {
  const [exams, setExams] = useState<Json[] | null>(null); const [labs, setLabs] = useState<Json[]>([])
  const [sched, setSched] = useState<Json | null>(null); const [resch, setResch] = useState<Json | null>(null)
  const load = useCallback(() => { void api<Json[]>('/exams').then(setExams); void api<Json[]>('/admin/laboratories').then(setLabs) }, [])
  useEffect(load, [load])
  const labName = (id: string) => labs.find(l => l.id === id)?.name ?? '—'
  return <div className="mx-auto max-w-6xl space-y-4 p-6"><h1 className="text-xl font-semibold">Examination schedule</h1>
    <Card>{!exams ? <Spinner /> : exams.length === 0 ? <Empty>Faculty have not created any examinations yet.</Empty> : <Table head={['Examination', 'Status', 'Batches', '']}>{exams.map(e => <tr key={e.id}><td className="font-medium">{e.title}<p className="text-xs font-normal text-slate-500">{e.duration_minutes} min · semester {e.semester_number}</p></td><td><Badge t={e.status === 'published' ? 'green' : 'amber'}>{e.status}</Badge></td>
      <td className="space-y-1">{e.batches.map((b: Json) => <div key={b.id} className="flex items-center gap-2 text-xs"><span className="w-16 font-medium">{b.name}</span><span>{fmt(b.start_at)} → {fmt(b.end_at)}</span><span>{labName(b.laboratory_id)}</span><span>{b.students}/{b.capacity}</span><Badge t="slate">{b.effective_status}</Badge>{b.status === 'scheduled' && <button className="text-indigo-800 hover:underline" onClick={() => setResch({ ...b, exam: e })}>Reschedule</button>}</div>)}{!e.batches.length && <span className="text-xs text-slate-500">Not scheduled</span>}</td>
      <td><Button variant="secondary" onClick={() => setSched(e)} disabled={e.status === 'cancelled'}>Schedule students</Button></td></tr>)}</Table>}</Card>
    {sched && <ScheduleModal exam={sched} labs={labs} onClose={() => { setSched(null); load() }} />}
    {resch && <RescheduleModal batch={resch} labs={labs} onClose={() => { setResch(null); load() }} />}</div>
}

function ScheduleModal({ exam, labs, onClose }: { exam: Json; labs: Json[]; onClose: () => void }) {
  const [sel, setSel] = useState<string[]>(labs[0] ? [labs[0].id] : []); const [start, setStart] = useState(isoLocal(new Date(Date.now() + 86400000))); const [gap, setGap] = useState(15)
  const [plan, setPlan] = useState<Json | null>(null); const [err, setErr] = useState<string[]>([]); const [ok, setOk] = useState(false)
  const body = () => ({ laboratory_ids: sel, first_start: toISO(start), gap_minutes: gap })
  const preview = async () => { setErr([]); setPlan(null); try { setPlan(await api(`/exams/${exam.id}/schedule/preview`, { body: body() })) } catch (e) { setErr(problems(e)) } }
  const apply = async () => { setErr([]); try { await api(`/exams/${exam.id}/schedule/apply`, { body: body() }); setOk(true) } catch (e) { setErr(problems(e)) } }
  return <Modal wide title={`Schedule: ${exam.title}`} onClose={onClose}>{ok ? <div className="space-y-3"><Notice kind="ok" items="Schedule applied. Students can now see their batch." /><Button onClick={onClose}>Done</Button></div> : <div className="space-y-4">
    <p className="text-sm text-slate-600">All students of the exam’s department and semester who are not yet enrolled are split evenly across the selected labs and time slots. Nothing is saved until you apply.</p>
    <div className="grid grid-cols-3 gap-3"><Field label="Laboratories"><div className="space-y-1">{labs.map(l => <label key={l.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={sel.includes(l.id)} onChange={e => setSel(s => e.target.checked ? [...s, l.id] : s.filter(x => x !== l.id))} />{l.name} ({l.capacity})</label>)}</div></Field>
      <Field label="First batch starts"><Input type="datetime-local" value={start} onChange={e => setStart(e.target.value)} /></Field><Field label="Gap between slots (min)"><Input type="number" min={0} value={gap} onChange={e => setGap(+e.target.value)} /></Field></div>
    <Button variant="secondary" onClick={preview} disabled={!sel.length}>Preview schedule</Button><Notice items={err} />
    {plan && <><Table head={['Batch', 'Lab', 'Start', 'End', 'Students']}>{plan.batches.map((b: Json) => <tr key={b.name}><td>{b.name}</td><td>{labs.find(l => l.id === b.laboratory_id)?.name}</td><td>{fmt(b.start_at)}</td><td>{fmt(b.end_at)}</td><td>{b.students} / {b.lab_capacity}</td></tr>)}</Table>
      {plan.conflicts.length > 0 ? <Notice items={['Conflicts must be resolved before applying:', ...plan.conflicts.map((c: Json) => c.type === 'lab' ? `Lab already booked: ${c.examination ?? c.detail}` : `Student ${c.usn} is already in “${c.examination}” at that time`)]} /> : <Button onClick={apply}>Apply schedule for {plan.total_students} students</Button>}</>}
  </div>}</Modal>
}

function RescheduleModal({ batch, labs, onClose }: { batch: Json; labs: Json[]; onClose: () => void }) {
  const [start, setStart] = useState(isoLocal(new Date(batch.start_at))); const [end, setEnd] = useState(isoLocal(new Date(batch.end_at))); const [lab, setLab] = useState(batch.laboratory_id)
  const [impact, setImpact] = useState<Json | null>(null); const [err, setErr] = useState<string[]>([]); const [ok, setOk] = useState(false)
  const body = () => ({ start_at: toISO(start), end_at: toISO(end), laboratory_id: lab })
  const preview = async () => { setErr([]); setImpact(null); try { setImpact(await api(`/batches/${batch.id}/reschedule/preview`, { body: body() })) } catch (e) { setErr(problems(e)) } }
  const apply = async () => { setErr([]); try { await api(`/batches/${batch.id}/reschedule/apply`, { body: body() }); setOk(true) } catch (e) { setErr(problems(e)) } }
  return <Modal title={`Reschedule ${batch.name}`} onClose={onClose}>{ok ? <div className="space-y-3"><Notice kind="ok" items="Rescheduled and recorded in the audit log." /><Button onClick={onClose}>Done</Button></div> : <div className="space-y-3">
    <div className="grid grid-cols-2 gap-3"><Field label="Start"><Input type="datetime-local" value={start} onChange={e => setStart(e.target.value)} /></Field><Field label="End"><Input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></Field></div>
    <Field label="Laboratory"><Select value={lab} onChange={e => setLab(e.target.value)}>{labs.map(l => <option key={l.id} value={l.id}>{l.name} ({l.capacity})</option>)}</Select></Field>
    <Button variant="secondary" onClick={preview}>Show impact</Button><Notice items={err} />
    {impact && <div className="space-y-2 text-sm"><p><b>{impact.affected_students}</b> students affected{impact.lab_change ? <> · lab changes <b>{impact.lab_change.from} → {impact.lab_change.to}</b></> : ''}</p>
      <p>Faculty notified: {impact.affected_faculty.map((f: Json) => f.name).join(', ')}</p>
      <p className="text-slate-600">{fmt(impact.time_change.from.start_at)} → <b>{fmt(impact.time_change.to.start_at)}</b></p>
      {impact.conflicts.length > 0 ? <Notice items={['Conflicts:', ...impact.conflicts.map((c: Json) => c.type === 'lab' ? `Lab booked: ${c.examination}` : `Student ${c.usn} clashes with ${c.examination}`)]} /> : <Button onClick={apply}>Confirm reschedule</Button>}</div>}</div>}</Modal>
}

export function Audit() {
  const [rows, setRows] = useState<Json[] | null>(null); const [action, setAction] = useState('')
  useEffect(() => { void api<Json[]>(`/admin/audit-logs?limit=200${action ? `&action=${action}` : ''}`).then(setRows) }, [action])
  return <div className="mx-auto max-w-6xl space-y-4 p-6"><div className="flex items-center justify-between"><h1 className="text-xl font-semibold">Audit log</h1><Input className="w-56" placeholder="Filter by action (e.g. mark_override)" value={action} onChange={e => setAction(e.target.value)} /></div>
    <Card>{!rows ? <Spinner /> : rows.length === 0 ? <Empty>No entries.</Empty> : <Table head={['When', 'Who', 'Action', 'Entity', 'Detail']}>{rows.map(r => <tr key={r.id}><td className="whitespace-nowrap text-xs">{fmt(r.created_at)}</td><td>{r.actor ?? 'system'}</td><td>{r.action.replace(/_/g, ' ')}</td><td className="text-xs text-slate-500">{r.entity_type}</td><td className="max-w-md truncate font-mono text-xs text-slate-600">{r.detail ? JSON.stringify(r.detail) : ''}</td></tr>)}</Table>}</Card></div>
}
