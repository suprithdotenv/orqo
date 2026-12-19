# 14 — Final Go / No-Go Decision

**Evidence quality caveat:** based on ~16 searches (summaries only), no interviews, no demos, no direct student/faculty posts. This is a **desk-research prior, not a validated conclusion.** Confidence is Low–Medium throughout.

## Decision: **NARROW, then VALIDATE before building. Do not build the full "exam OS."**

## Direct answers
1. **Real problem?** Partly. Exam-day failures at thousands of concurrent users are documented (DU 2020, Pune MBA ~4,000, Mumbai Univ. entrance, Samarth 2026) — *Medium*. Lab-practical pain (manual grading, batch scheduling, copying) is **plausible but unevidenced** — *Low*.
2. **Who suffers most?** Likely faculty/lab in-charges running coding practicals and exam cells during failures (hypothesis).
3. **Who pays?** Unknown. Probable: exam cell/principal/HOD budgets. No budget evidence found.
4. **Existing products?** CodeTantra (coding labs + proctored exams, 200–400 institutions claimed), Eklavvya (university exam mgmt, credit pricing), Teemly (cheap coding tests), Mettl, Moodle+SEB (free), Codio (parameterized).
5. **Why switch?** No convincing reason is evidenced today.
6. **Strongest wedge (hypothesis):** lab-practical operations — seat-constrained batch scheduling + fair per-student parameterized papers + LAN-reliable delivery, for autonomous colleges.
7. **AI document-to-exam differentiated?** Weakly. Useful, copyable, accuracy unproven; keep it as a time-saving feature with mandatory review.
8. **Coding editor?** Commodity. The sandbox is a security burden, not a moat.
9. **Randomization solved?** Partly (Codio, Moodle); *fair equivalence* is genuinely hard and under-served — but a feature.
10. **3k concurrency an advantage?** No. UniSA handled 4k on Moodle; it's table stakes, and scheduling can stagger load.
11. **Biggest technical risk:** untrusted code execution security (Judge0 CVEs prove it), then AI extraction trust.
12. **Biggest commercial risk:** entrenched incumbents with references + low ACV + slow, relationship-driven Indian institutional sales; free (Moodle) and cheap (Teemly) alternatives.
13. **Smallest pilot:** see `12_MVP_AND_PILOT_PLAN.md` — one autonomous-college department lab exam, shadow mode.
14. **First institution:** an autonomous engineering college (CSE/AIML) via a HOD champion + exam controller.
15. **Build / narrow / pivot / abandon:** **Narrow** to lab-practical operations; run Gate 0 validation first; **abandon** if Gate 0 fails.

## Scores (1–10; higher = more attractive, except competition where high = intense)
| Dimension | Score | Why |
|---|---|---|
| Problem severity | 5 | Failures are real and visible, but lab-specific pain unevidenced |
| Market demand | 5 | Large number of colleges; willingness to pay unknown |
| Competition intensity | 8 | CodeTantra, Eklavvya, Mettl, Teemly, Moodle, Codio |
| Differentiation | 4 | Mostly combinations of existing features; scheduling + LAN reliability may help |
| Technical feasibility | 7 | Doable by a small team except sandbox security and AI extraction quality need care |
| Institutional sales feasibility | 4 | Long cycles, relationships, incumbent references |
| Revenue potential | 5 | Modest ACV; scale needs many colleges |
| Overall attractiveness | **4** | Not compelling as briefed; conditional on discovering a real, unserved lab pain |

## What would change my mind
Up: ≥5 colleges describing the scheduling/lab pain as unsolved by current tools, with LOIs. Down: incumbent demos covering scheduling+randomization well, or colleges refusing to pay beyond free tools.
