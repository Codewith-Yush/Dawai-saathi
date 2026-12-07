"""Lightweight offline pre-commit checks for Windows/Linux/macOS.

Blocks:
1. Image files under data/images/ (privacy: never commit real prescription photos).
2. Potential API keys / secrets in staged or tracked files.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic"}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Stitch/Google OAuth-style token", re.compile(r"AQ\.[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("OpenAI/API sk- key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("AWS Access Key ID", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "Hardcoded secret assignment",
        re.compile(r"(?i)(api_key|secret_key|access_token)\s*[:=]\s*['\"][^'\"]{16,}['\"]"),
    ),
]


def _get_files_to_check(argv: list[str]) -> list[Path]:
    if argv:
        return [Path(p) for p in argv]
    res = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return []
    return [Path(line.strip()) for line in res.stdout.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    files = _get_files_to_check(list(argv if argv is not None else sys.argv[1:]))
    errors: list[str] = []

    for path in files:
        norm = path.as_posix()
        if norm.startswith("data/images/") and path.suffix.lower() in IMAGE_EXTS:
            errors.append(f"Blocked image under data/images/: {norm}")
            continue

        if not path.is_file() or path.suffix.lower() in IMAGE_EXTS:
            continue

        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"Potential {label} detected in {norm}")

    if errors:
        for err in errors:
            print(f"[pre-commit] ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
