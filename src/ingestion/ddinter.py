"""DDInter drug-drug interaction ingestion and order-independent deduplication."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.ingestion.adapters import SourceConfig, get_adapter

SEVERITY_RANK: dict[str, int] = {
    "Major": 3,
    "Moderate": 2,
    "Minor": 1,
    "Unknown": 0,
}

DDINTER_STATED_ASSOCIATIONS = 236_834


@dataclass(frozen=True)
class DdinterPair:
    """Canonicalized, order-independent drug-drug interaction pair."""

    drug_a: str
    drug_b: str
    id_a: str
    id_b: str
    level: str


@dataclass(frozen=True)
class DdinterStats:
    """Summary statistics from DDInter ingestion."""

    files_read: int
    raw_rows: int
    unique_pairs: int
    conflicts: int
    unique_drugs: int
    unique_ddinter_ids: int
    stated_associations: int = DDINTER_STATED_ASSOCIATIONS

    @property
    def coverage_pct(self) -> float:
        return (self.unique_pairs / self.stated_associations) * 100.0


def ingest_ddinter(
    raw_dir: Path,
    config: SourceConfig,
) -> tuple[list[DdinterPair], set[str], DdinterStats]:
    """Read all DDInter CSVs, deduplicate pairs order-independently, and resolve conflicts.

    If the same (drug_a, drug_b) pair appears with different severity levels across files,
    the more severe level is retained and counted in `stats.conflicts`.
    """
    files = sorted(raw_dir.glob(config.glob))
    if not files and not config.optional:
        raise FileNotFoundError(f"Missing DDInter files matching {config.glob} in {raw_dir}")

    adapter = get_adapter(config)
    pairs_map: dict[tuple[str, str], DdinterPair] = {}
    known_drugs: set[str] = set()
    known_ids: set[str] = set()
    raw_rows = 0
    conflicts = 0

    for path in files:
        for rec in adapter.iter_records(path):
            raw_rows += 1
            drug_a = rec["drug_a"].strip().lower()
            drug_b = rec["drug_b"].strip().lower()
            id_a = rec["id_a"].strip()
            id_b = rec["id_b"].strip()
            level = rec["level"].strip() or "Unknown"

            if not drug_a or not drug_b:
                continue

            known_drugs.add(drug_a)
            known_drugs.add(drug_b)
            if id_a:
                known_ids.add(id_a)
            if id_b:
                known_ids.add(id_b)

            if drug_a <= drug_b:
                key = (drug_a, drug_b)
                pair = DdinterPair(drug_a=drug_a, drug_b=drug_b, id_a=id_a, id_b=id_b, level=level)
            else:
                key = (drug_b, drug_a)
                pair = DdinterPair(drug_a=drug_b, drug_b=drug_a, id_a=id_b, id_b=id_a, level=level)

            existing = pairs_map.get(key)
            if existing is None:
                pairs_map[key] = pair
            elif existing.level != pair.level:
                conflicts += 1
                if SEVERITY_RANK.get(pair.level, -1) > SEVERITY_RANK.get(existing.level, -1):
                    pairs_map[key] = pair

    stats = DdinterStats(
        files_read=len(files),
        raw_rows=raw_rows,
        unique_pairs=len(pairs_map),
        conflicts=conflicts,
        unique_drugs=len(known_drugs),
        unique_ddinter_ids=len(known_ids),
    )
    return list(pairs_map.values()), known_drugs, stats
