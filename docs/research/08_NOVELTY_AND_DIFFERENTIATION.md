# 08 — Novelty and Differentiation

Confidence: **Low–Medium.** "Existing products" column reflects only what I could verify; "?" means I couldn't determine it, not that it's absent. Nothing here is technical novelty in the research sense; at best it is product/operational differentiation.

| # | Capability | Existing products | Current gap (evidence) | Difficulty | Buyer value | Copyable? | Standalone or feature? | Potential |
|---|---|---|---|---|---|---|---|---|
| 1 | AI paper → validated interactive exam | ? (no incumbent evidence found; Eklavvya/Mettl have bulk upload, depth unknown) | Unverified; OCR on messy Indian scans/math is hard; hallucinated answer keys are a real risk | High (quality), Med (build) | High *if accurate*; saves faculty hours | Yes, by anyone with an LLM | **Feature** | Medium, but fragile — LLM access is commoditized |
| 2 | Cross-department/lab scheduling engine | Eklavvya/CodeTantra dashboards (V); depth unknown | Unknown; plausible gap since this is ERP-like pain | Medium (solver + UX) | High for exam cells; **bound to real constraints (seats, faculty, rules)** | Moderate; requires domain data | Could be a wedge | **Medium–High, needs validation** |
| 3 | Fair randomization for neighbours | Codio, Moodle pools, Mettl (likely) | Solved in principle; **difficulty-equivalence is researched and hard** (UIUC) | Medium | High in labs | Yes | Feature | Low–Med |
| 4 | Parameterized coding questions | Codio (Nov 2022) | Rare in Indian tools (unverified); strong vs cross-batch sharing | High (authoring burden on faculty) | High but faculty must author templates | Moderate | Feature w/ real moat only if authoring is easy | Medium |
| 5 | Multi-language browser IDE | CodeTantra, Teemly, HackerRank, Codio, Judge0-based tools | Commodity | Low–Med | Table stakes | Easy | Feature | **None** |
| 6 | Unified theory + practical engine | Moodle, Mettl, Eklavvya (partly) | Practical depth in generalists is thin (hypothesis) | Medium | Medium | Easy-ish | Positioning | Low |
| 7 | Crash/network recovery | Everyone claims; DU/Pune failures show reality | Real, but claims are cheap and proof needs track record | Medium | High after one failure | Moderate | Reliability brand, earned slowly | Medium (trust) |
| 8 | Institution-specific workflows w/o custom dev | Often sold as customization | Unknown | High (config engine) | High in India | Hard | Platform-like | Medium, high build cost |
| 9 | Transparent audit trail/evidence | Partial in proctoring tools | Student-facing receipts are rare *(hypothesis)* | Low–Med | Medium (disputes) | Easy | Feature | Low |
| 10 | Proven 3k concurrency | Moodle/UniSA proved 4k | Not a gap technically | Medium | Medium | Easy | Table stakes | Low |
| 11 | On-prem / LAN-local mode | Eklavvya add-on (V), Moodle | Possibly under-served for lab exams; ops-heavy | Med–High | High where internet is poor | Moderate | Wedge candidate | Medium |
| 12 | AI-assisted evaluation | Eklavvya subjective workflow (V); CodeGrade-like tools | Descriptive-answer AI grading is trust-sensitive | High | High faculty-time value | Yes | Feature | Medium, but legal/trust risk |
| 13 | ERP/student-system integration | Sold as custom work | Heterogeneous ERPs make it a services trap | High | High | Hard | Services-heavy | Medium |

## Honest assessment
- Combining existing features is not novelty. Items 5, 10 are commodity; 3, 9 are features; 1 is easily replicated.
- The only combinations with plausible defensibility are **#2 (scheduling) + #11 (LAN-local reliability) + #4 (parameterized coding)** aimed at *lab practical exams* — and each needs customer validation, since an incumbent may already do them.
- **Distribution, trust and references beat features** in institutional sales; incumbents have a head start.
