# 12 — MVP and Pilot Plan

**Gate 0 (before any code): complete the interview programme and demos of competitors.** Do not build until Gate 0 passes (see criteria below).

## Gate 0 — validation (4–8 weeks, no code)
- 25–40 interviews across ≥8 colleges per `10_CUSTOMER_DISCOVERY_INTERVIEWS.md`.
- Sit through demos of CodeTantra, Eklavvya, Teemly; ask customers of each what they dislike.
- Collect 10+ real lab question papers and the actual scheduling spreadsheets to see the data.
- Benchmark OCR/VLM extraction on those papers (accuracy after human review time vs manual typing time).
- **Pass criteria:** ≥5 faculty/HODs describing a recent, costly lab-exam failure *unsolved by an existing tool*; ≥2 institutions willing to sign an LOI or pay for a pilot; identified a named budget owner.

## Smallest viable product worth piloting (only if Gate 0 passes)
**Lab practical exam runner for one department of an autonomous engineering college:**
1. Faculty uploads paper → AI-assisted extraction with mandatory review (small set of question types: MCQ, short answer, coding).
2. Coding questions in 3 languages (C, C++/Java, Python) with hidden tests and partial marks, in an isolated runner.
3. Batch scheduler for lab seats with clash detection and one-click reschedule + notices.
4. Per-student randomized papers (seeded, topic/difficulty-balanced); parameterized templates for a few question types.
5. Autosave/recovery; admin pause/extend; essential audit log; marks export to CSV/ERP format.
6. **Out of scope:** webcam/face proctoring, mobile, descriptive AI grading, multi-campus, ERP integrations.

## Pilot design
- Target: one autonomous college's CSE/AIML department (a few hundred students), internal lab test; run **alongside** the existing process first (shadow mode).
- Measure: faculty hours to create + grade vs baseline; incident count; recovery time; student-reported issues; marks reconciliation errors.
- Load test to 1.5× expected concurrency before the pilot.
- Success: measurable faculty time saved, zero lost submissions, and a signed paid renewal/expansion intent.
- Then repeat in 2 more colleges before any investment in scale.

## Who to approach first
Autonomous college (own exam rules, shorter decision chain), through a HOD champion + exam controller. Avoid university tenders initially.
