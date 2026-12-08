"""Strict normalization for salts, strengths, units, dosage forms, release types, and prices."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

CompositionTier = Literal[
    "single_salt",
    "two_salt_verified",
    "two_salt_unverified",
    "multi_salt_generic",
    "unparsed",
]

UNKNOWN = "unknown"

# Canonical dosage forms. Anything outside this mapping becomes UNKNOWN.
_DOSAGE_FORM_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:tablets?|tabs?)\b", re.I), "tablet"),
    (re.compile(r"\b(?:capsules?|caps?)\b", re.I), "capsule"),
    (re.compile(r"\b(?:syrups?|syr)\b", re.I), "syrup"),
    (re.compile(r"\b(?:suspensions?|susp)\b", re.I), "suspension"),
    (re.compile(r"\b(?:oral\s+solutions?|solutions?|soln)\b", re.I), "solution"),
    (re.compile(r"\b(?:injections?|inj|infusions?|iv\s+fluid)\b", re.I), "injection"),
    (re.compile(r"\b(?:gels?)\b", re.I), "gel"),
    (re.compile(r"\b(?:creams?)\b", re.I), "cream"),
    (re.compile(r"\b(?:ointments?|oint)\b", re.I), "ointment"),
    (re.compile(r"\b(?:eye\s+drops?|ear\s+drops?|nasal\s+drops?|drops?)\b", re.I), "drops"),
    (re.compile(r"\b(?:sprays?|nasal\s+spray)\b", re.I), "spray"),
    (re.compile(r"\b(?:inhalers?|rotacaps?|mdi|dpi|neb|respules?)\b", re.I), "inhaler"),
    (re.compile(r"\b(?:powders?|sachets?)\b", re.I), "powder"),
    (re.compile(r"\b(?:granules?)\b", re.I), "granules"),
    (re.compile(r"\b(?:lotions?)\b", re.I), "lotion"),
    (re.compile(r"\b(?:patch(?:es)?|transdermal)\b", re.I), "patch"),
    (re.compile(r"\b(?:suppositor(?:y|ies)|pessar(?:y|ies))\b", re.I), "suppository"),
    (re.compile(r"\b(?:condoms?)\b", re.I), "condom"),
]

# Explicit modified-release patterns.
_RELEASE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:sustained[\s-]*release|sr)\b", re.I), "SR"),
    (re.compile(r"\b(?:extended[\s-]*release|xr|er|xl)\b", re.I), "ER"),
    (re.compile(r"\b(?:prolonged[\s-]*release|pr)\b", re.I), "PR"),
    (re.compile(r"\b(?:controlled[\s-]*release|cr)\b", re.I), "CR"),
    (re.compile(r"\b(?:modified[\s-]*release|mr)\b", re.I), "MR"),
    (re.compile(r"\b(?:once[\s-]*daily|od)\b", re.I), "OD"),
    (
        re.compile(
            r"\b(?:delayed[\s-]*release|gastro[\s-]*resistant|enteric[\s-]*coated|dr|ec)\b",
            re.I,
        ),
        "DR",
    ),
]

_PHARMACOPEIA_RE = re.compile(r"\b(?:IP|BP|USP|NF)\b")
_MARKER_RE = re.compile(r"\(\s*[A-Za-z0-9]{1,3}\s*\)")
_WS_RE = re.compile(r"\s+")

_STRENGTH_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(mcg|ug|µg|mg|gm|gms|g|iu|%|ml|l)"
    r"(?:\s*/\s*(\d+(?:\.\d+)?)?\s*(ml|l|g))?"
    r"(?:\s*w\s*/\s*[wv])?",
    re.I,
)

_NPPA_PRICE_RE = re.compile(
    r"₹?\s*([\d,]+(?:\.\d+)?)\s*(?:\(\s*([^)]+)\s*\))?",
    re.I,
)
_PACK_QTY_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([a-zA-Z]+)?")


@dataclass(frozen=True)
class SaltSynonyms:
    """Loaded salt and salt-form synonym tables."""

    base_salts: dict[str, str]
    salt_forms: dict[str, str]

    @classmethod
    def from_yaml(cls, path: Path) -> SaltSynonyms:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        base = {
            k.strip().lower(): v.strip().lower()
            for k, v in raw.get("base_salt_synonyms", {}).items()
        }
        forms = {
            k.strip().lower(): v.strip().lower()
            for k, v in raw.get("salt_form_synonyms", {}).items()
        }
        return cls(base_salts=base, salt_forms=forms)


@dataclass(frozen=True)
class NormalizedSalt:
    """Normalized salt name keeping base salt and salt form separate."""

    base_salt: str
    salt_form: str | None = None

    @property
    def canonical(self) -> str:
        return f"{self.base_salt} {self.salt_form}".strip() if self.salt_form else self.base_salt


@dataclass(frozen=True)
class NormalizedStrength:
    """Normalized strength value and canonical unit."""

    value: float
    unit: str  # "mg", "iu", "%", "mg/ml", "iu/ml", etc.

    def matches(self, other: NormalizedStrength, rel_tol: float = 1e-6) -> bool:
        if self.unit != other.unit:
            return False
        if self.value == 0 and other.value == 0:
            return True
        denom = max(abs(self.value), abs(other.value), 1e-12)
        return abs(self.value - other.value) / denom <= rel_tol


@dataclass(frozen=True)
class SaltComponent:
    """One salt + strength pair in a medicine's composition."""

    salt: NormalizedSalt
    strength: NormalizedStrength | None


@dataclass(frozen=True)
class ParsedPrice:
    """Parsed price with pack/unit breakdown."""

    price_inr: float
    unit_price_inr: float | None
    pack_qty: float | None
    pack_unit: str | None


def normalize_salt_name(raw_name: str, synonyms: SaltSynonyms) -> NormalizedSalt:
    """Normalize a salt string, keeping base_salt and salt_form distinct."""
    cleaned = _MARKER_RE.sub(" ", raw_name)
    cleaned = _PHARMACOPEIA_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[,:;]+", " ", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip().lower()
    if not cleaned:
        return NormalizedSalt(base_salt="", salt_form=None)

    tokens = cleaned.split()
    salt_form: str | None = None
    if len(tokens) >= 2 and tokens[-1] in synonyms.salt_forms:
        salt_form = synonyms.salt_forms[tokens[-1]]
        base_tokens = tokens[:-1]
    else:
        base_tokens = tokens

    base_raw = " ".join(base_tokens)
    base_canon = synonyms.base_salts.get(base_raw, base_raw)
    return NormalizedSalt(base_salt=base_canon, salt_form=salt_form)


def normalize_strength(raw_strength: str) -> NormalizedStrength | None:
    """Normalize a strength string to canonical units (`mg`, `iu`, `%`, `mg/ml`, etc.).

    Returns None if units cannot be normalized (Rule S2).
    """
    if not raw_strength:
        return None
    m = _STRENGTH_RE.search(raw_strength.replace(",", ""))
    if not m:
        return None

    val = float(m.group(1))
    unit = m.group(2).lower()
    denom_val_str = m.group(3)
    denom_unit = m.group(4).lower() if m.group(4) else None

    # Normalize numerator mass units to mg
    if unit in {"g", "gm", "gms"}:
        val *= 1000.0
        unit = "mg"
    elif unit in {"mcg", "ug", "µg"}:
        val /= 1000.0
        unit = "mg"
    elif unit == "l":
        val *= 1000.0
        unit = "ml"

    if denom_unit:
        denom_val = float(denom_val_str) if denom_val_str else 1.0
        if denom_val == 0:
            return None
        if denom_unit == "l":
            denom_val *= 1000.0
            denom_unit = "ml"
        val = val / denom_val
        return NormalizedStrength(value=round(val, 6), unit=f"{unit}/{denom_unit}")

    if unit not in {"mg", "iu", "%", "ml"}:
        return None
    return NormalizedStrength(value=round(val, 6), unit=unit)


def normalize_dosage_form(text: str) -> str:
    """Extract canonical dosage form or return 'unknown'."""
    if not text:
        return UNKNOWN
    for pattern, form in _DOSAGE_FORM_PATTERNS:
        if pattern.search(text):
            return form
    return UNKNOWN


def normalize_release_type(text: str, dosage_form: str) -> str:
    """Extract release type (IR, SR, ER, PR, CR, MR, OD, DR) or 'unknown'.

    If dosage_form is 'unknown', release_type is also 'unknown' so unknowns
    never match anything.
    """
    if dosage_form == UNKNOWN or not text:
        return UNKNOWN
    for pattern, rel in _RELEASE_PATTERNS:
        if pattern.search(text):
            return rel
    return "IR"


def forms_compatible(form_a: str, form_b: str) -> bool:
    """Unknown dosage_form never matches anything, including another unknown."""
    if form_a == UNKNOWN or form_b == UNKNOWN:
        return False
    return form_a == form_b


def release_types_compatible(rel_a: str, rel_b: str) -> bool:
    """Unknown release_type never matches anything, including another unknown."""
    if rel_a == UNKNOWN or rel_b == UNKNOWN:
        return False
    return rel_a == rel_b


def parse_nppa_ceiling_price(raw: str) -> ParsedPrice | None:
    """Parse NPPA ceiling price strings like '₹ 0.28(1 Tablet)' or '₹ 31.89(250ml Glass)'."""
    if not raw:
        return None
    m = _NPPA_PRICE_RE.search(raw.strip())
    if not m:
        return None
    price = float(m.group(1).replace(",", ""))
    unit_desc = (m.group(2) or "").strip()
    pack_qty: float | None = None
    pack_unit: str | None = None
    unit_price: float | None = None

    if unit_desc:
        qm = _PACK_QTY_RE.match(unit_desc)
        if qm:
            pack_qty = float(qm.group(1))
            pack_unit = (qm.group(2) or "").lower() or None
            if pack_qty > 0:
                unit_price = round(price / pack_qty, 4)
        else:
            pack_unit = unit_desc.lower()
    return ParsedPrice(
        price_inr=price,
        unit_price_inr=unit_price,
        pack_qty=pack_qty,
        pack_unit=pack_unit,
    )


def parse_nppa_composition(
    formulation: str,
    dosage_strength: str,
    synonyms: SaltSynonyms,
) -> list[SaltComponent]:
    """Parse NPPA formulation + dosage_strength, including '(A)+(B)' combinations."""
    form_clean = _WS_RE.sub(" ", formulation).strip()
    ds_clean = _WS_RE.sub(" ", dosage_strength).strip()
    if not form_clean:
        return []

    raw_salts = [s.strip() for s in form_clean.split("+") if s.strip()]
    if len(raw_salts) == 1:
        salt = normalize_salt_name(raw_salts[0], synonyms)
        strength = normalize_strength(ds_clean)
        return [SaltComponent(salt=salt, strength=strength)]

    # Multi-salt NPPA entry: e.g. "Tablet 60 (A) + 30 mg (B)" or "Tablet 100/25 mg"
    strength_parts = [p.strip() for p in ds_clean.split("+")]
    if len(strength_parts) == len(raw_salts):
        # Propagate trailing unit if an earlier part has a bare number like "60 (A)"
        trailing_unit = ""
        last_norm = normalize_strength(strength_parts[-1])
        if last_norm is not None:
            trailing_unit = last_norm.unit

        components: list[SaltComponent] = []
        for raw_salt, raw_st in zip(raw_salts, strength_parts, strict=True):
            salt = normalize_salt_name(raw_salt, synonyms)
            st = normalize_strength(raw_st)
            if st is None and trailing_unit:
                num_m = re.search(r"(\d+(?:\.\d+)?)", raw_st)
                if num_m:
                    st = normalize_strength(f"{num_m.group(1)} {trailing_unit}")
            components.append(SaltComponent(salt=salt, strength=st))
        return components

    # Slash format: e.g. "Tablet 100/25 mg"
    slash_m = re.search(
        r"(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)+)\s*(mcg|ug|µg|mg|gm|gms|g|iu|%)",
        ds_clean,
        re.I,
    )
    if slash_m:
        nums = [n.strip() for n in slash_m.group(1).split("/")]
        unit = slash_m.group(2)
        if len(nums) == len(raw_salts):
            return [
                SaltComponent(
                    salt=normalize_salt_name(rs, synonyms),
                    strength=normalize_strength(f"{num} {unit}"),
                )
                for rs, num in zip(raw_salts, nums, strict=True)
            ]

    return [
        SaltComponent(salt=normalize_salt_name(rs, synonyms), strength=None) for rs in raw_salts
    ]


def parse_kaggle_composition(
    comp1: str,
    comp2: str,
    synonyms: SaltSynonyms,
) -> tuple[list[SaltComponent], CompositionTier]:
    """Parse Kaggle short_composition1/2 and assign safety composition tier.

    Until an independent brand-level source with complete composition is added,
    all 2-salt Kaggle rows are classified as `two_salt_unverified` (Rules S2, S11).
    """
    parts = [p.strip() for p in (comp1, comp2) if p and p.strip()]
    if not parts:
        return [], "unparsed"

    components: list[SaltComponent] = []
    for part in parts:
        # Format: "Amoxycillin  (500mg)"
        m = re.match(r"^(.+?)\s*\(([^)]+)\)\s*$", part)
        if m:
            salt = normalize_salt_name(m.group(1), synonyms)
            strength = normalize_strength(m.group(2))
        else:
            salt = normalize_salt_name(part, synonyms)
            strength = None
        if not salt.base_salt:
            return [], "unparsed"
        components.append(SaltComponent(salt=salt, strength=strength))

    if len(components) == 1:
        if components[0].strength is None:
            return components, "unparsed"
        return components, "single_salt"

    return components, "two_salt_unverified"


def make_salt_set_key(components: list[SaltComponent]) -> str | None:
    """Build order-independent canonical key for exact salt+strength matching.

    Returns None if any component lacks a normalized strength.
    """
    if not components:
        return None
    parts: list[str] = []
    for comp in components:
        if not comp.salt.canonical or comp.strength is None:
            return None
        parts.append(f"{comp.salt.canonical}|{comp.strength.value:g}|{comp.strength.unit}")
    parts.sort()
    return " + ".join(parts)


_UNIT_ALIASES: dict[str, str] = {
    "tablet": "tablet",
    "tablets": "tablet",
    "tab": "tablet",
    "tabs": "tablet",
    "capsule": "capsule",
    "capsules": "capsule",
    "cap": "capsule",
    "caps": "capsule",
    "ml": "ml",
    "l": "ml",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "vial": "vial",
    "vials": "vial",
    "ampoule": "vial",
    "ampoules": "vial",
    "sachet": "sachet",
    "sachets": "sachet",
    "patch": "patch",
    "patches": "patch",
    "suppository": "suppository",
    "suppositories": "suppository",
}


def normalize_unit_price(
    price_inr: float,
    pack_label: str,
    dosage_form: str,
) -> tuple[float | None, str | None]:
    """Compute per-unit price if both dosage_form and pack unit can be normalized.

    Rule S10 / Requirement 5: if form or unit cannot be normalized, return (None, None).
    """
    if price_inr <= 0 or dosage_form == UNKNOWN or not pack_label:
        return None, None

    text = pack_label.strip().lower()
    # Match "<qty> <unit>" e.g. "10 tablets", "100 ml", "15 gm", "1 injection"
    m = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]+)", text)
    if m:
        qty = float(m.group(1))
        raw_unit = m.group(2)
        if qty <= 0:
            return None, None
        # Handle "10's" -> m.group(2) is "s"
        if raw_unit == "s":
            if dosage_form in {"tablet", "capsule", "sachet", "patch", "suppository"}:
                return round(price_inr / qty, 4), dosage_form
            return None, None
        if raw_unit == "l":
            return round(price_inr / (qty * 1000.0), 4), "ml"
        if raw_unit in _UNIT_ALIASES:
            return round(price_inr / qty, 4), _UNIT_ALIASES[raw_unit]
        if raw_unit == "injection" and dosage_form == "injection":
            return round(price_inr / qty, 4), "vial"
        return None, None

    # Single vial without explicit number (e.g. "vial", "vial & wfi")
    if text.startswith("vial") and dosage_form == "injection":
        return round(price_inr, 4), "vial"

    return None, None


def load_nti_salts(path: Path) -> set[str]:
    """Load NTI salt names from configs/nti_drugs.yaml."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {s.strip().lower() for s in raw.get("nti_salts", []) if s and s.strip()}


def is_nti_product(
    components: list[SaltComponent],
    nti_salts: set[str],
    raw_texts: tuple[str, ...] = (),
) -> bool:
    """Return True if any listed salt or fallback raw composition text matches NTI list."""
    for comp in components:
        if comp.salt.base_salt in nti_salts or comp.salt.canonical in nti_salts:
            return True
    for txt in raw_texts:
        low = txt.lower()
        for nti in nti_salts:
            if re.search(rf"\b{re.escape(nti)}\b", low):
                return True
    return False


_PMBJP_NOISE_RE = re.compile(
    r"\b(?:IP|BP|USP|NF|tablets?|tabs?|capsules?|caps?|syrups?|suspensions?|solutions?|"
    r"injections?|gels?|creams?|ointments?|drops?|sprays?|inhalers?|rotacaps?|powders?|"
    r"sachets?|granules?|lotions?|sustained[\s-]*release|extended[\s-]*release|"
    r"prolonged[\s-]*release|controlled[\s-]*release|modified[\s-]*release|"
    r"gastro[\s-]*resistant|enteric[\s-]*coated|delayed[\s-]*release|"
    r"film[\s-]*coated|dispersible|chewable|oral|sterile|wfi|vial|eq\.?\s*to)\b",
    re.I,
)


def parse_pmbjp_composition(
    generic_name: str,
    synonyms: SaltSynonyms,
) -> tuple[list[SaltComponent], CompositionTier]:
    """Parse PMBJP wrapped generic_name into salt components and composition tier."""
    if not generic_name or not generic_name.strip():
        return [], "unparsed"

    # Split multi-salt combinations on ' and ', ' + ', or ', '
    segments = [
        s.strip()
        for s in re.split(r"\s+(?:and|\+)\s+|,\s+", generic_name.strip(), flags=re.I)
        if s.strip()
    ]
    components: list[SaltComponent] = []
    for seg in segments:
        strength = normalize_strength(seg)
        # Remove strength expression and dosage/release noise to isolate salt name
        salt_text = _STRENGTH_RE.sub(" ", seg)
        salt_text = _PMBJP_NOISE_RE.sub(" ", salt_text)
        salt_text = re.sub(r"[()\[\],;/]+", " ", salt_text)
        salt_text = _WS_RE.sub(" ", salt_text).strip()
        if not salt_text:
            continue
        salt = normalize_salt_name(salt_text, synonyms)
        if not salt.base_salt:
            continue
        components.append(SaltComponent(salt=salt, strength=strength))

    if not components:
        return [], "unparsed"
    if len(components) == 1:
        if components[0].strength is None:
            return components, "unparsed"
        return components, "single_salt"
    if any(c.strength is None for c in components):
        return components, "unparsed"
    return components, "multi_salt_generic"
