#!/usr/bin/env bash
set -euo pipefail

echo "[KINE-SSA v4.0] Installing Python package..."
python3 -m pip install --no-build-isolation --no-deps -e . 2>/dev/null || python3 -m pip install -e .

if command -v gcc >/dev/null 2>&1; then
  echo "[KINE-SSA v4.0] Compiling deterministic C99/OpenMP accelerator (-O3 -fno-math-errno -ffp-contract=off -fopenmp)..."
  if gcc -O3 -fno-math-errno -ffp-contract=off -fopenmp -Wall -Wextra -Werror -shared -fPIC \
      kine/c_accel/kine_simd.c -lm -o kine/c_accel/libkine_simd.so 2>/dev/null; then
    echo "[KINE-SSA v4.0] C99/OpenMP accelerator ready: kine/c_accel/libkine_simd.so"
  else
    echo "[KINE-SSA v4.0] OpenMP unavailable, compiling single-threaded C99 accelerator..."
    gcc -O3 -fno-math-errno -ffp-contract=off -Wall -Wextra -Werror -shared -fPIC \
      kine/c_accel/kine_simd.c -lm -o kine/c_accel/libkine_simd.so
    echo "[KINE-SSA v4.0] C99 accelerator ready: kine/c_accel/libkine_simd.so"
  fi
else
  echo "[KINE-SSA v4.0] gcc not found — using vectorized NumPy fallback backend."
fi

echo "[KINE-SSA v4.0] Running full verification test suite..."
python3 -W default -m unittest discover -s tests -p "test_*.py" -v
echo "[KINE-SSA v4.0] Installation & self-test complete."
