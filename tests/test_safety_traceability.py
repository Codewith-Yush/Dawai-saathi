"""Verify that every safety rule S1-S11 is documented in docs/SAFETY_TRACEABILITY.md."""

from __future__ import annotations

import re
from pathlib import Path

EXPECTED_RULES = [f"S{i}" for i in range(1, 12)]


def test_all_safety_rules_listed_in_traceability_doc() -> None:
    doc = Path(__file__).resolve().parents[1] / "docs" / "SAFETY_TRACEABILITY.md"
    assert doc.exists(), "docs/SAFETY_TRACEABILITY.md is missing"
    content = doc.read_text(encoding="utf-8")

    found_rules = set(re.findall(r"^\|\s*(S\d+)\s*\|", content, flags=re.MULTILINE))
    missing = [rule for rule in EXPECTED_RULES if rule not in found_rules]
    assert not missing, f"Missing safety rules in SAFETY_TRACEABILITY.md: {missing}"


def test_precommit_blocks_data_images_and_secrets(tmp_path: Path) -> None:
    from scripts.precommit_checks import main as check_main

    img_dir = tmp_path / "data" / "images"
    img_dir.mkdir(parents=True)
    img = img_dir / "sample.jpg"
    img.write_bytes(b"fake")
    assert check_main(["data/images/sample.jpg"]) == 1

    secret_file = tmp_path / "leak.txt"
    secret_file.write_text("AQ." + "Ab8RN6DummyTokenValue1234567890", encoding="utf-8")
    assert check_main([str(secret_file)]) == 1
