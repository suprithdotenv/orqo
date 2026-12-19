# 03 — Indian Market Problems

Confidence: **Low–Medium.** Evidence is news reports of large public-university exam failures; almost nothing on college-lab practicals.

## Documented (news) incidents
| Incident | What happened | Source type | Relevance |
|---|---|---|---|
| Delhi University OBE, 2020 | Mock tests hit 504 errors; portal crashed repeatedly during real exams; a student couldn't upload with a minute left; DU then accepted email submissions | News (Careers360, Newslaundry, HT) | Synchronized load + upload failures. COVID remote setting, not lab. |
| Univ. of Pune MBA online exam | ~4,000 first-year students; exam cancelled after server slowdown (year not shown) | News (Elets) | ~Our target scale (3–4k), failure by a vendor/university system |
| Mumbai Univ. PhD/LLM entrance | 90-min delay, one centre cancelled, centre-based | News (FPJ) | Lab/centre-based failures happen |
| Samarth portal, 2026 | Admissions/exam-form errors across several universities | News (Careers360) | ERP-side fragility; integration risk |

**Reading:** exam-day failure at 3–4k concurrent is a real, recurring headline risk. But these are mostly *state/central university portals*, not the product category we'd sell; they show the *consequence* of failure, not that customers will pay a startup to avoid it.

## VTU / autonomous colleges
- Only COVID-era circulars found: VTU allowed online internals; lab exams/viva by *internal* examiners from the same college; viva online "preferably". Whether online lab exams are current policy in 2026 is **unknown**.
- *Hypothesis (unverified):* most practical exams are still conducted on lab PCs with paper records and manual evaluation; marks reconciliation is manual. This is exactly what needs field validation.

## Build vs buy — reasons colleges build in-house
**No evidence found.** Candidate reasons (cost, ERP integration, data control, procurement, vendor lock-in) are hypotheses only. Peripheral evidence: academic papers/hobby projects (e.g., IJRASET "CodeMitra", Devpost "LearnIQ", dev.to "Labper", SCITEPRESS 2025 practical-exam paper) show students/faculty building lab-exam tools — suggests in-house DIY is common but says nothing about why.

## Pain-point template (to be filled by interviews)
| Pain | Who | Frequency | Workaround | Impact | Pays? | Evidence now |
|---|---|---|---|---|---|---|
| Server crash at exam start | Exam cell | rare but visible | postpone / email | high reputational | via univ. budget? | News only |
| Manual evaluation of many programs | Faculty | every lab exam | manual | time | indirect | Hypothesis |
| Batch/lab timetabling | Lab in-charge/HOD | each internal | spreadsheets | time | unknown | Hypothesis |
| Neighbour copying | Faculty | common? | seating | integrity | unknown | General research only (ASEE, Auckland) |
| Low-end PCs / OS mix | IT admin | constant | — | blocks browser-heavy tools | n/a | Hypothesis |

## Market structure (partly background knowledge)
Affiliating-university model: the university sets exam rules, colleges execute internals/labs. So **lab internals sit with the college (HOD/principal, small budgets), semester practicals sit with the university** (tenders, slow). The two have very different sales processes. Unverified.
