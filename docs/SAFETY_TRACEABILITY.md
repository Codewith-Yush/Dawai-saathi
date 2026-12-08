# Safety Traceability Matrix

Every safety rule (`S1`–`S11`) must map to at least one automated backend test (`@pytest.mark.safety("S#")`) and, where applicable, frontend Vitest tests tagged with `[S#]`.
`tests/test_safety_traceability.py` fails if any rule ID (`S1`–`S11`) is missing from this document (and in later phases, when tests are added, verifies the corresponding test markers).

| Rule ID | Rule Summary | Backend Test(s) | Frontend Test(s) | Status |
| :--- | :--- | :--- | :--- | :--- |
| S1 | Never suggest, calculate, or change a dose; display prescription text only | `planned (Phase 3/6)` | `planned (Phase 7B)` | Planned |
| S2 | Alternatives only on exact match of salt set, strength, form, release type, route (normalized units) | `planned (Phase 4)` | `planned (Phase 7B)` | Planned |
| S3 | NTI drugs: no alternatives, no savings, no comparison prices; show do-not-switch warning | `planned (Phase 4)` | `planned (Phase 7B)` | Planned |
| S4 | Below confidence threshold: never guess; show "Not sure" and ask user to confirm/type | `planned (Phase 3/6)` | `planned (Phase 7B)` | Planned |
| S5 | Missing DB facts: show "Information not available" / "जानकारी उपलब्ध नहीं है" | `planned (Phase 5/6)` | `planned (Phase 7B)` | Planned |
| S6 | Every results screen shows doctor/pharmacist disclaimer in English and Hindi | `planned (Phase 6)` | `planned (Phase 7B)` | Planned |
| S7 | Optional LLM (OFF by default) only rephrases retrieved DB facts; template fallback | `planned (Phase 5)` | `N/A` | Planned |
| S8 | No interaction record != safe; show coverage caveat ("No interaction found in our database. This does not guarantee there is none, and our data does not cover every medicine group."), checked count, and unchecked list (salts absent from DDInter go to could-not-check) | `planned (Phase 5/6)` | `planned (Phase 7B)` | Planned |
| S9 | Scope is printed prescriptions & strips/boxes; handwriting labeled experimental | `planned (Phase 2/6)` | `planned (Phase 7B)` | Planned |
| S10 | Every price shows source, "as of" date, and pharmacy price caveat | `planned (Phase 4/6)` | `planned (Phase 7B)` | Planned |
| S11 | Never say switch is safe/recommended; composition-only comparison + bilingual ask-doctor footer; no verdict for NTI | `planned (Phase 4)` | `planned (Phase 7B)` | Planned |
