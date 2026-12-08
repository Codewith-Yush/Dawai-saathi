"""SQLite schema and connection helpers for Dawai Saathi."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_row_id TEXT NOT NULL,
    name TEXT NOT NULL,
    manufacturer TEXT,
    granularity TEXT NOT NULL,
    dosage_form TEXT NOT NULL,
    release_type TEXT NOT NULL,
    composition_tier TEXT NOT NULL,
    salt_set_key TEXT,
    is_nti INTEGER NOT NULL DEFAULT 0,
    is_discontinued INTEGER NOT NULL DEFAULT 0,
    uses TEXT,
    side_effects TEXT
);

CREATE TABLE IF NOT EXISTS product_salts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL REFERENCES products(product_id),
    salt_order INTEGER NOT NULL,
    raw_salt TEXT NOT NULL,
    base_salt TEXT NOT NULL,
    salt_form TEXT,
    canonical_salt TEXT NOT NULL,
    strength_value REAL,
    strength_unit TEXT
);

CREATE TABLE IF NOT EXISTS prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id TEXT NOT NULL REFERENCES products(product_id),
    source TEXT NOT NULL,
    price_inr REAL NOT NULL,
    unit_price_inr REAL,
    unit_label TEXT,
    pack_label TEXT,
    price_basis TEXT NOT NULL,
    as_of_date TEXT NOT NULL,
    is_fallback INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ddinter_id_a TEXT NOT NULL,
    drug_a TEXT NOT NULL,
    ddinter_id_b TEXT NOT NULL,
    drug_b TEXT NOT NULL,
    level TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ddinter_drugs (
    drug_name TEXT PRIMARY KEY,
    ddinter_id TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS products_fts USING fts5(
    product_id UNINDEXED,
    name,
    salts_text,
    source UNINDEXED
);

CREATE TABLE IF NOT EXISTS brand_generic_matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    brand_product_id TEXT NOT NULL REFERENCES products(product_id),
    generic_product_id TEXT NOT NULL REFERENCES products(product_id),
    generic_source TEXT NOT NULL,
    salt_set_key TEXT NOT NULL,
    dosage_form TEXT NOT NULL,
    release_type TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_products_source_tier
    ON products(source, composition_tier);
CREATE INDEX IF NOT EXISTS idx_products_match_key
    ON products(salt_set_key, dosage_form, release_type);
CREATE INDEX IF NOT EXISTS idx_product_salts_pid
    ON product_salts(product_id);
CREATE INDEX IF NOT EXISTS idx_prices_pid
    ON prices(product_id);
CREATE INDEX IF NOT EXISTS idx_interactions_pair
    ON interactions(drug_a, drug_b);
CREATE INDEX IF NOT EXISTS idx_matches_brand
    ON brand_generic_matches(brand_product_id);
CREATE INDEX IF NOT EXISTS idx_matches_generic
    ON brand_generic_matches(generic_product_id);
"""


def init_db(db_path: Path, reset: bool = True) -> sqlite3.Connection:
    """Create (or reset) the SQLite database with the canonical schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if reset and db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.executescript(SCHEMA_SQL)
    return conn
