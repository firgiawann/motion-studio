#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

echo "[motion-studio] Setting up Python virtual environment (.venv)..."
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade -q pip setuptools wheel
.venv/bin/python -m pip install -q numpy pillow defusedxml jsonschema pyyaml fonttools websockets
.venv/bin/python -m pip install -q opencv-python-headless scipy || echo "[motion-studio] Optional vision deps skipped."

echo "[motion-studio] Installing editable packages (kine-engine + motion-studio)..."
.venv/bin/python -m pip install -q --no-build-isolation --no-deps -e packages/kine-engine
.venv/bin/python -m pip install -q --no-build-isolation --no-deps -e packages/motion-studio

if command -v gcc >/dev/null 2>&1; then
  echo "[motion-studio] Compiling deterministic KINE C99/OpenMP SIMD kernel..."
  if gcc -O3 -fno-math-errno -ffp-contract=off -fopenmp -Wall -Wextra -Werror -shared -fPIC \
      packages/kine-engine/kine/c_accel/kine_simd.c -lm \
      -o packages/kine-engine/kine/c_accel/libkine_simd.so 2>/dev/null; then
    echo "[motion-studio] Compiled C99/OpenMP libkine_simd.so"
  else
    gcc -O3 -fno-math-errno -ffp-contract=off -Wall -Wextra -Werror -shared -fPIC \
      packages/kine-engine/kine/c_accel/kine_simd.c -lm \
      -o packages/kine-engine/kine/c_accel/libkine_simd.so
    echo "[motion-studio] Compiled single-threaded C99 libkine_simd.so"
  fi
else
  echo "[motion-studio] gcc not found — KINE will use vectorized NumPy fallback."
fi

echo "[motion-studio] Running diagnostics (motion doctor)..."
.venv/bin/motion doctor --json
echo "[motion-studio] Done. Activate with: source .venv/bin/activate"
