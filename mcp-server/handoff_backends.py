#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""On-Demand Handoff Backends (`codex`, `grok`, `claude`, `custom-api`) +
Real-Time Live Stream Log Parser + Per-Lane tok/s Calculator.

Security Law (Fail-Closed):
  - `custom-api` accepts ONLY `api_key_env` (env var name) OR `secret_cmd_name`
    (invoked via `external secret hook (`SWARM_SECRET_CMD`)`). Raw secrets/keys/tokens are strictly
    rejected, never persisted, and scrubbed from every log/output/error string.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from worker_exec import _sanitized_worker_env as _base_sanitized_env
    from worker_exec import redact_secrets as _worker_redact_secrets
except Exception:
    _base_sanitized_env = None
    _worker_redact_secrets = None

PI_LOCAL_BIN = (Path.home() / ".local/bin/pi-local")
OMP_BIN = (Path.home() / ".local/bin/omp")
CODEX_BIN = (Path.home() / ".local/bin/codex")
GROK_BIN = (Path.home() / ".local/bin/grok")
XAI_BIN = (Path.home() / ".local/bin/xai")
CLAUDE_BIN = (Path.home() / ".local/bin/claude")
SWARM_SECRET_CMD = Path(os.environ.get("SWARM_SECRET_CMD", "")) if os.environ.get("SWARM_SECRET_CMD") else Path("/nonexistent-secret-cmd")

_ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_SECRET_CMD_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_FORBIDDEN_RAW_SECRET_KEYS = frozenset({
    "api_key", "apikey", "token", "access_token", "secret", "secret_key",
    "authorization", "bearer", "password", "passwd", "raw_key", "key",
})
_RAW_SECRET_VALUE_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bxai-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._+/=-]{12,}\b"),
    re.compile(r"(?i)\bBasic\s+[A-Za-z0-9._+/=-]{12,}\b"),
    re.compile(r"(?i)\b(?:authorization|x-api-key|api[_-]?key|secret)\s*[:=]\s*['\"]?[A-Za-z0-9._/+=-]{12,}['\"]?"),
)
_LOCAL_LAN_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "127.0.0.1", "127.0.0.1"})
_THINK_TAG_RE = re.compile(r"^\s*(?:<think>.*?</think>\s*|</think>\s*)+", re.S)

_LOG_PARSE_CACHE: Dict[str, Tuple[int, int, Dict[str, Any]]] = {}
_LOG_TAIL_BYTES = 1048576  # 1 MiB tail window -> covers large trailing agent_end lines while keeping <10ms parse


class SecretPolicyError(ValueError):
    """Raised when a caller passes raw credentials or violates fail-closed secret policy."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact_secrets(text: Any) -> str:
    """Redact API keys, Bearer/Basic tokens, and auth header values."""
    if text is None:
        return ""
    s = _worker_redact_secrets(str(text)) if _worker_redact_secrets is not None else str(text)
    for pat in _RAW_SECRET_VALUE_RES:
        s = pat.sub("[REDACTED]", s)
    return s


def _looks_like_raw_secret(val: str) -> bool:
    if not val:
        return False
    for pat in _RAW_SECRET_VALUE_RES:
        if pat.search(val):
            return True
    return False


def _clean_text(raw: str) -> str:
    if not raw:
        return ""
    s = raw
    if "</think>" in s:
        after = s.rsplit("</think>", 1)[1].strip()
        if after:
            s = after
    s = _THINK_TAG_RE.sub("", s).strip()
    return redact_secrets(s)


def _append_log_event(log_path: Optional[Path], event: Dict[str, Any]) -> None:
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    sanitized = json.loads(redact_secrets(json.dumps(event, ensure_ascii=False)))
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(sanitized, ensure_ascii=False) + "\n")
        fh.flush()


def _sanitized_handoff_env(
    readonly: bool,
    extra_keep: Optional[Sequence[str]] = None,
) -> Dict[str, str]:
    if _base_sanitized_env is not None:
        env = _base_sanitized_env(readonly=readonly)
    else:
        env = {
            k: os.environ[k]
            for k in ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TERM", "TMPDIR")
            if k in os.environ
        }
    for k in extra_keep or ():
        if k in os.environ and os.environ[k]:
            env[k] = os.environ[k]
    return env


async def _terminate_proc_group(proc: asyncio.subprocess.Process, grace_s: float = 2.0) -> None:
    if proc.returncode is not None:
        return
    import signal

    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=grace_s)
    except asyncio.TimeoutError:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Backend Discovery
# ---------------------------------------------------------------------------

def _is_exec(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def list_handoff_backends() -> List[Dict[str, Any]]:
    """Report live availability of local and on-demand external handoff backends."""
    agy_ok = False
    try:
        import google.antigravity  # type: ignore # noqa: F401
        agy_ok = True
    except Exception:
        agy_ok = False

    pi_ok = _is_exec(PI_LOCAL_BIN) or bool(shutil.which("pi-local"))
    omp_ok = _is_exec(OMP_BIN) or bool(shutil.which("omp"))
    codex_ok = _is_exec(CODEX_BIN) or bool(shutil.which("codex"))
    grok_ok = _is_exec(GROK_BIN) or bool(shutil.which("grok"))
    xai_ok = _is_exec(XAI_BIN) or bool(shutil.which("xai"))
    claude_ok = _is_exec(CLAUDE_BIN) or bool(shutil.which("claude"))

    return [
        {
            "id": "pi",
            "label": "Pi Local",
            "available": pi_ok,
            "path": str(PI_LOCAL_BIN) if _is_exec(PI_LOCAL_BIN) else (shutil.which("pi-local") or ""),
            "streaming": True,
            "local_only": True,
            "protocols": ["pi-json"],
        },
        {
            "id": "omp",
            "label": "Oh-My-Pi (OMP)",
            "available": omp_ok,
            "path": str(OMP_BIN) if _is_exec(OMP_BIN) else (shutil.which("omp") or ""),
            "streaming": True,
            "local_only": True,
            "protocols": ["pi-json"],
        },
        {
            "id": "agy-sdk",
            "label": "Antigravity Python SDK",
            "available": agy_ok,
            "path": "google.antigravity",
            "streaming": False,
            "local_only": True,
            "protocols": ["agy-sdk"],
        },
        {
            "id": "codex",
            "label": "Codex CLI (`codex exec --json`)",
            "available": codex_ok,
            "path": str(CODEX_BIN) if _is_exec(CODEX_BIN) else (shutil.which("codex") or ""),
            "streaming": True,
            "local_only": False,
            "protocols": ["codex-jsonl"],
        },
        {
            "id": "grok",
            "label": "Grok CLI + xAI Search (`grok -p` / `xai`)",
            "available": grok_ok or xai_ok,
            "path": str(GROK_BIN) if _is_exec(GROK_BIN) else (shutil.which("grok") or ""),
            "xai_available": xai_ok,
            "xai_path": str(XAI_BIN) if _is_exec(XAI_BIN) else (shutil.which("xai") or ""),
            "streaming": grok_ok,
            "local_only": False,
            "protocols": ["grok-stream-json", "xai-json"],
        },
        {
            "id": "claude",
            "label": "Claude Code CLI (`claude -p --output-format stream-json`)",
            "available": claude_ok,
            "path": str(CLAUDE_BIN) if _is_exec(CLAUDE_BIN) else (shutil.which("claude") or ""),
            "streaming": True,
            "local_only": False,
            "protocols": ["claude-stream-json"],
        },
        {
            "id": "custom-api",
            "label": "Custom OpenAI / Anthropic SSE Endpoint",
            "available": True,
            "path": "builtin-sse",
            "streaming": True,
            "local_only": False,
            "protocols": ["openai-sse", "anthropic-sse"],
            "auth_modes": ["api_key_env", "secret_cmd_name", "local_lan_no_auth"],
        },
    ]


# ---------------------------------------------------------------------------
# Command Builders & Event Normalizers (Codex / Grok / Claude)
# ---------------------------------------------------------------------------

def build_codex_command(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    sandbox: Optional[str] = None,
    ephemeral: bool = True,
    extra_args: Optional[Sequence[str]] = None,
) -> List[str]:
    """Build exact non-interactive `codex exec --json -C <cwd>` invocation."""
    exe = str(CODEX_BIN) if _is_exec(CODEX_BIN) else (shutil.which("codex") or str(CODEX_BIN))
    sb = sandbox or ("read-only" if readonly else "workspace-write")
    cmd = [exe, "exec", "--json", "--skip-git-repo-check", "-C", str(cwd), "-s", sb]
    if ephemeral:
        cmd.append("--ephemeral")
    if model:
        cmd.extend(["-m", str(model)])
    if extra_args:
        cmd.extend(str(a) for a in extra_args)
    cmd.append(prompt)
    return cmd


def normalize_codex_event(ev: Dict[str, Any], ts: Optional[float] = None) -> List[Dict[str, Any]]:
    """Normalize Codex `--json` JSONL events into unified stream events."""
    now = ts if ts is not None else time.time()
    out: List[Dict[str, Any]] = []
    etype = str(ev.get("type") or "").strip()

    item = ev.get("item") if isinstance(ev.get("item"), dict) else None
    if item is not None:
        itype = str(item.get("type") or "").lower()
        if itype in ("reasoning", "thinking"):
            txt = str(item.get("text") or item.get("summary") or "")
            if txt:
                out.append({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": txt, "ts": now})
        elif itype in ("agent_message", "assistant_message", "message"):
            txt = str(item.get("text") or item.get("content") or "")
            if txt and etype in ("item.completed", "item.updated", "message"):
                out.append({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": txt, "ts": now})
        elif itype in ("command_execution", "mcp_tool_call", "function_call", "tool_call"):
            tname = str(item.get("tool") or item.get("name") or itype)
            if etype == "item.started":
                out.append({"type": "tool_start", "tool_name": tname, "args": str(item.get("command") or item.get("arguments") or "")[:200], "ts": now})
            elif etype == "item.completed":
                out.append({"type": "tool_end", "tool_name": tname, "ts": now})

    if etype in ("agent_message_delta", "response.output_text.delta", "text_delta") and ev.get("delta"):
        out.append({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": str(ev["delta"]), "ts": now})
    elif etype in ("reasoning_delta", "response.reasoning_summary_text.delta", "thinking_delta") and ev.get("delta"):
        out.append({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": str(ev["delta"]), "ts": now})
    elif etype == "turn.completed" and isinstance(ev.get("usage"), dict):
        out.append({"type": "usage", "usage": ev["usage"], "ts": now})
    return out


def build_grok_command(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    mode: str = "grok",
    effort: Optional[str] = None,
    max_turns: Optional[int] = None,
) -> List[str]:
    """Build exact non-interactive `grok -p` or `xai <subcmd>` invocation."""
    mode_low = (mode or "grok").strip().lower()
    if mode_low.startswith("xai"):
        exe = str(XAI_BIN) if _is_exec(XAI_BIN) else (shutil.which("xai") or str(XAI_BIN))
        sub = mode_low.split("-", 1)[1] if "-" in mode_low else "web"
        if sub not in ("ask", "web", "research", "x", "pulse", "sentiment", "review"):
            sub = "web"
        cmd = [exe, sub, "--json"]
        if model:
            cmd.extend(["--model", str(model)])
        if effort in ("low", "high"):
            cmd.extend(["--effort", effort])
        cmd.append(prompt)
        return cmd

    exe = str(GROK_BIN) if _is_exec(GROK_BIN) else (shutil.which("grok") or str(GROK_BIN))
    cmd = [
        exe,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--cwd",
        str(cwd),
        "--no-memory",
    ]
    if readonly:
        cmd.extend(["--permission-mode", "plan", "--tools", "read,grep,find,ls"])
    else:
        cmd.extend(["--permission-mode", "bypassPermissions", "--always-approve"])
    if model:
        cmd.extend(["--model", str(model)])
    if effort in ("low", "medium", "high"):
        cmd.extend(["--reasoning-effort", effort])
    if max_turns and int(max_turns) > 0:
        cmd.extend(["--max-turns", str(int(max_turns))])
    return cmd


def build_claude_command(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    max_turns: Optional[int] = None,
) -> List[str]:
    """Build exact non-interactive `claude -p --output-format stream-json` invocation."""
    exe = str(CLAUDE_BIN) if _is_exec(CLAUDE_BIN) else (shutil.which("claude") or str(CLAUDE_BIN))
    cmd = [
        exe,
        "-p",
        "--verbose",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--no-session-persistence",
    ]
    if readonly:
        cmd.extend(["--permission-mode", "plan", "--restricted"])
    else:
        cmd.extend(["--permission-mode", "bypassPermissions"])
    if model:
        cmd.extend(["--model", str(model)])
    if max_turns and int(max_turns) > 0:
        cmd.extend(["--max-turns", str(int(max_turns))])
    cmd.append(prompt)
    return cmd


def _normalize_stream_json_event(ev: Dict[str, Any], ts: Optional[float] = None) -> List[Dict[str, Any]]:
    """Normalize Anthropic/Grok `stream-json` events into unified stream events."""
    now = ts if ts is not None else time.time()
    out: List[Dict[str, Any]] = []
    etype = str(ev.get("type") or "")

    # Partial streaming envelope: {"type":"stream_event","event":{...}}
    inner = ev.get("event") if etype == "stream_event" and isinstance(ev.get("event"), dict) else ev
    itype = str(inner.get("type") or "")

    if itype == "content_block_delta":
        delta = inner.get("delta") if isinstance(inner.get("delta"), dict) else {}
        dtype = str(delta.get("type") or "")
        if dtype == "thinking_delta" and delta.get("thinking"):
            out.append({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": str(delta["thinking"]), "ts": now})
        elif dtype == "text_delta" and delta.get("text"):
            out.append({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": str(delta["text"]), "ts": now})
    elif itype == "content_block_start":
        cb = inner.get("content_block") if isinstance(inner.get("content_block"), dict) else {}
        if cb.get("type") == "tool_use":
            out.append({"type": "tool_start", "tool_name": str(cb.get("name") or "tool"), "ts": now})
    elif etype == "assistant" and isinstance(ev.get("message"), dict):
        msg = ev["message"]
        for blk in msg.get("content") or []:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "thinking" and blk.get("thinking"):
                out.append({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": str(blk["thinking"]), "ts": now})
            elif btype == "text" and blk.get("text"):
                out.append({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": str(blk["text"]), "ts": now})
            elif btype == "tool_use":
                out.append({"type": "tool_start", "tool_name": str(blk.get("name") or "tool"), "ts": now})
    elif etype == "result":
        if ev.get("result"):
            out.append({"type": "result_text", "text": str(ev["result"]), "usage": ev.get("usage") or {}, "ts": now})
    return out


async def _run_cli_stream_handoff(
    *,
    backend: str,
    cmd: List[str],
    cwd: Path,
    log_path: Optional[Path],
    env: Dict[str, str],
    model: str,
    timeout_s: int,
    normalizer: Any,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    _append_log_event(log_path, {"type": "stream_start", "backend": backend, "provider": backend, "model": model, "ts": time.time()})

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        limit=8 * 1024 * 1024,
    )

    thinking_parts: List[str] = []
    text_parts: List[str] = []
    tool_calls: List[str] = []
    usage: Dict[str, Any] = {}
    final_result_text = ""
    raw_lines: List[str] = []
    stderr_chunks: List[bytes] = []
    timed_out = False

    async def _drain_stderr() -> None:
        assert proc.stderr is not None
        while True:
            ch = await proc.stderr.read(8192)
            if not ch:
                break
            if sum(len(c) for c in stderr_chunks) < 65536:
                stderr_chunks.append(ch)

    async def _read_stdout() -> None:
        nonlocal usage, final_result_text
        assert proc.stdout is not None
        while True:
            lb = await proc.stdout.readline()
            if not lb:
                break
            line = lb.decode("utf-8", "replace").strip()
            if not line:
                continue
            if not line.startswith("{"):
                if len(raw_lines) < 200:
                    raw_lines.append(line)
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            for nev in normalizer(ev, time.time()):
                ntype = nev.get("type")
                if ntype == "stream_delta":
                    if nev.get("delta_type") == "thinking_delta":
                        thinking_parts.append(str(nev.get("delta") or ""))
                    else:
                        text_parts.append(str(nev.get("delta") or ""))
                    _append_log_event(log_path, nev)
                elif ntype == "tool_start":
                    tname = str(nev.get("tool_name") or "tool")
                    tool_calls.append(tname)
                    _append_log_event(log_path, nev)
                elif ntype == "tool_end":
                    _append_log_event(log_path, nev)
                elif ntype == "usage" and isinstance(nev.get("usage"), dict):
                    usage = nev["usage"]
                elif ntype == "result_text":
                    final_result_text = str(nev.get("text") or "")
                    if isinstance(nev.get("usage"), dict) and nev["usage"]:
                        usage = nev["usage"]

    stderr_task = asyncio.create_task(_drain_stderr())
    try:
        await asyncio.wait_for(_read_stdout(), timeout=max(5, int(timeout_s)))
        await asyncio.wait_for(proc.wait(), timeout=5.0)
    except asyncio.TimeoutError:
        timed_out = True
        await _terminate_proc_group(proc)
    finally:
        if not stderr_task.done():
            try:
                await asyncio.wait_for(stderr_task, timeout=2.0)
            except Exception:
                stderr_task.cancel()

    elapsed_s = round(time.perf_counter() - t0, 3)
    rc = proc.returncode if proc.returncode is not None else -1
    stderr_text = redact_secrets(b"".join(stderr_chunks).decode("utf-8", "replace")).strip()
    answer = _clean_text(final_result_text or "".join(text_parts) or "\n".join(raw_lines))
    thinking = redact_secrets("".join(thinking_parts))

    _append_log_event(log_path, {
        "type": "final",
        "backend": backend,
        "provider": backend,
        "model": model,
        "text": answer,
        "thinking": thinking,
        "usage": usage,
        "duration_ms": round(elapsed_s * 1000.0, 2),
        "ts": time.time(),
    })

    if timed_out:
        status = "TIMEOUT"
        err = f"{backend} exceeded timeout_s={timeout_s}"
    elif rc == 0 and answer:
        status = "DONE"
        err = None
    elif rc == 0:
        status = "DONE_EMPTY"
        err = None
    else:
        status = "ERROR"
        err = stderr_text[-800:] or f"{backend} exited rc={rc}"

    return {
        "status": status,
        "backend": backend,
        "model": model,
        "exit_code": rc,
        "elapsed_s": elapsed_s,
        "answer": answer,
        "thinking": thinking,
        "tool_calls": tool_calls[:50],
        "usage": usage,
        "log_path": str(log_path) if log_path else None,
        "error": redact_secrets(err) if err else None,
    }


async def run_codex_handoff(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    timeout_s: int = 300,
    log_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run Codex CLI (`codex exec --json -C <cwd>`) and stream unified JSONL events."""
    cmd = build_codex_command(prompt, cwd, model=model, readonly=readonly)
    if not _is_exec(Path(cmd[0])) and not shutil.which("codex"):
        return {"status": "ERROR", "backend": "codex", "answer": "", "error": f"codex binary not found at {cmd[0]}"}
    env = _sanitized_handoff_env(readonly=readonly, extra_keep=("OPENAI_API_KEY", "CODEX_HOME"))
    return await _run_cli_stream_handoff(
        backend="codex",
        cmd=cmd,
        cwd=Path(cwd),
        log_path=Path(log_path) if log_path else None,
        env=env,
        model=model or "codex-default",
        timeout_s=timeout_s,
        normalizer=normalize_codex_event,
    )


async def run_grok_handoff(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    mode: str = "grok",
    effort: Optional[str] = None,
    max_turns: Optional[int] = None,
    timeout_s: int = 300,
    log_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run Grok CLI (`grok -p` or `xai <subcmd>`) and stream unified JSONL events."""
    cmd = build_grok_command(
        prompt, cwd, model=model, readonly=readonly, mode=mode, effort=effort, max_turns=max_turns
    )
    if not _is_exec(Path(cmd[0])) and not shutil.which(Path(cmd[0]).name):
        return {"status": "ERROR", "backend": "grok", "answer": "", "error": f"{cmd[0]} binary not found"}
    env = _sanitized_handoff_env(readonly=readonly, extra_keep=("XAI_API_KEY", "GROK_API_KEY", "GROK_SANDBOX"))

    def _norm_grok_or_xai(ev: Dict[str, Any], ts: float) -> List[Dict[str, Any]]:
        if mode.lower().startswith("xai"):
            txt = str(ev.get("text") or ev.get("answer") or ev.get("content") or "")
            res: List[Dict[str, Any]] = []
            if txt:
                res.append({"type": "result_text", "text": txt, "usage": ev.get("usage") or {}, "ts": ts})
            return res
        return _normalize_stream_json_event(ev, ts)

    return await _run_cli_stream_handoff(
        backend="grok",
        cmd=cmd,
        cwd=Path(cwd),
        log_path=Path(log_path) if log_path else None,
        env=env,
        model=model or ("xai" if mode.lower().startswith("xai") else "grok-default"),
        timeout_s=timeout_s,
        normalizer=_norm_grok_or_xai,
    )


async def run_claude_handoff(
    prompt: str,
    cwd: str | Path,
    *,
    model: Optional[str] = None,
    readonly: bool = False,
    max_turns: Optional[int] = None,
    timeout_s: int = 300,
    log_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run Claude Code CLI (`claude -p --output-format stream-json`) and stream JSONL."""
    cmd = build_claude_command(prompt, cwd, model=model, readonly=readonly, max_turns=max_turns)
    if not _is_exec(Path(cmd[0])) and not shutil.which("claude"):
        return {"status": "ERROR", "backend": "claude", "answer": "", "error": f"claude binary not found at {cmd[0]}"}
    env = _sanitized_handoff_env(readonly=readonly, extra_keep=("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"))
    return await _run_cli_stream_handoff(
        backend="claude",
        cmd=cmd,
        cwd=Path(cwd),
        log_path=Path(log_path) if log_path else None,
        env=env,
        model=model or "claude-default",
        timeout_s=timeout_s,
        normalizer=_normalize_stream_json_event,
    )


# ---------------------------------------------------------------------------
# Custom-API Streaming SSE Runner (Fail-Closed Security)
# ---------------------------------------------------------------------------

def validate_custom_api_auth_spec(
    *,
    base_url: str,
    api_key_env: str = "",
    secret_cmd_name: str = "",
    extra_headers: Optional[Dict[str, str]] = None,
    **forbidden_kwargs: Any,
) -> Dict[str, str]:
    """Fail-closed auth validator: accepts ONLY `api_key_env` or `secret_cmd_name`."""
    for bad_k, bad_v in forbidden_kwargs.items():
        if bad_k.lower() in _FORBIDDEN_RAW_SECRET_KEYS or (isinstance(bad_v, str) and _looks_like_raw_secret(bad_v)):
            raise SecretPolicyError(
                f"Fail-closed secret policy violation: raw secret parameter {bad_k!r} is forbidden; "
                "use `api_key_env` or `secret_cmd_name`."
            )

    if extra_headers:
        for hk, hv in extra_headers.items():
            if hk.lower() in ("authorization", "x-api-key", "api-key") or _looks_like_raw_secret(str(hv)):
                raise SecretPolicyError(
                    f"Fail-closed secret policy violation: auth header {hk!r} must not contain raw credentials."
                )

    env_name = (api_key_env or "").strip()
    sec_name = (secret_cmd_name or "").strip()
    if env_name and sec_name:
        raise SecretPolicyError("Specify either `api_key_env` OR `secret_cmd_name`, not both.")

    if env_name:
        if _looks_like_raw_secret(env_name) or not _ENV_NAME_RE.match(env_name):
            raise SecretPolicyError(
                f"Fail-closed secret policy violation: `api_key_env` must be an uppercase env var name, got {redact_secrets(env_name)!r}."
            )
        return {"mode": "env", "ref": env_name}

    if sec_name:
        if _looks_like_raw_secret(sec_name) or not _SECRET_CMD_NAME_RE.match(sec_name):
            raise SecretPolicyError(
                f"Fail-closed secret policy violation: invalid `secret_cmd_name` {redact_secrets(sec_name)!r}."
            )
        return {"mode": "orchee", "ref": sec_name}

    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if host in _LOCAL_LAN_HOSTS:
        return {"mode": "none", "ref": ""}
    raise SecretPolicyError(
        f"Non-local endpoint {base_url!r} requires `api_key_env` or `secret_cmd_name`."
    )


def _build_sse_endpoint_url(base_url: str, protocol: str) -> str:
    b = base_url.rstrip("/")
    if protocol == "anthropic":
        if b.endswith("/v1/messages") or b.endswith("/messages"):
            return b
        return f"{b}/messages" if b.endswith("/v1") else f"{b}/v1/messages"
    if b.endswith("/v1/chat/completions") or b.endswith("/chat/completions"):
        return b
    return f"{b}/chat/completions" if b.endswith("/v1") else f"{b}/v1/chat/completions"


def _stream_sse_sync(
    *,
    url: str,
    protocol: str,
    model: str,
    messages: List[Dict[str, Any]],
    api_key: str,
    system_prompt: str = "",
    temperature: Optional[float] = None,
    max_tokens: int = 131072,
    timeout_s: int = 180,
    extra_headers: Optional[Dict[str, str]] = None,
    log_path: Optional[Path] = None,
    emit_stdout: bool = False,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": "local-llm-swarm-mcp/1.0",
    }
    if extra_headers:
        for k, v in extra_headers.items():
            headers[str(k)] = str(v)

    if protocol == "anthropic":
        if api_key:
            headers["x-api-key"] = api_key
        headers.setdefault("anthropic-version", "2023-06-01")
        body: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": int(max_tokens),
            "stream": True,
        }
        if system_prompt:
            body["system"] = system_prompt
    else:
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        oai_msgs = list(messages)
        if system_prompt and not any(m.get("role") == "system" for m in oai_msgs):
            oai_msgs = [{"role": "system", "content": system_prompt}] + oai_msgs
        body = {
            "model": model,
            "messages": oai_msgs,
            "max_tokens": int(max_tokens),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
    if temperature is not None:
        body["temperature"] = float(temperature)

    def _emit(ev: Dict[str, Any]) -> None:
        if log_path is not None:
            _append_log_event(log_path, ev)
        if emit_stdout:
            sys.stdout.write(redact_secrets(json.dumps(ev, ensure_ascii=False)) + "\n")
            sys.stdout.flush()

    _emit({"type": "stream_start", "backend": "custom-api", "provider": protocol, "model": model, "ts": time.time()})

    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    thinking_parts: List[str] = []
    text_parts: List[str] = []
    tool_calls: List[str] = []
    usage: Dict[str, Any] = {}

    try:
        with urllib.request.urlopen(req, timeout=max(5, int(timeout_s))) as resp:
            cur_event = ""
            while True:
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line or line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    cur_event = line[6:].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                data_s = line[5:].strip()
                if data_s == "[DONE]":
                    break
                try:
                    payload = json.loads(data_s)
                except Exception:
                    continue
                if not isinstance(payload, dict):
                    continue

                now_ts = time.time()
                if protocol == "anthropic":
                    ptype = str(payload.get("type") or cur_event)
                    if ptype == "content_block_start":
                        cb = payload.get("content_block") or {}
                        if cb.get("type") == "tool_use":
                            tname = str(cb.get("name") or "tool")
                            tool_calls.append(tname)
                            _emit({"type": "tool_start", "tool_name": tname, "ts": now_ts})
                    elif ptype == "content_block_delta":
                        delta = payload.get("delta") or {}
                        dtype = delta.get("type")
                        if dtype == "thinking_delta" and delta.get("thinking"):
                            d = str(delta["thinking"])
                            thinking_parts.append(d)
                            _emit({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": d, "ts": now_ts})
                        elif dtype == "text_delta" and delta.get("text"):
                            d = str(delta["text"])
                            text_parts.append(d)
                            _emit({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": d, "ts": now_ts})
                    elif ptype == "message_delta" and isinstance(payload.get("usage"), dict):
                        usage.update(payload["usage"])
                    elif ptype == "message_start" and isinstance((payload.get("message") or {}).get("usage"), dict):
                        usage.update(payload["message"]["usage"])
                else:
                    if isinstance(payload.get("usage"), dict):
                        usage.update(payload["usage"])
                    choices = payload.get("choices") or []
                    if choices and isinstance(choices[0], dict):
                        delta = choices[0].get("delta") or {}
                        rc = delta.get("reasoning_content") or delta.get("reasoning")
                        if rc:
                            d = str(rc)
                            thinking_parts.append(d)
                            _emit({"type": "stream_delta", "delta_type": "thinking_delta", "channel": "thinking", "delta": d, "ts": now_ts})
                        ct = delta.get("content")
                        if ct:
                            d = str(ct)
                            text_parts.append(d)
                            _emit({"type": "stream_delta", "delta_type": "text_delta", "channel": "text", "delta": d, "ts": now_ts})
                        for tc in delta.get("tool_calls") or []:
                            if isinstance(tc, dict):
                                fn = (tc.get("function") or {}).get("name")
                                if fn:
                                    tool_calls.append(str(fn))
                                    _emit({"type": "tool_start", "tool_name": str(fn), "ts": now_ts})
    except urllib.error.HTTPError as exc:
        elapsed_s = round(time.perf_counter() - t0, 3)
        err_body = ""
        try:
            err_body = exc.read(1024).decode("utf-8", "replace")
        except Exception:
            pass
        err_msg = redact_secrets(f"HTTP {exc.code}: {err_body or exc.reason}")
        _emit({"type": "final", "backend": "custom-api", "provider": protocol, "model": model, "text": "", "thinking": redact_secrets("".join(thinking_parts)), "usage": usage, "error": err_msg, "duration_ms": round(elapsed_s * 1000.0, 2), "ts": time.time()})
        return {"status": "ERROR", "backend": "custom-api", "model": model, "elapsed_s": elapsed_s, "answer": "", "thinking": redact_secrets("".join(thinking_parts)), "tool_calls": tool_calls, "usage": usage, "error": err_msg}
    except Exception as exc:
        elapsed_s = round(time.perf_counter() - t0, 3)
        err_msg = redact_secrets(f"{type(exc).__name__}: {exc}")
        _emit({"type": "final", "backend": "custom-api", "provider": protocol, "model": model, "text": "", "thinking": redact_secrets("".join(thinking_parts)), "usage": usage, "error": err_msg, "duration_ms": round(elapsed_s * 1000.0, 2), "ts": time.time()})
        return {"status": "ERROR", "backend": "custom-api", "model": model, "elapsed_s": elapsed_s, "answer": "", "thinking": redact_secrets("".join(thinking_parts)), "tool_calls": tool_calls, "usage": usage, "error": err_msg}

    elapsed_s = round(time.perf_counter() - t0, 3)
    answer = _clean_text("".join(text_parts))
    thinking = redact_secrets("".join(thinking_parts))
    _emit({
        "type": "final",
        "backend": "custom-api",
        "provider": protocol,
        "model": model,
        "text": answer,
        "thinking": thinking,
        "usage": usage,
        "duration_ms": round(elapsed_s * 1000.0, 2),
        "ts": time.time(),
    })
    return {
        "status": "DONE" if answer else "DONE_EMPTY",
        "backend": "custom-api",
        "protocol": protocol,
        "model": model,
        "elapsed_s": elapsed_s,
        "answer": answer,
        "thinking": thinking,
        "tool_calls": tool_calls[:50],
        "usage": usage,
        "log_path": str(log_path) if log_path else None,
        "error": None,
    }


async def run_custom_api_handoff(
    prompt: str,
    *,
    base_url: str,
    model: str,
    protocol: str = "openai",
    api_key_env: str = "",
    secret_cmd_name: str = "",
    system_prompt: str = "",
    messages: Optional[List[Dict[str, Any]]] = None,
    temperature: Optional[float] = None,
    max_tokens: int = 131072,
    timeout_s: int = 180,
    extra_headers: Optional[Dict[str, str]] = None,
    log_path: Optional[str | Path] = None,
    **forbidden_kwargs: Any,
) -> Dict[str, Any]:
    """Stream SSE responses from any OpenAI- or Anthropic-compatible API to `log_path`."""
    auth = validate_custom_api_auth_spec(
        base_url=base_url,
        api_key_env=api_key_env,
        secret_cmd_name=secret_cmd_name,
        extra_headers=extra_headers,
        **forbidden_kwargs,
    )
    proto = (protocol or "openai").strip().lower()
    if proto not in ("openai", "anthropic"):
        raise ValueError(f"Unsupported protocol {protocol!r} (expected 'openai' or 'anthropic')")

    url = _build_sse_endpoint_url(base_url, proto)
    msg_list = list(messages) if messages else [{"role": "user", "content": prompt}]
    lp = Path(log_path) if log_path else None

    if auth["mode"] == "orchee":
        if not _is_exec(SWARM_SECRET_CMD) and not os.environ.get("SWARM_SECRET_CMD", ""):
            return {"status": "ERROR", "backend": "custom-api", "answer": "", "error": "External secret command not configured (set SWARM_SECRET_CMD or use api_key_env)"}
        sec_name = auth["ref"]
        env_var = re.sub(r"[^A-Za-z0-9]", "_", sec_name).upper()
        helper_cfg = json.dumps({
            "url": url,
            "protocol": proto,
            "model": model,
            "messages": msg_list,
            "system_prompt": system_prompt,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout_s": timeout_s,
            "extra_headers": extra_headers or {},
            "env_var": env_var,
            "module_dir": str(Path(__file__).resolve().parent),
        })
        runner_code = (
            "import json, os, sys; cfg = json.loads(sys.argv[1]); "
            "sys.path.insert(0, cfg['module_dir']); "
            "import handoff_backends as hb; "
            "res = hb._stream_sse_sync("
            "url=cfg['url'], protocol=cfg['protocol'], model=cfg['model'], "
            "messages=cfg['messages'], api_key=os.environ.get(cfg['env_var'], ''), "
            "system_prompt=cfg['system_prompt'], temperature=cfg['temperature'], "
            "max_tokens=cfg['max_tokens'], timeout_s=cfg['timeout_s'], "
            "extra_headers=cfg['extra_headers'], emit_stdout=True); "
            "sys.exit(0 if res.get('status') in ('DONE', 'DONE_EMPTY') else 1)"
        )
        exe = str(SWARM_SECRET_CMD) if _is_exec(SWARM_SECRET_CMD) else "swarm-secret-cmd"
        cmd = [exe, "run", sec_name, "--", sys.executable, "-c", runner_code, helper_cfg]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            env=_sanitized_handoff_env(readonly=False),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        t0 = time.perf_counter()
        final_res: Dict[str, Any] = {"status": "ERROR", "backend": "custom-api", "model": model, "answer": "", "thinking": "", "usage": {}}
        assert proc.stdout is not None
        while True:
            lb = await asyncio.wait_for(proc.stdout.readline(), timeout=max(10, int(timeout_s) + 10))
            if not lb:
                break
            line = lb.decode("utf-8", "replace").strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if lp is not None:
                _append_log_event(lp, ev)
            if ev.get("type") == "final":
                final_res = {
                    "status": "ERROR" if ev.get("error") else ("DONE" if ev.get("text") else "DONE_EMPTY"),
                    "backend": "custom-api",
                    "protocol": proto,
                    "model": model,
                    "elapsed_s": round(time.perf_counter() - t0, 3),
                    "answer": str(ev.get("text") or ""),
                    "thinking": str(ev.get("thinking") or ""),
                    "usage": ev.get("usage") or {},
                    "log_path": str(lp) if lp else None,
                    "error": ev.get("error"),
                }
        await proc.wait()
        if proc.returncode != 0 and not final_res.get("error"):
            err_b = await proc.stderr.read() if proc.stderr else b""
            final_res["error"] = redact_secrets(err_b.decode("utf-8", "replace"))[-600:] or f"swarm-secret-cmd exited rc={proc.returncode}"
        return final_res

    api_key = ""
    if auth["mode"] == "env":
        api_key = os.environ.get(auth["ref"], "")
        if not api_key:
            raise SecretPolicyError(f"Environment variable {auth['ref']!r} is unset or empty.")

    return await asyncio.to_thread(
        _stream_sse_sync,
        url=url,
        protocol=proto,
        model=model,
        messages=msg_list,
        api_key=api_key,
        system_prompt=system_prompt,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_s=timeout_s,
        extra_headers=extra_headers,
        log_path=lp,
        emit_stdout=False,
    )


# ---------------------------------------------------------------------------
# Real-Time Live Stream Log Parser (<5ms)
# ---------------------------------------------------------------------------

def _to_epoch_s(ts_val: Any) -> Optional[float]:
    if ts_val is None:
        return None
    if isinstance(ts_val, (int, float)):
        v = float(ts_val)
        return v / 1000.0 if v > 1e11 else v
    if isinstance(ts_val, str):
        s = ts_val.strip()
        if not s:
            return None
        try:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            return datetime.fromisoformat(s).timestamp()
        except Exception:
            try:
                v = float(s)
                return v / 1000.0 if v > 1e11 else v
            except Exception:
                return None
    return None


def parse_live_stream_lines(
    lines: Iterable[str],
    *,
    started_epoch: Optional[float] = None,
    file_mtime: Optional[float] = None,
    extra_turns_before_tail: int = 0,
    now_epoch: Optional[float] = None,
) -> Dict[str, Any]:
    """Parse pi/omp/codex/grok/custom-api streaming JSONL lines into live UI state."""
    thinking_chunks: List[str] = []
    text_chunks: List[str] = []
    active_tool: Optional[str] = None
    recent_tools: List[str] = []
    model: Optional[str] = None
    provider: Optional[str] = None
    turns_completed = int(extra_turns_before_tail)
    saw_stream = False
    is_closed = False
    first_decode_ts: Optional[float] = None
    last_event_ts: Optional[float] = None
    last_usage: Dict[str, Any] = {}
    total_output_tokens = 0
    turn_output_tokens = 0
    turn_started_new_msg = False

    def _note_ts(ts_raw: Any, is_decode: bool = False) -> None:
        nonlocal first_decode_ts, last_event_ts
        ep = _to_epoch_s(ts_raw)
        if ep is not None:
            last_event_ts = ep
            if is_decode and first_decode_ts is None:
                first_decode_ts = ep

    for raw in lines:
        s = raw.strip()
        if not s or not s.startswith("{"):
            continue
        try:
            ev = json.loads(s)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue

        etype = str(ev.get("type") or "")
        _note_ts(ev.get("timestamp") or ev.get("ts"), is_decode=False)

        if etype == "session":
            saw_stream = True
        elif etype in ("agent_start", "turn_start", "stream_start"):
            saw_stream = True
            is_closed = False
            if ev.get("model"):
                model = str(ev["model"])
            if ev.get("provider"):
                provider = str(ev["provider"])
            if etype == "stream_start" and first_decode_ts is None:
                _note_ts(ev.get("ts"), is_decode=True)
        elif etype == "message_start":
            saw_stream = True
            msg = ev.get("message") or {}
            mrole = str(msg.get("role") or "")
            if mrole == "assistant":
                is_closed = False
                turn_started_new_msg = True
                turn_output_tokens = 0
                thinking_chunks.clear()
                text_chunks.clear()
                if msg.get("model"):
                    model = str(msg["model"])
                if msg.get("provider"):
                    provider = str(msg["provider"])
                _note_ts(msg.get("timestamp") or ev.get("timestamp"), is_decode=True)
        elif etype == "message_update":
            saw_stream = True
            is_closed = False
            ame = ev.get("assistantMessageEvent") or {}
            stype = str(ame.get("type") or "")
            if stype == "thinking_delta":
                thinking_chunks.append(str(ame.get("delta") or ""))
            elif stype == "text_delta":
                text_chunks.append(str(ame.get("delta") or ""))
            elif stype == "toolcall_start":
                tname = str(ame.get("toolName") or ame.get("name") or "tool")
                active_tool = tname
                if not recent_tools or recent_tools[-1] != tname:
                    recent_tools.append(tname)
            elif stype == "toolcall_end":
                tc = ame.get("toolCall") or {}
                if isinstance(tc, dict) and tc.get("name"):
                    tname = str(tc["name"])
                    if not recent_tools or recent_tools[-1] != tname:
                        recent_tools.append(tname)
            u = ev.get("usage")
            if isinstance(u, dict) and int(u.get("output") or 0) > 0:
                last_usage = u
                turn_output_tokens = int(u["output"])
        elif etype == "tool_execution_start":
            saw_stream = True
            is_closed = False
            tname = str(ev.get("toolName") or ev.get("name") or "tool")
            active_tool = tname
            if not recent_tools or recent_tools[-1] != tname:
                recent_tools.append(tname)
        elif etype == "tool_execution_end":
            active_tool = None
        elif etype == "message_end":
            msg = ev.get("message") or {}
            if msg.get("role") == "assistant":
                _note_ts(msg.get("timestamp") or ev.get("timestamp"), is_decode=True)
                if msg.get("model"):
                    model = str(msg["model"])
                if msg.get("provider"):
                    provider = str(msg["provider"])
                u = msg.get("usage")
                if isinstance(u, dict):
                    last_usage = u
                    out_t = int(u.get("output") or u.get("output_tokens") or u.get("candidates_token_count") or 0)
                    if out_t > 0:
                        if turn_started_new_msg:
                            total_output_tokens += out_t
                            turn_output_tokens = out_t
                            turn_started_new_msg = False
                        elif out_t > turn_output_tokens:
                            total_output_tokens += (out_t - turn_output_tokens)
                            turn_output_tokens = out_t
                # If no deltas were captured (e.g. non-streaming final msg), extract content blocks
                if not thinking_chunks and not text_chunks and isinstance(msg.get("content"), list):
                    for blk in msg["content"]:
                        if not isinstance(blk, dict):
                            continue
                        if blk.get("type") == "thinking" and blk.get("thinking"):
                            thinking_chunks.append(str(blk["thinking"]))
                        elif blk.get("type") == "text" and blk.get("text"):
                            text_chunks.append(str(blk["text"]))
        elif etype == "turn_end":
            turns_completed += 1
            active_tool = None
        elif etype in ("agent_end", "agent_settled"):
            is_closed = True
            active_tool = None
        elif etype == "stream_delta":
            saw_stream = True
            is_closed = False
            _note_ts(ev.get("ts"), is_decode=True)
            dtype = str(ev.get("delta_type") or ev.get("channel") or "")
            d = str(ev.get("delta") or "")
            if "thinking" in dtype:
                thinking_chunks.append(d)
            else:
                text_chunks.append(d)
        elif etype in ("thinking_delta", "text_delta"):
            saw_stream = True
            is_closed = False
            _note_ts(ev.get("ts"), is_decode=True)
            d = str(ev.get("delta") or "")
            if etype == "thinking_delta":
                thinking_chunks.append(d)
            else:
                text_chunks.append(d)
        elif etype == "tool_start":
            saw_stream = True
            is_closed = False
            tname = str(ev.get("tool_name") or ev.get("name") or "tool")
            active_tool = tname
            if not recent_tools or recent_tools[-1] != tname:
                recent_tools.append(tname)
        elif etype == "tool_end":
            active_tool = None
        elif etype == "final":
            is_closed = True
            active_tool = None
            _note_ts(ev.get("ts"), is_decode=True)
            if ev.get("model"):
                model = str(ev["model"])
            if ev.get("provider"):
                provider = str(ev["provider"])
            if not text_chunks and ev.get("text"):
                text_chunks.append(str(ev["text"]))
            if not thinking_chunks and ev.get("thinking"):
                thinking_chunks.append(str(ev["thinking"]))
            if isinstance(ev.get("usage"), dict):
                last_usage = ev["usage"]
                out_t = int(ev["usage"].get("output") or ev["usage"].get("output_tokens") or ev["usage"].get("completion_tokens") or 0)
                if out_t > 0:
                    total_output_tokens = max(total_output_tokens, out_t)
                    turn_output_tokens = out_t
            turns_completed = max(turns_completed, 1)

    thinking = redact_secrets("".join(thinking_chunks))
    text = redact_secrets("".join(text_chunks))
    is_streaming = bool(saw_stream and not is_closed)

    char_tok_est = max(1, (len(thinking) + len(text)) // 4) if (thinking or text) else 0
    tokens_est = max(turn_output_tokens, total_output_tokens, char_tok_est)

    t_start = first_decode_ts or started_epoch
    t_end = (now_epoch if is_streaming and now_epoch is not None else None) or last_event_ts or file_mtime
    decode_elapsed_s: Optional[float] = None
    live_tok_s: Optional[float] = None
    if t_start is not None and t_end is not None and t_end >= t_start:
        decode_elapsed_s = max(0.05, t_end - t_start) if tokens_est > 0 else round(t_end - t_start, 3)
        if tokens_est > 0 and decode_elapsed_s > 0:
            live_tok_s = round(tokens_est / decode_elapsed_s, 1)

    return {
        "is_streaming": is_streaming,
        "thinking": thinking,
        "text": text,
        "active_tool": active_tool,
        "recent_tools": recent_tools[-12:],
        "tokens_est": int(tokens_est),
        "live_tok_s": live_tok_s,
        "decode_elapsed_s": round(decode_elapsed_s, 3) if decode_elapsed_s is not None else None,
        "model": model,
        "provider": provider,
        "last_event_ts": last_event_ts or file_mtime,
        "turns_completed": turns_completed,
        "usage": last_usage,
    }


def parse_live_stream_log(
    log_path: str | Path,
    started_epoch: Optional[float] = None,
) -> Dict[str, Any]:
    """Fast (<5ms) tail-aware parser for live pi/omp/codex/grok/custom-api JSONL logs."""
    empty = {
        "is_streaming": False,
        "thinking": "",
        "text": "",
        "active_tool": None,
        "recent_tools": [],
        "tokens_est": 0,
        "live_tok_s": None,
        "decode_elapsed_s": None,
        "model": None,
        "provider": None,
        "last_event_ts": None,
        "turns_completed": 0,
        "usage": {},
    }
    p = Path(log_path)
    if not p.is_file():
        return empty
    try:
        st = p.stat()
    except OSError:
        return empty

    cache_key = f"{p}:{started_epoch}"
    cached = _LOG_PARSE_CACHE.get(cache_key)
    if cached and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
        return dict(cached[2])

    extra_turns = 0
    lines: List[str]
    try:
        if st.st_size <= _LOG_TAIL_BYTES:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        else:
            head_len = st.st_size - _LOG_TAIL_BYTES
            with p.open("rb") as fh:
                head_bytes = fh.read(min(8192, head_len))
                if head_len > 8192:
                    fh.seek(8192)
                    # Count prior turn_end occurrences quickly in C
                    rem = head_len - 8192
                    extra_turns += head_bytes.count(b'"turn_end"')
                    while rem > 0:
                        blk = fh.read(min(262144, rem))
                        if not blk:
                            break
                        extra_turns += blk.count(b'"turn_end"')
                        rem -= len(blk)
                else:
                    extra_turns += head_bytes.count(b'"turn_end"')
                fh.seek(head_len)
                fh.readline()  # align to next full line
                tail_text = fh.read().decode("utf-8", "replace")
            head_lines = head_bytes.decode("utf-8", "replace").splitlines()[:4]
            lines = head_lines + tail_text.splitlines()
    except OSError:
        return empty

    parsed = parse_live_stream_lines(
        lines,
        started_epoch=started_epoch,
        file_mtime=st.st_mtime,
        extra_turns_before_tail=extra_turns,
        now_epoch=time.time() if (time.time() - st.st_mtime) < 30.0 else st.st_mtime,
    )
    if len(_LOG_PARSE_CACHE) > 256:
        _LOG_PARSE_CACHE.clear()
    _LOG_PARSE_CACHE[cache_key] = (st.st_size, st.st_mtime_ns, dict(parsed))
    return parsed


# ---------------------------------------------------------------------------
# Per-Lane tok/s Calculator
# ---------------------------------------------------------------------------

def _extract_output_tokens_from_usage(usage: Dict[str, Any]) -> int:
    if not isinstance(usage, dict):
        return 0
    for k in ("output", "output_tokens", "completion_tokens", "candidates_token_count"):
        v = usage.get(k)
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
    return 0


def _match_engine_load(thread: Dict[str, Any], engine_loads: Any) -> Optional[Dict[str, Any]]:
    if not engine_loads:
        return None
    engines_list: List[Dict[str, Any]] = []
    if isinstance(engine_loads, dict):
        if isinstance(engine_loads.get("engines"), list):
            engines_list = [e for e in engine_loads["engines"] if isinstance(e, dict)]
        else:
            for k, v in engine_loads.items():
                if isinstance(v, dict):
                    engines_list.append({"alias": k, **v})
    elif isinstance(engine_loads, list):
        engines_list = [e for e in engine_loads if isinstance(e, dict)]

    needles = {
        str(thread.get("model_alias") or "").lower(),
        str(thread.get("model") or "").lower(),
        str(thread.get("provider") or "").lower(),
        str(thread.get("base_url") or "").lower(),
    } - {""}
    for eng in engines_list:
        cand = {
            str(eng.get("alias") or "").lower(),
            str(eng.get("id") or "").lower(),
            str(eng.get("primary_model") or "").lower(),
            str(eng.get("pi_provider") or "").lower(),
            str(eng.get("base_url") or "").lower(),
        } - {""}
        models = {str(m).lower() for m in (eng.get("models") or [])}
        if needles & (cand | models):
            return eng
    return None


def compute_thread_tok_s(
    thread: Optional[Dict[str, Any]],
    detail_or_log: Any = None,
    engine_loads: Any = None,
) -> Dict[str, Any]:
    """Compute per-lane throughput (`live_stream`, `turn_usage`, or `engine_est`)."""
    th = thread or {}
    status = str(th.get("status") or "").strip().lower()
    is_running = status in ("running", "queued", "active")

    stream_info: Optional[Dict[str, Any]] = None
    detail_dict: Optional[Dict[str, Any]] = None
    if isinstance(detail_or_log, (str, Path)):
        stream_info = parse_live_stream_log(detail_or_log, started_epoch=th.get("started_epoch"))
    elif isinstance(detail_or_log, dict):
        if "live_tok_s" in detail_or_log and "tokens_est" in detail_or_log:
            stream_info = detail_or_log
        else:
            detail_dict = detail_or_log
            log_ref = th.get("log_file") or th.get("log_path") or (detail_dict.get("thread") or {}).get("log_file")
            if log_ref and Path(str(log_ref)).is_file():
                stream_info = parse_live_stream_log(str(log_ref), started_epoch=th.get("started_epoch"))
            elif detail_dict.get("raw_log_tail"):
                stream_info = parse_live_stream_lines(
                    str(detail_dict["raw_log_tail"]).splitlines(),
                    started_epoch=th.get("started_epoch"),
                )
    elif th.get("log_file") or th.get("log_path"):
        stream_info = parse_live_stream_log(
            str(th.get("log_file") or th.get("log_path")),
            started_epoch=th.get("started_epoch"),
        )

    if is_running:
        if stream_info and stream_info.get("live_tok_s") and int(stream_info.get("tokens_est") or 0) > 0:
            val = round(float(stream_info["live_tok_s"]), 1)
            return {"tok_s": val, "tok_s_source": "live_stream", "label": f"{val:.1f} tok/s"}

        eng = _match_engine_load(th, engine_loads)
        if eng is not None:
            metrics = eng.get("metrics") if isinstance(eng.get("metrics"), dict) else eng
            gen_tp = metrics.get("gen_throughput_tok_s")
            if isinstance(gen_tp, (int, float)) and gen_tp > 0:
                running_reqs = max(1, int(metrics.get("running_reqs") or 1))
                est = round(float(gen_tp) / running_reqs, 1)
                return {"tok_s": est, "tok_s_source": "engine_est", "label": f"~{est:.1f} tok/s (est)"}
        return {"tok_s": None, "tok_s_source": None, "label": "-"}

    # Completed / recent thread: compute from message usage metadata
    total_out = 0
    total_dur_ms = 0.0
    if detail_dict and isinstance(detail_dict.get("messages"), list):
        for msg in detail_dict["messages"]:
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                continue
            u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
            out_t = _extract_output_tokens_from_usage(u)
            dur_ms = msg.get("duration_ms") or u.get("duration_ms")
            if out_t > 0 and isinstance(dur_ms, (int, float)) and dur_ms > 0:
                total_out += out_t
                total_dur_ms += float(dur_ms)

    if total_out > 0 and total_dur_ms > 0:
        val = round(total_out / (total_dur_ms / 1000.0), 1)
        return {"tok_s": val, "tok_s_source": "turn_usage", "label": f"{val:.1f} tok/s"}

    th_usage = th.get("usage") if isinstance(th.get("usage"), dict) else {}
    th_out = _extract_output_tokens_from_usage(th_usage)
    th_dur_ms = th.get("duration_ms") or th_usage.get("duration_ms")
    if th_out > 0 and isinstance(th_dur_ms, (int, float)) and th_dur_ms > 0:
        val = round(th_out / (float(th_dur_ms) / 1000.0), 1)
        return {"tok_s": val, "tok_s_source": "turn_usage", "label": f"{val:.1f} tok/s"}
    if th_out > 0 and isinstance(th.get("elapsed_s"), (int, float)) and float(th["elapsed_s"]) > 0:
        val = round(th_out / float(th["elapsed_s"]), 1)
        return {"tok_s": val, "tok_s_source": "turn_usage", "label": f"{val:.1f} tok/s"}

    if stream_info:
        s_out = _extract_output_tokens_from_usage(stream_info.get("usage") or {})
        s_dur = stream_info.get("decode_elapsed_s")
        if s_out > 0 and isinstance(s_dur, (int, float)) and s_dur > 0:
            val = round(s_out / float(s_dur), 1)
            return {"tok_s": val, "tok_s_source": "turn_usage", "label": f"{val:.1f} tok/s"}
        if stream_info.get("live_tok_s"):
            val = round(float(stream_info["live_tok_s"]), 1)
            return {"tok_s": val, "tok_s_source": "live_stream", "label": f"{val:.1f} tok/s"}

    return {"tok_s": None, "tok_s_source": None, "label": "-"}
