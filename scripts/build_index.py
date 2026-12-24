#!/usr/bin/env python3
"""Validate universal presets and rebuild library/INDEX.json and root MANIFEST.json."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_DIR = REPO_ROOT / "library"
SCHEMAS_DIR = LIB_DIR / "schemas"
CATEGORIES = ("curves", "rigs", "typography", "transitions", "styles", "3d")
IGNORED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".kine_html_cache", "runs", "out", "dist", "build"}
IGNORED_SUFFIXES = {".so", ".pyc", ".pyo", ".mp4", ".mov", ".wav"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def load_preset_schema() -> Dict[str, Any]:
    return json.loads((SCHEMAS_DIR / "preset.schema.json").read_text(encoding="utf-8"))


def collect_presets(lib_dir: Path = LIB_DIR) -> List[Dict[str, Any]]:
    schema = load_preset_schema()
    validator = jsonschema.Draft202012Validator(schema)
    entries: List[Dict[str, Any]] = []
    seen_ids: set = set()

    for cat in CATEGORIES:
        cdir = lib_dir / cat
        if not cdir.exists():
            continue
        for path in sorted(cdir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            items = data.get("presets", []) if isinstance(data, dict) and "presets" in data else [data]
            for item in items:
                errs = list(validator.iter_errors(item))
                if errs:
                    msg = "; ".join(e.message for e in errs[:3])
                    raise ValueError(f"Schema validation failed in {path.relative_to(REPO_ROOT)} ({item.get('id')}): {msg}")
                if item["category"] != cat:
                    raise ValueError(f"Category mismatch for {item['id']}: expected {cat}, got {item['category']}")
                pid = f"{cat}/{item['id']}"
                if pid in seen_ids:
                    raise ValueError(f"Duplicate preset id: {pid}")
                seen_ids.add(pid)
                entries.append({
                    "id": item["id"],
                    "category": cat,
                    "title": item["title"],
                    "tags": item["tags"],
                    "engines": sorted(item["engines"].keys()),
                    "experimental": bool(item.get("experimental", False)),
                    "file": str(path.relative_to(REPO_ROOT)),
                    "content_hash": sha256_json(item),
                })
    return entries


def build_library_index(write: bool = True) -> Dict[str, Any]:
    entries = collect_presets(LIB_DIR)
    by_category = {c: 0 for c in CATEGORIES}
    for e in entries:
        by_category[e["category"]] += 1
    index = {
        "schema_version": "1.0.0",
        "total_presets": len(entries),
        "counts": by_category,
        "presets": entries,
    }
    if write:
        (LIB_DIR / "INDEX.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return index


def build_repo_manifest(write: bool = True) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    total_bytes = 0
    for p in sorted(REPO_ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(REPO_ROOT)
        if any(part in IGNORED_DIRS for part in rel.parts):
            continue
        if p.suffix in IGNORED_SUFFIXES or rel.name == "MANIFEST.json":
            continue
        data = p.read_bytes()
        total_bytes += len(data)
        files.append({
            "path": rel.as_posix(),
            "bytes": len(data),
            "sha256": sha256_bytes(data),
        })
    manifest = {
        "repository": "firgiawann/motion-studio",
        "schema_version": "2.0.0",
        "total_files": len(files),
        "total_bytes": total_bytes,
        "files": files,
    }
    if write:
        (REPO_ROOT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="Validate without writing INDEX.json / MANIFEST.json")
    ap.add_argument("--json", action="store_true", help="Print JSON summary")
    args = ap.parse_args()

    idx = build_library_index(write=not args.dry_run)
    man = build_repo_manifest(write=not args.dry_run)
    summary = {
        "dry_run": args.dry_run,
        "library_presets": idx["total_presets"],
        "counts": idx["counts"],
        "manifest_files": man["total_files"],
        "manifest_bytes": man["total_bytes"],
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Validated {idx['total_presets']} presets across {len(CATEGORIES)} categories; manifest={man['total_files']} files ({man['total_bytes']} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
