"""Environment Diagnostics (`motion doctor`) for KINE, Remotion, 3D Studio, and Vision tools."""
from __future__ import annotations

import importlib
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, find_repo_root


def _check_mod(mod: str) -> Dict[str, Any]:
    try:
        m = importlib.import_module(mod)
        return {"ok": True, "version": getattr(m, "__version__", "installed")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def find_chrome() -> Optional[str]:
    """Locate Chrome, Chromium, Brave, or Edge across Linux, macOS, and Windows."""
    for name in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome",
        "microsoft-edge",
        "msedge",
    ):
        exe = shutil.which(name)
        if exe:
            return exe

    candidates: List[str] = []
    if sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            ]
        )
    elif sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates.extend(
            [
                os.path.join(prog_files, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(prog_x86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(prog_files, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(prog_x86, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(prog_files, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            ]
        )

    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    return None


# Backward-compatible internal alias
_find_chrome = find_chrome


def _detect_runtime_context() -> Dict[str, Any]:
    is_ci = bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS") or os.environ.get("CODESPACES"))
    is_ssh = bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"))
    has_display = sys.platform in ("darwin", "win32") or bool(
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    )
    headless = is_ci or is_ssh or not has_display
    mode = "headless_vm" if headless else "local_interactive"
    return {
        "mode": mode,
        "has_display": has_display,
        "recommended_preview": (
            "motion preview (offline HTML) or direct MP4 render"
            if headless
            else "motion studio (live localhost workbench with replaceable slots & local MP4 export)"
        ),
    }


def run_doctor(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = repo_root or find_repo_root()
    runtime_ctx = _detect_runtime_context()
    binaries = {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "gcc": shutil.which("gcc"),
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
        "chrome": _find_chrome(),
    }
    python_mods = {
        mod: _check_mod(mod)
        for mod in ("numpy", "PIL", "cv2", "scipy", "defusedxml", "jsonschema", "yaml", "websockets", "kine")
    }
    simd_so = root / "packages" / "kine-engine" / "kine" / "c_accel" / "libkine_simd.so"
    studio3d_idx = root / "assets" / "studio3d" / "index.html"
    three_js = root / "assets" / "vendor" / "three" / "three.module.js"
    fonts_dir = root / "assets" / "fonts"
    font_files = sorted(p.name for p in fonts_dir.glob("*.[ot]tf")) if fonts_dir.is_dir() else []

    assets_dir = root / "assets"
    assets_bytes = sum(p.stat().st_size for p in assets_dir.rglob("*") if p.is_file()) if assets_dir.is_dir() else 0

    warnings: List[str] = []
    if not binaries["ffmpeg"]:
        warnings.append("ffmpeg missing: video encoding, audio muxing, and mobile preview disabled")
    if not binaries["chrome"]:
        warnings.append("Chrome/Chromium missing (optional — only needed for headless Remotion/Studio3D MP4 export)")
    if not simd_so.is_file():
        warnings.append("libkine_simd.so not compiled: KINE will run on vectorized NumPy fallback")
    if assets_bytes > 10 * 1024 * 1024:
        warnings.append(f"assets/ size ({assets_bytes} bytes) exceeds 10 MB budget")

    core_ok = bool(python_mods["numpy"]["ok"] and python_mods["PIL"]["ok"] and python_mods["defusedxml"]["ok"])
    return {
        "status": "OK" if (core_ok and not warnings) else ("WARN" if core_ok else "FAIL"),
        "motion_studio_version": __version__,
        "python": sys.version.split()[0],
        "repo_root": str(root),
        "runtime_context": runtime_ctx,
        "binaries": {k: {"ok": bool(v), "path": v} for k, v in binaries.items()},
        "python_modules": python_mods,
        "kine_simd_compiled": simd_so.is_file(),
        "assets": {
            "studio3d_ready": studio3d_idx.is_file(),
            "three_vendor_ready": three_js.is_file(),
            "bundled_fonts": font_files,
            "total_bytes": assets_bytes,
            "within_10mb_budget": assets_bytes <= 10 * 1024 * 1024,
        },
        "warnings": warnings,
    }
