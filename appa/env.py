"""Settings come from the environment only. For local development, `load_dev()` also reads
data/dev.env (written by scripts/dev-db.sh) and .env (source API keys); real environment variables win.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEV_FILES = (ROOT / "data" / "dev.env", ROOT / ".env")


def _read(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of a file; comments and blank lines are skipped."""
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                out[key.strip()] = value.strip().strip("'\"")
    return out


def load_dev(files: tuple[Path, ...] = DEV_FILES) -> None:
    """Fill in unset environment variables from the local development files."""
    for path in files:
        for key, value in _read(path).items():
            os.environ.setdefault(key, value)
