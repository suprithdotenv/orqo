# Load testing — results and what they do (not) show

**Conclusion first: the 2,000–3,000 concurrent-student target is NOT demonstrated, and is not claimed.** The only
measured scale is **300 virtual students on one development machine** that was simultaneously running k6, 2 API workers,
Postgres, Redis and 4 Docker-sandbox workers (12 cores, shared with other work). Treat every number as a *relative*
indicator of bottlenecks found, not as capacity.

## Method
`loadtest/seed.py` creates a department, N students, an exam (8 of 12 MCQ + 1 coding question) and opens it;
`loadtest/exam.js` (k6 in Docker, `--network host`) runs one virtual student each: login → list → start (jittered over
5 s) → paper → 8 autosaves (1–3 s apart) with heartbeats → final submit, plus one "admin" VU polling the monitoring
endpoints. Raw outputs: `logs/k6_300_run*.log`. Scenarios required by the brief that exist as parts of this script:
simultaneous login, exam start, autosave, final-submit spike, admin dashboard activity, coding runs (`-e CODE_RUNS=1`).
Question navigation is client-side and generates no server traffic by design.

## What the runs found (and what was fixed)
| Run | Change | Result (300 VUs) |
|---|---|---|
| 1 | baseline | login p95 **16.9 s**, autosave p95 2.8 s, 4% HTTP failures: `QueuePool limit … reached` → 500s; argon2 64 MiB × many threads |
| 2 | argon2 → OWASP-min params (19 MiB, t=2); bounded concurrent hashing; DB conn released before hashing | login p95 5.6 s, autosave p95 1.6 s; still 500s from pool exhaustion |
| 3 | async login with dedicated hash executor | worse: 28 login timeouts (hash queue + saturated box) |
| 4 | async `get_db` (sync-generator teardown needed a saturated thread-pool slot), thread tokens 64, PG `max_connections=200` | still 1.4% failures; 47 DB connections "idle in transaction" = requests waiting for CPU/GIL while holding connections |
| 5 | **admission control** (≤32 in-flight requests/worker; excess waits on the event loop without a connection; 503 + Retry-After after 20 s) | *invalid run* — the laptop was suspended mid-test (tokens expired, "8 h" durations) |
| 6 | same as 5, clean re-run, no code execution | **0.02 % failed (1/4801), no pool errors**; latencies: login p95 4.3 s, start p95 5.4 s, paper p95 7.1 s, autosave p95 5.7 s, final submit p95 8.8 s |

k6 thresholds I set (start p95 < 2 s, autosave p95 < 1 s, submit p95 < 3 s) were **not met** in the last run: the system degrades
gracefully (no errors) but is **slow under a 300-student synchronized burst on this box**. Median 3 s per request under 300
concurrent clients implies low-hundreds requests/s of capacity for the whole stack here.

Code execution (run 1/2/4 with `CODE_RUNS=1`): 300 simultaneous runs through 4 sandbox workers took p95 ≈ 45–98 s
round-trip — container-per-submission start-up and CPU contention. The queue behaved correctly (no lost jobs), but a
real exam needs more/bigger workers on separate hosts, pre-warmed containers, or Judge0-style isolate sandboxes.

## Known bottlenecks to fix before claiming more
1. API CPU: ORM-heavy handlers (e.g. paper render does per-question queries; ~10–20 queries/request). Cache the rendered paper per enrollment, eager-load, return ETags.
2. Run on dedicated hardware: separate API / DB / sandbox hosts; more API workers than 2; PgBouncer.
3. Login storms: stagger check-in or pre-issue sessions before the start time (login cost is deliberate argon2 work).
4. Sandbox start-up cost (~1–3 s/submission) and worker count.
5. Redis rate-limiting was enabled in these runs but not independently stressed.

## How to reproduce
```bash
backend/.venv/bin/python loadtest/seed.py --students 300 --start-in 3
docker run --rm --network host -v "$PWD/loadtest:/lt" -e STUDENTS=300 -e AUTOSAVES=8 -e START_JITTER=5 -e CODE_RUNS=0 \
   -e ADMIN_DURATION=1m grafana/k6 run /lt/exam.js
```
(Raise `LOGIN_RATE_LIMIT_PER_MIN` / `EXEC_RATE_LIMIT_PER_MIN` in `.env` for load tests, as done here.)
Also measure Postgres/Docker CPU and memory (`docker stats`) alongside — resource utilisation was only observed
informally here (load average ≈ 10–13 on 12 cores during runs), **not recorded systematically**.
