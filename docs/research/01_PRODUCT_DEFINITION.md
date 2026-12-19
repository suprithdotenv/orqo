# 01 — Product Definition

Status: definition derived from the brief, **sharpened by what the research did and did not support**. Not a spec.

## Original vision
AI-powered operating system for the full exam lifecycle (ingest → schedule → randomize → deliver → monitor → evaluate), India-first, 2–3k concurrent students, usable by non-technical faculty.

## Decomposed into separable products
| Module | Separate product? | Research verdict |
|---|---|---|
| A. Document→exam (reconstruct) and A'. Question generation | Two different capabilities; do not conflate. Reconstruct needs fidelity + review; generate needs pedagogical quality + answer-key verification | Reconstruct first. Generate stays as labelled drafts. Accuracy unmeasured. |
| B. Scheduling engine | Distinct, solver-based | Most plausible gap; unverified |
| C. Randomization | Engine + authoring | Known problem; difficulty equivalence is the hard part (UIUC) |
| D. Coding environment + sandbox | Commodity editor; hard sandbox | Table stakes; high security duty |
| E. Integrity/monitoring | Tiered | Essential audit log yes; invasive proctoring no |
| F. Admin/faculty UX | The real product surface | Where differentiation would have to live |

## Principles
- Faculty approves everything before publish; no auto-publish of AI output.
- Server-authoritative timing and submissions.
- Privacy by tier (essential / optional / intrusive); DPDP-aligned.
- Never run student code on app servers.

## Candidate positioning (to be tested, not asserted)
"The lab-practical exam runner for Indian engineering colleges: schedule batches across limited lab seats, give every seat a fair different paper, and mark programs automatically — reliable even on a college LAN." This is narrower than the brief by design.

## Non-goals (now)
General LMS, remote mass-proctoring, mobile exam app, ERP replacement, descriptive-answer auto-grading.
