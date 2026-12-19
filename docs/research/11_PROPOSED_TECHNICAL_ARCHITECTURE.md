# 11 — Proposed Technical Architecture (conditional on validation)

Status: **design proposal, not research findings.** Favour boring, operable tech for a 3–5 person team. Nothing is implemented.

## Principles
1. **Isolate five workloads** so none can starve the others: critical exam transactions; AI document workloads; untrusted code execution; monitoring events; analytics.
2. Server is the authority on time, identity and submissions; client is a resilient cache.
3. Modular monolith first (one deployable) + separate sandbox worker fleet. No microservices until needed.

## Components
| Layer | Choice (rationale) |
|---|---|
| Student exam client | Web SPA; whole paper loaded once; IndexedDB write-ahead; retry queue; CodeMirror 6 (lighter than Monaco on weak PCs — unverified) |
| Admin/faculty/student portals | Same app, role-based; admin UX is where most differentiation must come from |
| Core API | Modular monolith (e.g., TypeScript or Python/Go), stateless, behind load balancer |
| DB | PostgreSQL (transactions, row-level versioning for autosaves); separate analytics via read replica/export |
| Cache/queues | Redis for sessions/rate limits; durable queue (Postgres-based or Redis streams/NATS) for jobs |
| Paper delivery | Per-student seeded paper generated **before** start, encrypted blob in object storage/CDN; start releases key — removes start-time DB spike |
| Randomization | Deterministic seed = hash(exam, student, session); constrained selection by topic/difficulty/marks; seat-aware variant assignment; stored seed for audit/reproduction |
| Scheduler | Constraint solver (e.g., OR-Tools) behind a UI with "what changed/who's affected" preview, clash detection, notifications, audit log |
| Document AI | Async worker: OCR/VLM → structured questions → **mandatory human review queue** with confidence flags, answer-key disagreement checks, duplicate detection; two separate workflows: *reconstruct* vs *generate* (generate always marked draft) |
| Code execution | Separate VPC; queue → worker pool; per-run isolation (isolate/gVisor/Firecracker), no network, cgroup CPU/mem/time/pid limits, read-only runtimes, no secrets, patch cadence; app servers never run student code |
| Evaluation | Hidden tests, partial credit, output normalization, anti-hardcoding via randomized inputs; similarity analysis as batch job |
| Events/audit | Two streams: **essential audit** (append-only, hash-chained, in Postgres) and **telemetry** (best-effort, sampled, separate store) |
| Realtime | SSE/WebSocket for admin dashboards and pause/extend signals; clients poll as fallback |
| Auth | Institution-issued accounts/SSO optional; single active session; short-lived tokens; lab token for check-in |
| Deployment | Cloud default; **LAN-local single-node "exam box" mode** with sync-after as an option (wedge candidate) |
| Observability/DR | Metrics, tracing, alerting; PITR backups, tested restore; exam-day runbook; load-test pre-exam |

## Avoiding start-time bottleneck
Pre-stage papers and sessions; staggered check-in windows; static assets via CDN/LAN cache; start = tiny authenticated call; admission control with queue position messaging; autosave jitter.

## Biggest design risks
Sandbox security; faculty authoring effort for parameterized questions; AI extraction trust; LAN/on-prem ops cost.
