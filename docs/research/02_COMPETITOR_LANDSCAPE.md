# 02 — Competitor Landscape

Legend: **V** = vendor claim only, **?** = unknown (not investigated or not found — *not* "absent"). Sources in `13_SOURCE_REGISTER.md`. Confidence is **Low–Medium overall**: I read search summaries, not demos or manuals.

## Competitor notes

### CodeTantra (India) — the most direct threat
- Target: engineering colleges. Coding labs, lab-record verification, online coding exams, AI proctoring (V). Adoption: "~400 institutions" (older) vs ">200 institutions, 1M+ students" (2026 article) — contradiction. IIIT Hyderabad used it in 2020-21; MRCET, GPREC documents exist (college-published, somewhat independent evidence of real use). AICTE/MHRD MoU claimed (V).
- Unknown: pricing, concurrency tested, randomization depth, AI paper ingestion, scheduling engine, on-prem, complaints.
- **Implication:** the "coding lab + exam for Indian engineering colleges" slot is occupied by an incumbent with real distribution. This is the central commercial fact.

### Eklavvya (Splashgain, India)
- Target: universities, entrance exams, boards. University exam management, remote/image proctoring (suited to low bandwidth), secure browser, subjective evaluation with on-screen marking, hall tickets, role-based access (V). Named clients incl. Datta Meghe, NMIMS, Sharda; a quote claims Mumbai University 500k+ students (V, vendor-quoted).
- Pricing: public credit model, one credit = one candidate × one exam, annual subscription; add-ons (LMS, on-prem, app) raise price (V, pricing page).
- Unknown: coding environment depth, AI paper ingestion.

### Teemly (India)
- Founded 2022 per a listing; browser coding tests with test cases; from ₹4,999 excl. GST (third-party listing). Almost no public information. Unknown for everything else. **Low confidence.**

### Mercer | Mettl (India/global)
- Large assessment vendor; Secure Exam Browser, proctoring, coding assessments (V). Custom pricing; one reviewer says "very expensive compared to Eklavvya" (anecdote). Strong in corporate hiring and entrance exams; less a lab-practical tool *(background knowledge)*.

### Others in results
- Talview (proctoring + coding environment, V), ExamOnline (AI proctoring; a reviewer wanted an inbuilt coding console), Proctorly.ai, Codio (random + parameterized assessments — documented), Moodle + Safe Exam Browser (free, widely used, no native coding sandbox without plugins).

### Not investigated at all (honest gaps)
C-DAC e-Mulyankan (almost nothing verifiable found), Mindlogicx IntelliEXAMS, WOCLO, ProctAI, HackerRank, CodeGrade, Inspera, Respondus, TestWe, ExamSoft, Canvas integrations. *(Background knowledge, unverified: HackerRank/CodeGrade/Codio are coding-focused with strong auto-grading; Inspera/ExamSoft are Western high-stakes platforms; none are India-priced.)*

## Comparison matrix (V = vendor claim; ? = unknown)
| Capability | CodeTantra | Eklavvya | Teemly | Mettl | Moodle+SEB | Codio |
|---|---|---|---|---|---|---|
| Coding editor + auto-eval | V | ? | V | V | plugin only | documented |
| AI paper → exam ingestion | ? | ? | ? | ? | no | ? |
| Scheduling across labs/batches | V (dashboards) | V (univ. mgmt) | ? | V | manual | ? |
| Randomized per-student papers | ? | ? | ? | V (likely) | quiz random Qs | documented incl. parameterized |
| Proctoring | V | V | ? | V | SEB only | ? |
| Subjective evaluation | ? | V | ? | V | yes | ? |
| On-prem/hybrid | ? | V (add-on) | ? | ? | self-host | ? |
| Public pricing | no | credit model | from ₹4,999 | no | free | ? |

## The key question
*If a college can buy CodeTantra/Eklavvya/Teemly, why buy ours?*

**Evidence-based answer: there is no convincing answer yet.** Every feature in the brief is claimed by at least one incumbent or is documented elsewhere (Codio parameterization, Moodle randomization). What I could *not* find is evidence that any incumbent does well: (a) a scheduling engine that fits N students into M lab seats across batches with clash detection; (b) AI conversion of messy scanned papers with human approval; (c) strong LAN-local operation. These are **unverified gaps, not proven gaps** — an incumbent demo may close them. Verify by sitting through demos and talking to colleges that use these tools.
