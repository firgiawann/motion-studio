"""KINE v8.0 User-Authorized Feature Deactivation (`kine/deactive.py`).

Allows users to explicitly deactivate heavy or strict audit subsystems via
prompt flags (e.g. `-deactive verify, hunter` or `-deactive all`), which the
AI records inside the `.kine` script as an auditable directive:

    !deactive verify, hunter reason="User prompt: -deactive verify, hunter"

When present in a `.kine` script (or passed via `--deactive` / `-deactive` on
the CLI), KINE Engine genuinely short-circuits the deactivated subsystems at
both the CLI and Python API layers — returning `status: "DEACTIVATED"`,
exit code `0`, `0` warnings/errors, and `0` generated PNG strips.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

CANONICAL_DEACTIVE_MODULES: Tuple[str, ...] = (
    "verify",
    "hunter",
    "inspect",
    "gate",
    "kinematics",
    "contact-sheet",
    "preview-render",
)

_MODULE_ALIASES: Dict[str, str] = {
    # verify / QA warnings
    "verify": "verify",
    "qa": "verify",
    "warning": "verify",
    "warnings": "verify",
    "peringatan": "verify",
    "lint": "verify",
    # visual hunter & ref radar
    "hunter": "hunter",
    "hunt": "hunter",
    "visual_hunter": "hunter",
    "visual-hunter": "hunter",
    "visualhunter": "hunter",
    "hunt-ref": "hunter",
    "hunt_ref": "hunter",
    "radar": "hunter",
    # scene inspector
    "inspect": "inspect",
    "inspector": "inspect",
    "scene_inspector": "inspect",
    "scene-inspector": "inspect",
    # reference diff gate
    "gate": "gate",
    "diff_gate": "gate",
    "diff-gate": "gate",
    "audit-diff": "gate",
    "audit_diff": "gate",
    # kinematics tracker
    "kinematics": "kinematics",
    "track-kinematics": "kinematics",
    "track_kinematics": "kinematics",
    "tracker": "kinematics",
    # contact sheet preview
    "contact-sheet": "contact-sheet",
    "contact_sheet": "contact-sheet",
    # windowed 30fps preview render
    "preview-render": "preview-render",
    "preview_render": "preview-render",
    "slice": "preview-render",
    "contactsheet": "contact-sheet",
    "preview": "contact-sheet",
    # wildcard
    "all": "all",
    "audit": "all",
    "audits": "all",
    "semua": "all",
}


def normalize_deactive_targets(raw_targets: Iterable[str] | str) -> List[str]:
    """Normalize comma/space-separated module names and aliases into canonical targets."""
    if isinstance(raw_targets, str):
        items = [raw_targets]
    else:
        items = list(raw_targets)

    tokens: List[str] = []
    for item in items:
        if item is None:
            continue
        for part in re.split(r"[\s,;+]+", str(item).strip()):
            tok = part.strip().lower()
            if tok:
                tokens.append(tok)

    if not tokens:
        raise ValueError(
            "Empty !deactive target list. Valid modules: "
            + ", ".join(CANONICAL_DEACTIVE_MODULES)
            + ", all"
        )

    out: List[str] = []
    unknown: List[str] = []
    for tok in tokens:
        mapped = _MODULE_ALIASES.get(tok)
        if mapped is None:
            unknown.append(tok)
            continue
        if mapped == "all":
            for m in CANONICAL_DEACTIVE_MODULES:
                if m not in out:
                    out.append(m)
        elif mapped not in out:
            out.append(mapped)

    if unknown:
        raise ValueError(
            f"Unknown !deactive target(s): {', '.join(unknown)}. Valid modules: "
            + ", ".join(CANONICAL_DEACTIVE_MODULES)
            + ", all"
        )
    return out


def parse_deactive_prompt_flag(prompt_text: str) -> Optional[Dict[str, Any]]:
    """Extract a user prompt flag such as `-deactive verify, hunter` or `--deactive all`."""
    if not prompt_text:
        return None
    m = re.search(
        r"(?:^|\s)(?:-{1,2}deactiv(?:e|ate))\s+([A-Za-z0-9_,\-\+\s]+?)(?=\s*(?:\n|$|\.(?:\s|$)|--[a-zA-Z]))",
        prompt_text,
        flags=re.IGNORECASE,
    )
    if not m:
        return None
    raw_chunk = m.group(1).strip()
    # Keep only valid target tokens (stop at first non-module word if user continued sentence)
    valid_tokens: List[str] = []
    for part in re.split(r"[\s,;+]+", raw_chunk):
        tok = part.strip().lower().rstrip(".,;:")
        if not tok:
            continue
        if tok in _MODULE_ALIASES:
            valid_tokens.append(tok)
        else:
            break
    if not valid_tokens:
        return None
    modules = normalize_deactive_targets(valid_tokens)
    return {
        "modules": modules,
        "raw_flag": f"-deactive {', '.join(valid_tokens)}",
        "directive": format_deactive_directive(
            modules, reason=f"User prompt: -deactive {', '.join(valid_tokens)}"
        ),
        "authorized_by": "user",
    }


def format_deactive_directive(
    modules: Iterable[str] | str,
    reason: str = "User authorized via -deactive prompt flag",
) -> str:
    """Format a canonical `.kine` `!deactive` directive line."""
    norm = normalize_deactive_targets(modules)
    clean_reason = str(reason or "User authorized via -deactive prompt flag").replace('"', "'")
    return f'!deactive {", ".join(norm)} reason="{clean_reason}"'


def parse_deactive_directives_from_source(script_text: str) -> List[Dict[str, Any]]:
    """Fast zero-compile scan of `!deactive` / `!deactivate` lines in raw `.kine` text."""
    entries: List[Dict[str, Any]] = []
    if not script_text:
        return entries

    for line_no, raw_line in enumerate(script_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        # Strip inline // comments outside quotes
        in_quote = False
        cut_idx = -1
        for i in range(len(line) - 1):
            if line[i] == '"':
                in_quote = not in_quote
            elif not in_quote and line[i : i + 2] == "//":
                cut_idx = i
                break
        if cut_idx >= 0:
            line = line[:cut_idx].strip()

        if not (line.startswith("!deactive ") or line.startswith("!deactivate ")):
            continue

        body = line.split(None, 1)[1].strip()
        reason = ""
        authorized_by = "user"

        # Extract key="value" or key=value kwargs from the tail
        m_reason = re.search(r'reason="([^"]*)"', body)
        if m_reason:
            reason = m_reason.group(1).strip()
            body = (body[: m_reason.start()] + " " + body[m_reason.end() :]).strip()
        else:
            m_reason_bare = re.search(r"reason=(\S+)", body)
            if m_reason_bare:
                reason = m_reason_bare.group(1).strip()
                body = (body[: m_reason_bare.start()] + " " + body[m_reason_bare.end() :]).strip()

        m_auth = re.search(r'authorized_by="([^"]*)"', body)
        if m_auth:
            authorized_by = m_auth.group(1).strip() or "user"
            body = (body[: m_auth.start()] + " " + body[m_auth.end() :]).strip()
        else:
            m_auth_bare = re.search(r"authorized_by=(\S+)", body)
            if m_auth_bare:
                authorized_by = m_auth_bare.group(1).strip() or "user"
                body = (body[: m_auth_bare.start()] + " " + body[m_auth_bare.end() :]).strip()

        modules = normalize_deactive_targets(body)
        entries.append(
            {
                "modules": modules,
                "reason": reason or "User authorized via !deactive directive",
                "authorized_by": authorized_by,
                "line_no": line_no,
                "source": "script_directive",
            }
        )
    return entries


def is_module_deactivated(
    module: str,
    *,
    prog: Any = None,
    script_text: Optional[str] = None,
    script_path: Optional[str | Path] = None,
    cli_deactive: Optional[str | Sequence[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Check whether `module` is deactivated by CLI flag or `.kine` `!deactive` directive.

    Returns `None` if active, or an auditable metadata dictionary if deactivated.
    """
    target = _MODULE_ALIASES.get(str(module).strip().lower(), str(module).strip().lower())
    all_deactivated: List[str] = []
    reasons: List[str] = []
    sources: List[str] = []
    authorized_by = "user"
    matched = False

    # 1. CLI flag (--deactive / -deactive)
    if cli_deactive:
        cli_mods = normalize_deactive_targets(cli_deactive)
        for m in cli_mods:
            if m not in all_deactivated:
                all_deactivated.append(m)
        if target in cli_mods:
            matched = True
            sources.append("cli_flag")
            reasons.append(f"CLI --deactive {','.join(cli_mods)}")

    # 2. Parsed KineProgram directives
    if prog is not None and getattr(prog, "deactivations", None):
        for entry in prog.deactivations:
            mods = list(entry.get("modules", []))
            for m in mods:
                if m not in all_deactivated:
                    all_deactivated.append(m)
            if target in mods:
                matched = True
                sources.append("script_directive")
                if entry.get("reason"):
                    reasons.append(str(entry["reason"]))
                if entry.get("authorized_by"):
                    authorized_by = str(entry["authorized_by"])

    # 3. Raw script_text or script_path (zero-compile fast path)
    if not matched:
        raw = script_text
        if raw is None and script_path is not None:
            p = Path(script_path)
            if p.exists():
                try:
                    raw = p.read_text(encoding="utf-8")
                except Exception:
                    raw = None
        if raw:
            for entry in parse_deactive_directives_from_source(raw):
                mods = list(entry.get("modules", []))
                for m in mods:
                    if m not in all_deactivated:
                        all_deactivated.append(m)
                if target in mods:
                    matched = True
                    sources.append("script_directive")
                    if entry.get("reason"):
                        reasons.append(str(entry["reason"]))
                    if entry.get("authorized_by"):
                        authorized_by = str(entry["authorized_by"])

    if not matched:
        return None

    return {
        "module": target,
        "deactivated": True,
        "deactivated_modules": all_deactivated,
        "reason": "; ".join(dict.fromkeys(reasons)) or "User authorized deactivation",
        "authorized_by": authorized_by,
        "source": "+".join(dict.fromkeys(sources)) or "script_directive",
    }


def normalize_cli_argv(argv: Optional[Sequence[str]]) -> Optional[List[str]]:
    """Allow `-deactive` / `-deactivate` single-dash syntax alongside `--deactive` in CLI argv."""
    if argv is None:
        return None
    out: List[str] = []
    for tok in argv:
        low = tok.lower()
        if low in ("-deactive", "-deactivate"):
            out.append("--deactive")
        elif low.startswith("-deactive="):
            out.append("--deactive=" + tok.split("=", 1)[1])
        elif low.startswith("-deactivate="):
            out.append("--deactive=" + tok.split("=", 1)[1])
        else:
            out.append(tok)
    return out


def get_deactivated_modules(
    *,
    prog: Any = None,
    script_text: Optional[str] = None,
    script_path: Optional[str | Path] = None,
    cli_deactive: Optional[str | Sequence[str]] = None,
) -> List[str]:
    """Return sorted list of all canonical modules deactivated by CLI or script."""
    found: List[str] = []
    if cli_deactive:
        for m in normalize_deactive_targets(cli_deactive):
            if m not in found:
                found.append(m)
    if prog is not None and getattr(prog, "deactivations", None):
        for entry in prog.deactivations:
            for m in entry.get("modules", []):
                if m not in found:
                    found.append(m)
    raw = script_text
    if raw is None and script_path is not None:
        p = Path(script_path)
        if p.exists():
            try:
                raw = p.read_text(encoding="utf-8")
            except Exception:
                raw = None
    if raw:
        for entry in parse_deactive_directives_from_source(raw):
            for m in entry.get("modules", []):
                if m not in found:
                    found.append(m)
    return found


def deactivated_response(module: str, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Standardized zero-latency response dictionary when a module is deactivated."""
    info = dict(meta or {})
    return {
        "status": "DEACTIVATED",
        "module": info.get("module", module),
        "deactivated": True,
        "deactivated_modules": info.get("deactivated_modules", [module]),
        "reason": info.get("reason", "User authorized deactivation"),
        "authorized_by": info.get("authorized_by", "user"),
        "source": info.get("source", "script_directive"),
        "warnings": 0,
        "errors": 0,
    }
