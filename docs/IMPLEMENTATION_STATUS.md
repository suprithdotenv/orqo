# Implementation status

Last updated 2026-12-19. "Verified" means an automated test or the live end-to-end run exercised it.

## Test results
| Suite | Result |
|---|---|
| Backend pytest on SQLite | 58 passed, 2 skipped (Postgres-only race tests) |
| Backend pytest on **PostgreSQL 17** (incl. real Docker sandbox + race tests) | **60 passed** |
| Docker sandbox escape/abuse tests (fork bomb, memory bomb, infinite loop, output flood, no network, read-only FS, no host secrets, uid 65534, container cleanup) | 12 passed (C, C++, Python, Java run for real) |
| Frontend vitest (autosave/recovery engine) | 6 passed; `tsc -b` and `vite build` clean |
| End-to-end on live stack (`backend/scripts/e2e_demo.py`, 100 students, real gcc in sandbox) | **17/17 checks passed** in 169 s |
| k6 (300 VUs, one dev machine) | graceful (0.02 % errors) but **slow**; see `LOAD_TESTING.md`. 2–3k NOT tested |

## Implemented and verified
Auth (login, refresh rotation, logout/revocation, lockout, change/reset password, admin-created accounts, CSV import with preview) ·
RBAC + object-level authorization · departments/subjects/labs/faculty · scheduling (balanced batches, lab × student conflict detection,
reschedule preview with affected students/faculty/lab, audit log, advisory-lock serialisation) · question bank (MCQ, multi-select, short
answer, coding w/ hidden tests, parameterised variants, approval workflow) · randomization (seeded, reproducible, quota-stratified,
total-marks-preserving, validated at publish) · server-authoritative timing (late entry, pause/resume, extra time, terminate, auto-finalise) ·
exam delivery with versioned idempotent autosave, heartbeat, disconnect/reconnect events, receipts · coding execution via queue + Docker sandbox
with partial marks and no hidden-test leakage · grading, overrides preserving auto marks, CSV export · admin monitoring (SSE + polling fallback) and audit ·
PDF/DOCX upload validation and rule-based extraction into *draft* questions (no invented answer keys; AI-less operation) · UI for all three roles.

## Implemented but NOT verified (be careful)
- **Anthropic LLM extraction/generation path** (`services/extraction.py`): needs an API key; never run. Generation mode is unavailable without it.
- **Judge0 adapter**: no Judge0 instance available; never run.
- **S3/MinIO storage backend** (boto3): never run (local storage verified).
- **OCR** for scanned PDFs: code path exists; `tesseract` isn't installed here, so only the clear-error path is tested.
- **Redis rate limiting**: used in the load runs but not unit-tested separately.
- **The React UI has not been exercised in a browser by me** (only type-checked, built, and its autosave engine unit-tested). Expect visual/interaction bugs; the
  exam room, review modal and schedule dialogs especially need a hands-on pass. No frontend component/integration tests exist beyond autosave.

## Not implemented / deviations
- Webcam/AI proctoring (out of scope by design). Tamper-evident (hash-chained) audit log. Retention/deletion jobs. Email delivery. Dockerfiles/Helm for the app itself.
- WebSocket (SSE used for the admin monitor; students use heartbeat polling).
- Seat-aware neighbour de-duplication of papers (seat numbers are stored; assignment ignores them).
- Statistical validation that parameterised variants are equally difficult — **not claimed**.
- Multi-file coding projects; autocomplete beyond CodeMirror defaults; plagiarism analysis; code formatting.
- Admin UI has no "cancel exam"/"move student" screens (APIs exist). Faculty cannot edit exam pools after creation except via API while draft.
- Parameterised variant authoring is a plain-text format in the question form (works, but crude).
- Bulk student import hashes passwords synchronously: ~100 students ≈ 10 s; thousands will be slow (should be a background job).

## Known issues found but not fixed
- Latency under a synchronized 300-student burst on one box is multi-second (see load doc).
- `exec_worker` verdict "time_or_memory_limit" can't distinguish TLE from OOM.
- Late-added students after publish get a paper at schedule time (works) but there is no UI for adding a single student.
- Lint: a few `ruff` style rules are disabled in `pyproject.toml` (B904, E741, B007, B023, B905).

## Blockers / needs your decision
None blocking. Decisions that matter before a pilot: where the exec worker runs (dedicated VM), whether to use Judge0 or gVisor/Firecracker instead of plain Docker,
SMTP provider, which LLM provider/key to use for AI extraction, and the DPDP retention policy.
