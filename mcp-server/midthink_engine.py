#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Mid-Thinking Streaming Subagent Fork, Programmatic Oracles & Hyper-Think v2 Engine (`midthink_engine.py`).

Intercepts live SSE `reasoning_content` (`<think>`) streams from local OpenAI-compatible
SGLang engines (`qwen4-35b-a3b` up to 256K output / 128K thinking, `qwen38-flash-next`
up to 128K output / 2M context) and executes deterministic programmatic oracles, async
subagents, parallel cross-card fanouts, and cross-card verifiers WHILE the parent model
continues generating thinking tokens on its GPU.

Upgrades in Hyper-Think v2:
  1. Expanded mid-`<think>` deterministic oracles:
     - `<fork type="python">`: isolated Python 3 sandbox (numpy/scipy aware).
     - `<fork type="sympy">`: preloaded SymPy + exact rational arithmetic sandbox.
     - `<fork type="bash">`: guarded strictly read-only shell/pytest/git inspection.
     - `<fork type="lean4">`: AXLE Lean 4 proof check (with proprietary-content guard).
     - `<fork type="verify">`: cross-card independent verifier (`VERIFY_PASS` / `VERIFY_FAIL`).
     - `<fork type="subagent">`: focused local worker on Qwen4 or Flash-Next.
     - `<fork type="fanout">`: concurrent multi-subtask wave onto cross-card workers.
  2. `run_hyperthink_session`: 3-tier asymmetric reasoning loop:
     - Stage 1: `K` parallel prefix-shared `qwen4` (`:8014`) mid-think branches with live oracles.
     - Stage 2: Deterministic oracle-weighted canonical consensus gate.
     - Stage 3: Escalation on disagreement to cross-card `flash-next` (`:8012`) adversarial critic.
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

_FORK_TYPES = ("python", "sympy", "bash", "lean4", "verify", "subagent", "fanout")
_SHORT_TYPES_PAT = "|".join(_FORK_TYPES)
_FORK_TAG_RE = re.compile(
    rf"<fork(?P<short>_(?:{_SHORT_TYPES_PAT}))?(?P<attrs>[^>]*)>(?P<body>[\s\S]*?)</fork(?:_(?:{_SHORT_TYPES_PAT}))?>",
    re.I,
)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'>]+))')

_QWEN4_EFFORTS = ("off", "low", "high", "xhigh")
_FLASH_EFFORTS = ("off", "low", "medium", "xhigh")

_SYMPY_PREAMBLE = (
    "import math, itertools, functools\n"
    "from fractions import Fraction\n"
    "try:\n"
    "    import numpy as np\n"
    "except ImportError:\n"
    "    np = None\n"
    "import sympy as sp\n"
    "from sympy import (\n"
    "    symbols, Symbol, Rational, Integer, simplify, expand, factor, solve, solveset,\n"
    "    Matrix, Poly, gcd, lcm, binomial, factorial, Sum, Product, mod_inverse,\n"
    "    Eq, S, oo, sqrt, pi, E, I, diff, integrate, limit, series\n"
    ")\n"
)

_MUTATING_BASH_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsed\s+[^\n]*-i\b"), "sed -i in-place edit"),
    (re.compile(r"\bperl\s+[^\n]*-[a-zA-Z]*i\b"), "perl -i in-place edit"),
    (re.compile(r"(?:^|[;&|]\s*)(?:rm|mv|cp|install|truncate|shred|chmod|chown|unlink|rmdir|mkdir)\s+"), "filesystem mutation command"),
    (re.compile(r"\bgit\s+(?:commit|push|reset|checkout|switch|rebase|merge|cherry-pick|apply|am|clean|rm|mv|stash\s+drop)\b"), "mutating git command"),
    (re.compile(r"(?:^|[;&|]\s*)tee\s+(?!-a\s+/dev/null|/dev/null)"), "tee write"),
    (re.compile(r"(?:^|[^0-9&])>>?\s*(?!/dev/null\b|&\d)"), "shell file redirection"),
    (re.compile(r"\b(?:sudo|su|ssh|scp|rsync|kill|pkill|killall|systemctl)\b"), "privileged/remote/process control"),
    (re.compile(r"\bcurl\b[^\n]*(?:-X\s*(?:POST|PUT|DELETE|PATCH)|--data|-d\b|-F\b)"), "mutating HTTP request"),
)

_MUTATING_INLINE_SCRIPT_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bopen\s*\([^)\n]*,\s*(?:mode\s*=\s*)?['\"][^'\"]*[wax+][^'\"]*['\"]"), "inline script file write (open)"),
    (re.compile(r"\.(?:write_text|write_bytes)\s*\("), "inline script file write (Path.write_*)"),
    (re.compile(r"\b(?:os\.(?:remove|unlink|rename|replace|rmdir|makedirs|mkdir)|shutil\.(?:rmtree|move|copy|copy2|copytree))\s*\("), "inline script filesystem mutation"),
    (re.compile(r"\bfs\.(?:writeFile|writeFileSync|appendFile|appendFileSync|unlink|unlinkSync|rm|rmSync|rename|renameSync)\s*\("), "inline node filesystem mutation"),
)

_SENSITIVE_PATH_RE = re.compile(
    r"(?:~?/\.secrets|~?/\.ssh/(?:id_|authorized_keys)|/etc/shadow|\.config/ligandai-fleet|credentials\.json|\bAPI_KEY\b|\bSECRET_KEY\b)",
    re.I,
)

_PROPRIETARY_LEAN_GUARD_RE = re.compile(
    r"(?:proprietary_org|internal_project|10\.10\.\d+\.\d+|api[_-]?key|secret|password)",
    re.I,
)

_HEREDOC_START_RE = re.compile(r"(?:^|[^<])<<-?\s*(?:'([^']+)'|\"([^\"]+)\"|([A-Za-z_][A-Za-z0-9_]*))")

DEFAULT_MIDTHINK_SYSTEM_PROMPT = (
    "You are running inside Mid-Think Fork Mode with concurrent deterministic oracles and "
    "cross-card verification available WHILE you think.\n"
    "Inside your thinking (or response), whenever a calculation, symbolic algebra check, "
    "brute-force search, parallel subtask split, or independent verification would eliminate errors, "
    "emit inline fork tags IMMEDIATELY and keep reasoning while they execute in parallel:\n"
    "  <fork type=\"python\">...self-contained Python 3 script printing exact results...</fork>\n"
    "  <fork type=\"sympy\">...Python using preloaded sp/symbols/Rational/solve/simplify/Matrix...</fork>\n"
    "  <fork type=\"verify\" model=\"cross\" effort=\"low\">...concise claim/solution to verify independently...</fork>\n"
    "  <fork type=\"subagent\" model=\"auto\" effort=\"low\" role=\"explorer\">...independent subtask...</fork>\n"
    "  <fork type=\"fanout\" model=\"cross\" effort=\"low\">[\"subtask 1\", \"subtask 2\"]</fork>\n"
    "When you want the results of all forks emitted so far before continuing, emit `<join/>` and STOP.\n"
    "The engine will immediately inject `[MID-THINK FORK RESULTS]` and resume your session with "
    "`preserve_thinking=true` (preserving ~90%+ KV prefix cache). Once verified, output your final "
    "concise, exact answer with NO further `<fork>` or `<join/>` tags."
)

_SCIENCE_PY_CACHE: Optional[Tuple[str, bool]] = None
_SCIENCE_PY_LOCK = threading.Lock()


def _resolve_science_python() -> Tuple[str, bool]:
    """Return `(python_bin, use_isolated_flag)` prioritizing an env with sympy + numpy."""
    global _SCIENCE_PY_CACHE
    with _SCIENCE_PY_LOCK:
        if _SCIENCE_PY_CACHE is not None:
            return _SCIENCE_PY_CACHE
        candidates: List[str] = []
        for cand in (
            os.environ.get("MIDTHINK_SCIENCE_PYTHON") or "",
            sys.executable,
            "python3",
            shutil.which("python3") or "",
        ):
            if cand and Path(cand).is_file() and cand not in candidates:
                candidates.append(cand)
        # First pass: check sympy + numpy with -s (ignore ~/.local user site, keep env site-packages)
        for cand in candidates:
            for iso_flag in (True, False):
                args = [cand, "-I" if iso_flag else "-s", "-c", "import sympy, numpy"]
                try:
                    proc = subprocess.run(args, capture_output=True, text=True, timeout=6.0, check=False)
                    if proc.returncode == 0:
                        _SCIENCE_PY_CACHE = (cand, iso_flag)
                        return _SCIENCE_PY_CACHE
                except (OSError, subprocess.SubprocessError):
                    continue
        # Fallback: sympy alone
        for cand in candidates:
            try:
                proc = subprocess.run([cand, "-s", "-c", "import sympy"], capture_output=True, text=True, timeout=6.0, check=False)
                if proc.returncode == 0:
                    _SCIENCE_PY_CACHE = (cand, False)
                    return _SCIENCE_PY_CACHE
            except (OSError, subprocess.SubprocessError):
                continue
        _SCIENCE_PY_CACHE = (sys.executable, True)
        return _SCIENCE_PY_CACHE


def normalize_effort_for_alias(alias: str, effort: str) -> str:
    """Clamp requested effort onto the valid thinking-effort set for each serving engine."""
    al = (alias or "").strip().lower()
    ef = (effort or "auto").strip().lower()
    if "qwen4" in al:
        if ef in ("", "auto", "medium"):
            return "high"
        return ef if ef in _QWEN4_EFFORTS else "high"
    if "flash" in al or "qwen38" in al:
        if ef in ("", "auto", "high"):
            return "medium"
        return ef if ef in _FLASH_EFFORTS else "medium"
    return ef if ef in ("off", "low", "medium", "high", "xhigh") else "medium"


def default_max_tokens_for_alias(alias: str) -> int:
    """Return full native output budget (256K for Qwen4, 128K for Flash-Next)."""
    al = (alias or "").strip().lower()
    if "qwen4" in al:
        return 262144
    if "flash" in al or "qwen38" in al:
        return 131072
    return 65536


@dataclass
class ForkDirective:
    index: int
    fork_type: str  # python | sympy | bash | lean4 | verify | subagent | fanout
    body: str
    model: str = "auto"
    effort: str = "low"
    role: str = "explorer"
    source_channel: str = "thinking"  # thinking | content
    char_offset: int = 0


class MidThinkForkParser:
    """Incremental streaming parser that emits completed `<fork ...>...</fork>` directives mid-stream."""

    def __init__(self, max_forks: int = 12) -> None:
        self.max_forks = max(1, int(max_forks))
        self._buf: Dict[str, str] = {"thinking": "", "content": ""}
        self._cursor: Dict[str, int] = {"thinking": 0, "content": 0}
        self._emitted: int = 0

    def feed(self, channel: str, delta: str) -> List[ForkDirective]:
        if not delta or self._emitted >= self.max_forks:
            return []
        ch = "thinking" if channel == "thinking" else "content"
        self._buf[ch] += delta
        out: List[ForkDirective] = []
        buf = self._buf[ch]
        pos = self._cursor[ch]

        while self._emitted < self.max_forks:
            m = _FORK_TAG_RE.search(buf, pos)
            if not m:
                break
            pos = m.end()
            self._cursor[ch] = pos
            short_t = (m.group("short") or "").lstrip("_").lower()
            attrs: Dict[str, str] = {}
            for am in _ATTR_RE.finditer(m.group("attrs") or ""):
                k = am.group(1).strip().lower()
                v = (
                    am.group(2)
                    if am.group(2) is not None
                    else (am.group(3) if am.group(3) is not None else (am.group(4) or ""))
                ).strip()
                attrs[k] = v
            ftype = (attrs.get("type") or short_t or "subagent").strip().lower()
            if ftype in ("py", "calc"):
                ftype = "python"
            elif ftype in ("math", "algebra"):
                ftype = "sympy"
            elif ftype in ("sh", "shell"):
                ftype = "bash"
            elif ftype in ("lean", "axle"):
                ftype = "lean4"
            elif ftype in ("parallel", "batch"):
                ftype = "fanout"
            elif ftype not in _FORK_TYPES:
                ftype = "subagent"
            body = (m.group("body") or "").strip()
            if not body:
                continue
            self._emitted += 1
            out.append(
                ForkDirective(
                    index=self._emitted,
                    fork_type=ftype,
                    body=body,
                    model=(attrs.get("model") or ("cross" if ftype in ("verify", "fanout") else "auto")).strip(),
                    effort=(attrs.get("effort") or "low").strip().lower(),
                    role=(attrs.get("role") or ("verifier" if ftype == "verify" else "explorer")).strip().lower(),
                    source_channel=ch,
                    char_offset=m.start(),
                )
            )
        return out


def _strip_code_fence(code: str) -> str:
    clean = (code or "").strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean = "\n".join(lines).strip()
    return clean


def _execute_python_sandbox(code: str, timeout_s: float = 15.0, *, preamble: str = "") -> Dict[str, Any]:
    """Run an isolated Python 3 snippet inside a fresh temp directory with strict timeout."""
    t0 = time.monotonic()
    clean = _strip_code_fence(code)
    if not clean:
        return {"ok": False, "rc": -1, "output": "empty python block", "elapsed_s": 0.0}

    py_bin, iso_flag = _resolve_science_python()
    flag = "-I" if iso_flag else "-s"
    full_src = (preamble + "\n" + clean if preamble else clean) + "\n"

    with tempfile.TemporaryDirectory(prefix="midthink_py_") as tmpd:
        script_p = Path(tmpd) / "snippet.py"
        script_p.write_text(full_src, encoding="utf-8")
        safe_env = {
            "PATH": f"{Path(py_bin).parent}:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "HOME": tmpd,
            "TMPDIR": tmpd,
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                [py_bin, flag, str(script_p)],
                cwd=tmpd,
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=max(1.0, min(float(timeout_s), 60.0)),
                check=False,
            )
            out_s = (proc.stdout or "").strip()
            err_s = (proc.stderr or "").strip()
            combined = out_s if not err_s else (f"{out_s}\n[stderr]\n{err_s}" if out_s else f"[stderr]\n{err_s}")
            return {
                "ok": proc.returncode == 0,
                "rc": int(proc.returncode),
                "output": (combined or "(no stdout)")[:4000],
                "elapsed_s": round(time.monotonic() - t0, 3),
            }
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "rc": -9,
                "output": f"Python fork timed out after {timeout_s:.1f}s",
                "elapsed_s": round(time.monotonic() - t0, 3),
            }
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                "ok": False,
                "rc": -1,
                "output": f"Python fork error: {type(exc).__name__}: {exc}",
                "elapsed_s": round(time.monotonic() - t0, 3),
            }


def _execute_sympy_sandbox(code: str, timeout_s: float = 15.0) -> Dict[str, Any]:
    """Run isolated Python with SymPy + exact rational/algebra helpers pre-imported."""
    return _execute_python_sandbox(code, timeout_s=timeout_s, preamble=_SYMPY_PREAMBLE)


def strip_heredocs_and_quoted_literals(command: str) -> str:
    """Strip heredoc bodies and quoted string contents while keeping shell headers intact."""
    lines = (command or "").split("\n")
    kept_lines: List[str] = []
    pending_delims: List[str] = []
    for line in lines:
        if pending_delims:
            if line.strip() == pending_delims[0]:
                pending_delims.pop(0)
            continue
        for m in _HEREDOC_START_RE.finditer(line):
            delim = m.group(1) or m.group(2) or m.group(3)
            if delim:
                pending_delims.append(delim)
        kept_lines.append(line)
    no_heredoc = "\n".join(kept_lines)

    out_chars: List[str] = []
    quote: Optional[str] = None
    i = 0
    n = len(no_heredoc)
    while i < n:
        ch = no_heredoc[i]
        if quote is None:
            if ch == "\\" and i + 1 < n:
                out_chars.append(ch + no_heredoc[i + 1])
                i += 2
                continue
            if ch in ("'", '"'):
                quote = ch
            out_chars.append(ch)
        elif quote == "'":
            if ch == "'":
                quote = None
                out_chars.append(ch)
        else:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                quote = None
                out_chars.append(ch)
        i += 1
    return "".join(out_chars)


def is_safe_readonly_bash(command: str) -> Tuple[bool, str]:
    """Return `(is_safe, reason)` enforcing read-only bash semantics for mid-think inspection."""
    cmd = (command or "").strip()
    if not cmd:
        return False, "empty bash command"
    if _SENSITIVE_PATH_RE.search(cmd):
        return False, "sensitive credential path or variable reference"
    for pat, label in _MUTATING_INLINE_SCRIPT_PATTERNS:
        if pat.search(cmd):
            return False, label
    skeleton = re.sub(r"2>&1|1>&2|>\s*/dev/null|2>\s*/dev/null", "", strip_heredocs_and_quoted_literals(cmd))
    for pat, label in _MUTATING_BASH_PATTERNS:
        if pat.search(skeleton):
            return False, label
    return True, "ok"


def _execute_readonly_bash(
    command: str,
    cwd: Optional[str] = None,
    timeout_s: float = 20.0,
) -> Dict[str, Any]:
    """Execute a validated read-only bash command inside `cwd` with sanitized environment."""
    t0 = time.monotonic()
    clean = _strip_code_fence(command)
    ok_cmd, reason = is_safe_readonly_bash(clean)
    if not ok_cmd:
        return {
            "ok": False,
            "rc": -1,
            "output": f"Blocked mutating/unsafe bash command ({reason})",
            "elapsed_s": 0.0,
        }
    work_dir = str(Path(cwd).expanduser().resolve()) if cwd else tempfile.gettempdir()
    if not Path(work_dir).is_dir():
        work_dir = tempfile.gettempdir()
    safe_env = {
        "PATH": f"{Path.home() / '.local' / 'bin'}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(Path.home()),
        "TMPDIR": tempfile.gettempdir(),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        proc = subprocess.run(
            ["/bin/bash", "-lc", clean],
            cwd=work_dir,
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=max(1.0, min(float(timeout_s), 60.0)),
            check=False,
        )
        out_s = (proc.stdout or "").strip()
        err_s = (proc.stderr or "").strip()
        combined = out_s if not err_s else (f"{out_s}\n[stderr]\n{err_s}" if out_s else f"[stderr]\n{err_s}")
        return {
            "ok": proc.returncode == 0,
            "rc": int(proc.returncode),
            "output": (combined or "(no stdout)")[:4000],
            "elapsed_s": round(time.monotonic() - t0, 3),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "rc": -9,
            "output": f"Read-only bash timed out after {timeout_s:.1f}s",
            "elapsed_s": round(time.monotonic() - t0, 3),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "rc": -1,
            "output": f"Bash fork error: {type(exc).__name__}: {exc}",
            "elapsed_s": round(time.monotonic() - t0, 3),
        }


def _execute_lean4_axle(
    code: str,
    timeout_s: float = 30.0,
    *,
    axle_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Run formal Lean 4 verification via hosted AXLE CLI with proprietary-content guard."""
    t0 = time.monotonic()
    clean = _strip_code_fence(code)
    if not clean:
        return {"ok": False, "rc": -1, "output": "empty lean4 block", "elapsed_s": 0.0}
    if _PROPRIETARY_LEAN_GUARD_RE.search(clean):
        return {
            "ok": False,
            "rc": -1,
            "output": "Blocked: Lean 4 snippet matched proprietary/sensitive guard (never send private identifiers to external AXLE)",
            "elapsed_s": 0.0,
        }
    bin_path = axle_bin or (str(Path.home() / ".local" / "bin" / "axle") if (Path.home() / ".local" / "bin" / "axle").is_file() else shutil.which("axle"))
    if not bin_path or not Path(bin_path).is_file():
        return {"ok": False, "rc": -1, "output": "AXLE CLI unavailable on host", "elapsed_s": 0.0}
    with tempfile.TemporaryDirectory(prefix="midthink_lean_") as tmpd:
        lean_p = Path(tmpd) / "check.lean"
        lean_p.write_text(clean + "\n", encoding="utf-8")
        try:
            proc = subprocess.run(
                [bin_path, "check", str(lean_p), "--json"],
                cwd=tmpd,
                capture_output=True,
                text=True,
                timeout=max(5.0, min(float(timeout_s), 90.0)),
                check=False,
            )
            out_s = (proc.stdout or "").strip()
            err_s = (proc.stderr or "").strip()
            okay = proc.returncode == 0
            if out_s.startswith("{"):
                try:
                    parsed = json.loads(out_s)
                    if "okay" in parsed:
                        okay = bool(parsed["okay"]) and proc.returncode == 0
                    elif "ok" in parsed:
                        okay = bool(parsed["ok"]) and proc.returncode == 0
                except ValueError:
                    pass
            combined = out_s if not err_s else (f"{out_s}\n[stderr]\n{err_s}" if out_s else f"[stderr]\n{err_s}")
            return {
                "ok": okay,
                "rc": int(proc.returncode),
                "output": (combined or "(no axle output)")[:4000],
                "elapsed_s": round(time.monotonic() - t0, 3),
            }
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "rc": -9,
                "output": f"AXLE Lean 4 check timed out after {timeout_s:.1f}s",
                "elapsed_s": round(time.monotonic() - t0, 3),
            }
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                "ok": False,
                "rc": -1,
                "output": f"AXLE Lean 4 error: {type(exc).__name__}: {exc}",
                "elapsed_s": round(time.monotonic() - t0, 3),
            }


def _stream_chat_completion_sse(
    base_url: str,
    payload: Dict[str, Any],
    timeout_s: float = 300.0,
) -> Iterable[Dict[str, Any]]:
    """Minimal zero-dependency SSE reader for OpenAI-compatible `/chat/completions` endpoints."""
    url = base_url.rstrip("/") + "/chat/completions"
    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    body = json.dumps(payload).encode("utf-8")
    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=timeout_s)
    try:
        conn.request(
            "POST",
            path,
            body=body,
            headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "User-Agent": "local-llm-swarm-midthink/2.0",
            },
        )
        resp = conn.getresponse()
        if resp.status >= 400:
            err_body = resp.read().decode("utf-8", "replace")[:600]
            raise RuntimeError(f"HTTP {resp.status} from {url}: {err_body}")
        while True:
            raw_line = resp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", "replace").strip()
            if not line or not line.startswith("data:"):
                continue
            data_s = line[5:].strip()
            if data_s == "[DONE]":
                break
            try:
                ev = json.loads(data_s)
                if isinstance(ev, dict):
                    yield ev
            except ValueError:
                continue
    finally:
        try:
            conn.close()
        except OSError as exc:
            print(f"[midthink] socket close warning: {exc}", file=sys.stderr)


def _call_child_llm(
    *,
    base_url: str,
    model_id: str,
    alias: str,
    effort: str,
    role: str,
    task_body: str,
    is_verify: bool = False,
    temperature: float = 0.0,
    timeout_s: float = 120.0,
    stream_fn: Callable[[str, Dict[str, Any], float], Iterable[Dict[str, Any]]] = _stream_chat_completion_sse,
) -> Dict[str, Any]:
    """Execute a focused parallel child LLM call (subagent or independent cross-card verifier)."""
    t0 = time.monotonic()
    eff = normalize_effort_for_alias(alias, effort)
    sys_msg = (
        "You are an independent cross-card verifier. Check the claim/derivation rigorously, "
        "flag any arithmetic or logical flaw immediately, and reply concisely starting with VERIFY_PASS or VERIFY_FAIL."
        if is_verify
        else f"You are a focused local subagent (role={role}). Solve ONLY the requested subtask concisely and accurately."
    )
    payload: Dict[str, Any] = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": task_body},
        ],
        "max_tokens": 8192,
        "temperature": float(temperature),
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"reasoning_effort": eff, "preserve_thinking": False},
    }
    text_parts: List[str] = []
    usage: Dict[str, Any] = {}
    try:
        for ev in stream_fn(base_url, payload, timeout_s):
            if isinstance(ev.get("usage"), dict):
                usage = ev["usage"]
            for ch in ev.get("choices") or []:
                delta = ch.get("delta") if isinstance(ch, dict) else None
                if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                    text_parts.append(delta["content"])
        ans = "".join(text_parts).strip()
        return {
            "ok": bool(ans),
            "output": (ans or "(empty child response)")[:4000],
            "model": model_id,
            "alias": alias,
            "effort": eff,
            "usage": usage,
            "elapsed_s": round(time.monotonic() - t0, 3),
        }
    except Exception as exc:
        return {
            "ok": False,
            "output": f"Child LLM error ({alias}): {type(exc).__name__}: {exc}",
            "model": model_id,
            "alias": alias,
            "effort": eff,
            "usage": usage,
            "elapsed_s": round(time.monotonic() - t0, 3),
        }


def _parse_fanout_items(body: str, max_items: int = 8) -> List[Dict[str, str]]:
    """Parse `<fork type="fanout">` body from JSON array or `---`-delimited blocks."""
    raw = (body or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            arr = json.loads(raw)
            if isinstance(arr, list):
                out: List[Dict[str, str]] = []
                for item in arr[:max_items]:
                    if isinstance(item, str) and item.strip():
                        out.append({"task": item.strip(), "role": "explorer"})
                    elif isinstance(item, dict) and str(item.get("task") or "").strip():
                        out.append({
                            "task": str(item["task"]).strip(),
                            "role": str(item.get("role") or "explorer").strip().lower(),
                            "effort": str(item.get("effort") or "").strip().lower(),
                        })
                if out:
                    return out
        except ValueError:
            pass
    parts = [p.strip() for p in re.split(r"\n\s*---+\s*\n", raw) if p.strip()]
    if len(parts) == 1:
        parts = [p.strip() for p in raw.splitlines() if p.strip()]
    return [{"task": p, "role": "explorer"} for p in parts[:max_items]]


def _execute_fanout_fork(
    *,
    body: str,
    base_url: str,
    model_id: str,
    alias: str,
    effort: str,
    role: str,
    timeout_s: float,
    stream_fn: Callable[[str, Dict[str, Any], float], Iterable[Dict[str, Any]]],
) -> Dict[str, Any]:
    """Run up to 8 concurrent parallel child LLM subtasks for a mid-`<think>` fanout tag."""
    t0 = time.monotonic()
    items = _parse_fanout_items(body, max_items=8)
    if not items:
        return {"ok": False, "output": "empty fanout task list", "elapsed_s": 0.0, "children_count": 0}
    results: List[Dict[str, Any]] = [{} for _ in items]
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(items))) as subpool:
        futs = {
            subpool.submit(
                _call_child_llm,
                base_url=base_url,
                model_id=model_id,
                alias=alias,
                effort=it.get("effort") or effort,
                role=it.get("role") or role,
                task_body=it["task"],
                is_verify=False,
                timeout_s=timeout_s,
                stream_fn=stream_fn,
            ): idx
            for idx, it in enumerate(items)
        }
        for fut in concurrent.futures.as_completed(futs):
            idx = futs[fut]
            try:
                results[idx] = fut.result()
            except Exception as exc:
                results[idx] = {"ok": False, "output": f"fanout child error: {exc}", "elapsed_s": 0.0}

    ok_n = sum(1 for r in results if r.get("ok"))
    lines = [f"[FANOUT {ok_n}/{len(items)} succeeded on {alias}]"]
    tot_tok = 0
    for idx, r in enumerate(results, 1):
        ct = int((r.get("usage") or {}).get("completion_tokens") or 0)
        tot_tok += ct
        lines.append(f"  [{idx}] ok={bool(r.get('ok'))} ({r.get('elapsed_s', 0)}s): {str(r.get('output') or '')[:900]}")
    return {
        "ok": ok_n == len(items),
        "output": "\n".join(lines)[:4000],
        "elapsed_s": round(time.monotonic() - t0, 3),
        "children_count": len(items),
        "children_ok": ok_n,
        "children_completion_tokens": tot_tok,
    }


def _emit_log_event(log_fh: Any, log_lock: threading.Lock, obj: Dict[str, Any]) -> None:
    if log_fh is None:
        return
    with log_lock:
        try:
            log_fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
            log_fh.flush()
        except OSError as exc:
            print(f"[midthink] log write failed: {exc}", file=sys.stderr)


def _strip_fork_markup(text: str) -> str:
    """Clean trailing control tags from final answer text."""
    s = _FORK_TAG_RE.sub("", text or "")
    s = re.sub(r"</?join\s*/?>", "", s, flags=re.I)
    return s.strip()


def _extract_canonical_answer(text: str) -> str:
    """Extract normalized canonical answer token/string for deterministic cross-branch voting."""
    clean = _strip_fork_markup(text).strip()
    if not clean:
        return ""
    # Prefer strict JSON object if answer contains one
    m_json = re.search(r"\{[^{}]*\}", clean)
    if m_json:
        try:
            obj = json.loads(m_json.group(0))
            if isinstance(obj, dict) and obj:
                for k in ("answer", "result", "value", "final", "solution"):
                    if k in obj:
                        return str(obj[k]).strip()
                return json.dumps(obj, sort_keys=True)
        except ValueError:
            pass
    # Prefer \boxed{...} or FINAL ANSWER: ...
    m_box = re.findall(r"\\boxed\{([^{}]+)\}", clean)
    if m_box:
        return m_box[-1].strip()
    m_ans = re.findall(r"(?im)^(?:final\s+answer|answer)\s*[:=]\s*(.+)$", clean)
    if m_ans:
        return m_ans[-1].strip().rstrip(".")
    # Last non-empty line trimmed
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    tail = lines[-1] if lines else clean
    m_num = re.search(r"[-+]?\d+(?:/\d+|\.\d+)?\b", tail)
    if len(tail) > 64 and m_num:
        return m_num.group(0)
    return re.sub(r"\s+", " ", tail)[:160]


def run_midthink_session(
    *,
    task: str,
    primary_base_url: str,
    primary_model_id: str,
    primary_alias: str = "flash-next",
    effort: str = "low",
    cross_base_url: Optional[str] = None,
    cross_model_id: Optional[str] = None,
    cross_alias: Optional[str] = None,
    system_prompt: Optional[str] = None,
    max_rounds: int = 5,
    max_forks_per_round: int = 12,
    max_tokens: Optional[int] = None,
    allow_python: bool = True,
    allow_bash: bool = False,
    allow_lean4: bool = False,
    cwd: Optional[str] = None,
    extra_fork_guidance: str = "",
    temperature: Optional[float] = None,
    seed: Optional[int] = None,
    python_timeout_s: float = 15.0,
    timeout_s: float = 480.0,
    log_path: Optional[Path] = None,
    stream_fn: Callable[[str, Dict[str, Any], float], Iterable[Dict[str, Any]]] = _stream_chat_completion_sse,
    python_fn: Callable[[str, float], Dict[str, Any]] = _execute_python_sandbox,
    bash_fn: Optional[Callable[[str, Optional[str], float], Dict[str, Any]]] = None,
    lean4_fn: Optional[Callable[[str, float], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run a full multi-round Mid-Think Fork session with deterministic oracles & KV telemetry."""
    sess_t0 = time.monotonic()
    eff_primary = normalize_effort_for_alias(primary_alias, effort)
    eff_cross_url = (cross_base_url or primary_base_url).rstrip("/")
    eff_cross_mid = cross_model_id or primary_model_id
    eff_cross_alias = cross_alias or primary_alias

    native_cap = default_max_tokens_for_alias(primary_alias)
    req_mt = int(max_tokens) if (max_tokens is not None and int(max_tokens) > 0) else native_cap
    req_mt = max(1024, min(req_mt, native_cap))

    sys_txt = system_prompt if system_prompt is not None else DEFAULT_MIDTHINK_SYSTEM_PROMPT
    if not allow_python:
        sys_txt += "\nNOTE: Python/SymPy sandbox execution is disabled; use `<fork type=\"verify\">` or `<fork type=\"subagent\">`."
    if allow_bash:
        sys_txt += "\n  <fork type=\"bash\">...strictly read-only inspection (rg, git status/diff, pytest --cache-clear, ls)...</fork>"
    if allow_lean4:
        sys_txt += "\n  <fork type=\"lean4\">...non-proprietary Lean 4 theorem/proof verified via AXLE...</fork>"
    if extra_fork_guidance:
        sys_txt += "\n" + extra_fork_guidance.strip()

    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": sys_txt},
        {"role": "user", "content": task.strip()},
    ]

    log_lock = threading.Lock()
    log_fh = None
    if log_path is not None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_fh = log_path.open("a", encoding="utf-8")
        except OSError as exc:
            print(f"[midthink] failed to open log {log_path}: {exc}", file=sys.stderr)
            log_fh = None

    rounds_meta: List[Dict[str, Any]] = []
    all_forks: List[Dict[str, Any]] = []
    total_prompt_tokens = 0
    total_cached_tokens = 0
    cont_prompt_tokens = 0
    cont_cached_tokens = 0
    total_completion_tokens = 0
    total_reasoning_tokens = 0
    total_overlap_s = 0.0
    total_fork_wall_s = 0.0
    oracles_executed = 0
    oracles_passed = 0
    oracle_types: Dict[str, int] = {}
    fanout_children_count = 0
    final_answer = ""
    all_tool_names: List[str] = []

    exec_bash = bash_fn or _execute_readonly_bash
    exec_lean4 = lean4_fn or _execute_lean4_axle

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            for r_idx in range(1, max(1, min(int(max_rounds), 10)) + 1):
                remaining = max(10.0, float(timeout_s) - (time.monotonic() - sess_t0))
                if remaining <= 12.0 and r_idx > 1:
                    break

                round_t0 = time.monotonic()
                parser = MidThinkForkParser(max_forks=max_forks_per_round)
                inflight: List[Tuple[ForkDirective, float, concurrent.futures.Future]] = []

                _emit_log_event(
                    log_fh,
                    log_lock,
                    {"type": "message_start", "message": {"role": "assistant", "timestamp": int(time.time() * 1000)}},
                )

                def _dispatch_fork(d: ForkDirective, spawned_rel_s: float) -> None:
                    tool_label = f"midthink_fork:{d.fork_type}"
                    all_tool_names.append(tool_label)
                    _emit_log_event(
                        log_fh,
                        log_lock,
                        {"type": "tool_execution_start", "toolName": tool_label, "args": {"model": d.model, "preview": d.body[:100]}},
                    )

                    def _runner() -> Dict[str, Any]:
                        if d.fork_type == "python":
                            if not allow_python:
                                res = {"ok": False, "rc": -1, "output": "Python sandbox disabled", "elapsed_s": 0.0}
                            else:
                                res = python_fn(d.body, python_timeout_s)
                            res["target_alias"] = "python-sandbox"
                            res["is_oracle"] = True
                        elif d.fork_type == "sympy":
                            if not allow_python:
                                res = {"ok": False, "rc": -1, "output": "SymPy sandbox disabled", "elapsed_s": 0.0}
                            elif python_fn is _execute_python_sandbox:
                                res = _execute_sympy_sandbox(d.body, python_timeout_s)
                            else:
                                res = python_fn(_SYMPY_PREAMBLE + "\n" + d.body, python_timeout_s)
                            res["target_alias"] = "sympy-sandbox"
                            res["is_oracle"] = True
                        elif d.fork_type == "bash":
                            if not allow_bash:
                                res = {"ok": False, "rc": -1, "output": "Read-only bash oracle disabled", "elapsed_s": 0.0}
                            else:
                                res = exec_bash(d.body, cwd, max(python_timeout_s, 20.0))
                            res["target_alias"] = "readonly-bash"
                            res["is_oracle"] = True
                        elif d.fork_type == "lean4":
                            if not allow_lean4:
                                res = {"ok": False, "rc": -1, "output": "Lean 4 AXLE oracle disabled", "elapsed_s": 0.0}
                            else:
                                res = exec_lean4(d.body, max(python_timeout_s, 30.0))
                            res["target_alias"] = "axle-lean4"
                            res["is_oracle"] = True
                        elif d.fork_type == "fanout":
                            want_cross = d.model.lower() in ("cross", "other", "auto") or (
                                eff_cross_alias and d.model.lower() in eff_cross_alias.lower()
                            )
                            use_url = eff_cross_url if want_cross else primary_base_url
                            use_mid = eff_cross_mid if want_cross else primary_model_id
                            use_al = eff_cross_alias if want_cross else primary_alias
                            res = _execute_fanout_fork(
                                body=d.body,
                                base_url=use_url,
                                model_id=use_mid,
                                alias=use_al,
                                effort=d.effort,
                                role=d.role,
                                timeout_s=min(120.0, remaining),
                                stream_fn=stream_fn,
                            )
                            res["target_alias"] = f"fanout:{use_al}"
                            res["is_oracle"] = False
                        else:
                            want_cross = (
                                d.model.lower() in ("cross", "other", "auto")
                                or (d.fork_type == "verify" and d.model.lower() != primary_alias.lower())
                                or (eff_cross_alias and d.model.lower() in eff_cross_alias.lower())
                            )
                            use_url = eff_cross_url if want_cross else primary_base_url
                            use_mid = eff_cross_mid if want_cross else primary_model_id
                            use_al = eff_cross_alias if want_cross else primary_alias
                            res = _call_child_llm(
                                base_url=use_url,
                                model_id=use_mid,
                                alias=use_al,
                                effort=d.effort,
                                role=d.role,
                                task_body=d.body,
                                is_verify=(d.fork_type == "verify"),
                                timeout_s=min(120.0, remaining),
                                stream_fn=stream_fn,
                            )
                            res["target_alias"] = use_al
                            res["is_oracle"] = False
                        res["finished_rel_s"] = round(time.monotonic() - round_t0, 4)
                        _emit_log_event(log_fh, log_lock, {"type": "tool_execution_end", "toolName": tool_label})
                        return res

                    fut = pool.submit(_runner)
                    inflight.append((d, spawned_rel_s, fut))

                temp_use = float(temperature) if temperature is not None else (0.2 if r_idx == 1 else 0.1)
                payload: Dict[str, Any] = {
                    "model": primary_model_id,
                    "messages": messages,
                    "max_tokens": req_mt,
                    "temperature": temp_use,
                    "stop": ["<join/>", "</join>"],
                    "stream": True,
                    "stream_options": {"include_usage": True},
                    "chat_template_kwargs": {
                        "reasoning_effort": eff_primary,
                        "preserve_thinking": True,
                    },
                }
                if seed is not None:
                    payload["seed"] = int(seed) + r_idx - 1

                think_chunks: List[str] = []
                text_chunks: List[str] = []
                finish_reason = ""
                round_usage: Dict[str, Any] = {}

                for ev in stream_fn(primary_base_url, payload, remaining):
                    if isinstance(ev.get("usage"), dict):
                        round_usage = ev["usage"]
                    for ch in ev.get("choices") or []:
                        if not isinstance(ch, dict):
                            continue
                        if ch.get("finish_reason"):
                            finish_reason = str(ch["finish_reason"])
                        delta = ch.get("delta")
                        if not isinstance(delta, dict):
                            continue
                        r_tok = delta.get("reasoning_content") or delta.get("reasoning")
                        if isinstance(r_tok, str) and r_tok:
                            think_chunks.append(r_tok)
                            _emit_log_event(
                                log_fh,
                                log_lock,
                                {"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "delta": r_tok}},
                            )
                            for d in parser.feed("thinking", r_tok):
                                _dispatch_fork(d, round(time.monotonic() - round_t0, 4))
                        c_tok = delta.get("content")
                        if isinstance(c_tok, str) and c_tok:
                            text_chunks.append(c_tok)
                            _emit_log_event(
                                log_fh,
                                log_lock,
                                {"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": c_tok}},
                            )
                            for d in parser.feed("content", c_tok):
                                _dispatch_fork(d, round(time.monotonic() - round_t0, 4))

                parent_turn_end_s = round(time.monotonic() - round_t0, 4)
                think_s = "".join(think_chunks)
                text_s = "".join(text_chunks)

                p_tok = int(round_usage.get("prompt_tokens") or 0)
                c_tok = int(round_usage.get("completion_tokens") or 0)
                r_tok_n = int(
                    (round_usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
                    or round_usage.get("reasoning_tokens")
                    or (len(think_s) // 4)
                )
                cached_tok = int(
                    (round_usage.get("prompt_tokens_details") or {}).get("cached_tokens")
                    or round_usage.get("cached_tokens")
                    or 0
                )
                total_prompt_tokens += p_tok
                total_cached_tokens += cached_tok
                total_completion_tokens += c_tok or max(1, (len(think_s) + len(text_s)) // 4)
                total_reasoning_tokens += r_tok_n
                if r_idx >= 2 and p_tok > 0:
                    cont_prompt_tokens += p_tok
                    cont_cached_tokens += cached_tok

                _emit_log_event(
                    log_fh,
                    log_lock,
                    {
                        "type": "message_end",
                        "message": {
                            "role": "assistant",
                            "stopReason": finish_reason or "stop",
                            "usage": {"output": c_tok, "reasoning": r_tok_n, "prompt": p_tok, "cached": cached_tok},
                            "content": [
                                *([{"type": "thinking", "thinking": think_s}] if think_s else []),
                                *([{"type": "text", "text": text_s}] if text_s else []),
                            ],
                        },
                    },
                )

                round_fork_recs: List[Dict[str, Any]] = []
                for d, spawned_rel_s, fut in inflight:
                    try:
                        fres = fut.result(timeout=max(5.0, remaining))
                    except Exception as exc:
                        fres = {
                            "ok": False,
                            "output": f"Fork exception: {type(exc).__name__}: {exc}",
                            "elapsed_s": round(time.monotonic() - round_t0 - spawned_rel_s, 3),
                            "finished_rel_s": round(time.monotonic() - round_t0, 4),
                            "target_alias": d.model,
                            "is_oracle": d.fork_type in ("python", "sympy", "bash", "lean4"),
                        }
                    fin_rel_s = float(fres.get("finished_rel_s") or (spawned_rel_s + float(fres.get("elapsed_s") or 0.0)))
                    overlap_s = round(max(0.0, min(fin_rel_s, parent_turn_end_s) - spawned_rel_s), 4)
                    extra_wait_s = round(max(0.0, fin_rel_s - parent_turn_end_s), 4)
                    total_overlap_s += overlap_s
                    total_fork_wall_s += float(fres.get("elapsed_s") or 0.0)
                    is_oracle = bool(fres.get("is_oracle") or d.fork_type in ("python", "sympy", "bash", "lean4"))
                    if is_oracle:
                        oracles_executed += 1
                        if fres.get("ok"):
                            oracles_passed += 1
                        oracle_types[d.fork_type] = oracle_types.get(d.fork_type, 0) + 1
                    fanout_children_count += int(fres.get("children_count") or 0)
                    rec = {
                        "round": r_idx,
                        "index": d.index,
                        "type": d.fork_type,
                        "source_channel": d.source_channel,
                        "target": fres.get("target_alias") or d.model,
                        "role": d.role,
                        "is_oracle": is_oracle,
                        "ok": bool(fres.get("ok")),
                        "spawned_at_s": spawned_rel_s,
                        "parent_end_s": parent_turn_end_s,
                        "finished_at_s": fin_rel_s,
                        "elapsed_s": float(fres.get("elapsed_s") or 0.0),
                        "overlap_s": overlap_s,
                        "extra_wait_s": extra_wait_s,
                        "output": str(fres.get("output") or ""),
                    }
                    round_fork_recs.append(rec)
                    all_forks.append(rec)

                rounds_meta.append({
                    "round": r_idx,
                    "parent_turn_s": parent_turn_end_s,
                    "round_total_s": round(time.monotonic() - round_t0, 3),
                    "finish_reason": finish_reason,
                    "thinking_chars": len(think_s),
                    "text_chars": len(text_s),
                    "forks_count": len(round_fork_recs),
                    "prompt_tokens": p_tok,
                    "cached_tokens": cached_tok,
                    "completion_tokens": c_tok,
                    "kv_cache_hit_pct": round(100.0 * cached_tok / p_tok, 1) if p_tok > 0 else 0.0,
                })

                asst_msg: Dict[str, Any] = {"role": "assistant", "content": text_s}
                if think_s:
                    asst_msg["reasoning_content"] = think_s
                messages.append(asst_msg)

                if round_fork_recs and r_idx < max_rounds:
                    res_lines = [f"[MID-THINK FORK RESULTS — Round {r_idx}]"]
                    for rf in round_fork_recs:
                        res_lines.append(
                            f"- Fork #{rf['index']} ({rf['type']} -> {rf['target']}, ok={rf['ok']}, "
                            f"elapsed={rf['elapsed_s']}s, hidden_overlap={rf['overlap_s']}s):\n{rf['output']}"
                        )
                    res_lines.append(
                        "\nUse these verified mid-think fork results directly. "
                        "Emit additional `<fork>` tags + `<join/>` only if another check is needed; "
                        "otherwise output your final, exact answer now."
                    )
                    messages.append({"role": "user", "content": "\n".join(res_lines)})
                    continue

                final_answer = _strip_fork_markup(text_s)
                if not final_answer and think_s:
                    final_answer = _strip_fork_markup(think_s[-2000:])
                break
    finally:
        if log_fh is not None:
            try:
                log_fh.close()
            except OSError as exc:
                print(f"[midthink] log close failed: {exc}", file=sys.stderr)

    wall_s = round(time.monotonic() - sess_t0, 3)
    cont_kv_pct = round(100.0 * cont_cached_tokens / cont_prompt_tokens, 1) if cont_prompt_tokens > 0 else None
    overall_kv_pct = round(100.0 * total_cached_tokens / total_prompt_tokens, 1) if total_prompt_tokens > 0 else 0.0
    return {
        "ok": bool(final_answer),
        "answer": final_answer,
        "primary_model": primary_model_id,
        "primary_alias": primary_alias,
        "primary_effort": eff_primary,
        "cross_model": eff_cross_mid,
        "cross_alias": eff_cross_alias,
        "rounds": len(rounds_meta),
        "rounds_meta": rounds_meta,
        "forks_launched": len(all_forks),
        "oracles_executed": oracles_executed,
        "oracles_passed": oracles_passed,
        "oracle_types": oracle_types,
        "fanout_children_count": fanout_children_count,
        "forks": [
            {k: v for k, v in f.items() if k != "output"} | {"output_preview": f["output"][:300]}
            for f in all_forks
        ],
        "tool_calls": all_tool_names,
        "overlap_s_total": round(total_overlap_s, 3),
        "fork_wall_s_sum": round(total_fork_wall_s, 3),
        "overlap_pct": round(100.0 * total_overlap_s / total_fork_wall_s, 1) if total_fork_wall_s > 0 else 0.0,
        "usage": {
            "prompt_tokens": total_prompt_tokens,
            "cached_tokens": total_cached_tokens,
            "completion_tokens": total_completion_tokens,
            "reasoning_tokens": total_reasoning_tokens,
            "output": total_completion_tokens,
            "reasoning": total_reasoning_tokens,
        },
        "kv_cache_hit_pct": cont_kv_pct if cont_kv_pct is not None else overall_kv_pct,
        "continuation_kv_cache_hit_pct": cont_kv_pct,
        "wall_s": wall_s,
    }


@contextlib.contextmanager
def _zeta_8014_lease(
    lane: str,
    slots: int,
    ttl: int = 300,
    *,
    base_url: str = "",
) -> Iterator[bool]:
    """Acquire and deterministically release a Zeta :8014 cooperative burst lease when available."""
    if slots <= 0 or (base_url and ":8014" not in base_url):
        yield False
        return
    lease_bin = (os.environ.get("LOCAL_SWARM_LEASE_8014_BIN") or "").strip()
    if not lease_bin:
        cand = Path.home() / ".local" / "bin" / "fleet-autodrive"
        lease_bin = str(cand) if cand.is_file() else (shutil.which("fleet-autodrive") or "")
    if not lease_bin:
        yield False
        return
    lane_arg = (lane or "hyperthink").strip() or "hyperthink"
    acquired = False
    try:
        res = subprocess.run(
            [lease_bin, "lease-8014", "--lane", lane_arg, "--slots", str(int(slots)), "--ttl", str(int(ttl))],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        acquired = res.returncode == 0
        if not acquired:
            print(f"[midthink] lease-8014 acquire rc={res.returncode}: {(res.stderr or res.stdout).strip()[:160]}", file=sys.stderr)
    except Exception as exc:
        print(f"[midthink] lease-8014 warning: {exc}", file=sys.stderr)
    try:
        yield acquired
    finally:
        if acquired:
            try:
                subprocess.run(
                    [lease_bin, "lease-8014", "--lane", lane_arg, "--release"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
            except Exception as exc:
                print(f"[midthink] lease-8014 release warning: {exc}", file=sys.stderr)


def run_hyperthink_session(
    *,
    task: str,
    swarm_base_url: str,
    swarm_model_id: str,
    swarm_alias: str = "qwen4",
    swarm_effort: str = "low",
    critic_base_url: Optional[str] = None,
    critic_model_id: Optional[str] = None,
    critic_alias: Optional[str] = None,
    critic_effort: str = "medium",
    k_branches: int = 4,
    max_rounds_per_branch: int = 4,
    allow_python: bool = True,
    allow_bash: bool = False,
    allow_lean4: bool = False,
    cwd: Optional[str] = None,
    force_critic: bool = False,
    consensus_min: Optional[int] = None,
    timeout_s: float = 480.0,
    log_path: Optional[Path] = None,
    stream_fn: Callable[[str, Dict[str, Any], float], Iterable[Dict[str, Any]]] = _stream_chat_completion_sse,
    python_fn: Callable[[str, float], Dict[str, Any]] = _execute_python_sandbox,
    bash_fn: Optional[Callable[[str, Optional[str], float], Dict[str, Any]]] = None,
    lean4_fn: Optional[Callable[[str, float], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run Hyper-Think v2: K prefix-shared oracle-backed branches + deterministic consensus + cross-card critic."""
    sess_t0 = time.monotonic()
    k = max(2, min(int(k_branches), 16))
    eff_swarm = normalize_effort_for_alias(swarm_alias, swarm_effort)
    eff_critic_url = (critic_base_url or swarm_base_url).rstrip("/")
    eff_critic_mid = critic_model_id or swarm_model_id
    eff_critic_alias = critic_alias or swarm_alias
    eff_critic = normalize_effort_for_alias(eff_critic_alias, critic_effort)
    req_consensus = int(consensus_min) if consensus_min is not None else max(2, (k + 1) // 2)

    branch_system_prompt = (
        DEFAULT_MIDTHINK_SYSTEM_PROMPT
        + "\nHyper-Think Branch Protocol: Verify your core derivation using `<fork type=\"python\">` or "
        "`<fork type=\"sympy\">` before committing. Preserve any explicit JSON schema requested in the user prompt; "
        "otherwise end with `FINAL ANSWER: <value>`."
    )

    branch_results: List[Dict[str, Any]] = [{} for _ in range(k)]
    remaining_stage1 = max(20.0, float(timeout_s) * 0.72)

    # Launch Stage 1 parallel branches sharing identical system + user prompt prefix!
    def _run_branch(idx: int) -> Dict[str, Any]:
        temp_b = 0.0 if idx == 0 else round(min(0.65, 0.20 + 0.07 * idx), 2)
        return run_midthink_session(
            task=task,
            primary_base_url=swarm_base_url,
            primary_model_id=swarm_model_id,
            primary_alias=swarm_alias,
            effort=eff_swarm,
            cross_base_url=eff_critic_url,
            cross_model_id=eff_critic_mid,
            cross_alias=eff_critic_alias,
            system_prompt=branch_system_prompt,
            max_rounds=max_rounds_per_branch,
            max_forks_per_round=10,
            allow_python=allow_python,
            allow_bash=allow_bash,
            allow_lean4=allow_lean4,
            cwd=cwd,
            temperature=temp_b,
            seed=1000 + idx * 37,
            timeout_s=remaining_stage1,
            stream_fn=stream_fn,
            python_fn=python_fn,
            bash_fn=bash_fn,
            lean4_fn=lean4_fn,
        )

    lease_lane = (os.environ.get("LOCAL_SWARM_PARENT_LANE") or "").strip() or "hyperthink"
    lease_cm = (
        _zeta_8014_lease(lease_lane, min(k, 8), ttl=300, base_url=swarm_base_url)
        if stream_fn is _stream_chat_completion_sse
        else contextlib.nullcontext()
    )
    with lease_cm, concurrent.futures.ThreadPoolExecutor(max_workers=k) as pool:
        futs = {pool.submit(_run_branch, i): i for i in range(k)}
        for fut in concurrent.futures.as_completed(futs):
            idx = futs[fut]
            try:
                branch_results[idx] = fut.result()
            except Exception as exc:
                branch_results[idx] = {
                    "ok": False,
                    "answer": "",
                    "error": f"{type(exc).__name__}: {exc}",
                    "oracles_executed": 0,
                    "oracles_passed": 0,
                    "usage": {},
                    "wall_s": 0.0,
                }

    # Aggregate Stage 1 metrics & compute oracle-weighted consensus
    canon_counts: Counter[str] = Counter()
    oracle_verified_counts: Counter[str] = Counter()
    best_by_canon: Dict[str, Dict[str, Any]] = {}
    branch_summaries: List[Dict[str, Any]] = []
    tot_oracles_run = 0
    tot_oracles_pass = 0
    tot_comp_tok = 0
    tot_reason_tok = 0
    tot_prompt_tok = 0
    tot_cached_tok = 0
    kv_pcts: List[float] = []
    all_tools: List[str] = []

    for idx, br in enumerate(branch_results):
        ans_raw = str(br.get("answer") or "")
        canon = _extract_canonical_answer(ans_raw)
        o_run = int(br.get("oracles_executed") or 0)
        o_pass = int(br.get("oracles_passed") or 0)
        oracle_clean = o_pass > 0 and o_pass == o_run
        tot_oracles_run += o_run
        tot_oracles_pass += o_pass
        u = br.get("usage") or {}
        tot_comp_tok += int(u.get("completion_tokens") or 0)
        tot_reason_tok += int(u.get("reasoning_tokens") or 0)
        tot_prompt_tok += int(u.get("prompt_tokens") or 0)
        tot_cached_tok += int(u.get("cached_tokens") or 0)
        if br.get("kv_cache_hit_pct") is not None:
            kv_pcts.append(float(br["kv_cache_hit_pct"]))
        all_tools.extend(br.get("tool_calls") or [])
        if br.get("ok") and canon:
            canon_counts[canon] += 1
            if oracle_clean:
                oracle_verified_counts[canon] += 1
            prev = best_by_canon.get(canon)
            if prev is None or (oracle_clean and not prev.get("_oracle_clean")):
                best_by_canon[canon] = {"answer": ans_raw, "_oracle_clean": oracle_clean, "idx": idx}
        branch_summaries.append({
            "branch": idx,
            "ok": bool(br.get("ok")),
            "canon": canon,
            "oracles_executed": o_run,
            "oracles_passed": o_pass,
            "kv_cache_hit_pct": br.get("kv_cache_hit_pct", 0.0),
            "wall_s": br.get("wall_s", 0.0),
            "completion_tokens": int(u.get("completion_tokens") or 0),
        })

    winning_canon = ""
    consensus_votes = 0
    verified_winner = False
    if oracle_verified_counts:
        winning_canon, consensus_votes = oracle_verified_counts.most_common(1)[0]
        verified_winner = consensus_votes >= req_consensus
    elif canon_counts:
        winning_canon, consensus_votes = canon_counts.most_common(1)[0]

    escalated = bool(force_critic or not verified_winner)
    critic_summary: Optional[Dict[str, Any]] = None
    final_answer = (best_by_canon.get(winning_canon) or {}).get("answer") or ""
    if not final_answer:
        final_answer = next((str(br.get("answer") or "") for br in branch_results if br.get("ok") and br.get("answer")), "")

    if escalated:
        rem_critic = max(20.0, float(timeout_s) - (time.monotonic() - sess_t0))
        dossier_lines = [
            "=== ORIGINAL PROBLEM ===",
            task.strip(),
            "",
            f"=== {k} PARALLEL LOCAL BRANCH CANDIDATES (Adjudicate & Verify Independently) ===",
        ]
        for idx, br in enumerate(branch_results):
            canon = branch_summaries[idx]["canon"]
            o_run = branch_summaries[idx]["oracles_executed"]
            o_pass = branch_summaries[idx]["oracles_passed"]
            ans_clip = str(br.get("answer") or br.get("error") or "(empty)")[:900]
            forks_prev = "; ".join(
                f"{f.get('type')}(ok={f.get('ok')}): {str(f.get('output_preview') or '')[:180]}"
                for f in (br.get("forks") or [])[:4]
            )
            dossier_lines.append(
                f"- Branch {idx}: canon=`{canon}` oracles={o_pass}/{o_run} wall={br.get('wall_s', 0)}s\n"
                f"  Forks: {forks_prev or 'none'}\n  Answer: {ans_clip}"
            )
        dossier_lines.append(
            "\nYou are the cross-card Adversarial Critic & Synthesizer. Identify any subtle flaw or edge case "
            "across the branches, run your own `<fork type=\"sympy\">` or `<fork type=\"python\">` check mid-`<think>` "
            "if ANY ambiguity remains, and emit the single authoritative verified answer."
        )
        critic_res = run_midthink_session(
            task="\n".join(dossier_lines),
            primary_base_url=eff_critic_url,
            primary_model_id=eff_critic_mid,
            primary_alias=eff_critic_alias,
            effort=eff_critic,
            cross_base_url=swarm_base_url,
            cross_model_id=swarm_model_id,
            cross_alias=swarm_alias,
            max_rounds=3,
            allow_python=allow_python,
            allow_bash=allow_bash,
            allow_lean4=allow_lean4,
            cwd=cwd,
            timeout_s=rem_critic,
            stream_fn=stream_fn,
            python_fn=python_fn,
            bash_fn=bash_fn,
            lean4_fn=lean4_fn,
        )
        cu = critic_res.get("usage") or {}
        tot_comp_tok += int(cu.get("completion_tokens") or 0)
        tot_reason_tok += int(cu.get("reasoning_tokens") or 0)
        tot_prompt_tok += int(cu.get("prompt_tokens") or 0)
        tot_cached_tok += int(cu.get("cached_tokens") or 0)
        tot_oracles_run += int(critic_res.get("oracles_executed") or 0)
        tot_oracles_pass += int(critic_res.get("oracles_passed") or 0)
        all_tools.extend(critic_res.get("tool_calls") or [])
        if critic_res.get("ok") and critic_res.get("answer"):
            final_answer = str(critic_res["answer"])
        critic_summary = {
            "ok": bool(critic_res.get("ok")),
            "alias": eff_critic_alias,
            "effort": eff_critic,
            "oracles_executed": int(critic_res.get("oracles_executed") or 0),
            "oracles_passed": int(critic_res.get("oracles_passed") or 0),
            "wall_s": critic_res.get("wall_s", 0.0),
            "completion_tokens": int(cu.get("completion_tokens") or 0),
        }

    wall_s = round(time.monotonic() - sess_t0, 3)
    stage1_wall = max([float(b.get("wall_s") or 0.0) for b in branch_summaries] or [wall_s])
    stage1_tok = sum(int(b.get("completion_tokens") or 0) for b in branch_summaries)
    agg_tok_s = round(tot_comp_tok / wall_s, 1) if wall_s > 0 else 0.0
    swarm_tok_s = round(stage1_tok / stage1_wall, 1) if stage1_wall > 0 else 0.0
    mean_kv = round(sum(kv_pcts) / len(kv_pcts), 1) if kv_pcts else (
        round(100.0 * tot_cached_tok / tot_prompt_tok, 1) if tot_prompt_tok > 0 else 0.0
    )

    out_rec = {
        "ok": bool(final_answer),
        "answer": final_answer,
        "k_branches": k,
        "swarm_alias": swarm_alias,
        "swarm_model": swarm_model_id,
        "swarm_effort": eff_swarm,
        "critic_alias": eff_critic_alias,
        "critic_model": eff_critic_mid,
        "critic_effort": eff_critic,
        "escalated_to_critic": escalated,
        "consensus_canon": winning_canon,
        "consensus_votes": consensus_votes,
        "consensus_ratio": round(consensus_votes / k, 3),
        "verified_early_exit": bool(verified_winner and not escalated),
        "total_oracles_run": tot_oracles_run,
        "total_oracles_passed": tot_oracles_pass,
        "mean_kv_cache_hit_pct": mean_kv,
        "swarm_aggregate_tok_s": swarm_tok_s,
        "aggregate_completion_tok": tot_comp_tok,
        "aggregate_tok_s": agg_tok_s,
        "branches": branch_summaries,
        "critic_summary": critic_summary,
        "tool_calls": all_tools,
        "usage": {
            "prompt_tokens": tot_prompt_tok,
            "cached_tokens": tot_cached_tok,
            "completion_tokens": tot_comp_tok,
            "reasoning_tokens": tot_reason_tok,
            "output": tot_comp_tok,
            "reasoning": tot_reason_tok,
        },
        "wall_s": wall_s,
    }
    if log_path is not None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "hyperthink_summary", **out_rec}, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"[midthink] hyperthink log write failed: {exc}", file=sys.stderr)
    return out_rec
