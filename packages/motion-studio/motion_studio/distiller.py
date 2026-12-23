"""Recursive Self-Learning Distiller & Quality-Gated Learned Vault (`library/learned/`)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import find_repo_root
from .schema import CATEGORIES, content_hash, validate_preset

MAX_VAULT_BYTES = 5 * 1024 * 1024  # 5 MB safety cap


def _slugify(raw: str, fallback: str = "preset") -> str:
    s = re.sub(r"[^a-z0-9_-]+", "_", (raw or "").strip().lower()).strip("_-")
    if not s or not s[0].isalnum():
        s = f"{fallback}_{s}" if s else fallback
    return s[:64]


class LearnedVault:
    """Manages quality-gated recursive presets under `library/learned/`.

    Invariants:
    - NEVER writes to or overwrites core `library/<category>/` files.
    - Every entry passes JSON Schema validation and SHA-256 content_hash deduplication.
    - Lifecycle: `candidate` -> `learned` -> `promoted`.
    - Enforces `max_vault_bytes` size cap and records provenance + license in `journal.jsonl`.
    """

    def __init__(self, repo_root: Optional[Path] = None, max_vault_bytes: int = MAX_VAULT_BYTES):
        self.repo_root = (repo_root or find_repo_root()).resolve()
        self.learned_dir = self.repo_root / "library" / "learned"
        self.max_vault_bytes = max_vault_bytes
        self._ensure_layout()

    def _ensure_layout(self) -> None:
        (self.learned_dir / "candidate").mkdir(parents=True, exist_ok=True)
        for cat in CATEGORIES:
            (self.learned_dir / cat).mkdir(parents=True, exist_ok=True)
        idx = self.learned_dir / "INDEX.json"
        if not idx.exists():
            self._save_index([])
        journal = self.learned_dir / "journal.jsonl"
        if not journal.exists():
            journal.write_text("", encoding="utf-8")

    def vault_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.learned_dir.rglob("*") if p.is_file())

    def _index_path(self) -> Path:
        return self.learned_dir / "INDEX.json"

    def _load_index(self) -> Dict[str, Any]:
        return json.loads(self._index_path().read_text(encoding="utf-8"))

    def _save_index(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        doc = {
            "schema_version": "1.0.0",
            "vault_policy": {
                "quality_gate": ["candidate", "learned", "promoted"],
                "max_vault_bytes": self.max_vault_bytes,
                "dedup_by": "content_hash",
                "never_overwrite_core_library": True,
            },
            "total_entries": len(entries),
            "entries": entries,
        }
        self._index_path().write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return doc

    def _append_journal(self, event: Dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False) + "\n"
        with (self.learned_dir / "journal.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(line)

    def ingest_preset(
        self,
        preset: Dict[str, Any],
        *,
        source: str,
        license_id: str = "MIT",
        stage: str = "candidate",
        confidence: float = 0.75,
        notes: str = "",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        if stage not in ("candidate", "learned", "promoted"):
            raise ValueError(f"Invalid stage: {stage}")
        normalized = dict(preset)
        normalized["id"] = _slugify(str(normalized.get("id", "learned_item")), "learned")
        errs = validate_preset(normalized, self.repo_root)
        if errs:
            raise ValueError(f"Preset schema validation failed: {'; '.join(errs[:3])}")

        h = content_hash(normalized)
        idx = self._load_index()
        entries = list(idx.get("entries", []))

        # Deduplicate by content_hash: bump usage_count instead of duplicating
        for existing in entries:
            if existing.get("content_hash") == h:
                existing["usage_count"] = int(existing.get("usage_count", 1)) + 1
                existing["confidence"] = round(min(1.0, max(float(existing.get("confidence", 0.5)), confidence)), 3)
                if not dry_run:
                    target = self.learned_dir / existing["file"]
                    if target.is_file():
                        full = json.loads(target.read_text(encoding="utf-8"))
                        full["usage_count"] = existing["usage_count"]
                        full["confidence"] = existing["confidence"]
                        target.write_text(json.dumps(full, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    self._save_index(entries)
                    self._append_journal({
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "action": "dedup_bump",
                        "id": existing["id"],
                        "content_hash": h,
                        "source": source,
                        "license": license_id,
                    })
                return {"action": "dedup_bump", "dry_run": dry_run, "entry": existing}

        now = datetime.now(timezone.utc).isoformat()
        cat = normalized["category"]
        rel_file = f"candidate/{normalized['id']}.json" if stage == "candidate" else f"{cat}/{normalized['id']}.json"
        # Ensure filename uniqueness if id collides with different hash
        if (self.learned_dir / rel_file).exists():
            rel_file = rel_file.replace(".json", f"_{h[:8]}.json")

        entry_full = {
            "id": normalized["id"],
            "category": cat,
            "stage": stage,
            "content_hash": h,
            "confidence": round(max(0.0, min(1.0, float(confidence))), 3),
            "usage_count": 1,
            "created_at": now,
            "provenance": {"source": source, "license": license_id, "notes": notes},
            "preset": normalized,
        }
        payload = json.dumps(entry_full, indent=2, ensure_ascii=False) + "\n"
        if self.vault_bytes() + len(payload.encode("utf-8")) > self.max_vault_bytes:
            raise ValueError(f"Learned vault exceeds {self.max_vault_bytes} byte cap")

        summary_row = {
            "id": entry_full["id"],
            "category": cat,
            "stage": stage,
            "content_hash": h,
            "confidence": entry_full["confidence"],
            "usage_count": 1,
            "file": rel_file,
            "source": source,
            "license": license_id,
        }
        if not dry_run:
            out_path = self.learned_dir / rel_file
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(payload, encoding="utf-8")
            entries.append(summary_row)
            self._save_index(entries)
            self._append_journal({
                "ts": now,
                "action": "ingest",
                "id": entry_full["id"],
                "category": cat,
                "stage": stage,
                "content_hash": h,
                "source": source,
                "license": license_id,
            })
        return {"action": "ingested", "dry_run": dry_run, "entry": summary_row}

    def list_entries(self, category: Optional[str] = None, stage: Optional[str] = None) -> List[Dict[str, Any]]:
        entries = list(self._load_index().get("entries", []))
        if category:
            entries = [e for e in entries if e.get("category") == category]
        if stage:
            entries = [e for e in entries if e.get("stage") == stage]
        return entries

    def stats(self) -> Dict[str, Any]:
        entries = self.list_entries()
        by_stage = {"candidate": 0, "learned": 0, "promoted": 0}
        by_cat = {c: 0 for c in CATEGORIES}
        for e in entries:
            st = e.get("stage", "candidate")
            if st in by_stage:
                by_stage[st] += 1
            cat = e.get("category")
            if cat in by_cat:
                by_cat[cat] += 1
        used = self.vault_bytes()
        return {
            "total_entries": len(entries),
            "by_stage": by_stage,
            "by_category": by_cat,
            "vault_bytes": used,
            "max_vault_bytes": self.max_vault_bytes,
            "utilization_pct": round(100.0 * used / max(1, self.max_vault_bytes), 2),
        }

    def promote(self, entry_id: str, *, min_confidence: float = 0.7, dry_run: bool = False) -> Dict[str, Any]:
        """Promote candidate -> learned, or learned -> promoted (still safely inside library/learned/)."""
        idx = self._load_index()
        entries = list(idx.get("entries", []))
        target_row = next((e for e in entries if e.get("id") == entry_id), None)
        if target_row is None:
            raise KeyError(f"Learned entry not found: {entry_id}")
        if float(target_row.get("confidence", 0.0)) < min_confidence:
            raise ValueError(
                f"Entry '{entry_id}' confidence ({target_row.get('confidence')}) below gate ({min_confidence})"
            )

        cur_stage = target_row["stage"]
        next_stage = "learned" if cur_stage == "candidate" else "promoted"
        old_path = self.learned_dir / target_row["file"]
        new_rel = f"{target_row['category']}/{target_row['id']}.json"
        new_path = self.learned_dir / new_rel

        if not dry_run and old_path.is_file():
            full = json.loads(old_path.read_text(encoding="utf-8"))
            full["stage"] = next_stage
            new_path.parent.mkdir(parents=True, exist_ok=True)
            new_path.write_text(json.dumps(full, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            if old_path != new_path:
                old_path.unlink()
            target_row["stage"] = next_stage
            target_row["file"] = new_rel
            self._save_index(entries)
            self._append_journal({
                "ts": datetime.now(timezone.utc).isoformat(),
                "action": "promote",
                "id": entry_id,
                "from_stage": cur_stage,
                "to_stage": next_stage,
            })
        return {
            "id": entry_id,
            "from_stage": cur_stage,
            "to_stage": next_stage,
            "file": new_rel,
            "dry_run": dry_run,
        }
