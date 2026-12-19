# Implementation Plan

> Written alongside the first implementation phase (the repository was empty apart from `docs/research/`, so the
> assessment step was short). It reflects what was actually built; deviations from the brief are called out.

## 1. Repository assessment
- Started empty except for `docs/research/` (15 research files; their conclusion: narrow to *lab-practical operations*
  for autonomous engineering colleges, no webcam proctoring, sandbox security and LAN/on-prem reliability matter most,
  do not claim 2–3k capacity without load tests). Those constraints drive this plan.
- Host: Python 3.13 (via uv), Node 26, Docker 29, Redis/Postgres via Docker. Port 8000 on the dev machine is taken by an
  unrelated process, so Orqo's dev API uses **8010**; Postgres **55442**; Redis **56379**.

## 2. Architecture
Modular monolith + separate workers. Five workloads are isolated (research §12):

| Workload | Where | Notes |
|---|---|---|
| Critical exam transactions | FastAPI API (`/api/student/...`), PostgreSQL | stateless, idempotent, row-locked start/submit |
| AI document processing | `app.workers.ai_worker` (own process) | DB-backed queue, `SKIP LOCKED`; platform works without it |
| Untrusted code execution | `app.workers.exec_worker` (own process/host) | never runs in the API; Docker sandbox or Judge0 adapter |
| Monitoring events | `examination_events` rows, written on the request path (small, indexed) | can be moved to a separate sink later |
| Analytics / reports | read endpoints on the same DB (no separate store in MVP) | export CSV; replica later |

Key design decisions
- **Server-authoritative time** (`services/timing.py`): deadline = min(start+duration+extra, batch hard end) shifted by
  pauses. Browser clock never used. Expired enrollments are finalised lazily and by the worker sweeper.
- **Pre-generated papers**: seeded per-student paper is created at publish (or when a student is added later), so exam
  start is a single row update, not paper generation.
- **Local-first autosave**: revisions stored in IndexedDB, replayed idempotently; server keeps append-only versions.
- **Randomization** (`services/randomization.py`): per-student random seed stored; paper regenerable from seed. Fairness is
  structural (pools, difficulty quotas, uniform marks per stratum, validated at publish), **not statistically validated**.
- **Execution**: queue table + worker claim; hidden tests loaded only by the worker; students only ever get verdicts/counts.
- **Scheduling** (`services/scheduling.py`): balanced batch split over labs × time slots, lab/student conflict detection,
  Postgres advisory locks serialise concurrent schedule writes.

## 3. Modules → code
| Module | Backend | Frontend |
|---|---|---|
| Auth/RBAC | `routers/auth.py`, `deps.py`, `access.py`, `security.py` | `auth.tsx`, `Login.tsx` |
| Institution & students | `routers/admin.py` | `Admin.tsx` (Setup, Students) |
| Scheduling | `services/scheduling.py`, `routers/exams.py` | `Admin.tsx` (AdminExams) |
| Question bank / AI | `routers/questions.py`, `routers/documents.py`, `services/extraction.py`, `workers/ai_worker.py` | `Faculty.tsx`, `QuestionForm.tsx` |
| Randomization | `services/randomization.py`, `services/papers.py` | — |
| Student exam | `routers/student_exam.py` | `Student.tsx`, `ExamRoom.tsx`, `lib/autosave.ts` |
| Coding | `services/execution.py`, `workers/exec_worker.py` | `ExamRoom.tsx` (CodeMirror 6) |
| Results/overrides | `services/grading.py`, `routers/results.py` | `Faculty.tsx` (Results) |
| Monitoring/audit | `routers/monitor.py`, `services/audit.py` | `Admin.tsx` (AdminHome, Audit) |

## 4. Database
31 tables in `backend/app/models.py`, migration in `backend/alembic/versions/`. Deviations from the suggested list:
`roles` is an enum column on `users` (three fixed roles); `examination_sessions` are `examination_batches`; added
`auth_sessions`, `password_resets`, `pool_questions`, `question_results`. UUID PKs, uniqueness constraints
(`unique(exam, student)`, `unique(assignment, client_rev)`, `unique(assignment, position)`), check constraints
(marks > 0, end > start), indexes on lab/time, status/created, event type/time.

## 5. API
See `docs/API.md` (generated summary) and the live OpenAPI at `/docs` (dev only).

## 6. Security
See `docs/SECURITY.md` (threat controls, OWASP mapping, **known limitations**).

## 7. Phases (all six were attempted; see `IMPLEMENTATION_STATUS.md` for what is verified)
1 Foundation · 2 Exam management/scheduling · 3 Student exam/autosave · 4 Coding · 5 AI builder · 6 Reliability/load test/docs.

## 8. Testing strategy
pytest (SQLite for speed, **and the full suite on PostgreSQL**), real Docker sandbox tests (escape/abuse attempts),
race-condition tests on Postgres, vitest for the autosave engine, an end-to-end script against the live stack
(`backend/scripts/e2e_demo.py`), k6 load scripts (`loadtest/`).

## 9. Risks and dependencies
- Docker-socket worker is root-equivalent on its host → run workers on a dedicated VM; Judge0 adapter provided but untested.
- AI extraction quality unmeasured; heuristic extractor is simple; LLM path untested without an API key; OCR needs `tesseract`.
- Argon2 login cost at synchronized logins (see load test notes) → stagger/pre-login window.
- No email delivery (SMTP not configured); password-reset tokens are logged in dev only.
- 2–3k concurrency is **not claimed**.
