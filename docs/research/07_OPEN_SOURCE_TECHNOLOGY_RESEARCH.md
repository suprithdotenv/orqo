# 07 — Open-Source and Existing Technology

Only items marked **[S]** were checked this session. Others are *background knowledge, unverified* and need license/maintenance checks before use.

| Project | License | Status / notes | Verdict |
|---|---|---|---|
| **Judge0 CE [S]** | GPL-3.0 (official pages) | Three CVSS 9.1–10 sandbox-escape/SSRF CVEs (2024) fixed in 1.13.1; default config enabled network; 300+ exposed self-hosted instances at the time. Using it as a network service internally is generally considered OK under GPL, but get legal advice; embedding/distributing triggers copyleft. | Usable for prototype; must wrap in own hardening, patch policy, isolation. Not a security guarantee. |
| **Piston [S, weak]** | MIT (index listing) | Snapshot shows last push Feb 2025; current activity unverified. | Check live repo before relying. |
| **isolate** (used by Judge0) [S] | — (background: GPL-2) | Namespace/cgroup sandbox | Core primitive; consider directly. |
| **Safe Exam Browser [S]** | MPL | Windows/macOS/iOS only; Moodle integration; works well in managed labs | Good optional layer for lab PCs. |
| **Moodle [S]** | GPL (background) | Mature quizzes, SEB, load-tested at scale (UniSA) | Strong incumbent *and* a benchmark; no native lab-coding sandbox. |
| Monaco / CodeMirror | MIT / MIT *(background)* | Both fine editors; Monaco is heavy for low-end PCs, CodeMirror 6 lighter | Prefer CodeMirror 6 for weak lab hardware (hypothesis). |
| gVisor / Firecracker | Apache-2.0 *(background)* | Stronger isolation than plain containers | Candidate for sandbox tier. |
| OCR/doc parsing (Tesseract, PaddleOCR, VLM-based) | various | Accuracy on Indian scanned papers, Indic scripts, math: **unknown; must benchmark on real papers** | Benchmark first. |
| Scheduling | OR-Tools (Apache-2.0, *background*) | Timetabling = constraint satisfaction; feasible | Build scheduler on solver, not from scratch. |
| Auth/realtime | Keycloak, Postgres, Redis, NATS/SSE *(background)* | Standard | Prefer boring tech for small team. |

## Build vs reuse
Reuse: editors, isolate/gVisor, solver, Postgres. **Own:** exam-delivery transaction path, scheduler UX, randomization engine, review workflow, audit log. Judge0 is a convenience, not a foundation, given its security history and GPL.
