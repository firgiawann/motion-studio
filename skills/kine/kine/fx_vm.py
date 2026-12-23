"""KINE-FX-IR v4.0 Bounded-Loop SIMD Packet Bytecode VM & Built-In Post-FX Kernels.

Implements KINE-SSA v4.0 FX invariants:
- Zero JIT cold-start latency in --verify (<1 ms AST compile to packet bytecode).
- Hard security & DoS guardrails:
  * Strictly loop-free or bounded loop nesting depth <= 1, loop iterations 1 <= N <= 16.
  * Total static unrolled ops <= 64 per pixel.
  * <= 12 live plane registers (fitting inside 32 KB L1D).
  * Safe math whitelist + BoundedGather (`sample_bilinear`) over UV (u, v), pixel coords
    (px, py), time t, parameters p0..p3, and pixel RGBA.
  * Zero eval()/exec() — runs on a dedicated stack-based packet bytecode VM over float32 planes.
- 3-Tier Static ROI Interval Analyzer (`analyze_fx_roi`) classifying programs into
  `LOCAL_POINT`, `LOCAL_BOUNDED` (<= 32 px halo), or `GLOBAL_READ` (L2 barrier required).
- Built-in linear-light FX: separable Gaussian blur (energy-aware radius), OkLCh grade,
  radial bloom/glow, vignette, chromatic aberration, film grain, drop shadow.
"""

from __future__ import annotations

import ast
import math
import textwrap
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from scipy.ndimage import gaussian_filter

from .color import linear_rgb_to_oklab, oklab_to_linear_rgb_vec

# ---------------------------------------------------------------------------
# KINE-FX-IR v4.0 Constants & Whitelist
# ---------------------------------------------------------------------------

MAX_EXPR_OPS = 64
MAX_LIVE_REGS = 12
MAX_OPS = MAX_EXPR_OPS
MAX_LIVE_PLANES = MAX_LIVE_REGS
MAX_LOOP_ITERS = 16
MAX_LOOP_DEPTH = 1
LOCAL_BOUNDED_MAX_PAD = 32


def _smoothstep(e0: np.ndarray, e1: np.ndarray, x: np.ndarray) -> np.ndarray:
    diff = e1 - e0
    denom = np.where(np.abs(diff) > 1e-6, diff, np.float32(1e-6))
    k = np.clip((x - e0) / denom, np.float32(0.0), np.float32(1.0))
    return (k * k * (np.float32(3.0) - np.float32(2.0) * k)).astype(np.float32, copy=False)


# Strict 12-function safe math whitelist for fx.expr kernels
_SAFE_FUNCS: Dict[str, Callable[..., np.ndarray]] = {
    "sin": lambda x: np.sin(x, dtype=np.float32) if isinstance(x, np.ndarray) else np.float32(np.sin(x)),
    "cos": lambda x: np.cos(x, dtype=np.float32) if isinstance(x, np.ndarray) else np.float32(np.cos(x)),
    "abs": lambda x: np.abs(x),
    "sqrt": lambda x: np.sqrt(np.maximum(np.float32(0.0), x)),
    "exp": lambda x: np.exp(np.clip(x, np.float32(-20.0), np.float32(20.0))),
    "min": np.minimum,
    "max": np.maximum,
    "clamp": lambda x, lo, hi: np.clip(x, lo, hi),
    "mix": lambda a, b, t: a + (b - a) * t,
    "smoothstep": lambda e0, e1, x: _smoothstep(e0, e1, x),
    "floor": np.floor,
    "fract": lambda x: x - np.floor(x),
}

_FUNC_ARITY: Dict[str, int] = {
    "sin": 1,
    "cos": 1,
    "abs": 1,
    "sqrt": 1,
    "exp": 1,
    "floor": 1,
    "fract": 1,
    "min": 2,
    "max": 2,
    "clamp": 3,
    "mix": 3,
    "smoothstep": 3,
}

ALLOWED_FUNCS = frozenset(_SAFE_FUNCS.keys()) | frozenset({"sample_bilinear", "sum_loop"})

_ALLOWED_VARS = {
    "u",
    "v",
    "px",
    "py",
    "w",
    "h",
    "t",
    "r",
    "g",
    "b",
    "a",
    "p0",
    "p1",
    "p2",
    "p3",
    "pi",
}


# ---------------------------------------------------------------------------
# Exceptions & IR Data Structures
# ---------------------------------------------------------------------------

class FxCompileError(ValueError):
    """Raised when an fx.expr violates KINE-FX-IR safety, whitelist, or budget rules."""


FXCompileError = FxCompileError


@dataclass(frozen=True)
class FxInstruction:
    op: str
    arg: object = None


@dataclass
class FxProgram:
    """Compiled stack-based packet bytecode operating on float32 image planes."""

    instructions: List[FxInstruction]
    op_count: int
    max_stack_depth: int
    max_live_planes: int = 0
    loop_depth: int = 0
    has_gather: bool = False
    locals_count: int = 0


FXProgram = FxProgram


@dataclass(frozen=True)
class FXROISpec:
    """3-Tier static ROI classification for tile-scheduler & L2 barrier planning."""

    tier: str  # "LOCAL_POINT" | "LOCAL_BOUNDED" | "GLOBAL_READ"
    pad_x: int
    pad_y: int
    requires_l2_barrier: bool


# ---------------------------------------------------------------------------
# BoundedGather / Bilinear Sampler
# ---------------------------------------------------------------------------

class BoundedGather:
    """Strict clamped bilinear sampler over RGBA32F buffers (H, W, 4).

    Guarantees coordinates are sanitized (NaN/Inf -> finite) and clamped to
    [0, W-1] x [0, H-1] before indexing — never out-of-bounds, never NaN/Inf.
    """

    @staticmethod
    def sample(
        rgba_lin: np.ndarray,
        x: Union[np.ndarray, float],
        y: Union[np.ndarray, float],
        channel: Optional[int] = None,
    ) -> np.ndarray:
        if rgba_lin.ndim != 3 or rgba_lin.shape[2] != 4:
            raise ValueError(f"BoundedGather expects RGBA32F shape (H, W, 4), got {rgba_lin.shape}")
        h, w, _ = rgba_lin.shape
        if h == 0 or w == 0:
            return np.empty((h, w) if channel is not None else (h, w, 4), dtype=np.float32)

        x_arr = np.broadcast_to(np.asarray(x, dtype=np.float32), (h, w))
        y_arr = np.broadcast_to(np.asarray(y, dtype=np.float32), (h, w))

        max_x = float(max(0, w - 1))
        max_y = float(max(0, h - 1))
        x_clamped = np.clip(
            np.nan_to_num(x_arr, nan=0.0, posinf=max_x, neginf=0.0),
            np.float32(0.0),
            np.float32(max_x),
        )
        y_clamped = np.clip(
            np.nan_to_num(y_arr, nan=0.0, posinf=max_y, neginf=0.0),
            np.float32(0.0),
            np.float32(max_y),
        )

        x0 = np.floor(x_clamped).astype(np.intp)
        y0 = np.floor(y_clamped).astype(np.intp)
        x1 = np.minimum(x0 + 1, w - 1)
        y1 = np.minimum(y0 + 1, h - 1)

        wx = (x_clamped - x0.astype(np.float32)).astype(np.float32, copy=False)
        wy = (y_clamped - y0.astype(np.float32)).astype(np.float32, copy=False)
        wx0 = np.float32(1.0) - wx
        wy0 = np.float32(1.0) - wy

        if channel is not None:
            plane = rgba_lin[..., int(channel)]
            v00 = plane[y0, x0]
            v10 = plane[y0, x1]
            v01 = plane[y1, x0]
            v11 = plane[y1, x1]
            out = (v00 * wx0 + v10 * wx) * wy0 + (v01 * wx0 + v11 * wx) * wy
        else:
            v00 = rgba_lin[y0, x0]
            v10 = rgba_lin[y0, x1]
            v01 = rgba_lin[y1, x0]
            v11 = rgba_lin[y1, x1]
            wx_ = wx[..., None]
            wx0_ = wx0[..., None]
            wy_ = wy[..., None]
            wy0_ = wy0[..., None]
            out = (v00 * wx0_ + v10 * wx_) * wy0_ + (v01 * wx0_ + v11 * wx_) * wy_

        return np.nan_to_num(out.astype(np.float32, copy=False), nan=0.0, posinf=1.0, neginf=0.0)


def sample_bilinear(
    rgba_lin: np.ndarray,
    x: Union[np.ndarray, float],
    y: Union[np.ndarray, float],
    channel: Optional[int] = None,
) -> np.ndarray:
    """Functional entry point for BoundedGather bilinear sampling."""
    return BoundedGather.sample(rgba_lin, x, y, channel=channel)


# ---------------------------------------------------------------------------
# AST -> KINE-FX-IR v4.0 Bytecode Compiler (Zero eval/exec)
# ---------------------------------------------------------------------------

def _extract_const_int(node: ast.AST, context: str) -> int:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int):
            raise FxCompileError(f"{context} must be a positive integer constant, got {node.value!r}")
        return int(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        if isinstance(node.operand, ast.Constant) and isinstance(node.operand.value, int) and not isinstance(node.operand.value, bool):
            val = int(node.operand.value)
            return -val if isinstance(node.op, ast.USub) else val
    raise FxCompileError(f"{context} must be an integer constant")


def _extract_loop_bound(iter_node: ast.AST) -> int:
    if not isinstance(iter_node, ast.Call):
        raise FxCompileError("Bounded for loop must iterate over range(N)")
    if not isinstance(iter_node.func, ast.Name) or iter_node.func.id != "range":
        raise FxCompileError("Bounded for loop must iterate over range(N)")
    if iter_node.keywords or len(iter_node.args) != 1:
        raise FxCompileError("Bounded for loop range() requires exactly 1 integer constant argument")
    n = _extract_const_int(iter_node.args[0], "Loop bound N")
    if n < 1 or n > MAX_LOOP_ITERS:
        raise FxCompileError(f"Loop bound N={n} outside allowed range [1, {MAX_LOOP_ITERS}]")
    return n


def compile_fx_expr(expr: str) -> FxProgram:
    """Compile an FX expression or bounded-loop FX script into KINE-FX-IR v4.0 bytecode.

    Supports:
    - Single expressions (including `sum_loop(N, body_expr)` and `sample_bilinear(x, y[, ch])`).
    - Multi-statement FX scripts with local assignments, augmented assignments, bounded
      `for i in range(N):` loops (`1 <= N <= 16`, nesting depth <= 1), and final
      expression or `return` statement.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise FxCompileError("Empty FX expression")

    src = textwrap.dedent(expr).strip()
    is_expr_mode = False
    try:
        tree: ast.AST = ast.parse(src, mode="eval")
        is_expr_mode = True
    except SyntaxError:
        try:
            tree = ast.parse(src, mode="exec")
        except SyntaxError as exc:
            raise FxCompileError(f"Syntax error in fx.expr: {exc}") from exc

    instrs: List[FxInstruction] = []
    local_vars: Dict[str, int] = {}
    loop_vars: List[str] = []
    current_loop_depth = 0
    max_loop_depth = 0
    current_mult = 1
    static_unrolled_ops = 0
    has_gather = False
    sum_loop_counter = 0

    def add_instr(op: str, arg: object = None, *, count_op: bool = True) -> None:
        nonlocal static_unrolled_ops
        if count_op:
            static_unrolled_ops += current_mult
            if static_unrolled_ops > MAX_OPS:
                raise FxCompileError(
                    f"fx.expr exceeds hard static unrolled op budget ({static_unrolled_ops} > {MAX_OPS} ops)"
                )
        instrs.append(FxInstruction(op, arg))

    def emit_expr(node: ast.AST) -> None:
        nonlocal current_loop_depth, max_loop_depth, current_mult, has_gather, sum_loop_counter

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FxCompileError(f"Non-numeric constant disallowed: {node.value!r}")
            fval = float(node.value)
            if not math.isfinite(fval):
                raise FxCompileError(f"Non-finite constant disallowed: {node.value!r}")
            add_instr("CONST", fval)

        elif isinstance(node, ast.Name):
            name = node.id
            if name in loop_vars:
                add_instr("LOAD_LOOP", name)
            elif name in local_vars:
                add_instr("LOAD_LOCAL", name)
            elif name in _ALLOWED_VARS:
                add_instr("LOAD", name)
            else:
                raise FxCompileError(
                    f"Unknown variable '{name}'; allowed: {sorted(_ALLOWED_VARS)}"
                )

        elif isinstance(node, ast.UnaryOp):
            emit_expr(node.operand)
            if isinstance(node.op, ast.USub):
                add_instr("NEG")
            elif isinstance(node.op, ast.UAdd):
                pass
            else:
                raise FxCompileError(f"Unsupported unary op: {type(node.op).__name__}")

        elif isinstance(node, ast.BinOp):
            emit_expr(node.left)
            emit_expr(node.right)
            if isinstance(node.op, ast.Add):
                add_instr("ADD")
            elif isinstance(node.op, ast.Sub):
                add_instr("SUB")
            elif isinstance(node.op, ast.Mult):
                add_instr("MUL")
            elif isinstance(node.op, ast.Div):
                add_instr("DIV")
            elif isinstance(node.op, ast.Pow):
                add_instr("POW")
            else:
                raise FxCompileError(f"Unsupported binary op: {type(node.op).__name__}")

        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                fname = type(node.func).__name__
                raise FxCompileError(f"Disallowed callable target: {fname}")
            fname = node.func.id
            if node.keywords:
                raise FxCompileError("Keyword arguments disallowed in fx.expr")

            if fname == "sample_bilinear":
                if len(node.args) not in (2, 3):
                    raise FxCompileError(
                        f"sample_bilinear expects 2 or 3 arguments (x, y[, channel]), got {len(node.args)}"
                    )
                emit_expr(node.args[0])
                emit_expr(node.args[1])
                channel: Optional[int] = None
                if len(node.args) == 3:
                    channel = _extract_const_int(node.args[2], "sample_bilinear channel")
                    if channel < 0 or channel > 3:
                        raise FxCompileError(
                            f"sample_bilinear channel must be in [0, 3], got {channel}"
                        )
                has_gather = True
                add_instr("SAMPLE_BILINEAR", channel)

            elif fname == "sum_loop":
                if len(node.args) != 2:
                    raise FxCompileError("sum_loop expects 2 arguments: sum_loop(N, body_expr)")
                if current_loop_depth >= MAX_LOOP_DEPTH:
                    raise FxCompileError(
                        f"Loop nesting depth exceeds limit (max {MAX_LOOP_DEPTH})"
                    )
                n = _extract_const_int(node.args[0], "sum_loop count N")
                if n < 1 or n > MAX_LOOP_ITERS:
                    raise FxCompileError(
                        f"sum_loop count N={n} outside allowed range [1, {MAX_LOOP_ITERS}]"
                    )
                acc_name = f"__sum_acc_{sum_loop_counter}"
                sum_loop_counter += 1
                local_vars[acc_name] = len(local_vars)

                # Initialize accumulator = 0.0
                add_instr("CONST", 0.0)
                add_instr("STORE_LOCAL", acc_name)

                # Emit bounded loop bytecode
                loop_var = "i"
                add_instr("LOOP_BEGIN", (loop_var, n), count_op=False)
                body_start = len(instrs)

                current_loop_depth += 1
                max_loop_depth = max(max_loop_depth, current_loop_depth)
                prev_mult = current_mult
                current_mult *= n
                loop_vars.append(loop_var)
                try:
                    add_instr("LOAD_LOCAL", acc_name)
                    emit_expr(node.args[1])
                    add_instr("ADD")
                    add_instr("STORE_LOCAL", acc_name)
                finally:
                    loop_vars.pop()
                    current_mult = prev_mult
                    current_loop_depth -= 1

                add_instr("LOOP_END", (loop_var, body_start), count_op=False)
                add_instr("LOAD_LOCAL", acc_name)

            elif fname in _SAFE_FUNCS:
                expected_argc = _FUNC_ARITY[fname]
                if len(node.args) != expected_argc:
                    raise FxCompileError(
                        f"Function '{fname}' expects {expected_argc} arguments, got {len(node.args)}"
                    )
                for a in node.args:
                    emit_expr(a)
                add_instr("CALL", (fname, len(node.args)))
            else:
                raise FxCompileError(
                    f"Function '{fname}' not in KINE-FX-IR whitelist"
                )
        else:
            raise FxCompileError(f"Disallowed AST construct in fx.expr: {type(node).__name__}")

    def emit_stmts(stmts: Sequence[ast.stmt], *, allow_return: bool) -> Optional[str]:
        """Compile a sequence of statements. Returns last assigned local name if no value pushed."""
        nonlocal current_loop_depth, max_loop_depth, current_mult
        last_assigned: Optional[str] = None
        pushed_result = False

        for idx, stmt in enumerate(stmts):
            is_last = idx == len(stmts) - 1
            if isinstance(stmt, ast.Assign):
                if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
                    raise FxCompileError("Only simple single-variable assignments are allowed")
                target = stmt.targets[0].id
                if target in _ALLOWED_VARS or target in loop_vars:
                    raise FxCompileError(f"Cannot assign to read-only or loop variable '{target}'")
                emit_expr(stmt.value)
                if target not in local_vars:
                    local_vars[target] = len(local_vars)
                add_instr("STORE_LOCAL", target)
                last_assigned = target

            elif isinstance(stmt, ast.AugAssign):
                if not isinstance(stmt.target, ast.Name):
                    raise FxCompileError("Only simple variable augmented assignments are allowed")
                target = stmt.target.id
                if target not in local_vars:
                    raise FxCompileError(
                        f"Variable '{target}' must be initialized before augmented assignment"
                    )
                if target in _ALLOWED_VARS or target in loop_vars:
                    raise FxCompileError(f"Cannot mutate read-only or loop variable '{target}'")
                add_instr("LOAD_LOCAL", target)
                emit_expr(stmt.value)
                if isinstance(stmt.op, ast.Add):
                    add_instr("ADD")
                elif isinstance(stmt.op, ast.Sub):
                    add_instr("SUB")
                elif isinstance(stmt.op, ast.Mult):
                    add_instr("MUL")
                elif isinstance(stmt.op, ast.Div):
                    add_instr("DIV")
                else:
                    raise FxCompileError(f"Unsupported augmented op: {type(stmt.op).__name__}")
                add_instr("STORE_LOCAL", target)
                last_assigned = target

            elif isinstance(stmt, ast.For):
                if current_loop_depth >= MAX_LOOP_DEPTH:
                    raise FxCompileError(
                        f"Loop nesting depth exceeds limit (max {MAX_LOOP_DEPTH})"
                    )
                if stmt.orelse:
                    raise FxCompileError("for-else clauses are disallowed in KINE-FX-IR")
                if not isinstance(stmt.target, ast.Name):
                    raise FxCompileError("Loop target must be a single variable name")
                lvar = stmt.target.id
                if lvar in _ALLOWED_VARS or lvar in local_vars or lvar in loop_vars:
                    raise FxCompileError(f"Loop variable '{lvar}' shadows an existing variable")
                n = _extract_loop_bound(stmt.iter)
                if not stmt.body:
                    raise FxCompileError("Empty loop body disallowed")

                add_instr("LOOP_BEGIN", (lvar, n), count_op=False)
                body_start = len(instrs)

                current_loop_depth += 1
                max_loop_depth = max(max_loop_depth, current_loop_depth)
                prev_mult = current_mult
                current_mult *= n
                loop_vars.append(lvar)
                try:
                    inner_assigned = emit_stmts(stmt.body, allow_return=False)
                    if inner_assigned is not None:
                        last_assigned = inner_assigned
                finally:
                    loop_vars.pop()
                    current_mult = prev_mult
                    current_loop_depth -= 1

                add_instr("LOOP_END", (lvar, body_start), count_op=False)

            elif isinstance(stmt, ast.Return):
                if not allow_return or not is_last or stmt.value is None:
                    raise FxCompileError("return is only allowed as the final statement with a value")
                emit_expr(stmt.value)
                pushed_result = True

            elif isinstance(stmt, ast.Expr):
                if not allow_return or not is_last:
                    raise FxCompileError("Bare expression statements are only allowed as the final result")
                emit_expr(stmt.value)
                pushed_result = True

            else:
                raise FxCompileError(f"Disallowed statement in FX script: {type(stmt).__name__}")

        if allow_return and not pushed_result:
            if "out" in local_vars:
                add_instr("LOAD_LOCAL", "out")
            elif last_assigned is not None:
                add_instr("LOAD_LOCAL", last_assigned)
            else:
                raise FxCompileError("FX script produces no output value")

        return last_assigned

    if is_expr_mode:
        assert isinstance(tree, ast.Expression)
        emit_expr(tree.body)
    else:
        assert isinstance(tree, ast.Module)
        if not tree.body:
            raise FxCompileError("Empty FX script")
        emit_stmts(tree.body, allow_return=True)

    # Verify stack depth & live plane cap (<= MAX_LIVE_PLANES = 12 inside 32 KB L1D)
    depth = 0
    max_depth = 0
    for ins in instrs:
        if ins.op in ("CONST", "LOAD", "LOAD_LOCAL", "LOAD_LOOP"):
            depth += 1
        elif ins.op == "STORE_LOCAL":
            depth -= 1
        elif ins.op in ("ADD", "SUB", "MUL", "DIV", "POW"):
            depth -= 1
        elif ins.op == "SAMPLE_BILINEAR":
            # Pops x, y (2), pushes sampled plane (1) -> net -1
            depth -= 1
        elif ins.op == "CALL":
            _, argc = ins.arg  # type: ignore[misc]
            depth = depth - argc + 1
        elif ins.op in ("NEG", "LOOP_BEGIN", "LOOP_END"):
            pass
        if depth < 0:
            raise FxCompileError("Internal stack underflow in FX bytecode")
        max_depth = max(max_depth, depth)

    max_live_planes = max_depth + len(local_vars)
    if max_live_planes > MAX_LIVE_PLANES:
        raise FxCompileError(
            f"fx.expr exceeds L1D register cap ({max_live_planes} > {MAX_LIVE_PLANES} live planes)"
        )

    return FxProgram(
        instructions=instrs,
        op_count=static_unrolled_ops,
        max_stack_depth=max_depth,
        max_live_planes=max_live_planes,
        loop_depth=max_loop_depth,
        has_gather=has_gather,
        locals_count=len(local_vars),
    )


# ---------------------------------------------------------------------------
# 3-Tier Static ROI Interval Analyzer
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _AffineInterval:
    """Abstract value representing either:
    - base=None: bounded scalar/offset interval [lo, hi]
    - base='px' or 'py': coordinate plane plus bounded offset interval [lo, hi]
    - base='TOP': dynamic/unbounded value
    """

    base: Optional[str]
    lo: float = 0.0
    hi: float = 0.0


_TOP = _AffineInterval("TOP", -math.inf, math.inf)


def _ai_const(val: float) -> _AffineInterval:
    return _AffineInterval(None, val, val)


def _ai_join(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a == b:
        return a
    if a.base == b.base and a.base != "TOP":
        return _AffineInterval(a.base, min(a.lo, b.lo), max(a.hi, b.hi))
    return _TOP


def _ai_neg(a: _AffineInterval) -> _AffineInterval:
    if a.base is None:
        return _AffineInterval(None, -a.hi, -a.lo)
    return _TOP


def _ai_add(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a.base is None and b.base is None:
        return _AffineInterval(None, a.lo + b.lo, a.hi + b.hi)
    if a.base in ("px", "py") and b.base is None:
        return _AffineInterval(a.base, a.lo + b.lo, a.hi + b.hi)
    if a.base is None and b.base in ("px", "py"):
        return _AffineInterval(b.base, a.lo + b.lo, a.hi + b.hi)
    return _TOP


def _ai_sub(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a.base is None and b.base is None:
        return _AffineInterval(None, a.lo - b.hi, a.hi - b.lo)
    if a.base in ("px", "py") and b.base is None:
        return _AffineInterval(a.base, a.lo - b.hi, a.hi - b.lo)
    return _TOP


def _ai_mul(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a.base is None and b.base is None:
        prods = (a.lo * b.lo, a.lo * b.hi, a.hi * b.lo, a.hi * b.hi)
        return _AffineInterval(None, min(prods), max(prods))
    if a.base in ("px", "py") and b.base is None and b.lo == 1.0 and b.hi == 1.0:
        return a
    if b.base in ("px", "py") and a.base is None and a.lo == 1.0 and a.hi == 1.0:
        return b
    return _TOP


def _ai_div(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a.base is None and b.base is None:
        if b.lo > 1e-6 or b.hi < -1e-6:
            quots = (a.lo / b.lo, a.lo / b.hi, a.hi / b.lo, a.hi / b.hi)
            return _AffineInterval(None, min(quots), max(quots))
        return _TOP
    if a.base in ("px", "py") and b.base is None and b.lo == 1.0 and b.hi == 1.0:
        return a
    return _TOP


def _ai_pow(a: _AffineInterval, b: _AffineInterval) -> _AffineInterval:
    if a.base is None and b.base is None and b.lo == b.hi:
        exp = max(-8.0, min(8.0, b.lo))
        lo = max(0.0, a.lo)
        hi = max(0.0, a.hi)
        if exp < 0.0 and lo <= 0.0:
            return _TOP
        v1 = math.pow(lo, exp) if lo > 0.0 or exp >= 0.0 else 0.0
        v2 = math.pow(hi, exp) if hi > 0.0 or exp >= 0.0 else 0.0
        return _AffineInterval(None, min(v1, v2), max(v1, v2))
    return _TOP


def _ai_call(fname: str, args: Sequence[_AffineInterval]) -> _AffineInterval:
    if fname in ("sin", "cos"):
        return _AffineInterval(None, -1.0, 1.0)
    if fname in ("fract", "smoothstep"):
        return _AffineInterval(None, 0.0, 1.0)
    if fname == "abs":
        x = args[0]
        if x.base is None:
            lo = 0.0 if x.lo <= 0.0 <= x.hi else min(abs(x.lo), abs(x.hi))
            hi = max(abs(x.lo), abs(x.hi))
            return _AffineInterval(None, lo, hi)
        return _TOP
    if fname == "sqrt":
        x = args[0]
        if x.base is None:
            return _AffineInterval(None, math.sqrt(max(0.0, x.lo)), math.sqrt(max(0.0, x.hi)))
        return _TOP
    if fname == "exp":
        x = args[0]
        if x.base is None:
            return _AffineInterval(
                None,
                math.exp(max(-20.0, min(20.0, x.lo))),
                math.exp(max(-20.0, min(20.0, x.hi))),
            )
        return _TOP
    if fname == "floor":
        x = args[0]
        if x.base is None:
            return _AffineInterval(None, float(math.floor(x.lo)), float(math.floor(x.hi)))
        return _TOP
    if fname == "min":
        a, b = args
        if a.base is None and b.base is None:
            return _AffineInterval(None, min(a.lo, b.lo), min(a.hi, b.hi))
        return _TOP
    if fname == "max":
        a, b = args
        if a.base is None and b.base is None:
            return _AffineInterval(None, max(a.lo, b.lo), max(a.hi, b.hi))
        return _TOP
    if fname == "clamp":
        x, lo_a, hi_a = args
        if lo_a.base is None and hi_a.base is None and lo_a.lo <= hi_a.hi:
            if x.base is None:
                return _AffineInterval(
                    None,
                    max(lo_a.lo, min(hi_a.hi, x.lo)),
                    max(lo_a.lo, min(hi_a.hi, x.hi)),
                )
            return _AffineInterval(None, lo_a.lo, hi_a.hi)
        return _TOP
    if fname == "mix":
        a, b, t = args
        return _ai_add(a, _ai_mul(_ai_sub(b, a), t))
    return _TOP


def analyze_fx_roi(program: FxProgram) -> FXROISpec:
    """Statically inspect compiled KINE-FX-IR bytecode and classify ROI tier.

    Returns `FXROISpec(tier, pad_x, pad_y, requires_l2_barrier)`:
    - `LOCAL_POINT`: no `sample_bilinear` instruction present.
    - `LOCAL_BOUNDED`: all `sample_bilinear(x, y)` coordinates are statically bounded
      affine offsets from `(px, py)` within `<= 32 px` in both axes.
    - `GLOBAL_READ`: any `sample_bilinear` depends on dynamic/unbounded coordinates or
      exceeds the 32 px local halo cap (`requires_l2_barrier=True`).
    """
    instrs = program.instructions
    if not any(ins.op == "SAMPLE_BILINEAR" for ins in instrs):
        return FXROISpec(tier="LOCAL_POINT", pad_x=0, pad_y=0, requires_l2_barrier=False)

    max_pad_x = 0
    max_pad_y = 0
    is_global = False

    local_env: Dict[str, _AffineInterval] = {}
    loop_env: Dict[str, _AffineInterval] = {}
    stack: List[_AffineInterval] = []

    def exec_range(start: int, end: int) -> None:
        nonlocal max_pad_x, max_pad_y, is_global
        ip = start
        while ip < end:
            ins = instrs[ip]
            op = ins.op
            if op == "CONST":
                stack.append(_ai_const(float(ins.arg)))  # type: ignore[arg-type]
            elif op == "LOAD":
                var = str(ins.arg)
                if var == "px":
                    stack.append(_AffineInterval("px", 0.0, 0.0))
                elif var == "py":
                    stack.append(_AffineInterval("py", 0.0, 0.0))
                elif var == "pi":
                    stack.append(_ai_const(math.pi))
                elif var in ("u", "v"):
                    stack.append(_AffineInterval(None, 0.0, 1.0))
                else:
                    stack.append(_TOP)
            elif op == "LOAD_LOCAL":
                stack.append(local_env.get(str(ins.arg), _TOP))
            elif op == "LOAD_LOOP":
                stack.append(loop_env.get(str(ins.arg), _TOP))
            elif op == "STORE_LOCAL":
                val = stack.pop()
                local_env[str(ins.arg)] = val
            elif op == "NEG":
                stack.append(_ai_neg(stack.pop()))
            elif op == "ADD":
                b = stack.pop()
                a = stack.pop()
                stack.append(_ai_add(a, b))
            elif op == "SUB":
                b = stack.pop()
                a = stack.pop()
                stack.append(_ai_sub(a, b))
            elif op == "MUL":
                b = stack.pop()
                a = stack.pop()
                stack.append(_ai_mul(a, b))
            elif op == "DIV":
                b = stack.pop()
                a = stack.pop()
                stack.append(_ai_div(a, b))
            elif op == "POW":
                b = stack.pop()
                a = stack.pop()
                stack.append(_ai_pow(a, b))
            elif op == "CALL":
                fname, argc = ins.arg  # type: ignore[misc]
                args = [stack.pop() for _ in range(argc)][::-1]
                stack.append(_ai_call(fname, args))
            elif op == "SAMPLE_BILINEAR":
                y_ai = stack.pop()
                x_ai = stack.pop()
                if (
                    x_ai.base == "px"
                    and y_ai.base == "py"
                    and math.isfinite(x_ai.lo)
                    and math.isfinite(x_ai.hi)
                    and math.isfinite(y_ai.lo)
                    and math.isfinite(y_ai.hi)
                ):
                    px_pad = max(int(math.ceil(abs(x_ai.lo))), int(math.ceil(abs(x_ai.hi))))
                    py_pad = max(int(math.ceil(abs(y_ai.lo))), int(math.ceil(abs(y_ai.hi))))
                    if px_pad > LOCAL_BOUNDED_MAX_PAD or py_pad > LOCAL_BOUNDED_MAX_PAD:
                        is_global = True
                    else:
                        max_pad_x = max(max_pad_x, px_pad)
                        max_pad_y = max(max_pad_y, py_pad)
                else:
                    is_global = True
                # Result of sampling pixel data is dynamic color data
                stack.append(_TOP)
            elif op == "LOOP_BEGIN":
                lvar, count = ins.arg  # type: ignore[misc]
                # Find matching LOOP_END
                end_ip = ip + 1
                while end_ip < end and instrs[end_ip].op != "LOOP_END":
                    end_ip += 1
                loop_env[lvar] = _AffineInterval(None, 0.0, float(count - 1))
                # Two-pass abstract evaluation to capture loop-carried mutations soundly
                pre_env = dict(local_env)
                exec_range(ip + 1, end_ip)
                changed = False
                for k, v in list(local_env.items()):
                    if k in pre_env and pre_env[k] != v:
                        # Loop-carried accumulator/state -> widen to TOP
                        local_env[k] = _TOP
                        changed = True
                if changed:
                    exec_range(ip + 1, end_ip)
                loop_env.pop(lvar, None)
                ip = end_ip + 1
                continue
            ip += 1

    exec_range(0, len(instrs))

    if is_global:
        return FXROISpec(tier="GLOBAL_READ", pad_x=0, pad_y=0, requires_l2_barrier=True)
    return FXROISpec(
        tier="LOCAL_BOUNDED",
        pad_x=max_pad_x,
        pad_y=max_pad_y,
        requires_l2_barrier=False,
    )


# ---------------------------------------------------------------------------
# Vectorized Float32 Packet Bytecode VM Execution
# ---------------------------------------------------------------------------

def _align_pair(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    na = np.ndim(a)
    nb = np.ndim(b)
    if na == 2 and nb == 3:
        return a[..., None], b
    if na == 3 and nb == 2:
        return a, b[..., None]
    return a, b


def _align_many(args: List[np.ndarray]) -> List[np.ndarray]:
    if any(np.ndim(a) == 3 for a in args):
        return [a[..., None] if np.ndim(a) == 2 else a for a in args]
    return args


def run_fx_program(
    prog: FxProgram,
    rgba_lin: np.ndarray,
    t: float = 0.0,
    params: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
) -> np.ndarray:
    """Execute compiled KINE-FX-IR v4.0 packet bytecode over an RGBA32F buffer.

    Returns a deterministic, NaN/Inf-sanitized float32 array of shape `(H, W)` for
    scalar/single-channel expressions or `(H, W, 4)` when 4-channel `sample_bilinear(x, y)`
    is used.
    """
    rgba = np.nan_to_num(
        np.asarray(rgba_lin, dtype=np.float32), nan=0.0, posinf=1.0, neginf=0.0
    )
    h, w, _ = rgba.shape
    u = np.broadcast_to(np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :], (h, w))
    v = np.broadcast_to(np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None], (h, w))
    px = np.broadcast_to(np.arange(w, dtype=np.float32)[None, :], (h, w))
    py = np.broadcast_to(np.arange(h, dtype=np.float32)[:, None], (h, w))

    env: Dict[str, np.ndarray] = {
        "u": u,
        "v": v,
        "px": px,
        "py": py,
        "w": np.float32(w),
        "h": np.float32(h),
        "t": np.float32(t),
        "r": rgba[..., 0],
        "g": rgba[..., 1],
        "b": rgba[..., 2],
        "a": rgba[..., 3],
        "p0": np.float32(params[0]),
        "p1": np.float32(params[1]),
        "p2": np.float32(params[2]),
        "p3": np.float32(params[3]),
        "pi": np.float32(math.pi),
    }

    locals_env: Dict[str, np.ndarray] = {}
    loop_counters: Dict[str, Tuple[int, int]] = {}
    stack: List[np.ndarray] = []

    instrs = prog.instructions
    n_instrs = len(instrs)
    ip = 0

    while ip < n_instrs:
        ins = instrs[ip]
        op = ins.op

        if op == "CONST":
            stack.append(np.float32(ins.arg))
        elif op == "LOAD":
            stack.append(env[str(ins.arg)])
        elif op == "LOAD_LOCAL":
            stack.append(locals_env[str(ins.arg)])
        elif op == "LOAD_LOOP":
            cur, _ = loop_counters[str(ins.arg)]
            stack.append(np.float32(cur))
        elif op == "STORE_LOCAL":
            locals_env[str(ins.arg)] = stack.pop()
        elif op == "NEG":
            stack.append(-stack.pop())
        elif op == "ADD":
            b = stack.pop()
            a = stack.pop()
            a, b = _align_pair(a, b)
            stack.append(a + b)
        elif op == "SUB":
            b = stack.pop()
            a = stack.pop()
            a, b = _align_pair(a, b)
            stack.append(a - b)
        elif op == "MUL":
            b = stack.pop()
            a = stack.pop()
            a, b = _align_pair(a, b)
            stack.append(a * b)
        elif op == "DIV":
            b = stack.pop()
            a = stack.pop()
            a, b = _align_pair(a, b)
            safe_b = np.where(np.abs(b) > 1e-6, b, np.float32(1e-6))
            stack.append(a / safe_b)
        elif op == "POW":
            b = stack.pop()
            a = stack.pop()
            a, b = _align_pair(a, b)
            base = np.maximum(np.float32(0.0), a)
            exp = np.clip(b, np.float32(-8.0), np.float32(8.0))
            safe_base = np.where((base == 0.0) & (exp < 0.0), np.float32(1e-6), base)
            stack.append(np.power(safe_base, exp, dtype=np.float32))
        elif op == "CALL":
            fname, argc = ins.arg  # type: ignore[misc]
            args = [stack.pop() for _ in range(argc)][::-1]
            args = _align_many(args)
            stack.append(_SAFE_FUNCS[fname](*args))
        elif op == "SAMPLE_BILINEAR":
            y_coord = stack.pop()
            x_coord = stack.pop()
            ch = ins.arg  # Optional[int]
            stack.append(BoundedGather.sample(rgba, x_coord, y_coord, channel=ch))  # type: ignore[arg-type]
        elif op == "LOOP_BEGIN":
            lvar, count = ins.arg  # type: ignore[misc]
            loop_counters[lvar] = (0, int(count))
        elif op == "LOOP_END":
            lvar, body_start = ins.arg  # type: ignore[misc]
            cur, count = loop_counters[lvar]
            nxt = cur + 1
            if nxt < count:
                loop_counters[lvar] = (nxt, count)
                ip = int(body_start)
                continue
            loop_counters.pop(lvar, None)

        ip += 1

    res = stack[-1]
    if np.ndim(res) == 0:
        val = float(res)
        if not math.isfinite(val):
            val = 1.0 if (math.isinf(val) and val > 0) else 0.0
        return np.full((h, w), val, dtype=np.float32)
    return np.nan_to_num(res.astype(np.float32, copy=False), nan=0.0, posinf=1.0, neginf=0.0)


eval_fx_program = run_fx_program


# ---------------------------------------------------------------------------
# Built-in Linear-Light SIMD Post-FX Primitives (fx.*)
# ---------------------------------------------------------------------------

def energy_aware_blur_radius(sigma: float, l_max: float = 1.0) -> int:
    """Agent 3/12 invariant: R_eff = sigma * sqrt(2 * ln(L_max / 1e-4)) to prevent HDR tile seams."""
    if sigma <= 0.0:
        return 0
    ratio = max(1.1, float(l_max) / 1e-4)
    return int(math.ceil(sigma * math.sqrt(2.0 * math.log(ratio))))


def apply_fx_blur(rgba_lin: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.05:
        return rgba_lin
    out = np.empty_like(rgba_lin)
    for c in range(4):
        out[..., c] = gaussian_filter(rgba_lin[..., c], sigma=float(sigma), mode="nearest")
    return out


def apply_fx_glow(rgba_lin: np.ndarray, threshold: float = 0.65, sigma: float = 12.0, intensity: float = 0.75) -> np.ndarray:
    """Linear-light HDR bloom/glow (never washes out like sRGB blur)."""
    lum = 0.2126 * rgba_lin[..., 0] + 0.7152 * rgba_lin[..., 1] + 0.0722 * rgba_lin[..., 2]
    mask = np.clip((lum - threshold) / max(1e-4, 1.0 - threshold), 0.0, 10.0)
    bright = rgba_lin.copy()
    bright[..., :3] *= mask[..., None]
    blurred = apply_fx_blur(bright, sigma=sigma)
    out = rgba_lin.copy()
    out[..., :3] = out[..., :3] + blurred[..., :3] * float(intensity)
    return out


def apply_fx_vignette(rgba_lin: np.ndarray, strength: float = 0.35, radius: float = 0.75) -> np.ndarray:
    h, w, _ = rgba_lin.shape
    from .rasterizer import _C_LIB
    if _C_LIB is not None and hasattr(_C_LIB, "kine_fx_grade_vignette_f32"):
        out = np.ascontiguousarray(rgba_lin, dtype=np.float32).copy()
        _C_LIB.kine_fx_grade_vignette_f32(
            out.ctypes.data, w, h,
            1.0, 1.0, 1.0,
            float(strength), float(radius * 0.5), float(max(1e-4, radius * 0.95)),
        )
        return out
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    d = np.sqrt(xx * xx + yy * yy)
    vig = 1.0 - float(strength) * _smoothstep(np.float32(radius * 0.5), np.float32(radius * 1.45), d)
    out = rgba_lin.copy()
    out[..., :3] *= vig[..., None]
    return out


def apply_fx_chroma_aberration(rgba_lin: np.ndarray, shift_px: float = 3.0) -> np.ndarray:
    s = int(round(shift_px))
    if s == 0:
        return rgba_lin
    out = rgba_lin.copy()
    out[..., 0] = np.roll(rgba_lin[..., 0], s, axis=1)
    out[..., 2] = np.roll(rgba_lin[..., 2], -s, axis=1)
    return out


def apply_fx_grade_oklch(
    rgba_lin: np.ndarray,
    exposure: float = 1.0,
    contrast: float = 1.0,
    sat: float = 1.0,
    saturation: Optional[float] = None,
    hue_shift_deg: float = 0.0,
) -> np.ndarray:
    """Perceptual OkLCh color grading in vectorized linear space."""
    eff_sat = float(saturation) if saturation is not None else float(sat)
    exp_val = float(exposure)
    con_val = float(contrast)
    hue_val = float(hue_shift_deg)

    from .rasterizer import _C_LIB
    if _C_LIB is not None and hasattr(_C_LIB, "kine_fx_grade_oklch_f32") and rgba_lin.ndim == 3 and rgba_lin.shape[2] == 4:
        h, w, _ = rgba_lin.shape
        src_c = np.ascontiguousarray(rgba_lin, dtype=np.float32)
        out_c = np.empty_like(src_c)
        _C_LIB.kine_fx_grade_oklch_f32(
            src_c.ctypes.data,
            out_c.ctypes.data,
            w,
            h,
            exp_val,
            con_val,
            eff_sat,
            hue_val,
        )
        return out_c

    rgb = np.nan_to_num(
        rgba_lin[..., :3].astype(np.float32, copy=False),
        nan=0.0,
        posinf=1e4,
        neginf=0.0,
    )
    rgb = np.maximum(np.float32(0.0), rgb * np.float32(exp_val))

    if abs(con_val - 1.0) > 1e-4:
        zero_mask = rgb <= np.float32(0.0)
        safe_ratio = np.maximum(np.float32(1e-7), rgb / np.float32(0.18))
        rgb = np.maximum(np.float32(0.0), np.float32(0.18) * np.power(safe_ratio, np.float32(con_val)))
        rgb = np.where(zero_mask, np.float32(0.0), rgb)
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=1e4, neginf=0.0)

    if abs(eff_sat - 1.0) < 1e-4 and abs(hue_val) < 1e-4:
        out = rgba_lin.copy()
        out[..., :3] = rgb
        return out

    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    l = np.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = np.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = np.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b_ = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s

    rad = math.radians(hue_val)
    ch, sh = math.cos(rad), math.sin(rad)
    a2 = (a * ch - b_ * sh) * eff_sat
    b2 = (a * sh + b_ * ch) * eff_sat
    r2, g2, b2_out = oklab_to_linear_rgb_vec(L, a2, b2)
    out = rgba_lin.copy()
    out[..., 0] = np.nan_to_num(np.maximum(0.0, r2), nan=0.0, posinf=1e4, neginf=0.0)
    out[..., 1] = np.nan_to_num(np.maximum(0.0, g2), nan=0.0, posinf=1e4, neginf=0.0)
    out[..., 2] = np.nan_to_num(np.maximum(0.0, b2_out), nan=0.0, posinf=1e4, neginf=0.0)
    return out


# =========================================================================
# KINE v8.0 Native Mograph Production FX (Alight Motion Forensics Suite)
# =========================================================================

def _safe_rgba_f32(rgba_lin: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgba_lin, dtype=np.float32)
    return np.nan_to_num(arr, nan=0.0, posinf=1e4, neginf=0.0)


def apply_fx_exposure_flash(
    rgba_lin: np.ndarray,
    exposure_ev: float = 0.0,
    shoulder: float = 1.0,
) -> np.ndarray:
    """Linear-light EV exposure flash bridge (e.g. 0 -> +2.0 EV -> 0 across cuts).

    Scales linear RGB by 2^(clamped_ev) with smooth filmic highlight compression
    above `shoulder` so bright flashes bloom gracefully without harsh digital clipping.
    """
    src = _safe_rgba_f32(rgba_lin)
    ev = float(exposure_ev) if math.isfinite(float(exposure_ev)) else 0.0
    ev = max(-8.0, min(8.0, ev))
    if abs(ev) < 1e-5:
        return src.copy()
    gain = float(2.0 ** ev)
    out = src.copy()
    rgb = np.maximum(0.0, src[..., :3] * gain)
    sh = max(0.1, float(shoulder))
    if ev > 0.0:
        # Smooth shoulder rolloff for values > sh: sh + (x - sh) / (1 + (x - sh))
        over = np.maximum(0.0, rgb - sh)
        rgb = np.where(rgb > sh, sh + over / (1.0 + 0.35 * over), rgb)
    out[..., :3] = np.nan_to_num(rgb, nan=0.0, posinf=1e4, neginf=0.0)
    return out


def apply_fx_softglow(
    rgba_lin: np.ndarray,
    threshold: float = 0.55,
    sigma: float = 16.0,
    intensity: float = 0.65,
    tint: Tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> np.ndarray:
    """Beat-stepped linear-light Soft Glow (AM `softglow` equivalent) with optional RGB tint."""
    src = _safe_rgba_f32(rgba_lin)
    inten = float(intensity) if math.isfinite(float(intensity)) else 0.0
    sig = float(sigma) if math.isfinite(float(sigma)) else 0.0
    if inten <= 1e-5 or sig <= 0.05:
        return src.copy()
    thr = max(0.0, min(0.99, float(threshold)))
    lum = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    # Smooth knee around threshold for silky softglow
    knee = np.clip((lum - thr) / max(1e-4, 1.0 - thr), 0.0, 10.0)
    mask = knee * knee / (1.0 + knee)
    bright = src.copy()
    bright[..., 0] *= mask * float(tint[0])
    bright[..., 1] *= mask * float(tint[1])
    bright[..., 2] *= mask * float(tint[2])
    blurred = apply_fx_blur(bright, sigma=min(sig, 128.0))
    out = src.copy()
    out[..., :3] = np.maximum(0.0, out[..., :3] + blurred[..., :3] * inten)
    return out


def _bilinear_warp_rgba(src: np.ndarray, map_x: np.ndarray, map_y: np.ndarray, valid_mask: Optional[np.ndarray] = None) -> np.ndarray:
    """Vectorized bilinear RGBA32F sampler with zero out-of-bounds crash or NaN."""
    h, w, c = src.shape
    if h == 0 or w == 0:
        return src.copy()
    mx = np.nan_to_num(map_x.astype(np.float32), nan=-10.0, posinf=-10.0, neginf=-10.0)
    my = np.nan_to_num(map_y.astype(np.float32), nan=-10.0, posinf=-10.0, neginf=-10.0)
    in_bounds = (mx >= 0.0) & (mx <= float(w - 1)) & (my >= 0.0) & (my <= float(h - 1))
    if valid_mask is not None:
        in_bounds = in_bounds & valid_mask

    x0 = np.clip(np.floor(mx).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(my).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(mx - x0, 0.0, 1.0)[..., None]
    fy = np.clip(my - y0, 0.0, 1.0)[..., None]

    v00 = src[y0, x0]
    v10 = src[y0, x1]
    v01 = src[y1, x0]
    v11 = src[y1, x1]
    top = v00 * (1.0 - fx) + v10 * fx
    bot = v01 * (1.0 - fx) + v11 * fx
    res = top * (1.0 - fy) + bot * fy
    res = np.where(in_bounds[..., None], res, np.float32(0.0))
    return np.nan_to_num(res, nan=0.0, posinf=1e4, neginf=0.0)


def apply_fx_directional_motion_blur(
    rgba_lin: np.ndarray,
    vx_px: float = 0.0,
    vy_px: float = 0.0,
    tune: float = 1.0,
    samples: int = 9,
) -> np.ndarray:
    """Analytical directional shutter motion blur (`motionblur4` with animatable `tune`).

    Integrates symmetric shutter window [-0.5*tune*v .. +0.5*tune*v] with N odd samples.
    """
    src = _safe_rgba_f32(rgba_lin)
    t_val = float(tune) if math.isfinite(float(tune)) else 0.0
    vx = (float(vx_px) if math.isfinite(float(vx_px)) else 0.0) * max(0.0, min(4.0, t_val))
    vy = (float(vy_px) if math.isfinite(float(vy_px)) else 0.0) * max(0.0, min(4.0, t_val))
    mag = math.hypot(vx, vy)
    if mag < 0.25:
        return src.copy()

    # Clamp maximum blur span to prevent runaway memory/aliasing on extreme velocities
    max_span = max(float(src.shape[0]), float(src.shape[1])) * 0.5
    if mag > max_span:
        scale = max_span / mag
        vx *= scale
        vy *= scale

    n_samp = max(3, min(31, int(samples) | 1))
    h, w, _ = src.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    acc = np.zeros_like(src, dtype=np.float32)
    offsets = np.linspace(-0.5, 0.5, n_samp, dtype=np.float32)
    for frac in offsets:
        sx = np.clip(xx - frac * vx, 0.0, float(w - 1))
        sy = np.clip(yy - frac * vy, 0.0, float(h - 1))
        acc += _bilinear_warp_rgba(src, sx, sy)
    return acc / np.float32(n_samp)


def apply_fx_flip3_perspective(
    rgba_lin: np.ndarray,
    tilt_x_deg: float = 0.0,
    tilt_y_deg: float = 0.0,
    fov_px: float = 1200.0,
) -> np.ndarray:
    """Exact 3D planar homography card tilt (`flip3` equivalent) around layer center.

    Tilts the plane by `tilt_x_deg` (pitch around X) and `tilt_y_deg` (yaw around Y)
    with perspective camera at distance `fov_px`. Clamps angles strictly away from
    singular 90-degree edge-on planes to guarantee finite inverse homography.
    """
    src = _safe_rgba_f32(rgba_lin)
    tx = float(tilt_x_deg) if math.isfinite(float(tilt_x_deg)) else 0.0
    ty = float(tilt_y_deg) if math.isfinite(float(tilt_y_deg)) else 0.0
    if abs(tx) < 1e-4 and abs(ty) < 1e-4:
        return src.copy()
    tx = max(-82.0, min(82.0, tx))
    ty = max(-82.0, min(82.0, ty))
    h, w, _ = src.shape
    f = max(float(max(w, h)) * 0.5, float(fov_px) if math.isfinite(float(fov_px)) else 1200.0)

    rx = math.radians(tx)
    ry = math.radians(ty)
    cx_r, sx_r = math.cos(rx), math.sin(rx)
    cy_r, sy_r = math.cos(ry), math.sin(ry)

    # Rotation matrix R = Ry @ Rx
    R = np.array(
        [
            [cy_r, sy_r * sx_r, sy_r * cx_r],
            [0.0, cx_r, -sx_r],
            [-sy_r, cy_r * sx_r, cy_r * cx_r],
        ],
        dtype=np.float64,
    )
    # Planar homography H maps centered source (u, v, 1) -> centered dest (x, y, w):
    # [X, Y, Z]^T = R * [u, v, 0]^T + [0, 0, f]^T -> x = f*X/Z, y = f*Y/Z
    H = np.array(
        [
            [f * R[0, 0], f * R[0, 1], 0.0],
            [f * R[1, 0], f * R[1, 1], 0.0],
            [R[2, 0], R[2, 1], f],
        ],
        dtype=np.float64,
    )
    det = float(np.linalg.det(H))
    if abs(det) < 1e-9:
        return src.copy()
    H_inv = np.linalg.inv(H)

    cx0, cy0 = (w - 1) * 0.5, (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx = xx - cx0
    dy = yy - cy0
    denom = H_inv[2, 0] * dx + H_inv[2, 1] * dy + H_inv[2, 2]
    valid = np.abs(denom) > 1e-6
    safe_denom = np.where(valid, denom, 1.0)
    su = (H_inv[0, 0] * dx + H_inv[0, 1] * dy + H_inv[0, 2]) / safe_denom + cx0
    sv = (H_inv[1, 0] * dx + H_inv[1, 1] * dy + H_inv[1, 2]) / safe_denom + cy0
    return _bilinear_warp_rgba(src, su, sv, valid_mask=valid)


def apply_fx_skew(
    rgba_lin: np.ndarray,
    skew_x_deg: float = 0.0,
    skew_y_deg: float = 0.0,
) -> np.ndarray:
    """Exact 2D affine shear warp around layer center (`skew` equivalent)."""
    src = _safe_rgba_f32(rgba_lin)
    sx_d = max(-75.0, min(75.0, float(skew_x_deg) if math.isfinite(float(skew_x_deg)) else 0.0))
    sy_d = max(-75.0, min(75.0, float(skew_y_deg) if math.isfinite(float(skew_y_deg)) else 0.0))
    if abs(sx_d) < 1e-4 and abs(sy_d) < 1e-4:
        return src.copy()
    kx = math.tan(math.radians(sx_d))
    ky = math.tan(math.radians(sy_d))
    det = 1.0 - kx * ky
    if abs(det) < 1e-4:
        return src.copy()
    h, w, _ = src.shape
    cx0, cy0 = (w - 1) * 0.5, (h - 1) * 0.5
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    dx = xx - cx0
    dy = yy - cy0
    su = (dx - kx * dy) / det + cx0
    sv = (-ky * dx + dy) / det + cy0
    return _bilinear_warp_rgba(src, su, sv)


def render_procedural_dots_field(
    width: int,
    height: int,
    spacing_px: float = 48.0,
    radius_px: float = 2.5,
    phase_x: float = 0.0,
    phase_y: float = 0.0,
    color_lin: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    opacity: float = 0.35,
) -> np.ndarray:
    """Anti-aliased SDF procedural `dots2` infinite parallax field (zero edge seams)."""
    w = max(1, int(width))
    h = max(1, int(height))
    sp = max(4.0, float(spacing_px))
    rad = max(0.5, min(sp * 0.45, float(radius_px)))
    op = max(0.0, min(1.0, float(opacity)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    gx = ((xx + float(phase_x)) % sp) - 0.5 * sp
    gy = ((yy + float(phase_y)) % sp) - 0.5 * sp
    dist = np.sqrt(gx * gx + gy * gy)
    cov = np.clip((rad + 0.5 - dist), 0.0, 1.0) * np.float32(op)
    out = np.zeros((h, w, 4), dtype=np.float32)
    out[..., 0] = cov * np.float32(color_lin[0])
    out[..., 1] = cov * np.float32(color_lin[1])
    out[..., 2] = cov * np.float32(color_lin[2])
    out[..., 3] = cov
    return out


def render_procedural_grid_field(
    width: int,
    height: int,
    spacing_px: float = 64.0,
    line_w: float = 1.5,
    phase_x: float = 0.0,
    phase_y: float = 0.0,
    color_lin: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    opacity: float = 0.25,
) -> np.ndarray:
    """Anti-aliased SDF procedural `grid2` infinite parallax field (zero edge seams)."""
    w = max(1, int(width))
    h = max(1, int(height))
    sp = max(4.0, float(spacing_px))
    hw = max(0.25, min(sp * 0.4, float(line_w) * 0.5))
    op = max(0.0, min(1.0, float(opacity)))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = np.abs(((xx + float(phase_x)) % sp) - 0.5 * sp)
    dy = np.abs(((yy + float(phase_y)) % sp) - 0.5 * sp)
    d = np.minimum(dx, dy)
    cov = np.clip((hw + 0.5 - d), 0.0, 1.0) * np.float32(op)
    out = np.zeros((h, w, 4), dtype=np.float32)
    out[..., 0] = cov * np.float32(color_lin[0])
    out[..., 1] = cov * np.float32(color_lin[1])
    out[..., 2] = cov * np.float32(color_lin[2])
    out[..., 3] = cov
    return out


def apply_blend_exclude(dst_lin: np.ndarray, src_lin: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """Exact CSS/AM `exclude` (Exclusion) blend mode in premultiplied linear RGBA32F:
    B(Cb, Cs) = Cb + Cs - 2 * Cb * Cs.
    """
    dst = _safe_rgba_f32(dst_lin)
    src = _safe_rgba_f32(src_lin)
    op = max(0.0, min(1.0, float(opacity)))
    as_ = np.clip(src[..., 3:4] * np.float32(op), 0.0, 1.0)
    ab = np.clip(dst[..., 3:4], 0.0, 1.0)
    cs = np.where(as_ > 1e-6, src[..., :3] * np.float32(op) / np.maximum(as_, 1e-6), 0.0)
    cb = np.where(ab > 1e-6, dst[..., :3] / np.maximum(ab, 1e-6), 0.0)
    blended = np.clip(cb + cs - 2.0 * cb * cs, 0.0, 1e4)
    out_a = as_ + ab * (1.0 - as_)
    out_rgb = as_ * (1.0 - ab) * cs + ab * (1.0 - as_) * cb + as_ * ab * blended
    out = np.empty_like(dst)
    out[..., :3] = out_rgb
    out[..., 3:4] = out_a
    return out


def apply_blend_mask(dst_lin: np.ndarray, mask_lin: np.ndarray, invert: bool = False) -> np.ndarray:
    """Alpha/luma reveal mask compositing (AM `embedScene` + `blending="mask"`)."""
    dst = _safe_rgba_f32(dst_lin)
    msk = _safe_rgba_f32(mask_lin)
    m = np.clip(msk[..., 3:4], 0.0, 1.0)
    if invert:
        m = 1.0 - m
    return dst * m
