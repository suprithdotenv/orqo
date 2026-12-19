# Security notes

Mapped to the threat model in `docs/research/05_CHEATING_AND_SECURITY_THREAT_MODEL.md`. "Verified" = covered by an automated test in this repo.

## Implemented controls
| Area | Control | Verified |
|---|---|---|
| Passwords | Argon2id (argon2-cffi defaults); no plaintext anywhere; temp passwords shown once | tests/test_auth |
| Sessions | 30-min JWT access token bound to a server-side session row; refresh-token rotation (single use); logout/password change/deactivation revoke sessions | yes |
| Brute force | per-email + per-IP rate limit; lockout (8 failures → 15 min); identical error for unknown user / bad password | yes |
| RBAC | role dependency on every router; **object-level** checks: students only reach enrollments they own (404 on others'), faculty only their exams/questions, everything scoped to the caller's institution | yes |
| Answer key / hidden tests | never serialised to students; coding results expose only counts and per-case verdicts; only *sample* (non-hidden) cases are shown | yes |
| Timing | server-computed deadline; no client time input; pauses/extensions are audited | yes |
| Idempotency/races | per-(question,revision) unique key; row lock on start/submit; advisory locks on schedule writes | yes (Postgres) |
| Uploads | size limit, magic-byte type check (client MIME ignored), extension/content match, PDF active-content (`/JavaScript`,`/Launch`,`/OpenAction`,`/EmbeddedFile`) rejected, DOCX macros/zip-bomb rejected, random storage keys, never served back | yes |
| CSV export | formula-injection guard (`=,+,-,@` prefixed) | partially |
| Sandbox | per-submission container: `--network none`, read-only rootfs, tmpfs work dir, cap-drop ALL, no-new-privileges, uid 65534, memory/pids/cpu limits, wall-clock + output caps, no secrets/env, containers always reaped | yes (fork bomb, memory bomb, network, FS, output flood, infinite loop) |
| Headers/CORS | nosniff, frame-deny, no-store, explicit CORS allow-list, no cookies (bearer tokens → no CSRF surface) | — |
| Audit | admin actions (`audit_logs`) and exam events (`examination_events`) are append-only by convention (no update/delete API); mark overrides keep original marks | yes |
| Privacy | no webcam/face/audio; tab-switch recording is **opt-in per exam, disclosed to the student** and never auto-penalised | yes |

## Known limitations (read before a pilot)
1. **Docker-based sandbox is defence in depth, not a proof.** The worker needs the Docker socket (root-equivalent). Run it on a dedicated VM with no access to the DB host, API secrets or other tenants. A kernel/runtime zero-day defeats it. For stronger isolation use gVisor/Firecracker runtimes (not implemented).
2. **Judge0 adapter is untested** (no instance in this repo's environment). If used: ≥ 1.13.1, private network only, `enable_network=false`; its 2024 sandbox-escape CVEs are the reason.
3. Audit log is **not tamper-evident** (no hash chain, DB admin can edit). Planned in the research doc; not built.
4. Access tokens are bearer tokens held in memory; refresh token in `localStorage` (XSS would expose it). No CSP header set yet.
5. In-process rate limiting is per API instance unless `REDIS_URL` is set (Redis path implemented, only lightly exercised).
6. No email: password reset tokens are logged (dev). Do not run production without a real mailer.
7. Student/biometric data: no biometrics collected. DPDP obligations (notice, retention, deletion, breach reporting, DPO/consent text) are **organisational work not implemented in code**; there is no automated retention/deletion job.
8. Heuristic PDF rejection is string-based, not a full malware scan. Parse documents in the AI worker only (already separate).
9. Randomised papers do not prevent students sharing *concepts*; parameterised variants only change substituted values.
10. Not penetration-tested. OWASP ASVS/API Top-10 were used as a checklist, not formally assessed.
