# 06 — High Concurrency and Reliability

Confidence: **Medium on principles, Low on numbers.** No exact performance figures are asserted. "Theoretical" below means reasoning, not measurement.

## Evidence
- UniSA: up to 4,000 concurrent Moodle quiz-takers; six weeks of load testing; monitored to 9,000 concurrent users; the Online Users block was a bottleneck. https://www.itnews.com.au/news/how-the-university-of-south-australia-scaled-its-systems-for-all-online-exams
- Moodle forum practitioners: the risk is the **synchronized start** (CPU), not steady state; test with realistic quizzes. Rule-of-thumb "1 GB RAM per 50 users" is informal and unvalidated. https://moodle.org/mod/forum/discuss.php?d=404539
- City, Univ. of London: widen the exam window; split 500+ cohorts into groups. https://city-uk-ett.libguides.com/staff/moodle/quiz/performance-concurrent
- Indian failures (DU 2020, Pune MBA ~4,000 students): see 03.

## Takeaway
3,000 concurrent users is **not exotic** for a well-built system (UniSA ran 4k on Moodle after tuning). It is a *reliability/credibility* hurdle, not a technical moat. Colleges also often can sidestep it by **staggering batches** — which a scheduler gives for free.

## Workloads (analysis)
| Workload | Shape | Design response |
|---|---|---|
| 3,000 logins | spike | Pre-issue sessions/tokens before the exam window; staggered check-in; stateless auth |
| Exam start | spike, heaviest | **Pre-generate and pre-cache each student's paper** (seeded) before start; paper is a static, signed, encrypted blob; "start" only releases a key |
| Navigation | client-side | Whole paper in client; no per-click server round trip |
| Autosave | steady, small writes | Batched every N s, versioned, idempotent; write-ahead to IndexedDB; append-only log |
| Code run | CPU burst, untrusted | Queue + separate sandbox worker pool; admission control; per-student rate limit |
| Submissions | end-of-exam spike | Idempotent submit, local retry w/ backoff, server-side grace window |
| Events | high volume, low value | Separate ingestion path; may drop/sample under pressure; never blocks exam transactions |
| Dashboards | read-heavy | Read replica / cache; not on critical DB |

## Failure design
Client survives disconnect (local queue, resumes, timer authority on server with extension rules); clear "saved on server at HH:MM" indicator; admin pause/extend; recoverable per-student state; backups + tested restore; runbook for exam day.

## Sizing (hypothesis; must be load-tested before quoting)
| Students | Likely approach | Cost note |
|---|---|---|
| 500 | one modest app node + Postgres + small sandbox pool (or one lab server on-prem) | very low |
| 2,000–3,000 | 2–3 stateless app nodes, managed Postgres, Redis, autoscaled sandbox workers | cost dominated by code-execution if heavy; **not measured** |
| 10,000 | multi-AZ, partitioned by exam/session, CDN for papers | needs real testing |
I give no rupee/dollar figures because none are evidenced; build a cost model from a load test.

## Offline/weak network
Lab LANs are often the best network available; **on-prem/LAN-local server mode** may be more reliable than cloud for lab exams (hypothesis; ties to a possible wedge).
