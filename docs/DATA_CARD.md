# Data Card — Dawai Saathi (Phase 1)

This document records the datasets ingested in Phase 1, their provenance, `as_of_date`, known limitations, and safety/verification constraints.

## 1. Sources Summary

| Source | File(s) | Granularity | `as_of_date` | Raw Rows | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **NPPA** (Pharma Sahi Daam) | `nppa/All Drugs Ceiling Prices.csv` | Molecule / formulation | `2026-12-08` (from header `DATE` row, DD/MM/YYYY) | 915 | Ceiling price (excluding taxes) per unit; parsed unit prices e.g. `0.28 (1 Tablet)` |
| **PMBJP** (Jan Aushadhi) | `pmbjp/Product List.csv` | Generic SKU | `unknown` (pending user-provided portal download date) | 2,453 | Wrapped multi-line `Generic Name` / `Unit Size` merged; MRP incl. tax |
| **Kaggle A–Z Medicines** | `kaggle/A_Z_medicines_dataset_of_India.csv` | Brand | `2022-11` | 253,973 | Flagged fallback MRP only; `short_composition1` + `short_composition2` only |
| **Kaggle Usage/Side Effects** | `kaggle/medicine_dataset.csv` | Brand | `unknown` | 248,218 | Optional uses & side effects; `substitute0`–`substitute4` **explicitly ignored** |
| **DDInter** | `ddinter/ddinter_downloads_code_{A,B,D,H,L copy,P,R,V}.csv` | Salt–salt interaction | `unknown` | 222,383 | Deduplicated to **160,235** unique pairs (0 level conflicts) across **1,939** drugs |

## 2. DDInter Coverage Gap (Safety Rule S8)

- DDInter's download page only provides ATC groups **A, B, D, H, L, P, R, V**.
- ATC groups **C** (Cardiovascular), **G** (Genitourinary), **J** (Anti-infectives), **M** (Musculoskeletal), **N** (Nervous system), and **S** (Sensory organs) are **not downloadable**.
- After order-independent deduplication across the 8 available files:
  - **160,235** unique drug pairs (vs **236,834** associations stated on DDInter's website — **67.66%** coverage; **76,599** associations missing).
  - **0** severity level conflicts (`Major` > `Moderate` > `Minor` > `Unknown`).
  - **1,939** unique drug names.
- **Required behavior:**
  - Salts that appear nowhere in DDInter must be placed in the **"Could not check"** list, never under "No interaction found".
  - S8 message: *"No interaction found in our database. This does not guarantee there is none, and our data does not cover every medicine group."*

## 3. Composition Verification Tiers (Safety Rules S2, S11)

- `A_Z_medicines_dataset_of_India.csv` only exposes `short_composition1` and `short_composition2`, which truncates 3+ salt combinations.
- NPPA and PMBJP are generic-level sources and **cannot** verify a Kaggle brand's complete composition (a 3-salt brand could match a 2-salt generic on its first two salts).
- Therefore, until an independent **brand-level** source with complete composition is added, all 2-salt Kaggle rows are classified as **`two_salt_unverified`**:
  - Show composition **"as listed"**.
  - **No alternatives** and **no compare verdict** (S2, S11).
  - Single-salt Kaggle rows (`single_salt`) and generic PMBJP/NPPA entries remain valid on the generic side of an alternative.

## 4. Price Priority & Disagreements (Safety Rule S10)

1. NPPA ceiling price (excluding taxes, per unit)
2. PMBJP Jan Aushadhi MRP (including taxes)
3. Kaggle MRP (flagged fallback only, `as_of_date: 2022-11`)

Every displayed price must include its source, `as_of_date`, and *"Prices may differ at your pharmacy."*
