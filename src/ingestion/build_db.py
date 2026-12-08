"""Build the Phase 1 canonical SQLite database and generate matching/coverage reports."""

from __future__ import annotations

import json
import random
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.common.normalization import (
    UNKNOWN,
    SaltComponent,
    SaltSynonyms,
    forms_compatible,
    is_nti_product,
    load_nti_salts,
    make_salt_set_key,
    normalize_dosage_form,
    normalize_release_type,
    normalize_unit_price,
    parse_kaggle_composition,
    parse_nppa_ceiling_price,
    parse_nppa_composition,
    parse_pmbjp_composition,
    release_types_compatible,
)
from src.ingestion.adapters import get_adapter, load_source_configs
from src.ingestion.db import init_db
from src.ingestion.ddinter import ingest_ddinter


def _make_base_salt_key(components: list[SaltComponent]) -> str | None:
    """Order-independent key using base_salt only (for salt-form mismatch diagnostics)."""
    if not components:
        return None
    parts: list[str] = []
    for c in components:
        if not c.salt.base_salt or c.strength is None:
            return None
        parts.append(f"{c.salt.base_salt}|{c.strength.value:g}|{c.strength.unit}")
    parts.sort()
    return " + ".join(parts)


def build_phase1_db(
    raw_dir: Path = Path("data/raw"),
    config_dir: Path = Path("configs"),
    db_path: Path = Path("data/processed/dawai_saathi.db"),
    report_path: Path = Path("reports/phase1_ingestion_report.json"),
) -> dict[str, Any]:
    """Ingest all approved Phase 1 sources into SQLite and compute matching/safety metrics."""
    t0 = time.perf_counter()
    configs = load_source_configs(config_dir / "column_mappings.yaml")
    synonyms = SaltSynonyms.from_yaml(config_dir / "salt_synonyms.yaml")
    nti_salts = load_nti_salts(config_dir / "nti_drugs.yaml")

    conn = init_db(db_path, reset=True)
    cur = conn.cursor()

    # Optional Kaggle uses / side effects lookup (substitutes explicitly ignored)
    uses_map: dict[str, tuple[str, str]] = {}
    uses_cfg = configs.get("kaggle_uses")
    if uses_cfg:
        for path in sorted(raw_dir.glob(uses_cfg.glob)):
            adapter = get_adapter(uses_cfg)
            for rec in adapter.iter_records(path):
                key = rec["name"].strip().lower()
                if key and key not in uses_map:
                    uses_map[key] = (rec.get("uses", "").strip(), rec.get("side_effects", "").strip())

    # Track records in memory for fast matching & diagnostics
    # Each entry: (product_id, name, comps, form, rel, tier, salt_key, base_key, is_nti)
    brands: list[dict[str, Any]] = []
    generics: list[dict[str, Any]] = []
    tier_counts: Counter[str] = Counter()
    nti_counts: Counter[str] = Counter()
    unit_price_counts: Counter[str] = Counter()

    def _insert_product(
        *,
        product_id: str,
        source: str,
        source_row_id: str,
        name: str,
        manufacturer: str | None,
        granularity: str,
        dosage_form: str,
        release_type: str,
        tier: str,
        salt_key: str | None,
        is_nti: bool,
        is_discontinued: bool,
        uses: str | None,
        side_effects: str | None,
        components: list[SaltComponent],
        price_row: tuple[float, float | None, str | None, str | None, str, str, int] | None,
    ) -> None:
        cur.execute(
            """
            INSERT INTO products (
                product_id, source, source_row_id, name, manufacturer, granularity,
                dosage_form, release_type, composition_tier, salt_set_key,
                is_nti, is_discontinued, uses, side_effects
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product_id,
                source,
                source_row_id,
                name,
                manufacturer,
                granularity,
                dosage_form,
                release_type,
                tier,
                salt_key,
                1 if is_nti else 0,
                1 if is_discontinued else 0,
                uses,
                side_effects,
            ),
        )
        salts_text_parts: list[str] = []
        for idx, comp in enumerate(components, start=1):
            cur.execute(
                """
                INSERT INTO product_salts (
                    product_id, salt_order, raw_salt, base_salt, salt_form,
                    canonical_salt, strength_value, strength_unit
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    product_id,
                    idx,
                    comp.salt.canonical,
                    comp.salt.base_salt,
                    comp.salt.salt_form,
                    comp.salt.canonical,
                    comp.strength.value if comp.strength else None,
                    comp.strength.unit if comp.strength else None,
                ),
            )
            salts_text_parts.append(comp.salt.canonical)

        cur.execute(
            "INSERT INTO products_fts (product_id, name, salts_text, source) VALUES (?, ?, ?, ?)",
            (product_id, name, " ".join(salts_text_parts), source),
        )
        if price_row is not None:
            price_inr, unit_price, unit_label, pack_label, price_basis, as_of_date, is_fb = (
                price_row
            )
            cur.execute(
                """
                INSERT INTO prices (
                    product_id, source, price_inr, unit_price_inr, unit_label,
                    pack_label, price_basis, as_of_date, is_fallback
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    product_id,
                    source,
                    price_inr,
                    unit_price,
                    unit_label,
                    pack_label,
                    price_basis,
                    as_of_date,
                    is_fb,
                ),
            )
            unit_price_counts[f"{source}:{'has_unit' if unit_price is not None else 'no_unit'}"] += (
                1
            )

    # 1. Ingest NPPA
    nppa_cfg = configs["nppa"]
    for path in sorted(raw_dir.glob(nppa_cfg.glob)):
        adapter = get_adapter(nppa_cfg)
        rows = list(adapter.iter_records(path))
        as_of = adapter.extracted_as_of_date or "unknown"
        for rec in rows:
            sl_no = rec["sl_no"]
            pid = f"nppa:{sl_no}"
            formulation = " ".join(rec["formulation"].split())
            ds = " ".join(rec["dosage_strength"].split())
            form = normalize_dosage_form(ds)
            rel = normalize_release_type(ds, form)
            comps = parse_nppa_composition(formulation, ds, synonyms)
            if not comps or any(c.strength is None for c in comps):
                tier = "unparsed"
            elif len(comps) == 1:
                tier = "single_salt"
            else:
                tier = "multi_salt_generic"

            salt_key = (
                make_salt_set_key(comps)
                if tier in {"single_salt", "multi_salt_generic"}
                and form != UNKNOWN
                and rel != UNKNOWN
                else None
            )
            base_key = _make_base_salt_key(comps)
            is_nti = is_nti_product(comps, nti_salts, (formulation,))
            parsed_price = parse_nppa_ceiling_price(rec["ceiling_price"])
            price_row = None
            if parsed_price is not None:
                unit_p, unit_l = (
                    (parsed_price.unit_price_inr, parsed_price.pack_unit)
                    if form != UNKNOWN
                    else (None, None)
                )
                # Normalize pack_unit via normalize_unit_price if available
                if unit_p is not None and unit_l is not None:
                    norm_p, norm_l = normalize_unit_price(
                        parsed_price.price_inr,
                        f"{parsed_price.pack_qty or 1} {unit_l}",
                        form,
                    )
                    unit_p, unit_l = norm_p, norm_l
                price_row = (
                    parsed_price.price_inr,
                    unit_p,
                    unit_l,
                    rec["ceiling_price"],
                    nppa_cfg.price_basis or "ceiling_ex_tax",
                    as_of,
                    0,
                )

            _insert_product(
                product_id=pid,
                source="nppa",
                source_row_id=sl_no,
                name=f"{formulation} ({ds})".strip(),
                manufacturer=None,
                granularity=nppa_cfg.granularity,
                dosage_form=form,
                release_type=rel,
                tier=tier,
                salt_key=salt_key,
                is_nti=is_nti,
                is_discontinued=False,
                uses=None,
                side_effects=None,
                components=comps,
                price_row=price_row,
            )
            tier_counts[f"nppa:{tier}"] += 1
            if is_nti:
                nti_counts["nppa"] += 1
            generics.append(
                {
                    "product_id": pid,
                    "source": "nppa",
                    "name": f"{formulation} ({ds})",
                    "comps": comps,
                    "form": form,
                    "rel": rel,
                    "tier": tier,
                    "salt_key": salt_key,
                    "base_key": base_key,
                    "is_nti": is_nti,
                    "unit_price": price_row[1] if price_row else None,
                    "unit_label": price_row[2] if price_row else None,
                    "price_basis": nppa_cfg.price_basis or "ceiling_ex_tax",
                }
            )

    # 2. Ingest PMBJP
    pmbjp_cfg = configs["pmbjp"]
    for path in sorted(raw_dir.glob(pmbjp_cfg.glob)):
        adapter = get_adapter(pmbjp_cfg)
        as_of = pmbjp_cfg.as_of_date or "unknown"
        for rec in adapter.iter_records(path):
            code = rec["drug_code"]
            pid = f"pmbjp:{code}"
            gname = rec["generic_name"].strip()
            form = normalize_dosage_form(gname)
            rel = normalize_release_type(gname, form)
            comps, tier = parse_pmbjp_composition(gname, synonyms)
            salt_key = (
                make_salt_set_key(comps)
                if tier in {"single_salt", "multi_salt_generic"}
                and form != UNKNOWN
                and rel != UNKNOWN
                else None
            )
            base_key = _make_base_salt_key(comps)
            is_nti = is_nti_product(comps, nti_salts, (gname,))

            price_row = None
            try:
                mrp_val = float(rec["mrp"].replace(",", ""))
            except ValueError:
                mrp_val = 0.0
            if mrp_val > 0:
                unit_p, unit_l = normalize_unit_price(mrp_val, rec["unit_size"], form)
                price_row = (
                    mrp_val,
                    unit_p,
                    unit_l,
                    rec["unit_size"],
                    pmbjp_cfg.price_basis or "mrp_incl_tax",
                    as_of,
                    0,
                )

            _insert_product(
                product_id=pid,
                source="pmbjp",
                source_row_id=code,
                name=gname,
                manufacturer="PMBJP Jan Aushadhi",
                granularity=pmbjp_cfg.granularity,
                dosage_form=form,
                release_type=rel,
                tier=tier,
                salt_key=salt_key,
                is_nti=is_nti,
                is_discontinued=False,
                uses=None,
                side_effects=None,
                components=comps,
                price_row=price_row,
            )
            tier_counts[f"pmbjp:{tier}"] += 1
            if is_nti:
                nti_counts["pmbjp"] += 1
            generics.append(
                {
                    "product_id": pid,
                    "source": "pmbjp",
                    "name": gname,
                    "comps": comps,
                    "form": form,
                    "rel": rel,
                    "tier": tier,
                    "salt_key": salt_key,
                    "base_key": base_key,
                    "is_nti": is_nti,
                    "unit_price": price_row[1] if price_row else None,
                    "unit_label": price_row[2] if price_row else None,
                    "price_basis": pmbjp_cfg.price_basis or "mrp_incl_tax",
                }
            )

    # 3. Ingest Kaggle A-Z
    k_cfg = configs["kaggle_az"]
    for path in sorted(raw_dir.glob(k_cfg.glob)):
        adapter = get_adapter(k_cfg)
        as_of = k_cfg.as_of_date or "unknown"
        for rec in adapter.iter_records(path):
            rid = rec["id"]
            pid = f"kaggle_az:{rid}"
            name = rec["name"].strip()
            pack = rec["pack_size"].strip()
            # Extract dosage form & release type from name + pack_size
            combined_text = f"{name} {pack}".strip()
            form = normalize_dosage_form(combined_text)
            rel = normalize_release_type(combined_text, form)
            comps, tier = parse_kaggle_composition(
                rec["composition_1"], rec["composition_2"], synonyms
            )
            salt_key = (
                make_salt_set_key(comps)
                if tier == "single_salt" and form != UNKNOWN and rel != UNKNOWN
                else None
            )
            base_key = _make_base_salt_key(comps)
            is_nti = is_nti_product(
                comps, nti_salts, (rec["composition_1"], rec["composition_2"], name)
            )
            is_disc = rec["is_discontinued"].strip().upper() == "TRUE"
            u_info = uses_map.get(name.lower())

            price_row = None
            try:
                mrp_val = float(rec["price"].replace(",", ""))
            except ValueError:
                mrp_val = 0.0
            if mrp_val > 0:
                unit_p, unit_l = normalize_unit_price(mrp_val, pack, form)
                price_row = (
                    mrp_val,
                    unit_p,
                    unit_l,
                    pack,
                    k_cfg.price_basis or "mrp_incl_tax",
                    as_of,
                    1,
                )

            _insert_product(
                product_id=pid,
                source="kaggle_az",
                source_row_id=rid,
                name=name,
                manufacturer=rec["manufacturer"].strip() or None,
                granularity=k_cfg.granularity,
                dosage_form=form,
                release_type=rel,
                tier=tier,
                salt_key=salt_key,
                is_nti=is_nti,
                is_discontinued=is_disc,
                uses=u_info[0] if u_info and u_info[0] else None,
                side_effects=u_info[1] if u_info and u_info[1] else None,
                components=comps,
                price_row=price_row,
            )
            tier_counts[f"kaggle_az:{tier}"] += 1
            if is_nti:
                nti_counts["kaggle_az"] += 1
            brands.append(
                {
                    "product_id": pid,
                    "name": name,
                    "comps": comps,
                    "form": form,
                    "rel": rel,
                    "tier": tier,
                    "salt_key": salt_key,
                    "base_key": base_key,
                    "is_nti": is_nti,
                    "unit_price": price_row[1] if price_row else None,
                    "unit_label": price_row[2] if price_row else None,
                    "price_basis": k_cfg.price_basis or "mrp_incl_tax",
                }
            )

    # 4. Ingest DDInter
    dd_pairs, _dd_drugs, dd_stats = ingest_ddinter(raw_dir, configs["ddinter"])
    dd_drug_id_map: dict[str, str] = {}
    for pair in dd_pairs:
        cur.execute(
            """
            INSERT INTO interactions (ddinter_id_a, drug_a, ddinter_id_b, drug_b, level)
            VALUES (?, ?, ?, ?, ?)
            """,
            (pair.id_a, pair.drug_a, pair.id_b, pair.drug_b, pair.level),
        )
        if pair.drug_a not in dd_drug_id_map:
            dd_drug_id_map[pair.drug_a] = pair.id_a
        if pair.drug_b not in dd_drug_id_map:
            dd_drug_id_map[pair.drug_b] = pair.id_b

    for dname, did in dd_drug_id_map.items():
        cur.execute(
            "INSERT INTO ddinter_drugs (drug_name, ddinter_id) VALUES (?, ?)",
            (dname, did),
        )

    # 5. Match single-salt non-NTI Kaggle brands to PMBJP & NPPA generics
    generic_index: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    generic_base_index: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)

    for g in generics:
        if g["is_nti"] or g["form"] == UNKNOWN or g["rel"] == UNKNOWN:
            continue
        if g["salt_key"]:
            generic_index[(g["salt_key"], g["form"], g["rel"])].append(g)
        if g["base_key"]:
            generic_base_index[(g["base_key"], g["form"], g["rel"])].append(g)

    matched_pairs_records: list[dict[str, Any]] = []
    non_matches_with_reason: list[dict[str, Any]] = []
    unmatched_salts: Counter[str] = Counter()
    salt_form_mismatch_candidates: Counter[tuple[str, str, str, str]] = Counter()

    brands_matched_pmbjp: set[str] = set()
    brands_matched_nppa: set[str] = set()
    generics_matched: set[str] = set()
    single_non_nti_brands = 0

    # Price comparisons strictly within mrp_incl_tax (PMBJP vs Kaggle)
    mrp_comparisons: list[dict[str, Any]] = []
    disagreement_count = 0

    match_inserts: list[tuple[str, str, str, str, str, str]] = []

    for b in brands:
        if b["tier"] != "single_salt":
            non_matches_with_reason.append(
                {"brand": b["name"], "reason": b["tier"], "salt": ""}
            )
            continue
        if b["is_nti"]:
            non_matches_with_reason.append(
                {
                    "brand": b["name"],
                    "reason": "nti_excluded_s3",
                    "salt": b["comps"][0].salt.canonical if b["comps"] else "",
                }
            )
            continue

        single_non_nti_brands += 1
        if b["form"] == UNKNOWN:
            non_matches_with_reason.append(
                {
                    "brand": b["name"],
                    "reason": "unknown_dosage_form",
                    "salt": b["comps"][0].salt.canonical,
                }
            )
            continue
        if b["rel"] == UNKNOWN:
            non_matches_with_reason.append(
                {
                    "brand": b["name"],
                    "reason": "unknown_release_type",
                    "salt": b["comps"][0].salt.canonical,
                }
            )
            continue

        key = (b["salt_key"], b["form"], b["rel"])
        hits = [
            g
            for g in generic_index.get(key, [])
            if forms_compatible(b["form"], g["form"])
            and release_types_compatible(b["rel"], g["rel"])
        ]
        if hits:
            for g in hits:
                match_inserts.append(
                    (
                        b["product_id"],
                        g["product_id"],
                        g["source"],
                        b["salt_key"],
                        b["form"],
                        b["rel"],
                    )
                )
                generics_matched.add(g["product_id"])
                if g["source"] == "pmbjp":
                    brands_matched_pmbjp.add(b["product_id"])
                    if (
                        b["unit_price"] is not None
                        and g["unit_price"] is not None
                        and b["unit_label"] == g["unit_label"]
                        and b["price_basis"] == g["price_basis"] == "mrp_incl_tax"
                    ):
                        ratio = b["unit_price"] / g["unit_price"] if g["unit_price"] > 0 else None
                        if ratio is not None:
                            if abs(b["unit_price"] - g["unit_price"]) / max(g["unit_price"], 1e-9) > 0.2:
                                disagreement_count += 1
                            mrp_comparisons.append(
                                {
                                    "brand": b["name"],
                                    "generic": g["name"],
                                    "brand_unit_price": b["unit_price"],
                                    "pmbjp_unit_price": g["unit_price"],
                                    "unit_label": b["unit_label"],
                                    "price_basis": "mrp_incl_tax",
                                    "ratio": round(ratio, 2),
                                }
                            )
                elif g["source"] == "nppa":
                    brands_matched_nppa.add(b["product_id"])

                matched_pairs_records.append(
                    {
                        "brand_id": b["product_id"],
                        "brand_name": b["name"],
                        "generic_id": g["product_id"],
                        "generic_source": g["source"],
                        "generic_name": g["name"],
                        "salt_set_key": b["salt_key"],
                        "dosage_form": b["form"],
                        "release_type": b["rel"],
                        "brand_unit_price": b["unit_price"],
                        "brand_price_basis": b["price_basis"],
                        "generic_unit_price": g["unit_price"],
                        "generic_price_basis": g["price_basis"],
                        "unit_label": b["unit_label"],
                    }
                )
        else:
            b_salt = b["comps"][0].salt.canonical
            unmatched_salts[b_salt] += 1
            # Check if base_salt + strength + form + release matches a generic (salt_form mismatch only)
            base_hits = generic_base_index.get((b["base_key"], b["form"], b["rel"]), [])
            if base_hits:
                for gh in base_hits:
                    g_salt = gh["comps"][0].salt.canonical
                    if g_salt != b_salt:
                        salt_form_mismatch_candidates[
                            (b_salt, g_salt, b["form"], b["rel"])
                        ] += 1
                reason = "salt_form_mismatch_only"
            else:
                reason = "no_matching_generic"

            non_matches_with_reason.append(
                {
                    "brand": b["name"],
                    "reason": reason,
                    "salt": b_salt,
                    "form": b["form"],
                    "release": b["rel"],
                }
            )

    cur.executemany(
        """
        INSERT INTO brand_generic_matches (
            brand_product_id, generic_product_id, generic_source,
            salt_set_key, dosage_form, release_type
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        match_inserts,
    )
    conn.commit()
    conn.close()

    rng = random.Random(42)
    sample_matched = rng.sample(
        matched_pairs_records, min(30, len(matched_pairs_records))
    )
    sample_non_matched = rng.sample(
        non_matches_with_reason, min(30, len(non_matches_with_reason))
    )

    pmbjp_total = sum(1 for g in generics if g["source"] == "pmbjp")
    nppa_total = sum(1 for g in generics if g["source"] == "nppa")
    pmbjp_matched = sum(1 for g in generics if g["source"] == "pmbjp" and g["product_id"] in generics_matched)
    nppa_matched = sum(1 for g in generics if g["source"] == "nppa" and g["product_id"] in generics_matched)

    report = {
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "db_path": str(db_path.as_posix()),
        "tier_counts": dict(tier_counts),
        "nti_counts": dict(nti_counts),
        "unit_price_counts": dict(unit_price_counts),
        "ddinter": {
            "files_read": dd_stats.files_read,
            "raw_rows": dd_stats.raw_rows,
            "unique_pairs": dd_stats.unique_pairs,
            "conflicts": dd_stats.conflicts,
            "unique_drugs": dd_stats.unique_drugs,
            "unique_ddinter_ids": dd_stats.unique_ddinter_ids,
            "stated_associations": dd_stats.stated_associations,
            "coverage_pct": round(dd_stats.coverage_pct, 2),
        },
        "match_rates": {
            "single_salt_non_nti_brands": single_non_nti_brands,
            "brands_matched_pmbjp": len(brands_matched_pmbjp),
            "brands_matched_pmbjp_pct": round(
                len(brands_matched_pmbjp) / max(single_non_nti_brands, 1) * 100, 2
            ),
            "brands_matched_nppa": len(brands_matched_nppa),
            "brands_matched_nppa_pct": round(
                len(brands_matched_nppa) / max(single_non_nti_brands, 1) * 100, 2
            ),
            "pmbjp_total": pmbjp_total,
            "pmbjp_matched": pmbjp_matched,
            "pmbjp_matched_pct": round(pmbjp_matched / max(pmbjp_total, 1) * 100, 2),
            "nppa_total": nppa_total,
            "nppa_matched": nppa_matched,
            "nppa_matched_pct": round(nppa_matched / max(nppa_total, 1) * 100, 2),
            "total_match_rows": len(match_inserts),
        },
        "mrp_incl_tax_comparison": {
            "price_basis": "mrp_incl_tax",
            "comparable_pairs": len(mrp_comparisons),
            "disagreement_gt_20pct_count": disagreement_count,
            "disagreement_gt_20pct_pct": round(
                disagreement_count / max(len(mrp_comparisons), 1) * 100, 2
            ),
        },
        "top_50_salt_form_mismatch_candidates": [
            {
                "brand_salt": bs,
                "generic_salt": gs,
                "dosage_form": df,
                "release_type": rt,
                "brand_count": cnt,
            }
            for (bs, gs, df, rt), cnt in salt_form_mismatch_candidates.most_common(50)
        ],
        "top_50_unmatched_salts": [
            {"salt": s, "brand_count": c} for s, c in unmatched_salts.most_common(50)
        ],
        "sample_30_matched_pairs": sample_matched,
        "sample_30_non_matches": sample_non_matched,
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = build_phase1_db()
    print(f"Built {rep['db_path']} in {rep['elapsed_seconds']}s")
    print("Match rates:", json.dumps(rep["match_rates"], indent=2))
    print("MRP comparison (mrp_incl_tax only):", json.dumps(rep["mrp_incl_tax_comparison"], indent=2))
