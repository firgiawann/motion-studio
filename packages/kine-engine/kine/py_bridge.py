"""
KINE Engine v10.2.0 — Native Python Mode Bridge (`kine/py_bridge.py`)
=====================================================================
Executes a Python Mode (.py) KINE scene directly in-process (zero subprocess
overhead) and returns validated canonical KINE-SSA (.kine) DSL source.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path


PY_EXTENSIONS = {".py"}


class KinePythonScriptError(RuntimeError):
    """Raised when a KINE Python Mode (.py) script fails to execute or emits invalid DSL."""


def transpile_py_to_kine(py_path: Path) -> str:
    """
    Import and evaluate a KINE Python Mode (.py) file cleanly in-process.
    The script must expose one of:
      - `scene` (a `KineScene` instance or `.kine` string)
      - `build_scene()` returning a `KineScene` or `.kine` string
      - `main()` returning a `KineScene` or `.kine` string
    """
    py_path = Path(py_path).resolve()
    if not py_path.exists():
        raise KinePythonScriptError(f"Python scene file not found: {py_path}")

    mod_name = f"_kine_py_scene_{abs(hash(str(py_path)))}"
    spec = importlib.util.spec_from_file_location(mod_name, str(py_path))
    if spec is None or spec.loader is None:
        raise KinePythonScriptError(f"Could not load Python module spec for {py_path}")

    module = importlib.util.module_from_spec(spec)
    added_sys_path = False
    parent_str = str(py_path.parent)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
        added_sys_path = True

    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise KinePythonScriptError(f"Failed executing KINE Python scene {py_path.name}: {exc}") from exc
    finally:
        if added_sys_path and parent_str in sys.path:
            sys.path.remove(parent_str)

    target = None
    if hasattr(module, "scene"):
        target = getattr(module, "scene")
    elif hasattr(module, "build_scene") and callable(getattr(module, "build_scene")):
        target = module.build_scene()
    elif hasattr(module, "main") and callable(getattr(module, "main")):
        target = module.main()
    else:
        raise KinePythonScriptError(
            f"KINE Python scene {py_path.name} must define `scene` (KineScene) or `build_scene()`."
        )

    if isinstance(target, str):
        kine_src = target
    elif hasattr(target, "to_kine") and callable(target.to_kine):
        try:
            kine_src = target.to_kine()
        except Exception as exc:
            raise KinePythonScriptError(f"Failed serializing KINE Python scene {py_path.name}: {exc}") from exc
    else:
        raise KinePythonScriptError(
            f"KINE Python scene {py_path.name} returned unsupported object of type {type(target).__name__}."
        )

    if not kine_src.strip():
        raise KinePythonScriptError(f"KINE Python scene {py_path.name} emitted empty .kine source.")

    for bad_tok in ("NaN", "nan", "Infinity", "-Infinity", "inf", "=None"):
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(bad_tok)}(?![A-Za-z0-9_])", kine_src):
            raise KinePythonScriptError(
                f"Emitted .kine DSL from {py_path.name} contains illegal token `{bad_tok}`."
            )

    return kine_src
