"""
KINE Engine v10.1.0 — Zero-Dependency TypeScript Mode Bridge (`kine/ts_bridge.py`)
=================================================================================
Allows writing KINE motion graphics scenes in TypeScript (.ts) using `ts_sdk/kine_sdk.ts`
and executing/compiling them transparently into canonical KINE-SSA (.kine) DSL via Node.js
(compatible with Node 16/18/20/22+ with ZERO npm install or external tsc/tsx dependencies).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


TS_EXTENSIONS = {".ts", ".mts", ".cts"}
JS_EXTENSIONS = {".js", ".mjs", ".cjs"}
NODE_SCRIPT_EXTENSIONS = TS_EXTENSIONS | JS_EXTENSIONS
SDK_IMPORT_ALIASES = {
    "kine_sdk",
    "./kine_sdk",
    "../ts_sdk/kine_sdk",
    "./ts_sdk/kine_sdk",
    "@kine/sdk",
    "kine",
    "kine/sdk",
}


class KineTypeScriptError(RuntimeError):
    """Raised when TypeScript transpilation, Node execution, or KINE DSL validation fails."""


def get_sdk_ts_path() -> Path:
    """Locate the bundled `ts_sdk/kine_sdk.ts` file relative to the `kine` package."""
    pkg_root = Path(__file__).resolve().parent.parent
    candidate = pkg_root / "ts_sdk" / "kine_sdk.ts"
    if candidate.exists():
        return candidate
    raise KineTypeScriptError(f"Bundled KINE TypeScript SDK not found at {candidate}")


# ---------------------------------------------------------------------------
# Lexer-Aware Zero-Dependency TypeScript-to-CommonJS Transpiler
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"""
    (?P<BLOCK_COMMENT>/\*[\s\S]*?\*/)
    |(?P<LINE_COMMENT>//[^\n]*)
    |(?P<TEMPLATE>`(?:\\.|[^`\\])*`)
    |(?P<DSTRING>"(?:\\.|[^"\\])*")
    |(?P<SSTRING>'(?:\\.|[^'\\])*')
    |(?P<REGEX>/(?![/*])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n])+/[gimsuy]*)
    |(?P<NUMBER>\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)
    |(?P<IDENT>[A-Za-z_$][A-Za-z0-9_$]*)
    |(?P<OP>===|!==|==|!=|<=|>=|=>|\.\.\.|\?\?|\?\.|&&|\|\||[+\-*/%&|^~!<>=?:;,.\(\)\{\}\[\]])
    |(?P<NEWLINE>\r?\n)
    |(?P<WS>[ \t]+)
    |(?P<OTHER>.)
    """,
    re.VERBOSE,
)

# Operators/keywords after which `/` starts a regex literal rather than division
_REGEX_PREV_KEYWORDS = {
    "return", "case", "throw", "in", "of", "typeof", "void", "delete", "new", "yield", "await",
}
_REGEX_PREV_OPS = {
    "(", "[", "{", ",", ";", ":", "=", "==", "===", "!=", "!==", "&&", "||", "??",
    "!", "?", "+", "-", "*", "%", "&", "|", "^", "~", "<", ">", "<=", ">=", "=>",
}


def _tokenize_ts(src: str) -> List[Tuple[str, str]]:
    """Tokenize TypeScript source preserving strings, comments, regexes, and whitespace."""
    tokens: List[Tuple[str, str]] = []
    pos = 0
    n = len(src)
    last_sig: Optional[Tuple[str, str]] = None

    while pos < n:
        ch = src[pos]
        # Disambiguate `/` (regex vs division)
        if ch == "/" and (pos + 1 < n and src[pos + 1] not in ("/", "*")):
            allow_regex = (
                last_sig is None
                or (last_sig[0] == "IDENT" and last_sig[1] in _REGEX_PREV_KEYWORDS)
                or (last_sig[0] == "OP" and last_sig[1] in _REGEX_PREV_OPS)
            )
            if not allow_regex:
                tokens.append(("OP", "/"))
                last_sig = ("OP", "/")
                pos += 1
                continue

        m = _TOKEN_RE.match(src, pos)
        if not m:
            tokens.append(("OTHER", src[pos]))
            pos += 1
            continue
        kind = m.lastgroup or "OTHER"
        text = m.group(0)
        tokens.append((kind, text))
        if kind not in ("WS", "NEWLINE", "LINE_COMMENT", "BLOCK_COMMENT"):
            last_sig = (kind, text)
        pos = m.end()
    return tokens


def _next_sig(tokens: List[Tuple[str, str]], i: int) -> int:
    n = len(tokens)
    while i < n and tokens[i][0] in ("WS", "NEWLINE", "LINE_COMMENT", "BLOCK_COMMENT"):
        i += 1
    return i


def _prev_sig(tokens: List[Tuple[str, str]], i: int) -> int:
    while i >= 0 and tokens[i][0] in ("WS", "NEWLINE", "LINE_COMMENT", "BLOCK_COMMENT"):
        i -= 1
    return i


def _skip_balanced(tokens: List[Tuple[str, str]], i: int, open_ch: str, close_ch: str) -> int:
    """Starting at `open_ch`, return index immediately after matching `close_ch`."""
    depth = 0
    n = len(tokens)
    while i < n:
        if tokens[i][0] == "OP":
            if tokens[i][1] == open_ch:
                depth += 1
            elif tokens[i][1] == close_ch:
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    return n


def _skip_type_expr(tokens: List[Tuple[str, str]], i: int, stop_ops: set) -> int:
    """Advance past a TypeScript type expression until one of `stop_ops` at depth 0."""
    n = len(tokens)
    p_depth = 0
    b_depth = 0
    c_depth = 0
    a_depth = 0
    while i < n:
        k, v = tokens[i]
        if k == "OP":
            if p_depth == 0 and b_depth == 0 and c_depth == 0 and a_depth == 0 and v in stop_ops:
                return i
            if v == "(":
                p_depth += 1
            elif v == ")":
                if p_depth == 0:
                    return i
                p_depth -= 1
            elif v == "[":
                b_depth += 1
            elif v == "]":
                if b_depth == 0:
                    return i
                b_depth -= 1
            elif v == "{":
                c_depth += 1
            elif v == "}":
                if c_depth == 0:
                    return i
                c_depth -= 1
            elif v == "<":
                a_depth += 1
            elif v == ">":
                if a_depth > 0:
                    a_depth -= 1
        elif k == "NEWLINE" and "\n" in stop_ops and p_depth == 0 and b_depth == 0 and c_depth == 0 and a_depth == 0:
            return i
        i += 1
    return n



def _skip_return_type(tokens: List[Tuple[str, str]], i: int) -> int:
    """Skip a function/method return type (including object types like `{ a: T }`) up to body `{`."""
    n = len(tokens)
    while i < n:
        j = _skip_type_expr(tokens, i, {"{", ";", "\n"})
        if j < n and tokens[j] == ("OP", "{"):
            after_blk = _skip_balanced(tokens, j, "{", "}")
            nxt = _next_sig(tokens, after_blk)
            # If another `{` or type combinator follows, this `{...}` was an object type literal, not the body
            if nxt < n and tokens[nxt] in (("OP", "{"), ("OP", "|"), ("OP", "&"), ("OP", "[")):
                i = nxt
                if tokens[nxt] == ("OP", "{"):
                    return nxt
                continue
            return j
        return j
    return n

def _strip_param_list(tokens: List[Tuple[str, str]], open_idx: int) -> Tuple[str, int]:
    """Strip TypeScript annotations and parameter modifiers inside `(...)`."""
    end_idx = _skip_balanced(tokens, open_idx, "(", ")")
    inner = tokens[open_idx + 1 : end_idx - 1]
    out: List[str] = ["("]
    j = 0
    m = len(inner)
    while j < m:
        k, v = inner[j]
        # Strip access modifiers inside constructor params (public/private/protected/readonly)
        if k == "IDENT" and v in ("public", "private", "protected", "readonly"):
            nxt = _next_sig(inner, j + 1)
            if nxt < m and inner[nxt][0] == "IDENT":
                j += 1
                continue
        # Optional parameter `?` before `:` or `,` or end
        if k == "OP" and v == "?":
            nxt = _next_sig(inner, j + 1)
            if nxt >= m or (inner[nxt][0] == "OP" and inner[nxt][1] in (":", ",", "=")):
                j += 1
                continue
        # Parameter type annotation `: Type`
        if k == "OP" and v == ":":
            j = _skip_type_expr(inner, j + 1, {",", "="})
            continue
        # Nested arrow / default value containing `as Type`
        if k == "IDENT" and v == "as":
            j = _skip_type_expr(inner, j + 1, {",", "=", ")", "}", "]"})
            continue
        out.append(v)
        j += 1
    out.append(")")
    return "".join(out), end_idx


def strip_typescript_types(source: str, sdk_js_path: Optional[Path] = None) -> str:
    """
    Transpile KINE TypeScript (.ts) source into executable CommonJS JavaScript
    compatible with Node.js 16/18/20/22+ with zero external npm dependencies.
    """
    tokens = _tokenize_ts(source)
    n = len(tokens)
    out: List[str] = []
    exported_names: List[str] = []
    i = 0
    brace_depth = 0
    class_depths: List[int] = []

    while i < n:
        k, v = tokens[i]

        # Track brace depth for class body detection
        if k == "OP" and v == "{":
            brace_depth += 1
            out.append(v)
            i += 1
            continue
        if k == "OP" and v == "}":
            brace_depth = max(0, brace_depth - 1)
            if class_depths and brace_depth < class_depths[-1]:
                class_depths.pop()
            out.append(v)
            i += 1
            continue

        # 1. Strip `import ... from "..."` -> CommonJS require(...)
        if k == "IDENT" and v == "import" and brace_depth == 0:
            nxt = _next_sig(tokens, i + 1)
            # `import type ...;` -> strip entirely
            if nxt < n and tokens[nxt] == ("IDENT", "type"):
                while i < n and not (tokens[i] == ("OP", ";") or tokens[i][0] == "NEWLINE"):
                    i += 1
                if i < n and tokens[i] == ("OP", ";"):
                    i += 1
                continue

            # Collect full (possibly multi-line) import statement up to `;` or newline outside `{...}`
            stmt_start = i
            j = i + 1
            imp_brace = 0
            while j < n:
                tk, tv = tokens[j]
                if tk == "OP" and tv == "{":
                    imp_brace += 1
                elif tk == "OP" and tv == "}":
                    imp_brace = max(0, imp_brace - 1)
                elif imp_brace == 0 and (tokens[j] == ("OP", ";") or (tk == "NEWLINE" and "from" in "".join(t[1] for t in tokens[stmt_start:j]))):
                    break
                j += 1
            stmt = "".join(t[1] for t in tokens[stmt_start:j]).strip()
            if j < n and tokens[j] == ("OP", ";"):
                j += 1

            m_imp = re.match(r'^import\s+(.+?)\s+from\s+["\']([^"\']+)["\']$', stmt, re.DOTALL)
            if m_imp:
                binding = m_imp.group(1).strip()
                mod_spec = m_imp.group(2).strip()
                if sdk_js_path is not None and (
                    mod_spec in SDK_IMPORT_ALIASES or mod_spec.endswith("kine_sdk") or mod_spec.endswith("kine_sdk.ts")
                ):
                    req_target = json.dumps(str(sdk_js_path))
                else:
                    req_target = json.dumps(mod_spec)

                # Handle `* as X`, `{ a, b as c }`, or default import
                if binding.startswith("* as "):
                    alias = binding[5:].strip()
                    out.append(f"const {alias} = require({req_target});")
                elif binding.startswith("{") and binding.endswith("}"):
                    inner_b = binding[1:-1]
                    # Convert `a as b` -> `a: b` and drop `type X`
                    parts = []
                    for p in inner_b.split(","):
                        p = p.strip()
                        if not p or p.startswith("type "):
                            continue
                        p = re.sub(r"\s+as\s+", ": ", p)
                        parts.append(p)
                    out.append(f"const {{ {', '.join(parts)} }} = require({req_target});")
                else:
                    out.append(f"const _imp_{stmt_start} = require({req_target}); const {binding} = _imp_{stmt_start}.default || _imp_{stmt_start};")
                i = j
                continue

        # 2. Strip `export` keyword & record exported symbol
        if k == "IDENT" and v == "export" and brace_depth == 0:
            nxt = _next_sig(tokens, i + 1)
            if nxt < n:
                nk, nv = tokens[nxt]
                if nk == "IDENT" and nv == "default":
                    out.append("module.exports.default = ")
                    i = nxt + 1
                    continue
                if nk == "IDENT" and nv in ("type", "interface"):
                    i = nxt
                    continue
                if nk == "IDENT" and nv in ("const", "let", "var", "function", "class", "async"):
                    # Peek exported identifier name
                    name_idx = _next_sig(tokens, nxt + 1)
                    if nv == "async" and name_idx < n and tokens[name_idx] == ("IDENT", "function"):
                        name_idx = _next_sig(tokens, name_idx + 1)
                    if name_idx < n and tokens[name_idx][0] == "IDENT":
                        exported_names.append(tokens[name_idx][1])
                    i = nxt
                    continue

        # 3. Strip `interface Name ... { ... }`
        if k == "IDENT" and v == "interface" and brace_depth == 0:
            j = i + 1
            while j < n and tokens[j] != ("OP", "{"):
                j += 1
            if j < n:
                i = _skip_balanced(tokens, j, "{", "}")
                continue

        # 4. Strip `type Name = ...;`
        if k == "IDENT" and v == "type" and brace_depth == 0:
            nxt = _next_sig(tokens, i + 1)
            if nxt < n and tokens[nxt][0] == "IDENT":
                eq_scan = _next_sig(tokens, nxt + 1)
                if eq_scan < n and tokens[eq_scan][0] == "OP" and tokens[eq_scan][1] in ("=", "<"):
                    j = _skip_type_expr(tokens, eq_scan, {";"})
                    if j < n and tokens[j] == ("OP", ";"):
                        j += 1
                    i = j
                    continue

        # 5. Track `class Name {`
        if k == "IDENT" and v == "class":
            out.append(v)
            j = i + 1
            while j < n and tokens[j] != ("OP", "{"):
                if tokens[j] == ("IDENT", "implements"):
                    j = _skip_type_expr(tokens, j + 1, {"{"})
                    continue
                out.append(tokens[j][1])
                j += 1
            if j < n and tokens[j] == ("OP", "{"):
                brace_depth += 1
                class_depths.append(brace_depth)
                out.append("{")
                i = j + 1
                continue

        # 6. Strip class modifiers & typed fields inside class body
        if class_depths and brace_depth == class_depths[-1]:
            if k == "IDENT" and v in ("public", "private", "protected", "readonly"):
                nxt = _next_sig(tokens, i + 1)
                if nxt < n and tokens[nxt][0] == "IDENT":
                    i = nxt
                    continue
            # Class field: `ident?: Type = val;` or `ident: Type;`
            if k == "IDENT" and v not in ("constructor", "get", "set", "static", "async", "return", "if", "for", "while"):
                prev = _prev_sig(tokens, i - 1)
                if prev < 0 or tokens[prev][1] in ("{", ";", "}") or tokens[prev][1] in ("public", "private", "protected", "readonly", "static"):
                    nxt = _next_sig(tokens, i + 1)
                    if nxt < n and tokens[nxt] == ("OP", "?") and _next_sig(tokens, nxt + 1) < n and tokens[_next_sig(tokens, nxt + 1)] == ("OP", ":"):
                        nxt = _next_sig(tokens, nxt + 1)
                    if nxt < n and tokens[nxt] == ("OP", ":"):
                        after_type = _skip_type_expr(tokens, nxt + 1, {"=", ";", "\n"})
                        if after_type < n and tokens[after_type] == ("OP", "="):
                            out.append(v)
                            out.append(" ")
                            i = after_type
                            continue
                        else:
                            # Uninitialized typed field declaration -> omit
                            i = after_type + (1 if after_type < n and tokens[after_type] == ("OP", ";") else 0)
                            continue

        # 7. Strip variable declaration type annotations: `const x: Type = ...`
        if k == "IDENT" and v in ("const", "let", "var"):
            out.append(v)
            i += 1
            # Copy whitespace + identifier
            while i < n and tokens[i][0] in ("WS", "NEWLINE"):
                out.append(tokens[i][1])
                i += 1
            if i < n and tokens[i][0] == "IDENT":
                out.append(tokens[i][1])
                i += 1
                nxt = _next_sig(tokens, i)
                if nxt < n and tokens[nxt] == ("OP", ":"):
                    i = _skip_type_expr(tokens, nxt + 1, {"=", ";", "\n", "in", "of"})
                    out.append(" ")
            continue

        # 8. Strip function / method / constructor parameter & return types
        if k == "IDENT" and v in ("function", "constructor"):
            out.append(v)
            i += 1
            while i < n and tokens[i][0] in ("WS", "NEWLINE"):
                out.append(tokens[i][1])
                i += 1
            if i < n and tokens[i][0] == "IDENT":
                out.append(tokens[i][1])
                i += 1
            nxt = _next_sig(tokens, i)
            if nxt < n and tokens[nxt] == ("OP", "<"):
                nxt = _next_sig(tokens, _skip_balanced(tokens, nxt, "<", ">"))
            if nxt < n and tokens[nxt] == ("OP", "("):
                params_js, after_p = _strip_param_list(tokens, nxt)
                out.append(params_js)
                nxt2 = _next_sig(tokens, after_p)
                if nxt2 < n and tokens[nxt2] == ("OP", ":"):
                    after_ret = _skip_return_type(tokens, nxt2 + 1)
                    out.append(" ")
                    i = after_ret
                else:
                    i = after_p
                continue

        # Class or object-literal shorthand method: `methodName(...) : RetType {`
        if brace_depth > 0 and k == "IDENT" and v not in ("if", "for", "while", "switch", "catch", "with", "return", "throw", "typeof", "delete", "void", "new", "await", "yield"):
            prev = _prev_sig(tokens, i - 1)
            valid_method_start = (
                prev < 0
                or tokens[prev] in (("OP", "{"), ("OP", ";"), ("OP", ","), ("OP", "}"))
                or (tokens[prev][0] == "IDENT" and tokens[prev][1] in ("async", "static", "get", "set", "public", "private", "protected", "readonly"))
            )
            nxt = _next_sig(tokens, i + 1)
            if valid_method_start and nxt < n and tokens[nxt] == ("OP", "<"):
                nxt = _next_sig(tokens, _skip_balanced(tokens, nxt, "<", ">"))
            if valid_method_start and nxt < n and tokens[nxt] == ("OP", "("):
                params_js, after_p = _strip_param_list(tokens, nxt)
                nxt2 = _next_sig(tokens, after_p)
                if nxt2 < n and tokens[nxt2] == ("OP", ":"):
                    after_ret = _skip_return_type(tokens, nxt2 + 1)
                    if after_ret < n and tokens[after_ret] == ("OP", "{"):
                        out.append(v)
                        out.append(params_js)
                        out.append(" ")
                        i = after_ret
                        continue
                elif nxt2 < n and tokens[nxt2] == ("OP", "{"):
                    out.append(v)
                    out.append(params_js)
                    out.append(" ")
                    i = nxt2
                    continue

        # 9. Arrow functions with typed params / return types: `(a: number): string =>`
        if k == "OP" and v == "(":
            end_p = _skip_balanced(tokens, i, "(", ")")
            nxt = _next_sig(tokens, end_p)
            is_arrow = False
            after_ret = end_p
            if nxt < n and tokens[nxt] == ("OP", "=>"):
                is_arrow = True
                after_ret = nxt
            elif nxt < n and tokens[nxt] == ("OP", ":"):
                cand = _skip_type_expr(tokens, nxt + 1, {"=>", ";", "\n", ")", "}", ","})
                if cand < n and tokens[cand] == ("OP", "=>"):
                    is_arrow = True
                    after_ret = cand
            if is_arrow:
                params_js, _ = _strip_param_list(tokens, i)
                out.append(params_js)
                out.append(" ")
                i = after_ret
                continue

        # 10. Strip `as Type` / `as const` assertions
        if k == "IDENT" and v == "as":
            prev = _prev_sig(tokens, i - 1)
            if prev >= 0 and (tokens[prev][0] in ("IDENT", "NUMBER", "DSTRING", "SSTRING", "TEMPLATE") or tokens[prev][1] in (")", "]", "}")):
                i = _skip_type_expr(tokens, i + 1, {",", ";", ")", "}", "]", "\n"})
                continue

        out.append(v)
        i += 1

    if exported_names:
        out.append("\n")
        seen = set()
        for name in exported_names:
            if name not in seen:
                seen.add(name)
                out.append(f"module.exports.{name} = {name};\n")

    return "".join(out)


def _ensure_node_available() -> str:
    node_bin = shutil.which("node")
    if not node_bin:
        raise KineTypeScriptError(
            "Node.js (`node`) was not found on PATH. Install Node.js (v16+) to use KINE TypeScript Mode (-typescript)."
        )
    return node_bin


def transpile_ts_to_kine(ts_path: Path, timeout_sec: float = 30.0) -> str:
    """
    Execute a KINE TypeScript scene file (.ts) in Node.js via the zero-dependency
    type-stripper bridge and return validated canonical KINE-SSA (.kine) source.
    """
    ts_path = Path(ts_path).resolve()
    if not ts_path.exists():
        raise KineTypeScriptError(f"TypeScript scene file not found: {ts_path}")

    node_bin = _ensure_node_available()
    sdk_ts = get_sdk_ts_path()
    sdk_js_code = strip_typescript_types(sdk_ts.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix="kine_ts_") as tmpdir:
        tmp = Path(tmpdir)
        sdk_js_path = tmp / "kine_sdk.js"
        sdk_js_path.write_text(sdk_js_code, encoding="utf-8")

        user_ts_src = ts_path.read_text(encoding="utf-8")
        user_js_code = strip_typescript_types(user_ts_src, sdk_js_path=sdk_js_path)
        # Also resolve CommonJS require("kine_sdk" | "./kine_sdk" | "@kine/sdk" | "kine")
        def _rewrite_cjs_req(m):
            spec = m.group(2).strip()
            if spec in SDK_IMPORT_ALIASES or spec.endswith("kine_sdk") or spec.endswith("kine_sdk.ts") or spec.endswith("kine_sdk.js"):
                return f"require({json.dumps(str(sdk_js_path))})"
            return m.group(0)
        user_js_code = re.sub(r'require\(\s*(["\'])([^"\']+)\1\s*\)', _rewrite_cjs_req, user_js_code)
        user_js_path = tmp / f"{ts_path.stem}.js"
        user_js_path.write_text(user_js_code, encoding="utf-8")

        runner_js = tmp / "_kine_runner.js"
        runner_js.write_text(
            f"""
const mod = require({json.dumps(str(user_js_path))});
const target = (mod && mod.default) ? mod.default : mod;
let kineText = "";
if (typeof target === "string") {{
  kineText = target;
}} else if (target && typeof target.toKine === "function") {{
  kineText = target.toKine();
}} else if (typeof target === "function") {{
  const res = target();
  kineText = (res && typeof res.toKine === "function") ? res.toKine() : String(res);
}} else {{
  throw new Error("KINE TS file must `export default scene` (KineScene instance or .kine string).");
}}
process.stdout.write(JSON.stringify({{ kine: kineText }}));
""",
            encoding="utf-8",
        )

        proc = subprocess.run(
            [node_bin, str(runner_js)],
            cwd=str(ts_path.parent),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0:
            raise KineTypeScriptError(
                f"Failed executing KINE TypeScript scene {ts_path.name}:\n{proc.stderr.strip() or proc.stdout.strip()}"
            )

        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise KineTypeScriptError(
                f"Invalid JSON output from KINE TypeScript runner (avoid console.log to stdout; use console.error): {exc}\nRaw stdout: {proc.stdout[:400]}"
            ) from exc

        kine_src = str(payload.get("kine", ""))
        if not kine_src.strip():
            raise KineTypeScriptError(f"KINE TypeScript scene {ts_path.name} emitted empty .kine source.")

        # Strict numeric hygiene check on emitted DSL
        for bad_tok in ("NaN", "Infinity", "-Infinity", "=undefined"):
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(bad_tok)}(?![A-Za-z0-9_])", kine_src):
                raise KineTypeScriptError(
                    f"Emitted .kine DSL from {ts_path.name} contains illegal token `{bad_tok}`."
                )

        return kine_src


transpile_js_to_kine = transpile_ts_to_kine


def load_kine_source(path: Path) -> str:
    """
    Unified multi-language loader for all KINE CLI commands:
    - `.ts` / `.mts` / `.cts` -> TypeScript Mode (-typescript) via Node.js bridge
    - `.js` / `.mjs` / `.cjs` -> JavaScript Mode (-javascript) via Node.js bridge
    - `.py`                   -> Python Mode (-python) natively in-process
    - `.kine` (default)       -> reads canonical KINE-SSA DSL verbatim
    """
    p = Path(path)
    ext = p.suffix.lower()
    if ext in NODE_SCRIPT_EXTENSIONS:
        return transpile_ts_to_kine(p)
    if ext == ".py":
        from .py_bridge import transpile_py_to_kine
        return transpile_py_to_kine(p)
    return p.read_text(encoding="utf-8")
