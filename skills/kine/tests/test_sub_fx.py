"""Comprehensive unit tests for KINE-FX-IR v4.0 VM, BoundedGather, and 3-Tier ROI Analyzer."""

from __future__ import annotations

import ast
import pathlib
import time
import unittest
import warnings

import numpy as np

from kine import fx_vm
from kine.fx_vm import (
    ALLOWED_FUNCS,
    BoundedGather,
    FXCompileError,
    FXProgram,
    FXROISpec,
    FxCompileError,
    FxProgram,
    LOCAL_BOUNDED_MAX_PAD,
    MAX_LIVE_PLANES,
    MAX_LOOP_DEPTH,
    MAX_LOOP_ITERS,
    MAX_OPS,
    analyze_fx_roi,
    compile_fx_expr,
    eval_fx_program,
    run_fx_program,
    sample_bilinear,
)


def _make_gradient_rgba(h: int = 16, w: int = 20) -> np.ndarray:
    """Create a deterministic RGBA32F test buffer where R=x, G=y, B=x+2*y, A=1.0."""
    xs = np.arange(w, dtype=np.float32)[None, :]
    ys = np.arange(h, dtype=np.float32)[:, None]
    rgba = np.zeros((h, w, 4), dtype=np.float32)
    rgba[..., 0] = xs
    rgba[..., 1] = ys
    rgba[..., 2] = xs + 2.0 * ys
    rgba[..., 3] = 1.0
    return rgba


class TestKineFxIRv4(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Backward Compatibility & Security Invariants
    # ------------------------------------------------------------------

    def test_public_symbols_and_constants(self):
        self.assertIs(FXProgram, FxProgram)
        self.assertIs(FXCompileError, FxCompileError)
        self.assertIs(eval_fx_program, run_fx_program)
        self.assertEqual(MAX_OPS, 64)
        self.assertEqual(MAX_LIVE_PLANES, 12)
        self.assertEqual(MAX_LOOP_ITERS, 16)
        self.assertEqual(MAX_LOOP_DEPTH, 1)
        self.assertEqual(LOCAL_BOUNDED_MAX_PAD, 32)
        for fn in ("sin", "cos", "abs", "sqrt", "exp", "min", "max", "clamp", "mix", "smoothstep", "floor", "fract", "sample_bilinear", "sum_loop"):
            self.assertIn(fn, ALLOWED_FUNCS)

    def test_zero_eval_or_exec_in_vm_source(self):
        src_path = pathlib.Path(fx_vm.__file__)
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(
                    node.func.id,
                    {"eval", "exec", "compile"},
                    f"Forbidden builtin call {node.func.id}() found in fx_vm.py",
                )

    def test_backward_compatible_point_expression(self):
        prog = compile_fx_expr("clamp(0.5 + 0.5 * sin(u * pi * 2.0 + t), 0.0, 1.0)")
        self.assertIsInstance(prog, FXProgram)
        rgba = _make_gradient_rgba(12, 16)
        out1 = eval_fx_program(prog, rgba, 0.25)
        out2 = run_fx_program(prog, rgba, 0.25)
        self.assertEqual(out1.shape, (12, 16))
        self.assertEqual(out1.dtype, np.float32)
        np.testing.assert_array_equal(out1, out2)
        self.assertTrue(np.all(np.isfinite(out1)))

    # ------------------------------------------------------------------
    # 2. Bounded For Loop Bytecode & Compile-Time Enforcement
    # ------------------------------------------------------------------

    def test_bounded_for_loop_script_and_bytecode(self):
        script = """
        acc = 0.0
        for i in range(5):
            acc += i + p0
        return acc
        """
        prog = compile_fx_expr(script)
        ops = [ins.op for ins in prog.instructions]
        self.assertIn("LOOP_BEGIN", ops)
        self.assertIn("LOOP_END", ops)
        self.assertEqual(prog.loop_depth, 1)
        self.assertLessEqual(prog.op_count, MAX_OPS)
        self.assertLessEqual(prog.max_live_planes, MAX_LIVE_PLANES)

        rgba = _make_gradient_rgba(8, 8)
        out = eval_fx_program(prog, rgba, 0.0, params=(2.0, 0.0, 0.0, 0.0))
        # sum_{i=0..4} (i + 2) = 10 + 10 = 20
        self.assertEqual(out.shape, (8, 8))
        self.assertEqual(out.dtype, np.float32)
        np.testing.assert_allclose(out, 20.0, rtol=1e-6, atol=1e-6)

    def test_sum_loop_expression(self):
        prog = compile_fx_expr("sum_loop(4, i * 2.0 + 1.0)")
        ops = [ins.op for ins in prog.instructions]
        self.assertIn("LOOP_BEGIN", ops)
        self.assertIn("LOOP_END", ops)
        rgba = _make_gradient_rgba(4, 6)
        out = eval_fx_program(prog, rgba)
        # 1 + 3 + 5 + 7 = 16
        np.testing.assert_allclose(out, 16.0, rtol=1e-6, atol=1e-6)

    def test_loop_bound_enforcement(self):
        bad_scripts = [
            "acc = 0.0\nfor i in range(0):\n    acc += i\nacc",
            "acc = 0.0\nfor i in range(-2):\n    acc += i\nacc",
            "acc = 0.0\nfor i in range(17):\n    acc += i\nacc",
            "acc = 0.0\nfor i in range(2.5):\n    acc += i\nacc",
            "acc = 0.0\nfor i in range(True):\n    acc += i\nacc",
            "acc = 0.0\nfor i in range(p0):\n    acc += i\nacc",
            "sum_loop(0, i)",
            "sum_loop(17, i)",
            "sum_loop(p0, i)",
            "sum_loop(True, i)",
        ]
        for s in bad_scripts:
            with self.subTest(script=s):
                with self.assertRaises(FXCompileError):
                    compile_fx_expr(s)

    def test_loop_nesting_depth_rejected(self):
        nested_for = """
        acc = 0.0
        for i in range(2):
            for j in range(2):
                acc += i + j
        acc
        """
        with self.assertRaises(FXCompileError):
            compile_fx_expr(nested_for)

        nested_sum = "sum_loop(2, sum_loop(2, i))"
        with self.assertRaises(FXCompileError):
            compile_fx_expr(nested_sum)

        mixed_nest = """
        acc = 0.0
        for k in range(2):
            acc += sum_loop(2, i)
        acc
        """
        with self.assertRaises(FXCompileError):
            compile_fx_expr(mixed_nest)

    def test_static_unrolled_op_budget_enforced(self):
        # 16 iterations * 5 ops/iter = 80 > 64 -> must reject
        over_budget = """
        acc = 0.0
        for i in range(16):
            acc += i + 1.0
        acc
        """
        with self.assertRaises(FXCompileError):
            compile_fx_expr(over_budget)

        # Flat expression exceeding 64 ops
        huge = " + ".join(["u"] * 40)  # 40 LOAD + 39 ADD = 79 ops > 64
        with self.assertRaises(FXCompileError):
            compile_fx_expr(huge)

    def test_max_live_planes_enforced(self):
        # 13 local variables -> exceeds MAX_LIVE_PLANES (12)
        many_locals = "\n".join([f"v{k} = u + {k}.0" for k in range(13)]) + "\nv12"
        with self.assertRaises(FXCompileError):
            compile_fx_expr(many_locals)

        # Deeply right-nested expression pushing > 12 operands onto stack simultaneously
        deep = "u + (u + (u + (u + (u + (u + (u + (u + (u + (u + (u + (u + u)))))))))))"
        with self.assertRaises(FXCompileError):
            compile_fx_expr(deep)

    def test_disallowed_constructs_rejected(self):
        bad_inputs = [
            "__import__('os').system('id')",
            "while True: pass",
            "x = 1.0\nif x:\n    x = 2.0\nx",
            "eval('1+1')",
            "sin(u, v)",
            "clamp(u, 0.0)",
            "sin(x=u)",
            "sample_bilinear(px, py, 4)",
            "sample_bilinear(px, py, -1)",
            "sample_bilinear(px, py, p0)",
            "u.real",
            "px = 1.0\npx",
            "",
        ]
        for s in bad_inputs:
            with self.subTest(expr=s):
                with self.assertRaises(FXCompileError):
                    compile_fx_expr(s)

    # ------------------------------------------------------------------
    # 3. sample_bilinear / BoundedGather Accuracy & Clamping
    # ------------------------------------------------------------------

    def test_sample_bilinear_exact_integer_and_fractional(self):
        rgba = _make_gradient_rgba(10, 12)

        # Exact integer shift (+2, +1)
        prog_int = compile_fx_expr("sample_bilinear(px + 2.0, py + 1.0)")
        out_int = eval_fx_program(prog_int, rgba)
        self.assertEqual(out_int.shape, (10, 12, 4))
        self.assertEqual(out_int.dtype, np.float32)
        # Interior pixel (y=3, x=4) samples (y=4, x=6) -> R=6, G=4, B=6+8=14, A=1
        np.testing.assert_allclose(out_int[3, 4], [6.0, 4.0, 14.0, 1.0], rtol=1e-5, atol=1e-5)

        # Fractional midpoint (+0.5, +0.5)
        prog_frac = compile_fx_expr("sample_bilinear(px + 0.5, py + 0.5)")
        out_frac = eval_fx_program(prog_frac, rgba)
        # Interior pixel (y=3, x=4) samples (y=3.5, x=4.5) -> R=4.5, G=3.5, B=4.5+7.0=11.5, A=1.0
        np.testing.assert_allclose(out_frac[3, 4], [4.5, 3.5, 11.5, 1.0], rtol=1e-5, atol=1e-5)

        # Single-channel gather returns (H, W)
        prog_ch = compile_fx_expr("sample_bilinear(px + 0.5, py + 0.5, 2)")
        out_ch = eval_fx_program(prog_ch, rgba)
        self.assertEqual(out_ch.shape, (10, 12))
        np.testing.assert_allclose(out_ch[3, 4], 11.5, rtol=1e-5, atol=1e-5)

    def test_sample_bilinear_strict_clamping_and_nan_inf_safety(self):
        rgba = _make_gradient_rgba(8, 10)

        # Far out-of-bounds negative and positive offsets
        prog_neg = compile_fx_expr("sample_bilinear(px - 1000.0, py - 1000.0)")
        out_neg = eval_fx_program(prog_neg, rgba)
        np.testing.assert_allclose(out_neg, np.broadcast_to(rgba[0, 0], rgba.shape), rtol=1e-6, atol=1e-6)

        prog_pos = compile_fx_expr("sample_bilinear(px + 1000.0, py + 1000.0)")
        out_pos = eval_fx_program(prog_pos, rgba)
        np.testing.assert_allclose(out_pos, np.broadcast_to(rgba[7, 9], rgba.shape), rtol=1e-6, atol=1e-6)

        # Direct BoundedGather with NaN, +Inf, -Inf coordinates
        x_bad = np.array([[np.nan, np.inf, -np.inf, 2.5]], dtype=np.float32)
        y_bad = np.array([[np.inf, -np.inf, np.nan, 1.5]], dtype=np.float32)
        small = _make_gradient_rgba(4, 4)
        with warnings.catch_warnings(record=True) as wlog:
            warnings.simplefilter("always")
            gathered = BoundedGather.sample(small, np.broadcast_to(x_bad, (4, 4)), np.broadcast_to(y_bad, (4, 4)))
            gathered_fn = sample_bilinear(small, np.broadcast_to(x_bad, (4, 4)), np.broadcast_to(y_bad, (4, 4)))
        self.assertEqual(len(wlog), 0)
        self.assertTrue(np.all(np.isfinite(gathered)))
        np.testing.assert_array_equal(gathered, gathered_fn)

        # 1x1 buffer edge case
        tiny = np.array([[[0.25, 0.5, 0.75, 1.0]]], dtype=np.float32)
        out_tiny = eval_fx_program(prog_pos, tiny)
        np.testing.assert_allclose(out_tiny, tiny, rtol=1e-6, atol=1e-6)

    def test_bounded_loop_box_blur_with_sample_bilinear(self):
        rgba = _make_gradient_rgba(12, 16)
        # 5-tap horizontal box blur: sum_{i=0..4} sample_bilinear(px + i - 2, py) / 5
        script = """
        acc = 0.0
        for i in range(5):
            acc += sample_bilinear(px + i - 2.0, py)
        return acc / 5.0
        """
        prog = compile_fx_expr(script)
        roi = analyze_fx_roi(prog)
        self.assertEqual(roi, FXROISpec(tier="LOCAL_BOUNDED", pad_x=2, pad_y=0, requires_l2_barrier=False))

        out = eval_fx_program(prog, rgba)
        self.assertEqual(out.shape, (12, 16, 4))
        # For linear gradient in interior (x in 2..13), symmetric 5-tap average equals exact center pixel!
        np.testing.assert_allclose(out[:, 2:14, :], rgba[:, 2:14, :], rtol=1e-5, atol=1e-5)

    def test_2d_and_4ch_broadcasting(self):
        rgba = _make_gradient_rgba(8, 8)
        prog = compile_fx_expr("u * sample_bilinear(px + 1.0, py)")
        out = eval_fx_program(prog, rgba)
        self.assertEqual(out.shape, (8, 8, 4))
        self.assertTrue(np.all(np.isfinite(out)))

    # ------------------------------------------------------------------
    # 4. 3-Tier Static ROI Interval Analyzer
    # ------------------------------------------------------------------

    def test_roi_local_point(self):
        p1 = compile_fx_expr("clamp(r * 0.5 + g * 0.5, 0.0, 1.0)")
        self.assertEqual(
            analyze_fx_roi(p1),
            FXROISpec(tier="LOCAL_POINT", pad_x=0, pad_y=0, requires_l2_barrier=False),
        )
        p2 = compile_fx_expr("sum_loop(4, sin(u + i))")
        self.assertEqual(
            analyze_fx_roi(p2),
            FXROISpec(tier="LOCAL_POINT", pad_x=0, pad_y=0, requires_l2_barrier=False),
        )

    def test_roi_local_bounded(self):
        # Constant integer offsets
        p_const = compile_fx_expr("sample_bilinear(px + 3.0, py - 2.0)")
        self.assertEqual(
            analyze_fx_roi(p_const),
            FXROISpec(tier="LOCAL_BOUNDED", pad_x=3, pad_y=2, requires_l2_barrier=False),
        )

        # Fractional offsets ceil properly
        p_frac = compile_fx_expr("sample_bilinear(px + 1.25, py - 0.5)")
        self.assertEqual(
            analyze_fx_roi(p_frac),
            FXROISpec(tier="LOCAL_BOUNDED", pad_x=2, pad_y=1, requires_l2_barrier=False),
        )

        # Bounded trig & clamp offsets
        p_trig = compile_fx_expr("sample_bilinear(px + sin(t) * 4.0, py + clamp(p0, -6.0, 3.0))")
        self.assertEqual(
            analyze_fx_roi(p_trig),
            FXROISpec(tier="LOCAL_BOUNDED", pad_x=4, pad_y=6, requires_l2_barrier=False),
        )

        # Exact 32 px boundary stays LOCAL_BOUNDED
        p_32 = compile_fx_expr("sample_bilinear(px + 32.0, py - 32.0)")
        self.assertEqual(
            analyze_fx_roi(p_32),
            FXROISpec(tier="LOCAL_BOUNDED", pad_x=32, pad_y=32, requires_l2_barrier=False),
        )

        # Multiple gathers take max padding across all calls
        p_multi = compile_fx_expr("0.5 * sample_bilinear(px - 5.0, py + 1.0) + 0.5 * sample_bilinear(px + 2.0, py - 7.0)")
        self.assertEqual(
            analyze_fx_roi(p_multi),
            FXROISpec(tier="LOCAL_BOUNDED", pad_x=5, pad_y=7, requires_l2_barrier=False),
        )

    def test_roi_global_read(self):
        global_cases = [
            "sample_bilinear(px + 33.0, py)",
            "sample_bilinear(px, py - 32.5)",
            "sample_bilinear(px + p0, py)",
            "sample_bilinear(px + r * 8.0, py)",
            "sample_bilinear(py, px)",
            "sample_bilinear(u * 100.0, v * 100.0)",
            "sample_bilinear(px * 0.5, py)",
            "0.5 * sample_bilinear(px + 1.0, py) + 0.5 * sample_bilinear(px + p1, py)",
        ]
        for expr in global_cases:
            with self.subTest(expr=expr):
                prog = compile_fx_expr(expr)
                roi = analyze_fx_roi(prog)
                self.assertEqual(roi.tier, "GLOBAL_READ")
                self.assertTrue(roi.requires_l2_barrier)

    # ------------------------------------------------------------------
    # 5. Zero Warnings, NaN/Inf Sanitization & Vectorized Performance
    # ------------------------------------------------------------------

    def test_zero_warnings_and_nan_inf_sanitization(self):
        rgba = _make_gradient_rgba(16, 16)
        rgba[0, 0, 0] = np.nan
        rgba[0, 1, 0] = np.inf
        rgba[0, 2, 0] = -np.inf

        edge_exprs = [
            "r / 0.0",
            "0.0 ** -2.0",
            "sqrt(-5.0) + exp(100.0)",
            "sample_bilinear(px + 1.0 / 0.0, py - 1.0 / 0.0)",
        ]
        with warnings.catch_warnings(record=True) as wlog:
            warnings.simplefilter("always")
            for expr in edge_exprs:
                prog = compile_fx_expr(expr)
                out = eval_fx_program(prog, rgba, 0.5)
                self.assertEqual(out.dtype, np.float32)
                self.assertTrue(np.all(np.isfinite(out)), f"Non-finite output for {expr}")
        self.assertEqual(len(wlog), 0, f"Unexpected warnings: {[str(w.message) for w in wlog]}")

    def test_vectorized_performance_and_determinism(self):
        rgba = _make_gradient_rgba(128, 128)
        script = """
        acc = 0.0
        for i in range(4):
            acc += sample_bilinear(px + i - 1.5, py)
        return acc * 0.25
        """
        t0 = time.perf_counter()
        prog = compile_fx_expr(script)
        compile_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(compile_ms, 50.0)

        out_a = eval_fx_program(prog, rgba, 0.1)
        out_b = eval_fx_program(prog, rgba, 0.1)
        np.testing.assert_array_equal(out_a, out_b)
        self.assertEqual(out_a.dtype, np.float32)


if __name__ == "__main__":
    unittest.main()
