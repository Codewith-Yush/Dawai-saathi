"""Generate and verify data/raw/MANIFEST.json with SHA-256 hashes."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute hex SHA-256 digest of a file without loading it all into RAM."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(
    raw_dir: Path,
    file_records: list[dict[str, Any]],
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Write data/raw/MANIFEST.json from ingested file metadata."""
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "raw_dir": str(raw_dir.as_posix()),
        "files": file_records,
    }
    target = output_path or (raw_dir / "MANIFEST.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def generate_raw_manifest(
    raw_dir: Path,
    config_path: Path,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Scan raw files configured in `config_path` and write MANIFEST.json."""
    from src.ingestion.adapters import get_adapter, load_source_configs

    configs = load_source_configs(config_path)
    records: list[dict[str, Any]] = []
    for source_name, cfg in configs.items():
        matched_files = sorted(raw_dir.glob(cfg.glob))
        if not matched_files and not cfg.optional:
            raise FileNotFoundError(f"Missing required raw files for {source_name}: {cfg.glob}")
        for path in matched_files:
            adapter = get_adapter(cfg)
            row_count = sum(1 for _ in adapter.iter_records(path))
            records.append(
                {
                    "source": source_name,
                    "path": path.relative_to(raw_dir).as_posix(),
                    "sha256": compute_sha256(path),
                    "size_bytes": path.stat().st_size,
                    "row_count": row_count,
                    "as_of_date": adapter.extracted_as_of_date or "unknown",
                }
            )
    return build_manifest(raw_dir=raw_dir, file_records=records, output_path=output_path)
