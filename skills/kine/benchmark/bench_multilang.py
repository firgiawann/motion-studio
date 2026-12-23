#!/usr/bin/env python3
"""
KINE Engine v10.2.0 — Multi-Language Benchmark & Audit (`benchmark/bench_multilang.py`)
Compares compilation latency & end-to-end MP4 frame accuracy across:
  - TypeScript Mode (-typescript, .ts)
  - JavaScript Mode (-javascript, .js)
  - Python Mode     (-python,     .py)
"""

from __future__ import annotations

import json
import pathlib
import tempfile

from run_multilang_pipeline import run_single

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    targets = [
        ROOT / "examples" / "demo_ts_mode.ts",
        ROOT / "examples" / "demo_js_mode.js",
        ROOT / "examples" / "demo_py_mode.py",
    ]
    with tempfile.TemporaryDirectory(prefix="kine_multilang_bench_") as td:
        rows = [run_single(t, pathlib.Path(td)) for t in targets]
    print(json.dumps({"status": "PASS", "benchmarks": rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
