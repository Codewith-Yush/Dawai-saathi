# Architecture & Engineering Decisions

Short log of key technical decisions for Dawai Saathi.

---

## ADR-001: Python 3.11 Virtual Environment on Windows
- **Context:** System default `python` is 3.14.8. An initial `py --list` check listed `3.11` as an installable launcher target, but `py -0p` confirmed Python 3.11 was not yet installed on the machine.
- **Decision:** User will install Python 3.11 manually; pin `.venv` to `py -3.11 -m venv .venv` and target `py311` in `pyproject.toml` and CI.

## ADR-002: Cross-Platform Task Runner & Node Invocation on Windows
- **Context:** `make` is not installed on Windows, and PowerShell ExecutionPolicy blocks `npm.ps1`.
- **Decision:** Use `scripts/tasks.py` as a cross-platform task runner (`py -3.11 scripts/tasks.py <task>`) and invoke Node tooling via `npm.cmd`. Enforce LF line endings via `.gitattributes` (with CRLF for `.ps1`/`.bat`/`.cmd`).

## ADR-003: Pre-Commit Privacy & Secret Scanning
- **Context:** Real anonymized prescription images in `data/images/` must never be committed, and API keys (e.g., Stitch `AQ.` keys) must never enter git history.
- **Decision:** Use a local Python pre-commit hook (`scripts/precommit_checks.py`) that runs offline on Windows with zero extra binaries to (1) block any image files staged under `data/images/` and (2) scan staged text files for common secret/key patterns.

## ADR-004: Docker Desktop Evaluation Before Phase 6
- **Context:** Docker is not currently installed, and the development laptop has 7.3 GB RAM (CPU-only).
- **Decision:** Install nothing in Phase 0. Before Phase 6, test whether Docker Desktop is workable within 7.3 GB RAM. If it is too heavy, build and test the Docker image in GitHub Actions and run the app locally without Docker.

## ADR-005: Peak Memory (RSS) in Phase 2 OCR Benchmark
- **Context:** With 7.3 GB total RAM and CPU-only deployment targets, OCR engine memory footprint is a hard constraint alongside accuracy and latency.
- **Decision:** Measure and report peak RSS memory alongside CER/WER and p50/p95 latency in the Phase 2 OCR benchmark.

## ADR-006: `AGENTS.md` Without `GEMINI.md` Override
- **Context:** In Antigravity, `GEMINI.md` takes precedence over `AGENTS.md`.
- **Decision:** Keep all always-on rules in a concise root `AGENTS.md` and do not create a competing `GEMINI.md`.

## ADR-007: Phase 1 Data Sources, Manual Download & Price Priority
- **Context:** Datasets must have verified URLs, licences/terms, and latest data dates before ingestion, and prices must never be silently mixed across sources (Rule S10).
- **Decision:** Approved sources are NPPA (Pharma Sahi Daam), PMBJP (Jan Aushadhi), Kaggle (specific dataset chosen by user), and DDInter (pending terms review). WHO ATC and RxNorm are dropped for now; salt normalization will use composition columns plus a small synonym table. User downloads all datasets manually via browser. Price priority: (1) NPPA ceiling price, (2) PMBJP price for Jan Aushadhi items, (3) Kaggle MRP as a flagged fallback only, with disagreement rates reported.

## ADR-008: Frontend Toolchain Version Verification in Phase 7
- **Context:** Node.js `v26.11.1` is installed.
- **Decision:** Re-verify exact Vite, Vitest, and Tailwind CSS compatibility against Node 26 using `npm.cmd view` at Phase 7 start rather than relying on Phase 0 web search notes.
