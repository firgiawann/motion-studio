"""Alight Motion XML Harvester — safely distills curves, null rigs, and palettes into LearnedVault."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from kine.am_interop import extract_am_preset_bundle

from .distiller import LearnedVault, _slugify


def harvest_am_xml(
    xml_text: str,
    *,
    source: str,
    license_id: str = "unknown-user-supplied",
    repo_root: Optional[Path] = None,
    stage: str = "candidate",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Safely parse an AM XML document and ingest discovered curves/rigs into `library/learned/`."""
    bundle = extract_am_preset_bundle(xml_text)
    vault = LearnedVault(repo_root=repo_root)
    title_slug = _slugify(bundle["meta"].get("title", "am_scene"), "am")
    ingested: List[Dict[str, Any]] = []

    for i, c in enumerate(bundle["curves"], 1):
        p = c["params"]
        preset = {
            "id": f"am_{title_slug}_curve_{i}",
            "category": "curves",
            "title": f"Harvested AM Curve #{i} ({bundle['meta'].get('title', 'Scene')})",
            "description": f"Cubic-bezier harvested from {source}.",
            "tags": ["alight-motion", "harvested", "bezier"],
            "params": {"kind": "bezier", "x1": p[0], "y1": p[1], "x2": p[2], "y2": p[3]},
            "engines": {
                "kine": {"token": c["kine"]},
                "remotion": {"expr": f"Easing.bezier({p[0]}, {p[1]}, {p[2]}, {p[3]})"},
                "threejs": {"css": c["css"]},
                "alight_motion": {"easing": f"cubicBezier({p[0]}, {p[1]}, {p[2]}, {p[3]})"},
            },
            "provenance": {"source": source, "license": license_id},
        }
        ingested.append(
            vault.ingest_preset(
                preset, source=source, license_id=license_id, stage=stage, confidence=0.8, dry_run=dry_run
            )
        )

    for i, rig in enumerate(bundle["null_rigs"], 1):
        preset = {
            "id": f"am_{title_slug}_rig_{i}",
            "category": "rigs",
            "title": f"Harvested AM Null Rig: {rig.get('label', 'null')} (Experimental)",
            "description": f"Null object rig harvested from {source}. Experimental export.",
            "tags": ["alight-motion", "harvested", "null-rig", "experimental"],
            "experimental": True,
            "params": {
                "label": rig.get("label", "null"),
                "start_ms": rig.get("start_ms", 0.0),
                "end_ms": rig.get("end_ms", 3000.0),
            },
            "engines": {
                "kine": {"node": "null"},
                "alight_motion": {"tag": "nullobj", "experimental": True},
            },
            "provenance": {"source": source, "license": license_id},
        }
        ingested.append(
            vault.ingest_preset(
                preset, source=source, license_id=license_id, stage=stage, confidence=0.72, dry_run=dry_run
            )
        )

    return {
        "source": source,
        "license": license_id,
        "dry_run": dry_run,
        "meta": bundle["meta"],
        "curves_found": len(bundle["curves"]),
        "null_rigs_found": len(bundle["null_rigs"]),
        "effects_mapped": bundle["effects"],
        "effects_unmapped": bundle["unmapped_effects"],
        "palette": bundle["palette"],
        "ingested": ingested,
    }
