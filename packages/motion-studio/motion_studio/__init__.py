"""Motion Studio — Unified Motion Graphics, Camera Rigging, 3D Explainer & Recursive Learning Suite."""
from __future__ import annotations

from pathlib import Path

__version__ = "1.0.0"


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the motion-studio monorepo root containing library/ and packages/."""
    cur = (start or Path(__file__).resolve()).resolve()
    for parent in [cur, *cur.parents]:
        if (parent / "library").is_dir() and (parent / "packages").is_dir():
            return parent
    return Path.cwd().resolve()
