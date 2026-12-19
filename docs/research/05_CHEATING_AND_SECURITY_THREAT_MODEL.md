# 05 — Cheating and Security Threat Model (defensive)

Confidence: **Medium on control effectiveness (general literature + analysis), Low on Indian-lab prevalence (no direct evidence found).** This is defensive modelling only; no bypass instructions.

## Evidence base
- Proctorio efficacy (Twente 2021, n=30; 6 cheaters): automatic flagging caught **0 of 6**, human review 1 of 6; human false positives 4%. Small study, but it's the most rigorous found. https://www.scitepress.org/Papers/2021/103996/103996.pdf
- Duolingo WIP (2025): ~1% estimated false-positive upper bound; reviewer confirmation bias and nationality differences observed. https://aclanthology.org/2025.aimecon-wip.11
- arXiv review (2024): little peer-reviewed evidence on remote-proctoring efficacy; bias/false-positive concerns. https://arxiv.org/pdf/2406.18900
- Safe Exam Browser: open-source, Windows/macOS/iOS only; no phones/Chromebooks; lighter checks may suffice in managed labs. https://docs.moodle.org/503/en/Safe_Exam_Browser
- Judge0 sandbox-escape CVEs (CVSS 10.0) show code runners are a high-value attack target. https://www.securityweek.com/critical-vulnerabilities-in-judge0-lead-to-sandbox-escape-host-takeover/

## Key insight
In a **supervised college lab** the threat is mostly *neighbour-copying, phones, and cross-batch sharing*, not remote impersonation. Webcam AI is aimed at the remote case and is the **weakest value-for-intrusion** control here. (Analysis; confirm in interviews.)

## Threat table
| Threat | Realistic in Indian lab? | Evidence | Controls | Residual / bypass | False-positive risk | Worth building? |
|---|---|---|---|---|---|---|
| Copying from neighbour screen | Very likely *(hypothesis)* | General research | Per-student randomized/parameterized papers; seating-aware variants | Students can still discuss verbally | none | **Yes — core** |
| Cross-batch question sharing | Very likely | Intuitive; no India data | Large pools, parameterized variants, per-session seeds, short windows between batches, no question reuse | Concepts leak even if values change | none | **Yes** |
| Phones/photos of screen | Likely | — | Human invigilation, phone deposit; screen watermarking with student ID (deters sharing photos) | Not technically preventable | n/a | Watermark: yes |
| Tab switch/other apps | Likely on unmanaged PCs | — | Kiosk/SEB on managed PCs; log events | Browsers can't enforce; second device | High if flagging alone (network/OS popups) | Log only; don't auto-penalize |
| Impersonation | Low in lab, higher in remote | — | Roll-no + one-time lab-issued token; invigilator check | Proxy sitting | low | Token yes; face match no |
| Credential sharing / session reuse | Medium | — | Single active session per student, device binding, short tokens | Shared at lab | low | Yes |
| Source copying/plagiarism | Likely | ASEE | AST-based similarity (MOSS-like), paste/keystroke telemetry | Refactoring evades; coincidence on small problems | **High on short programs** | Similarity as *review aid*, never auto-verdict |
| Hardcoded outputs vs visible tests | Likely | — | Hidden tests, randomized inputs | — | low | Yes |
| Code-runner escape / host takeover | Realistic (CVEs exist) | Judge0 CVEs | No code on app servers; gVisor/Firecracker/isolate, no network, cgroup limits, patch policy, separate VPC | Zero-days | — | **Mandatory** |
| API tampering (answers, timers, other student's data) | Realistic | OWASP API Top 10 | Server-side timer/authority, authZ per object (BOLA), idempotent signed submits, rate limits | — | — | **Mandatory** |
| Replay / double submit / race | Medium | — | Idempotency keys, versioned autosaves, optimistic locking | — | — | Yes |
| DoS (intentional or accidental) | Accidental stampede likely | DU/Pune incidents | Admission control, queue, staggered start | — | — | Yes |
| Webcam/face/multi-person AI | Low value in lab | Twente, arXiv | — | — | **High + bias + privacy** | **No in MVP** |
| Screen recording | Medium | — | Sampled screenshots only on flag | Storage/privacy cost | — | Optional, off by default |

## Tiering (privacy-conscious)
1. **Essential audit log (always):** login, start, question view, autosave versions, run/submit, disconnect/reconnect, admin overrides (append-only, hash-chained).
2. **Optional monitoring (per-exam opt-in, disclosed):** fullscreen/tab-blur events, paste counts, similarity reports.
3. **Highly intrusive (not recommended; DPDP-risky):** continuous webcam, face matching, audio, screen recording.

## Standards to apply
OWASP ASVS (L2), OWASP API Security Top 10, container hardening (rootless, seccomp, no network), encryption in transit/at rest, tamper-evident logs, incident-response runbook. (Standards named from background knowledge; not re-fetched this session.)

## DPDP notes (medium confidence; gazette not read)
Rules notified Nov 2025 with ~18-month phase-in (to ~May 2027). Educational institutions get limited exemptions on parental consent/behavioural-monitoring restrictions *only for defined purposes* — so exam integrity monitoring needs a documented purpose, minimal data, retention limits, and access control. Biometric (face) processing raises the risk bar. Get a lawyer to confirm. Sources: https://pib.gov.in/PressReleasePage.aspx?PRID=2190655 , https://www.barandbench.com/view-point/meity-notifies-final-digital-personal-data-protection-rules-2025
