import { useState } from 'react'
import { api, problems, type Json } from '../api'
import { Button, Field, Input, Notice, Select, Textarea } from './ui'

type Opt = { text: string; is_correct: boolean }
type TC = { stdin: string; expected_stdout: string; is_hidden: boolean; weight: number; variant_label: string }

const parseVariants = (txt: string) => txt.split('\n').map(l => l.trim()).filter(Boolean).map(l => {
  const [label, rest = ''] = l.split('|').map(s => s.trim())
  return { label, params: Object.fromEntries(rest.split(';').map(p => p.trim()).filter(Boolean).map(p => { const i = p.indexOf('='); return [p.slice(0, i).trim(), p.slice(i + 1).trim()] })) }
})

export default function QuestionForm({ q, subjects, onSaved, onCancel }: { q?: Json; subjects: Json[]; onSaved: (q: Json) => void; onCancel: () => void }) {
  const [subject_id, setSubject] = useState<string>(q?.subject_id ?? subjects[0]?.id ?? '')
  const [qtype, setType] = useState<string>(q?.qtype ?? 'mcq')
  const [title, setTitle] = useState(q?.title ?? '')
  const [description, setDesc] = useState(q?.description ?? '')
  const [marks, setMarks] = useState<number>(q?.marks ?? 2)
  const [difficulty, setDiff] = useState(q?.difficulty ?? 'medium')
  const [topic, setTopic] = useState(q?.topic ?? 'general')
  const [options, setOptions] = useState<Opt[]>(q?.options?.length ? q.options.map((o: Json) => ({ text: o.text, is_correct: o.is_correct })) : [{ text: '', is_correct: true }, { text: '', is_correct: false }, { text: '', is_correct: false }, { text: '', is_correct: false }])
  const [accepted, setAccepted] = useState<string>((q?.eval_spec?.accepted ?? []).join('\n'))
  const [langs, setLangs] = useState<string[]>(q?.eval_spec?.languages ?? ['c', 'cpp', 'python', 'java'])
  const vlabel = (id: string | null) => q?.variants?.find((v: Json) => v.id === id)?.label ?? ''
  const [cases, setCases] = useState<TC[]>((q?.test_cases ?? []).map((t: Json) => ({ stdin: t.stdin, expected_stdout: t.expected_stdout, is_hidden: t.is_hidden, weight: t.weight, variant_label: vlabel(t.variant_id) })))
  const [variants, setVariants] = useState<string>((q?.variants ?? []).map((v: Json) => `${v.label} | ${Object.entries(v.params).map(([k, x]) => `${k}=${x}`).join('; ')}`).join('\n'))
  const [errs, setErrs] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const choice = qtype === 'mcq' || qtype === 'multi_select'

  const save = async () => {
    setBusy(true); setErrs([])
    const body = { subject_id, qtype, title, description, marks, difficulty, topic,
      options: choice ? options.filter(o => o.text.trim()) : [], accepted_answers: qtype === 'short_answer' ? accepted.split('\n').map(s => s.trim()).filter(Boolean) : [],
      languages: langs, variants: qtype === 'coding' ? parseVariants(variants) : [],
      test_cases: qtype === 'coding' ? cases.map(c => ({ ...c, variant_label: c.variant_label || null })) : [] }
    try { onSaved(q ? await api(`/questions/${q.id}`, { method: 'PUT', body }) : await api('/questions', { body })) }
    catch (e) { setErrs(problems(e)) }
    setBusy(false)
  }
  const setOpt = (i: number, p: Partial<Opt>) => setOptions(o => o.map((x, j) => j === i ? { ...x, ...p } : p.is_correct && qtype === 'mcq' ? { ...x, is_correct: false } : x))
  return <div className="space-y-4">
    {q?.extraction_notes?.length > 0 && <Notice kind="info" items={['AI extraction notes (confidence ' + Math.round((q.confidence ?? 0) * 100) + '%):', ...q.extraction_notes]} />}
    <div className="grid grid-cols-2 gap-3">
      <Field label="Subject"><Select value={subject_id} onChange={e => setSubject(e.target.value)}>{subjects.map(s => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}</Select></Field>
      <Field label="Type"><Select value={qtype} onChange={e => setType(e.target.value)}><option value="mcq">Multiple choice (one answer)</option><option value="multi_select">Multiple select</option><option value="short_answer">Short answer</option><option value="coding">Coding</option></Select></Field>
    </div>
    <Field label="Title / question"><Input value={title} onChange={e => setTitle(e.target.value)} maxLength={300} /></Field>
    <Field label="Description (optional)" hint={qtype === 'coding' ? 'Use {{name}} placeholders for parameterised variants.' : undefined}><Textarea rows={3} value={description} onChange={e => setDesc(e.target.value)} /></Field>
    <div className="grid grid-cols-3 gap-3">
      <Field label="Marks"><Input type="number" min={0.5} step={0.5} value={marks} onChange={e => setMarks(+e.target.value)} /></Field>
      <Field label="Difficulty"><Select value={difficulty} onChange={e => setDiff(e.target.value)}><option>easy</option><option>medium</option><option>hard</option></Select></Field>
      <Field label="Topic"><Input value={topic} onChange={e => setTopic(e.target.value)} /></Field>
    </div>
    {choice && <fieldset className="space-y-2"><legend className="text-sm font-medium">Options — mark the correct {qtype === 'mcq' ? 'one' : 'ones'}</legend>
      {options.map((o, i) => <div key={i} className="flex items-center gap-2"><input type={qtype === 'mcq' ? 'radio' : 'checkbox'} aria-label={`Option ${i + 1} is correct`} checked={o.is_correct} onChange={e => setOpt(i, { is_correct: e.target.checked })} /><Input value={o.text} placeholder={`Option ${i + 1}`} onChange={e => setOpt(i, { text: e.target.value })} /></div>)}
      <Button variant="ghost" onClick={() => setOptions(o => [...o, { text: '', is_correct: false }])}>+ Add option</Button></fieldset>}
    {qtype === 'short_answer' && <Field label="Accepted answers (one per line)" hint="Matched ignoring case and extra spaces. Anything else is flagged for manual marking."><Textarea rows={3} value={accepted} onChange={e => setAccepted(e.target.value)} /></Field>}
    {qtype === 'coding' && <>
      <fieldset><legend className="text-sm font-medium">Languages</legend><div className="mt-1 flex gap-4 text-sm">{['c', 'cpp', 'python', 'java'].map(l => <label key={l} className="flex items-center gap-1.5"><input type="checkbox" checked={langs.includes(l)} onChange={e => setLangs(x => e.target.checked ? [...x, l] : x.filter(y => y !== l))} />{l === 'cpp' ? 'C++' : l[0].toUpperCase() + l.slice(1)}</label>)}</div></fieldset>
      <Field label="Parameterised variants (optional)" hint="One per line: label | name=value; name2=value2. Test cases can be bound to a variant label."><Textarea rows={2} className="font-mono" value={variants} onChange={e => setVariants(e.target.value)} placeholder="small | n=5&#10;large | n=50" /></Field>
      <div><div className="mb-1 flex items-center justify-between"><span className="text-sm font-medium">Test cases</span><Button variant="ghost" onClick={() => setCases(c => [...c, { stdin: '', expected_stdout: '', is_hidden: true, weight: 1, variant_label: '' }])}>+ Add test case</Button></div>
        {cases.length === 0 && <p className="text-sm text-slate-500">Add at least one. Hidden cases are never shown to students.</p>}
        <div className="space-y-2">{cases.map((c, i) => <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2 rounded-md border border-slate-200 p-2">
          <Textarea rows={2} className="font-mono text-xs" placeholder="stdin" aria-label={`Test ${i + 1} input`} value={c.stdin} onChange={e => setCases(x => x.map((y, j) => j === i ? { ...y, stdin: e.target.value } : y))} />
          <Textarea rows={2} className="font-mono text-xs" placeholder="expected stdout" aria-label={`Test ${i + 1} expected output`} value={c.expected_stdout} onChange={e => setCases(x => x.map((y, j) => j === i ? { ...y, expected_stdout: e.target.value } : y))} />
          <div className="w-28 space-y-1 text-xs"><label className="flex items-center gap-1"><input type="checkbox" checked={c.is_hidden} onChange={e => setCases(x => x.map((y, j) => j === i ? { ...y, is_hidden: e.target.checked } : y))} />Hidden</label>
            <Input type="number" min={0.1} step={0.5} value={c.weight} aria-label="Weight" onChange={e => setCases(x => x.map((y, j) => j === i ? { ...y, weight: +e.target.value } : y))} />
            <Input placeholder="variant" value={c.variant_label} onChange={e => setCases(x => x.map((y, j) => j === i ? { ...y, variant_label: e.target.value } : y))} />
            <button className="text-red-700 hover:underline" onClick={() => setCases(x => x.filter((_, j) => j !== i))}>Remove</button></div></div>)}</div></div></>}
    <Notice items={errs} />
    <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onCancel}>Cancel</Button><Button onClick={save} disabled={busy || !title || !subject_id}>{busy ? 'Saving…' : q ? 'Save changes' : 'Create question'}</Button></div>
  </div>
}
