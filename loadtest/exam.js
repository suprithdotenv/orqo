// k6 load test for the exam path. Usage (see docs/LOAD_TESTING.md):
//   k6 run -e STUDENTS=300 -e SCENARIO=all loadtest/exam.js
// Scenarios: login | start | autosave | submit | admin (or "all": a full synchronized exam per virtual student).
import http from 'k6/http'
import { check, sleep, group } from 'k6'
import { Trend, Counter } from 'k6/metrics'
import exec from 'k6/execution'

const seed = JSON.parse(open('./seed.json'))
const N = Math.min(+__ENV.STUDENTS || 300, seed.students.length)
const BASE = (__ENV.API || seed.api) + '/api'
const AUTOSAVES = +__ENV.AUTOSAVES || 10
const t_login = new Trend('t_login', true), t_start = new Trend('t_exam_start', true), t_paper = new Trend('t_paper', true)
const t_save = new Trend('t_autosave', true), t_submit = new Trend('t_final_submit', true), t_admin = new Trend('t_admin_dashboard', true), t_code = new Trend('t_code_run_roundtrip', true)
const errors = new Counter('app_errors')
const J = { 'Content-Type': 'application/json' }

export const options = {
  scenarios: {
    students: { executor: 'per-vu-iterations', vus: N, iterations: 1, maxDuration: '30m' },
    admin: { executor: 'constant-vus', vus: 1, duration: __ENV.ADMIN_DURATION || '3m', exec: 'admin' },
  },
  thresholds: {
    t_exam_start: ['p(95)<2000'], t_autosave: ['p(95)<1000'], t_final_submit: ['p(95)<3000'], app_errors: ['count<1'],
    http_req_failed: ['rate<0.01'],
  },
}

function auth(tok) { return { headers: { ...J, Authorization: `Bearer ${tok}` } } }
function ok(r, name, trend) { if (trend) trend.add(r.timings.duration); const good = check(r, { [name]: (x) => x.status >= 200 && x.status < 300 }); if (!good) errors.add(1); return good }

export default function () {
  const me = seed.students[exec.vu.idInTest - 1]
  let tok
  group('login', () => {
    const r = http.post(`${BASE}/auth/login`, JSON.stringify({ email: me.email, password: me.password }), { headers: J })
    ok(r, 'login 200', t_login); tok = r.json('access_token')
  })
  if (!tok) return
  const h = auth(tok)
  const list = http.get(`${BASE}/student/exams`, h).json()
  const eid = list[0].enrollment_id
  sleep(Math.random() * (+__ENV.START_JITTER || 5))               // students do not click in the same millisecond
  const s = http.post(`${BASE}/student/exams/${eid}/start`, null, h)
  ok(s, 'start 200', t_start)
  const p = http.get(`${BASE}/student/exams/${eid}/paper`, h)
  ok(p, 'paper 200', t_paper)
  const qs = p.json('questions') || []
  for (let i = 0; i < AUTOSAVES; i++) {           // question navigation is client-side; the server sees autosaves + heartbeats
    const q = qs[i % qs.length]
    const answer = q.qtype === 'coding' ? { code: `print(${i})`, language: 'python' } : { selected: [q.options[0].id] }
    ok(http.put(`${BASE}/student/exams/${eid}/answers`, JSON.stringify({ items: [{ assignment_id: q.assignment_id, client_rev: i + 1, answer }] }), h), 'autosave 200', t_save)
    if (i % 3 === 0) http.post(`${BASE}/student/exams/${eid}/heartbeat`, null, h)
    sleep(1 + Math.random() * 2)
  }
  const code = qs.find((q) => q.qtype === 'coding')
  if (code && (+__ENV.CODE_RUNS || 0) > 0) {
    const t0 = Date.now()
    let r = http.post(`${BASE}/student/exams/${eid}/code/run`, JSON.stringify({ assignment_id: code.assignment_id, language: 'python', source: 'print(input())', stdin: '7\n' }), h)
    if (r.status === 202) { const id = r.json('id'); for (let k = 0; k < 60; k++) { sleep(0.5); const g = http.get(`${BASE}/student/exams/${eid}/code/submissions/${id}`, h); if (g.json('status') === 'done' || g.json('status') === 'error') break } t_code.add(Date.now() - t0) }
  }
  sleep(Math.random() * (+__ENV.SUBMIT_JITTER || 3))
  ok(http.post(`${BASE}/student/exams/${eid}/submit`, JSON.stringify({ confirm: true }), h), 'submit 200', t_submit)
}

export function admin() {
  const tok = http.post(`${BASE}/auth/login`, JSON.stringify(seed.admin), { headers: J }).json('access_token')
  const h = auth(tok)
  for (let i = 0; i < 20; i++) {
    ok(http.get(`${BASE}/monitor/overview`, h), 'overview 200', t_admin)
    ok(http.get(`${BASE}/monitor/exams/${seed.exam_id}/students`, h), 'student list 200', t_admin)
    sleep(3)
  }
}
