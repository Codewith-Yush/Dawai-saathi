"""Unit tests for Phase 1 normalization, DDInter deduplication, and safety rules."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.common.normalization import (
    UNKNOWN,
    SaltSynonyms,
    forms_compatible,
    normalize_dosage_form,
    normalize_release_type,
    normalize_salt_name,
    normalize_strength,
    parse_kaggle_composition,
    parse_nppa_ceiling_price,
    parse_nppa_composition,
    release_types_compatible,
)
from src.ingestion.adapters import SourceConfig
from src.ingestion.ddinter import ingest_ddinter

SYNONYMS = SaltSynonyms.from_yaml(Path("configs/salt_synonyms.yaml"))


def test_unknown_dosage_form_and_release_never_match() -> None:
    assert not forms_compatible(UNKNOWN, UNKNOWN)
    assert not forms_compatible(UNKNOWN, "tablet")
    assert forms_compatible("tablet", "tablet")

    assert not release_types_compatible(UNKNOWN, UNKNOWN)
    assert not release_types_compatible(UNKNOWN, "IR")
    assert release_types_compatible("SR", "SR")
    assert not release_types_compatible("IR", "SR")


def test_unit_normalization_s2() -> None:
    s_g = normalize_strength("1 g")
    s_mg = normalize_strength("1000 mg")
    assert s_g is not None and s_mg is not None
    assert s_g.matches(s_mg)

    s_mcg = normalize_strength("500 mcg")
    s_mg2 = normalize_strength("0.5 mg")
    assert s_mcg is not None and s_mg2 is not None
    assert s_mcg.matches(s_mg2)

    assert normalize_strength("congested") is None


def test_salt_form_kept_distinct_unless_synonym() -> None:
    diclo_na = normalize_salt_name("Diclofenac Sodium", SYNONYMS)
    diclo_k = normalize_salt_name("Diclofenac Potassium", SYNONYMS)
    assert diclo_na.base_salt == "diclofenac"
    assert diclo_na.salt_form == "sodium"
    assert diclo_k.salt_form == "potassium"
    assert diclo_na.canonical != diclo_k.canonical

    amox = normalize_salt_name("Amoxycillin", SYNONYMS)
    assert amox.base_salt == "amoxicillin"


def test_nppa_price_and_combo_parsing() -> None:
    p = parse_nppa_ceiling_price("₹ 0.28(1 Tablet)")
    assert p is not None
    assert p.price_inr == pytest.approx(0.28)
    assert p.unit_price_inr == pytest.approx(0.28)
    assert p.pack_unit == "tablet"

    comps = parse_nppa_composition(
        "Abacavir (A)+Lamivudine (B)", "Tablet 60 (A) + 30 mg (B)", SYNONYMS
    )
    assert len(comps) == 2
    assert comps[0].salt.base_salt == "abacavir"
    assert comps[0].strength is not None and comps[0].strength.value == pytest.approx(60.0)
    assert comps[1].salt.base_salt == "lamivudine"
    assert comps[1].strength is not None and comps[1].strength.value == pytest.approx(30.0)


def test_kaggle_two_salt_is_unverified() -> None:
    comps, tier = parse_kaggle_composition(
        "Amoxycillin  (500mg)",
        "Clavulanic Acid (125mg)",
        SYNONYMS,
    )
    assert len(comps) == 2
    assert tier == "two_salt_unverified"

    comps1, tier1 = parse_kaggle_composition("Azithromycin (500mg)", "", SYNONYMS)
    assert len(comps1) == 1
    assert tier1 == "single_salt"


def test_dosage_form_and_release_extraction() -> None:
    assert normalize_dosage_form("Aspirin Gastro- resistant Tablets IP 150 mg") == "tablet"
    assert normalize_release_type("Aspirin Gastro- resistant Tablets IP 150 mg", "tablet") == "DR"
    assert (
        normalize_release_type("Diclofenac Sodium Prolonged Release Tablets IP 100 mg", "tablet")
        == "PR"
    )
    assert normalize_release_type("Azithral 500 Tablet", "tablet") == "IR"
    assert normalize_release_type("Something", UNKNOWN) == UNKNOWN


def test_ddinter_deduplication_and_conflict_resolution(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text(
        "DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nD1,Warfarin,D2,Aspirin,Moderate\n",
        encoding="utf-8",
    )
    (tmp_path / "b.csv").write_text(
        "DDInterID_A,Drug_A,DDInterID_B,Drug_B,Level\nD2,Aspirin,D1,Warfarin,Major\n",
        encoding="utf-8",
    )
    cfg = SourceConfig(
        name="ddinter",
        glob="*.csv",
        format="csv",
        encoding="utf-8",
        columns={
            "id_a": "DDInterID_A",
            "drug_a": "Drug_A",
            "id_b": "DDInterID_B",
            "drug_b": "Drug_B",
            "level": "Level",
        },
    )
    pairs, drugs, stats = ingest_ddinter(tmp_path, cfg)
    assert stats.raw_rows == 2
    assert stats.unique_pairs == 1
    assert stats.conflicts == 1
    assert pairs[0].level == "Major"
    assert drugs == {"aspirin", "warfarin"}
