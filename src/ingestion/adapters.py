"""Source-agnostic CSV adapters driven by configs/column_mappings.yaml."""

from __future__ import annotations

import csv
import re
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class SourceConfig:
    """Loaded configuration for one raw data source."""

    name: str
    glob: str
    format: str
    encoding: str
    columns: dict[str, str]
    as_of_date: str | None = None
    price_basis: str | None = None
    is_fallback: bool = False
    granularity: str = "unknown"
    optional: bool = False
    header_row_index: int = 0
    date_row_index: int | None = None
    date_format: str = "%d/%m/%Y"


def load_source_configs(config_path: Path) -> dict[str, SourceConfig]:
    """Load source definitions from configs/column_mappings.yaml."""
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    configs: dict[str, SourceConfig] = {}
    for name, cfg in raw.get("sources", {}).items():
        configs[name] = SourceConfig(
            name=name,
            glob=cfg["glob"],
            format=cfg["format"],
            encoding=cfg.get("encoding", "utf-8-sig"),
            columns=cfg["columns"],
            as_of_date=cfg.get("as_of_date"),
            price_basis=cfg.get("price_basis"),
            is_fallback=bool(cfg.get("is_fallback", False)),
            granularity=cfg.get("granularity", "unknown"),
            optional=bool(cfg.get("optional", False)),
            header_row_index=int(cfg.get("header_row_index", 0)),
            date_row_index=cfg.get("date_row_index"),
            date_format=cfg.get("date_format", "%d/%m/%Y"),
        )
    return configs


class SourceAdapter(ABC):
    """Base adapter yielding canonical-key dicts from a raw file."""

    def __init__(self, config: SourceConfig) -> None:
        self.config = config
        self.extracted_as_of_date: str | None = config.as_of_date

    @abstractmethod
    def iter_records(self, path: Path) -> Iterator[dict[str, Any]]:
        """Yield mapped records from `path`."""


class CsvAdapter(SourceAdapter):
    """Standard header-on-row-0 CSV adapter."""

    def iter_records(self, path: Path) -> Iterator[dict[str, Any]]:
        with path.open("r", encoding=self.config.encoding, errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                yield {
                    canon_key: (row.get(src_col) or "").strip()
                    for canon_key, src_col in self.config.columns.items()
                }


class NppaBannerCsvAdapter(SourceAdapter):
    """NPPA CSV adapter: parses DD/MM/YYYY header date and skips title banner."""

    def iter_records(self, path: Path) -> Iterator[dict[str, Any]]:
        with path.open("r", encoding=self.config.encoding, errors="replace", newline="") as f:
            reader = csv.reader(f)
            rows = list(reader)

        if self.config.date_row_index is not None and self.config.date_row_index < len(rows):
            date_row = rows[self.config.date_row_index]
            for idx, cell in enumerate(date_row):
                if cell.strip().upper() == "DATE" and idx + 1 < len(date_row):
                    raw_dt = date_row[idx + 1].strip()
                    try:
                        parsed = datetime.strptime(raw_dt, self.config.date_format)
                        self.extracted_as_of_date = parsed.strftime("%Y-%m-%d")
                    except ValueError:
                        self.extracted_as_of_date = raw_dt
                    break

        header_idx = self.config.header_row_index
        if header_idx >= len(rows):
            return
        headers = rows[header_idx]
        col_indices = {
            canon_key: headers.index(src_col)
            for canon_key, src_col in self.config.columns.items()
            if src_col in headers
        }

        for row in rows[header_idx + 1 :]:
            if not row or not any(c.strip() for c in row):
                continue
            record = {
                canon_key: (row[idx].strip() if idx < len(row) else "")
                for canon_key, idx in col_indices.items()
            }
            if not record.get("sl_no", "").isdigit():
                continue
            yield record


_PMBJP_TAIL_LINE_RE = re.compile(
    r"^(?:IP|BP|USP|and|with|tablets?|capsules?|syrup|gel|cream|ointment|drops?|"
    r"injection|solution|suspension|powder|spray|napkins?|pack|xxl|regular|"
    r"\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|%|iu|w/w|w/v))",
    re.IGNORECASE,
)


class PmbjpWrappedCsvAdapter(SourceAdapter):
    """PMBJP CSV adapter that merges multi-line wrapped Generic Name / Unit Size cells."""

    def iter_records(self, path: Path) -> Iterator[dict[str, Any]]:
        with path.open("r", encoding=self.config.encoding, errors="replace", newline="") as f:
            reader = csv.reader(f)
            headers = next(reader, None)
            if not headers:
                return
            rows = list(reader)

        col_idx = {
            canon_key: headers.index(src_col)
            for canon_key, src_col in self.config.columns.items()
            if src_col in headers
        }
        sr_i = col_idx["sr_no"]
        code_i = col_idx["drug_code"]
        name_i = col_idx["generic_name"]
        unit_i = col_idx["unit_size"]
        mrp_i = col_idx["mrp"]

        anchor_indices = [
            i
            for i, r in enumerate(rows)
            if len(r) > max(sr_i, code_i) and r[sr_i].strip().isdigit() and r[code_i].strip() != ""
        ]
        if not anchor_indices:
            return

        # Determine split points between consecutive anchors using vertical-centering symmetry
        # adjusted by continuation-line heuristics.
        starts = [0] * len(anchor_indices)
        ends = [len(rows) - 1] * len(anchor_indices)

        for k in range(len(anchor_indices) - 1):
            a_curr = anchor_indices[k]
            a_next = anchor_indices[k + 1]
            gap_indices = list(range(a_curr + 1, a_next))
            if not gap_indices:
                ends[k] = a_curr
                starts[k + 1] = a_next
                continue

            # Expected trailing count mirrors leading count of current anchor
            leading_curr = a_curr - starts[k]
            split_pos = min(len(gap_indices), leading_curr)
            # Adjust if line at split_pos clearly continues current item (e.g., "325mg Tablets")
            while split_pos < len(gap_indices):
                line_text = _cell(rows[gap_indices[split_pos]], name_i)
                if line_text and _PMBJP_TAIL_LINE_RE.match(line_text):
                    split_pos += 1
                else:
                    break

            ends[k] = a_curr + split_pos
            starts[k + 1] = a_curr + split_pos + 1

        # Trim trailing footer notes (e.g., "*Conditions apply") after last anchor
        last_a = anchor_indices[-1]
        for idx in range(last_a + 1, len(rows)):
            first_cell = _cell(rows[idx], 0)
            if first_cell.startswith("*"):
                ends[-1] = idx - 1
                break

        for k, anchor in enumerate(anchor_indices):
            block = rows[starts[k] : ends[k] + 1]
            anchor_row = rows[anchor]
            generic_parts = [_cell(r, name_i) for r in block if _cell(r, name_i)]
            unit_parts = [_cell(r, unit_i) for r in block if _cell(r, unit_i)]
            yield {
                "sr_no": _cell(anchor_row, sr_i),
                "drug_code": _cell(anchor_row, code_i),
                "generic_name": " ".join(generic_parts).strip(),
                "unit_size": " ".join(unit_parts).strip(),
                "mrp": _cell(anchor_row, mrp_i),
            }


def _cell(row: list[str], idx: int) -> str:
    return row[idx].strip() if idx < len(row) else ""


def get_adapter(config: SourceConfig) -> SourceAdapter:
    """Factory returning the configured adapter for `config.format`."""
    if config.format == "csv":
        return CsvAdapter(config)
    if config.format == "nppa_banner_csv":
        return NppaBannerCsvAdapter(config)
    if config.format == "pmbjp_wrapped_csv":
        return PmbjpWrappedCsvAdapter(config)
    raise ValueError(f"Unsupported adapter format: {config.format}")
