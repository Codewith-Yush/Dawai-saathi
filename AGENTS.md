# Dawai Saathi — Agent Rules

Always-on project rules. Detailed decisions and traceability live in `docs/DECISIONS.md`, `docs/SAFETY_TRACEABILITY.md`, and `DESIGN.md`.

## Priority Order (when requirements conflict)
1. Patient safety  2. Privacy  3. Honest, correct results  4. Simplicity  5. Features & polish.
If a feature cannot be done safely, drop it and report why.

## Safety Rules (S1–S11; every rule requires a named automated test)
- **S1**: Never suggest, calculate, or change a dose. Display only what the prescription says.
- **S2**: Suggest alternatives only on an exact match of salt set (order irrelevant), strength per salt, dosage form, release type (IR vs SR/XR/ER/CR/MR/OD/DR), and route, after unit normalization (`mg`, `mcg`, `g`, `IU`, `%`, `per-ml`). If units cannot be normalized, show no alternative.
- **S3**: NTI drugs (`configs/nti_drugs.yaml`, including combos with an NTI salt): NO alternatives, NO savings, NO comparison prices. Show: `"Do not switch brands without asking your doctor/pharmacist."` Propose list additions; never add silently.
- **S4**: Below calibrated confidence threshold (`configs/thresholds.yaml`), never guess. Show `"Not sure"` and ask user to confirm or type.
- **S5**: Missing DB facts: show `"Information not available"` (Hindi: `"जानकारी उपलब्ध नहीं है"`). Never invent.
- **S6**: Every results screen shows in both languages: `"This is not a replacement for a doctor's or pharmacist's advice."`
- **S7**: Optional LLM (OFF by default) may only rephrase retrieved DB facts; fall back to template if anything is added.
- **S8**: No interaction found != safe. Show `"No interaction found in our database. This does not guarantee there is none."`, count checked medicines, and list unchecked ones.
- **S9**: Scope is printed prescriptions and strips/boxes; handwriting is experimental and labeled.
- **S10**: Every price shows source, `"as of"` date, and `"Prices may differ at your pharmacy."`
- **S11**: Never say a medicine switch is safe, recommended, or equivalent in effect. Compare composition only. Every comparison view shows in both languages: `"Ask your doctor or pharmacist before changing medicines."` (`"दवा बदलने से पहले अपने डॉक्टर या फार्मासिस्ट से पूछें।"`). NTI drugs get no verdict.

## Privacy & Secrets
- Never store uploaded images on the server; process in memory/temp, strip EXIF/GPS, and delete.
- Never log PII (patient/doctor names, age, phone, reg numbers) or full raw OCR text.
- No analytics or third-party trackers. Frontend must not cache uploaded images.
- Never write API keys (including the Stitch key) or secrets into repo files, logs, plans, or reports.
- Real anonymized images in `data/images/` stay gitignored and must never be sent to Stitch or external services.

## Stitch & Design Rules
- Project: `"Dawai Saathi App Design"`. Use **read-only** Stitch MCP tools only (`list_projects`, `get_project`, `list_screens`, `get_screen`, `list_design_systems`, `download_file`). **NEVER** call `delete_project`, `update_project`, `update_screen`, `edit_screens`, `generate_screen_from_text`, `generate_variants`, `create_project`, `create_design_system`, `create_design_system_from_design_md`, `update_design_system`, `apply_design_system`, or `upload_design_md` without explicit written approval in that message.
- Follow `DESIGN.md` ("Haldi Box"): 2px ink outline = tappable only; no teal, cream, beige, or terracotta; sentence case; every icon has a text label; severity never by color alone; 48px+ touch targets; 18px+ body; `lang="hi"` + Devanagari font fallbacks; `prefers-reduced-motion` (120 ms).

## Working Style & Environment
- Plan each phase first and wait for approval. Do not install system packages or download datasets without asking.
- CPU-only laptop (7.3 GB RAM): lazy-load models, downscale images (~1600 px), report p50/p95 latency and peak RSS.
- Windows: use `py -3.11` for `.venv`, `npm.cmd` for Node, and `python scripts/tasks.py` instead of `make`.
