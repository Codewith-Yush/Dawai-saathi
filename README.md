# Dawai Saathi (दवाई साथी)

An India-focused, privacy-first, CPU-only medicine assistant (MSc Data Science portfolio project).

> **Medical Disclaimer:** This is not a replacement for a doctor's or pharmacist's advice.

## Scope
- Reads **printed** prescriptions and medicine strips/boxes via OCR (handwriting is experimental).
- Human-in-the-loop confirmation before any lookup.
- Maps brands to exact salt compositions, finds cheaper same-composition alternatives (highlighting Jan Aushadhi / PMBJP), compares old vs. new medicines on composition only, checks drug-drug interactions, and explains medicines in plain English and Hindi using database facts only.

## Project Layout
```text
dawai-saathi/
  AGENTS.md              # Always-on agent rules
  DESIGN.md              # Haldi Box design tokens (added in Phase 7A)
  configs/               # NTI drug list and calibrated thresholds
  data/                  # raw, interim, processed, annotations, synthetic, images (gitignored)
  src/                   # Modular pipeline (preprocessing, ocr, ner, matching, alternatives, compare, interactions, explain, evaluation, common)
  api/                   # FastAPI backend
  app/                   # React PWA + app/design/ (Stitch exports)
  docs/                  # DECISIONS.md, SAFETY_TRACEABILITY.md
  reports/               # Evaluation outputs (JSON + markdown)
  scripts/               # Cross-platform task runner & pre-commit checks
  tests/                 # Automated unit, integration, and safety tests
```

## Setup (Phase 0)
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/tasks.py check
```

## Current Status
- **Phase 0** in progress: repository scaffold, tooling, CI, and safety traceability skeleton.
