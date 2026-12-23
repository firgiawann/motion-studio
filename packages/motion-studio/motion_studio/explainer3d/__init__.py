"""Unified Dual-Mode 3D Explainer Pipeline ($0 Local Three.js + Optional Cloud APIs via Env Vars)."""
from __future__ import annotations

from .render3d import render_story_frames, page_for_story

__all__ = ["render_story_frames", "page_for_story"]
