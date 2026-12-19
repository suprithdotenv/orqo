# 13 — Source Register & Research Log

All sources accessed **2026-12-18** via the WebSearch tool (search-result summaries only; **I did not open or read the full pages**). Evidence labels: **[V]** vendor claim, **[I]** independent/primary, **[N]** news, **[F]** forum/anecdote, **[T]** third-party listing.

## Honest disclosure of research limits (read first)
- This was **not** a 60–75 minute session. It was ~16 web searches in two parallel batches, plus synthesis. The 60-minute requirement could not be met; I will not pretend otherwise.
- Searches returned summaries, not full page reads. Nothing here was verified against full documents.
- **No direct Reddit/X/Quora/YouTube posts were found.** One Reddit-targeted search returned only general cheating anecdotes (US/NZ context), nothing on Indian lab exams. Section 04 therefore contains **no** student/faculty quotes. Any "pain point" there is a hypothesis unless tied to a source below.
- No product demos, manuals, screenshots, or customer interviews were inspected. Competitor feature tables are therefore mostly **unknown**, not "no".
- Statements marked *(background knowledge)* in other files come from my training, not from this session's sources, and need verification.

## Research log (topics → what was found)
| # | Topic | Result | Confidence |
|---|---|---|---|
| 1 | Eklavvya | Splashgain product; remote/image proctoring, secure browser, subjective eval, univ. exam mgmt; named clients are vendor-reported | Med (vendor) |
| 2 | CodeTantra | Coding lab + proctored exam; "~400" (older) vs ">200 institutions, 1M+ students" (2026 article) — **contradiction** | Med-Low on numbers |
| 3 | Teemly | Almost no public info; Techjockey listing: founded 2022, browser coding tests, from ₹4,999 excl. GST | Low |
| 4 | Judge0 | Sandbox escape CVEs fixed in 1.13.1; GPL-3.0 | High (CVEs), Med (license reading) |
| 5 | Piston | MIT per index; last push Feb 2025 in snapshot; current status unverified | Low |
| 6 | DPDP Rules 2025 | Notified Nov 2025; ~18-month phase-in; educational-institution carve-outs limited to defined purposes | Med (no gazette read) |
| 7 | Exam portal failures | DU OBE 2020, Pune MBA, Mumbai Univ. PhD/LLM entrance, Samarth portal 2026 | Med (news) |
| 8 | Moodle load | UniSA 6-week load test; start-spike is the risk; forum rules of thumb | Med-Low |
| 9 | Proctoring efficacy | Twente Proctorio study n=30; Duolingo WIP; EFF | Med (small studies) |
| 10 | e-Mulyankan | Almost nothing verified | Low |
| 11 | Pricing | Eklavvya credit model; Mettl custom; CodeTantra unknown | Med |
| 12 | VTU lab exam rules | Only COVID-era circulars found; current rules unknown | Low |
| 13 | Safe Exam Browser | MPL; Windows/macOS/iOS only; lighter checks acceptable in managed labs | Med |
| 14 | Randomized exams | Codio random/parameterized; UIUC research on difficulty variance | Med |

## Contradictions noted
- CodeTantra institution count: ~400 vs >200. Unresolved.
- DPDP notification date: 13 vs 14 Nov 2025 across sources.
- Eklavvya "credit" pricing vs a third-party "$600/yr" figure — the latter is usage-dependent and unverified.

## Sources
- Eklavvya: https://www.eklavvya.com/university-examination-management/ , https://www.eklavvya.com/pricing , https://www.capterra.in/software/1019111/eklavvya- [V/T]
- CodeTantra: https://theinterview.world/?p=9071 , https://www.bizzbuzz.news/education/bits-alumni-led-codetantra-powers-ai-based-coding-education-1387339 , https://www.iiit.ac.in/naac/bestpratices-2021/ , https://www.gprec.ac.in/cse innovation teaching/Codetantra_VSH.pdf [V/I-college]
- Teemly: https://www.techjockey.com/detail/teemly [T]
- Mettl: https://mettl.com/pricing/ , https://mettl.com/online-exam-software-system/ [V]
- Judge0 CVEs: https://www.securityweek.com/critical-vulnerabilities-in-judge0-lead-to-sandbox-escape-host-takeover/ , https://nvd.nist.gov/vuln/detail/CVE-2024-29021 , https://tantosec.com/blog/judge0/ [I]
- Judge0 license: https://github.com/judge0/judge0 , https://ce.judge0.com/ [I]
- Piston: https://awesome.ecosyste.ms/projects/github.com%2Fengineer-man%2Fpiston [T]
- DPDP: https://pib.gov.in/PressReleasePage.aspx?PRID=2190655 , https://www.barandbench.com/view-point/meity-notifies-final-digital-personal-data-protection-rules-2025 [I/legal commentary]
- Portal failures: https://news.careers360.com/du-obe-chaos-and-panic-reign-over-final-year-exams , https://www.newslaundry.com/2020/07/09/delhi-universitys-online-mock-exams-are-a-disaster-students-claim , https://digitallearning.eletsonline.com/?p=34829 , https://www.freepressjournal.in/education/watch-mumbai-university-phd-llm-entrance-test-faces-90-minute-delay-due-to-technical-glitch-chaos-at-thakur-college-dombivli-exam-centres , https://news.careers360.com/samarth-portal-glitches-mar-admissions-exams-payment-2026-tiss-patna-university-bhu-bbau-du-cuet-13000-institutes-1-8-cr-students [N]
- Moodle/load: https://www.itnews.com.au/news/how-the-university-of-south-australia-scaled-its-systems-for-all-online-exams , https://moodle.org/mod/forum/discuss.php?d=404539 , https://city-uk-ett.libguides.com/staff/moodle/quiz/performance-concurrent [N/F]
- Proctoring: https://www.scitepress.org/Papers/2021/103996/103996.pdf , https://aclanthology.org/2025.aimecon-wip.11 , https://arxiv.org/pdf/2406.18900 , https://www.eff.org/deeplinks/2021/06/long-overdue-reckoning-online-proctoring-companies-may-finally-be-here [I/advocacy]
- SEB: https://safeexambrowser.org/about_overview_en.html , https://docs.moodle.org/503/en/Safe_Exam_Browser [I]
- Randomization: https://docs.codio.com/instructors/authoring/assessments/random.html , https://zilles.web.engr.illinois.edu/papers/exam_variant_sigcse_2022.pdf , https://peer.asee.org/33228.pdf [I/V]
- VTU: https://www.deccanherald.com/india/karnataka/be-students-to-take-online-test-for-internal-assessment-828652.html [N, 2020]
- Lab cheating research: https://nemo.asee.org/public/conferences/365/papers/47322/download , https://researchspace.auckland.ac.nz/bitstream/handle/2292/67689/2023210926.pdf [I]

## Unanswered questions (must be answered by field work, not desk research)
Current VTU/autonomous lab-exam rules; real procurement process and budgets; CodeTantra/Teemly real pricing; whether colleges that "built in-house" did so and why; actual cheating prevalence in Indian labs; lab LAN/hardware reality; OCR accuracy on Indian-style scanned papers; Piston current maintenance.
