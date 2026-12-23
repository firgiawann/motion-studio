"""Universal Preset Schema Loader, Validator & Cross-Engine Resolver."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import jsonschema

from . import find_repo_root

CATEGORIES = ("curves", "rigs", "typography", "transitions", "styles", "3d")


def content_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_preset_schema(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = repo_root or find_repo_root()
    return json.loads((root / "library" / "schemas" / "preset.schema.json").read_text(encoding="utf-8"))


def validate_preset(preset: Dict[str, Any], repo_root: Optional[Path] = None) -> List[str]:
    schema = load_preset_schema(repo_root)
    validator = jsonschema.Draft202012Validator(schema)
    return [err.message for err in validator.iter_errors(preset)]


def load_all_presets(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    include_learned: bool = True,
    repo_root: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    root = repo_root or find_repo_root()
    lib_dir = root / "library"
    cats = (category,) if category else CATEGORIES
    results: List[Dict[str, Any]] = []

    for cat in cats:
        cdir = lib_dir / cat
        if cdir.is_dir():
            for p in sorted(cdir.glob("*.json")):
                data = json.loads(p.read_text(encoding="utf-8"))
                items = data.get("presets", []) if isinstance(data, dict) and "presets" in data else [data]
                for item in items:
                    if tag and tag not in item.get("tags", []):
                        continue
                    results.append(item)
        if include_learned:
            ldir = lib_dir / "learned" / cat
            if ldir.is_dir():
                for p in sorted(ldir.glob("*.json")):
                    entry = json.loads(p.read_text(encoding="utf-8"))
                    preset = entry.get("preset", entry)
                    if tag and tag not in preset.get("tags", []):
                        continue
                    results.append(preset)
    return results


def get_preset(
    preset_id: str,
    category: Optional[str] = None,
    repo_root: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    for item in load_all_presets(category=category, repo_root=repo_root):
        if item.get("id") == preset_id:
            return item
    return None
