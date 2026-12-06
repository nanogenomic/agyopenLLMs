#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Autonomous local worker runner (pi-local --worker + official google-antigravity SDK)
and bounded parallel fanout with strict timeout/process-group teardown, verify_cmd,
SHA-16 provenance collection, and zero secret leakage.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from engines import probe_all_engines, resolve_effort_for_alias, resolve_target_model

PI_LOCAL_BIN = Path(str(Path.home() / ".local" / "bin" / "pi-local"))
MAX_FANOUT_CONCURRENCY = 6
MAX_ANSWER_CHARS = 32_000
MAX_VERIFY_OUT_CHARS = 4_000
MAX_VERIFY_ERR_CHARS = 2_000

_SECRET_ENV_PAT = re.compile(r"(?:KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH|COOKIE|BEARER)", re.I)
_SAFE_ENV_KEEP = {
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "XDG_RUNTIME_DIR",
    "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
    "ANTIGRAVITY_CONVERSATION_ID",
    "AGY_APP_CONV_ID",
    "PI_PARENT_CONV",
    "PI_PARENT_LANE",
    "PI_PARENT_KIND",
    "PI_LOCAL_BIN",
}
_SECRET_VAL_RES = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{20,}\b"),
]
_FORBIDDEN_HASH_PAT = re.compile(r"(?i)(?:^|/)(?:\.secrets|\.env(?:\.|$)|.*\.pem$|.*\.key$|.*credentials.*|.*token.*\.json$)")
_PATH_TOKEN_RE = re.compile(r"(?:(?:/[A-Za-z0-9._+-]+)+(?:\.[A-Za-z0-9_-]+)?)")
_THINK_BLOCK_RE = re.compile(r"^\s*(?:<think>.*?</think>\s*|</think>\s*)+", re.S)
_XML_TOOL_LEAK_RE = re.compile(r"(?:</?(?:parameter|invoke|function_calls)\b[^>]*>\s*)+", re.I)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact_secrets(text: str) -> str:
    if not text:
        return ""
    out = text
    for pat in _SECRET_VAL_RES:
        out = pat.sub("[REDACTED]", out)
    return out


def _clean_assistant_text(raw: str) -> str:
    if not raw:
        return ""
    cleaned = raw
    # Some local SGLang/Qwen templates omit the opening <think> tag and emit "<reasoning></think><answer>"
    if "</think>" in cleaned:
        after = cleaned.rsplit("</think>", 1)[1].strip()
        if after:
            cleaned = after
    cleaned = _THINK_BLOCK_RE.sub("", cleaned).strip()
    cleaned = _XML_TOOL_LEAK_RE.sub(" ", cleaned).strip()
    return redact_secrets(cleaned)


def _compact_tool_hint(tool_name: str, args: Any) -> str:
    name = str(tool_name or "tool")
    if not isinstance(args, dict) or not args:
        return name
    bits: List[str] = []
    for k in ("path", "pattern", "command", "query", "file"):
        if k in args and args[k] is not None:
            v = redact_secrets(str(args[k]).replace("\n", " ").strip())
            if len(v) > 60:
                v = v[:57] + "..."
            bits.append(f"{k}={v}")
            if len(bits) >= 2:
                break
    return f"{name}({', '.join(bits)})" if bits else name


class PiEventTracker:
    """Incremental JSONL event accumulator for pi/omp `--mode json` streams."""

    def __init__(self) -> None:
        self.turns = 0
        self.tool_calls: List[str] = []
        self.tool_calls_total = 0
        self.active_tools: Dict[str, str] = {}
        self.last_tool: str = ""
        self.last_tool_error: str = ""
        self.final_answer: str = ""
        self.last_thinking: str = ""
        self.in_flight_text: List[str] = []
        self.in_flight_thinking: List[str] = []
        self.usage: Dict[str, Any] = {}
        self.stop_reason: str = ""
        self.upstream_error: str = ""
        self.raw_non_json: List[str] = []

    def feed_line(self, raw_line: str) -> Optional[str]:
        line = (raw_line or "").strip()
        if not line:
            return None
        if not line.startswith("{"):
            if len(self.raw_non_json) < 100:
                self.raw_non_json.append(line)
            return None
        try:
            ev = json.loads(line)
        except Exception:
            return None

        etype = ev.get("type")
        if etype == "turn_end":
            self.turns += 1
        elif etype == "tool_execution_start":
            tname = str(ev.get("toolName") or ev.get("name") or "")
            if tname:
                self.tool_calls.append(tname)
                self.tool_calls_total += 1
                hint = _compact_tool_hint(tname, ev.get("args"))
                self.last_tool = hint
                tc_id = str(ev.get("toolCallId") or f"idx-{self.tool_calls_total}")
                self.active_tools[tc_id] = hint
        elif etype == "tool_execution_end":
            tname = str(ev.get("toolName") or ev.get("name") or "")
            tc_id = str(ev.get("toolCallId") or "")
            if tc_id and tc_id in self.active_tools:
                self.active_tools.pop(tc_id, None)
            elif tname and self.active_tools:
                for k, v in list(self.active_tools.items()):
                    if v == tname or v.startswith(f"{tname}("):
                        self.active_tools.pop(k, None)
                        break
            if ev.get("isError"):
                res = ev.get("result")
                err_snippet = ""
                if isinstance(res, dict):
                    for blk in res.get("content") or []:
                        if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                            err_snippet = blk["text"].strip()
                            break
                if not err_snippet and res is not None:
                    err_snippet = str(res)
                self.last_tool_error = redact_secrets(err_snippet.replace("\n", " "))[:240]
        elif etype == "message_update":
            ame = ev.get("assistantMessageEvent")
            if isinstance(ame, dict):
                am_type = ame.get("type")
                delta = ame.get("delta")
                if isinstance(delta, str) and delta:
                    if am_type == "text_delta" and sum(len(x) for x in self.in_flight_text) < 32_000:
                        self.in_flight_text.append(delta)
                    elif am_type == "thinking_delta" and sum(len(x) for x in self.in_flight_thinking) < 8_000:
                        self.in_flight_thinking.append(delta)
        elif etype in ("message_end", "agent_end"):
            msgs = [ev.get("message") or {}] if etype == "message_end" else list(reversed(ev.get("messages") or []))
            for msg in msgs:
                if not isinstance(msg, dict) or msg.get("role") != "assistant":
                    continue
                txt = _extract_pi_assistant_text(msg)
                cleaned_txt = _clean_assistant_text(txt)
                if cleaned_txt:
                    self.final_answer = txt
                content = msg.get("content")
                if isinstance(content, list):
                    thk_parts = [
                        str(blk.get("thinking") or "")
                        for blk in content
                        if isinstance(blk, dict) and blk.get("type") == "thinking" and blk.get("thinking")
                    ]
                    if thk_parts:
                        self.last_thinking = "\n".join(thk_parts)
                    for blk in content:
                        if isinstance(blk, dict) and blk.get("type") in ("toolCall", "tool_use") and blk.get("name"):
                            bname = str(blk["name"])
                            if bname not in self.tool_calls:
                                self.tool_calls.append(bname)
                if isinstance(msg.get("usage"), dict):
                    self.usage = msg["usage"]
                if msg.get("stopReason"):
                    self.stop_reason = str(msg["stopReason"])
                if msg.get("errorMessage"):
                    self.upstream_error = str(msg["errorMessage"])
                if etype == "message_end":
                    self.in_flight_text.clear()
                    self.in_flight_thinking.clear()
                break
        return str(etype) if etype else None

    def finalize(self, answer_limit: int = MAX_ANSWER_CHARS) -> Dict[str, Any]:
        cleaned = _clean_assistant_text(self.final_answer)
        in_flight_txt = _clean_assistant_text("".join(self.in_flight_text))
        if not cleaned and in_flight_txt:
            cleaned = in_flight_txt
        if not cleaned and self.raw_non_json:
            cleaned = _clean_assistant_text("\n".join(self.raw_non_json))

        thinking_src = self.last_thinking or "".join(self.in_flight_thinking)
        thinking_tail = redact_secrets(thinking_src.strip())[-350:] if thinking_src.strip() else ""

        seen_tc: set[str] = set()
        uniq_tc: List[str] = []
        for tc in self.tool_calls:
            if tc not in seen_tc:
                seen_tc.add(tc)
                uniq_tc.append(tc)

        active_list = list(self.active_tools.values())
        active_tool = active_list[-1] if active_list else ""
        has_stream = bool(self.in_flight_text or self.in_flight_thinking)
        partial_progress = {
            "turns_completed": self.turns,
            "tool_calls_count": self.tool_calls_total,
            "unique_tools": uniq_tc[:20],
            "active_tool": active_tool or None,
            "last_tool": self.last_tool or None,
            "last_tool_error": self.last_tool_error or None,
            "last_stop_reason": self.stop_reason or None,
            "last_text_tail": cleaned[-500:] if cleaned else None,
            "last_thinking_tail": thinking_tail or None,
            "has_in_flight_stream": has_stream,
        }
        return {
            "answer": cleaned[:answer_limit],
            "turns": self.turns or (1 if cleaned else 0),
            "tool_calls": uniq_tc[:50],
            "tool_calls_total": self.tool_calls_total,
            "usage": {
                k: self.usage.get(k)
                for k in ("input", "output", "cacheRead", "cacheWrite", "reasoning", "totalTokens")
                if k in self.usage
            },
            "stop_reason": self.stop_reason,
            "upstream_error": self.upstream_error,
            "partial_progress": partial_progress,
        }


def classify_timeout_reason(timeout_s: int, partial: Optional[Dict[str, Any]]) -> str:
    """Produce a concrete, non-empty diagnostic reason for a timeout."""
    p = partial or {}
    turns = int(p.get("turns_completed") or 0)
    tc_count = int(p.get("tool_calls_count") or 0)
    active_tool = str(p.get("active_tool") or "").strip()
    last_tool = str(p.get("last_tool") or "").strip()
    has_stream = bool(p.get("has_in_flight_stream"))

    if active_tool:
        code = f"in_flight_tool:{active_tool}"
    elif turns == 0 and tc_count == 0 and not has_stream:
        code = "startup_or_queue_wait"
    elif turns >= 12 or tc_count >= 12:
        code = "turn_loop_exhausted"
    elif has_stream:
        code = "in_flight_generation"
    else:
        code = "wall_clock_timeout"

    return (
        f"{code}: exceeded timeout_s={timeout_s} after {turns} turns, "
        f"{tc_count} tool calls (active={active_tool or 'none'}, last={last_tool or 'none'})"
    )


def format_partial_progress_summary(partial: Optional[Dict[str, Any]]) -> str:
    if not isinstance(partial, dict):
        return ""
    bits = [
        f"turns={partial.get('turns_completed', 0)}",
        f"tools={partial.get('tool_calls_count', 0)}",
    ]
    if partial.get("active_tool"):
        bits.append(f"active={partial['active_tool']}")
    elif partial.get("last_tool"):
        bits.append(f"last={partial['last_tool']}")
    tail = (partial.get("last_text_tail") or partial.get("last_thinking_tail") or "").replace("\n", " ").strip()
    if tail:
        bits.append(f"snippet={tail[:140]}")
    return "; ".join(bits)


def _sanitized_worker_env(readonly: bool) -> Dict[str, str]:
    env: Dict[str, str] = {}
    for k, v in os.environ.items():
        if k in _SAFE_ENV_KEEP or k.startswith("PI_"):
            if not _SECRET_ENV_PAT.search(k):
                env[k] = v
    env["PI_SWARM_WORKER"] = "1"
    env["PI_SWARM_READONLY"] = "1" if readonly else "0"
    env["PI_SGLANG_ROLE"] = "worker"
    env["PI_SGLANG_PRIORITY"] = "50"
    env["PI_OFFLINE"] = "1"
    return env


def _sha16_file(path: Path) -> Optional[str]:
    try:
        resolved = path.resolve()
        if not resolved.is_file():
            return None
        if _FORBIDDEN_HASH_PAT.search(str(resolved)):
            return None
        if resolved.stat().st_size > 64 * 1024 * 1024:
            return None
        h = hashlib.sha256()
        with resolved.open("rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""):
                h.update(blk)
        return h.hexdigest()[:16]
    except Exception:
        return None


def _git_status_snapshot(work_dir: Path) -> Dict[str, str]:
    """Snapshot git porcelain status lines -> mtime/size fingerprint to detect newly modified files."""
    snap: Dict[str, str] = {}
    try:
        p = subprocess.run(
            ["git", "-C", str(work_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if p.returncode != 0:
            return snap
        for line in p.stdout.splitlines():
            if len(line) < 4:
                continue
            rel = line[3:].strip()
            if " -> " in rel:
                rel = rel.split(" -> ", 1)[1].strip()
            cand = (work_dir / rel).resolve()
            if cand.is_file():
                st = cand.stat()
                snap[str(cand)] = f"{line[:2]}:{st.st_mtime_ns}:{st.st_size}"
    except Exception:
        pass
    return snap


def _collect_file_sha16s(
    work_dir: Path,
    answer_text: str,
    git_before: Optional[Dict[str, str]] = None,
    readonly: bool = False,
    limit: int = 20,
) -> Dict[str, str]:
    """Collect SHA-16s of files modified during this run (git diff) plus explicitly cited regular files."""
    out: Dict[str, str] = {}
    # 1. Only hash git files that actually changed during this worker run (never unrelated dirty files!)
    if not readonly and git_before is not None:
        git_after = _git_status_snapshot(work_dir)
        for path_s, fp in git_after.items():
            if git_before.get(path_s) != fp:
                digest = _sha16_file(Path(path_s))
                if digest:
                    out[path_s] = digest
                    if len(out) >= limit:
                        return out

    # 2. Scan answer text for explicitly cited existing regular file paths
    for m in _PATH_TOKEN_RE.findall(answer_text or ""):
        if len(out) >= limit:
            break
        cand = Path(m)
        if cand.is_file():
            digest = _sha16_file(cand)
            if digest:
                out[str(cand.resolve())] = digest
    return out


async def _terminate_proc_group(proc: asyncio.subprocess.Process, grace_s: float = 2.0) -> None:
    if proc.returncode is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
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
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except Exception:
            pass


async def _run_verify_cmd(verify_cmd: str, work_dir: Path, timeout_s: int) -> Dict[str, Any]:
    t0 = time.perf_counter()
    v_timeout = max(5, min(int(timeout_s), 120))
    env = _sanitized_worker_env(readonly=False)
    try:
        proc = await asyncio.create_subprocess_exec(
            "bash",
            "-lc",
            verify_cmd,
            cwd=str(work_dir),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        timed_out = False
        try:
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=v_timeout)
        except asyncio.TimeoutError:
            timed_out = True
            await _terminate_proc_group(proc)
            out_b, err_b = b"", b"verify_cmd timed out"
        out_s = redact_secrets(out_b.decode("utf-8", "replace"))
        err_s = redact_secrets(err_b.decode("utf-8", "replace"))
        return {
            "verify_cmd": verify_cmd,
            "verify_rc": 124 if timed_out else int(proc.returncode if proc.returncode is not None else -1),
            "verify_timed_out": timed_out,
            "verify_elapsed_s": round(time.perf_counter() - t0, 2),
            "verify_stdout_tail": out_s[-MAX_VERIFY_OUT_CHARS:],
            "verify_stderr_tail": err_s[-MAX_VERIFY_ERR_CHARS:],
        }
    except Exception as exc:
        return {
            "verify_cmd": verify_cmd,
            "verify_rc": -1,
            "verify_timed_out": False,
            "verify_elapsed_s": round(time.perf_counter() - t0, 2),
            "verify_stdout_tail": "",
            "verify_stderr_tail": f"verify_cmd execution error: {type(exc).__name__}: {exc}",
        }


def _extract_pi_assistant_text(msg: Dict[str, Any]) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for blk in content:
            if isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str):
                parts.append(blk["text"])
        return "\n".join(parts)
    return ""


async def _run_pi_backend(
    task: str,
    resolved: Dict[str, Any],
    work_dir: Path,
    readonly: bool,
    timeout_s: int,
    max_turns: int,
    role: str = "implementer",
    effort: str = "auto",
) -> Dict[str, Any]:
    if not PI_LOCAL_BIN.is_file() or not os.access(PI_LOCAL_BIN, os.X_OK):
        return {
            "status": "ERROR",
            "backend": "pi",
            "exit_code": -1,
            "stop_reason": "binary_missing",
            "elapsed_s": 0.0,
            "answer": "",
            "stderr_tail": "",
            "error": f"pi-local executable not found at {PI_LOCAL_BIN}",
            "timeout_reason": None,
            "partial_progress": None,
            "turns": 0,
            "tool_calls": [],
            "usage": {},
        }

    eff = resolve_effort_for_alias(
        str(resolved.get("resolved_alias") or ""),
        role=role,
        requested_effort=effort,
    )

    cmd = [
        str(PI_LOCAL_BIN),
        "--worker",
        "--model",
        resolved["pi_model_arg"],
        "--effort",
        eff,
        "--cwd",
        str(work_dir),
        "--no-extensions",
        "--offline",
        "-p",
        "--mode",
        "json",
    ]
    # Load ONLY worker-safe extensions (matches local-swarm.ts):
    # - local-swarm.ts enforces PI_SWARM_READONLY=1 mechanically
    # - sglang-native.ts sets priority=50, preserve_thinking, and >10KB tool slimming
    # Skips orchee-context.ts which injects custom-role messages rejected by :8012 Flash-Next.
    for ext_name in ("local-swarm.ts", "sglang-native.ts"):
        ext_path = Path.home() / ".pi" / "agent" / "extensions" / ext_name
        if ext_path.is_file():
            cmd.extend(["-e", str(ext_path)])
    role_compat_ext = Path(__file__).resolve().parent / "pi_role_compat.ts"
    if role_compat_ext.is_file():
        cmd.extend(["-e", str(role_compat_ext)])
    cmd.extend(["--", task])
    env = _sanitized_worker_env(readonly=readonly)
    t0 = time.perf_counter()

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(work_dir),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
        limit=8 * 1024 * 1024,
    )

    tracker = PiEventTracker()
    forced_status: Optional[str] = None
    stderr_chunks: List[bytes] = []

    async def _drain_stderr() -> None:
        assert proc.stderr is not None
        while True:
            chunk = await proc.stderr.read(8192)
            if not chunk:
                break
            if sum(len(c) for c in stderr_chunks) < 65536:
                stderr_chunks.append(chunk)

    stderr_task = asyncio.create_task(_drain_stderr())

    async def _read_stdout_events() -> None:
        nonlocal forced_status
        assert proc.stdout is not None
        while True:
            line_b = await proc.stdout.readline()
            if not line_b:
                break
            etype = tracker.feed_line(line_b.decode("utf-8", "replace"))
            if etype == "turn_end" and tracker.turns >= max_turns:
                forced_status = "TURN_CAP"
                await _terminate_proc_group(proc)
                break

    try:
        await asyncio.wait_for(_read_stdout_events(), timeout=timeout_s)
        await asyncio.wait_for(proc.wait(), timeout=5.0)
    except asyncio.TimeoutError:
        forced_status = "TIMEOUT"
        await _terminate_proc_group(proc)
    finally:
        if not stderr_task.done():
            try:
                await asyncio.wait_for(stderr_task, timeout=2.0)
            except Exception:
                stderr_task.cancel()

    stderr_text = redact_secrets(b"".join(stderr_chunks).decode("utf-8", "replace")).strip()
    parsed = tracker.finalize(answer_limit=MAX_ANSWER_CHARS)
    cleaned_answer = parsed["answer"]
    partial_progress = parsed["partial_progress"]

    rc = proc.returncode if proc.returncode is not None else -1
    if forced_status:
        status = forced_status
    elif parsed["upstream_error"] or parsed["stop_reason"] == "error":
        status = "ERROR"
    elif rc == 0 and cleaned_answer:
        status = "DONE"
    elif rc == 0:
        status = "DONE_EMPTY"
    else:
        status = "ERROR"

    timeout_reason: Optional[str] = None
    err_msg: Optional[str] = None
    if status == "TIMEOUT":
        rc = 124 if rc in (-1, -15, -9, 0) else rc
        timeout_reason = classify_timeout_reason(timeout_s, partial_progress)
        err_msg = timeout_reason
    elif status not in ("DONE", "TURN_CAP"):
        err_cand = (
            (parsed["upstream_error"] or "").strip()
            or stderr_text[-800:].strip()
            or (partial_progress.get("last_tool_error") or "").strip()
        )
        err_msg = redact_secrets(err_cand) or f"pi failed with status={status} rc={rc} stop_reason={parsed['stop_reason'] or 'unknown'}"

    return {
        "status": status,
        "backend": "pi",
        "exit_code": rc,
        "stop_reason": parsed["stop_reason"] or status.lower(),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "turns": parsed["turns"],
        "tool_calls": parsed["tool_calls"],
        "usage": parsed["usage"],
        "answer": cleaned_answer,
        "stderr_tail": stderr_text[-1500:] if stderr_text else "",
        "error": err_msg,
        "timeout_reason": timeout_reason,
        "partial_progress": partial_progress if status != "DONE" else None,
        "effort": eff,
    }


async def _run_agy_sdk_backend(
    task: str,
    resolved: Dict[str, Any],
    work_dir: Path,
    readonly: bool,
    timeout_s: int,
    max_turns: int,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        import google.antigravity as ga  # type: ignore
    except Exception as exc:
        return {
            "status": "ERROR",
            "backend": "agy-sdk",
            "exit_code": -1,
            "stop_reason": "sdk_unavailable",
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "turns": 0,
            "tool_calls": [],
            "usage": {},
            "answer": "",
            "stderr_tail": "",
            "error": f"google-antigravity SDK is not available in venv ({type(exc).__name__}: {exc}). Use backend='pi' instead.",
        }

    disabled_tools = None
    if readonly:
        disabled_tools = [
            ga.BuiltinTools.CREATE_FILE,
            ga.BuiltinTools.EDIT_FILE,
            ga.BuiltinTools.RUN_COMMAND,
            ga.BuiltinTools.SCHEDULE,
            ga.BuiltinTools.INVOKE_SUBAGENT,
            ga.BuiltinTools.RUN_WORKFLOW,
            ga.BuiltinTools.GENERATE_IMAGE,
        ]

    cfg = ga.LocalOpenAIAgentConfig(
        model=resolved["model_id"],
        base_url=resolved["base_url"],
        workspaces=[str(work_dir)],
        capabilities=ga.CapabilitiesConfig(
            enable_subagents=False,
            disabled_tools=disabled_tools,
        ),
        budget_config=ga.types.BudgetConfig(max_model_calls=max(1, int(max_turns))),
        env={"OPENAI_API_KEY": "local-llm-swarm-no-key"},
    )

    try:
        async def _exec() -> Tuple[str, List[str], Dict[str, Any], str]:
            async with ga.Agent(cfg) as ag:
                resp = await ag.chat(task)
                chunks = await resp.resolve()
                text_parts: List[str] = []
                tcalls: List[str] = []
                for ch in chunks:
                    cname = type(ch).__name__
                    if cname == "Text" and hasattr(ch, "text"):
                        text_parts.append(str(ch.text))
                    elif cname == "ToolCall":
                        tcalls.append(str(getattr(ch, "name", "tool_call")))
                u = resp.usage_metadata
                u_dict: Dict[str, Any] = {}
                if u is not None:
                    for field in ("prompt_token_count", "candidates_token_count", "total_token_count", "input_tokens", "output_tokens"):
                        if hasattr(u, field) and getattr(u, field) is not None:
                            u_dict[field] = getattr(u, field)
                return "".join(text_parts), tcalls, u_dict, str(resp.stop_reason)

        raw_text, tool_calls, usage_dict, stop_reason = await asyncio.wait_for(_exec(), timeout=timeout_s)
        cleaned = _clean_assistant_text(raw_text)
        return {
            "status": "DONE" if cleaned else "DONE_EMPTY",
            "backend": "agy-sdk",
            "exit_code": 0,
            "stop_reason": stop_reason,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "turns": max(1, len(tool_calls) + 1) if cleaned else 0,
            "tool_calls": tool_calls[:50],
            "usage": usage_dict,
            "answer": cleaned[:MAX_ANSWER_CHARS],
            "stderr_tail": "",
            "error": None if cleaned else "agy-sdk returned empty assistant text",
        }
    except asyncio.TimeoutError:
        to_reason = f"wall_clock_timeout: agy-sdk exceeded timeout_s={timeout_s} with 0 turns"
        return {
            "status": "TIMEOUT",
            "backend": "agy-sdk",
            "exit_code": 124,
            "stop_reason": "timeout",
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "turns": 0,
            "tool_calls": [],
            "usage": {},
            "answer": "",
            "stderr_tail": "",
            "error": to_reason,
            "timeout_reason": to_reason,
            "partial_progress": {"turns_completed": 0, "tool_calls_count": 0, "unique_tools": [], "active_tool": None, "last_tool": None},
        }
    except Exception as exc:
        return {
            "status": "ERROR",
            "backend": "agy-sdk",
            "exit_code": -1,
            "stop_reason": "exception",
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "turns": 0,
            "tool_calls": [],
            "usage": {},
            "answer": "",
            "stderr_tail": "",
            "error": f"agy-sdk error: {type(exc).__name__}: {redact_secrets(str(exc))[:600]}",
            "timeout_reason": None,
            "partial_progress": None,
        }


async def run_local_agent(
    task: str,
    model: str = "auto",
    cwd: str = "",
    verify_cmd: str = "",
    readonly: bool = False,
    backend: str = "pi",
    timeout_s: int = 240,
    max_turns: int = 25,
    probe_snapshot: Optional[Dict[str, Any]] = None,
    role: str = "implementer",
    effort: str = "auto",
) -> Dict[str, Any]:
    """Execute one autonomous local worker task on Zeta/Delta ($0 cloud quota)."""
    task_s = (task or "").strip()
    if not task_s:
        return {"status": "ERROR", "error": "task must be a non-empty string", "timestamp_utc": _utc_now()}

    timeout_clamped = max(5, min(int(timeout_s), 1800))
    turns_clamped = max(1, min(int(max_turns), 100))
    backend_norm = (backend or "pi").strip().lower()

    if cwd and cwd.strip():
        work_dir = Path(cwd.strip()).expanduser()
        if not work_dir.is_dir():
            return {
                "status": "ERROR",
                "error": f"cwd does not exist or is not a directory: {work_dir}",
                "timestamp_utc": _utc_now(),
            }
        work_dir = work_dir.resolve()
    else:
        work_dir = Path.cwd().resolve()

    resolved = await asyncio.to_thread(resolve_target_model, model, task_s, probe_snapshot)
    if not resolved["up"]:
        return {
            "status": "ERROR",
            "error": f"Target local model '{model}' resolved to '{resolved['resolved_alias']}' ({resolved['base_url']}) which is currently DOWN.",
            "routing": resolved,
            "cwd": str(work_dir),
            "readonly": bool(readonly),
            "backend": backend_norm,
            "timestamp_utc": _utc_now(),
        }

    git_before: Optional[Dict[str, str]] = None
    if not readonly:
        git_before = await asyncio.to_thread(_git_status_snapshot, work_dir)

    if backend_norm == "pi":
        res = await _run_pi_backend(
            task=task_s,
            resolved=resolved,
            work_dir=work_dir,
            readonly=bool(readonly),
            timeout_s=timeout_clamped,
            max_turns=turns_clamped,
            role=role,
            effort=effort,
        )
    elif backend_norm == "agy-sdk":
        res = await _run_agy_sdk_backend(
            task=task_s,
            resolved=resolved,
            work_dir=work_dir,
            readonly=bool(readonly),
            timeout_s=timeout_clamped,
            max_turns=turns_clamped,
        )
    else:
        return {
            "status": "ERROR",
            "error": f"Unsupported backend '{backend}'. Valid values: 'pi', 'agy-sdk'.",
            "routing": resolved,
            "timestamp_utc": _utc_now(),
        }

    verify_info: Optional[Dict[str, Any]] = None
    if verify_cmd and verify_cmd.strip():
        verify_info = await _run_verify_cmd(verify_cmd.strip(), work_dir, timeout_s=timeout_clamped)

    file_sha16s = await asyncio.to_thread(
        _collect_file_sha16s, work_dir, res.get("answer", ""), git_before, bool(readonly)
    )

    receipt: Dict[str, Any] = {
        "timestamp_utc": _utc_now(),
        "status": res["status"],
        "backend": res["backend"],
        "cloud_quota_cost": "$0 (100% local LAN)",
        "cwd": str(work_dir),
        "readonly": bool(readonly),
        "routing": {
            "requested_model": resolved["requested"],
            "resolved_alias": resolved["resolved_alias"],
            "model_id": resolved["model_id"],
            "base_url": resolved["base_url"],
            "failover_from": resolved["failover_from"],
            "cascade": resolved["cascade_decision"],
        },
        "exit_code": res["exit_code"],
        "stop_reason": res["stop_reason"],
        "elapsed_s": res["elapsed_s"],
        "turns": res["turns"],
        "tool_calls": res["tool_calls"],
        "usage": res["usage"],
        "answer": res["answer"],
        "stderr_tail": res["stderr_tail"],
        "error": res["error"],
        "timeout_reason": res.get("timeout_reason"),
        "partial_progress": res.get("partial_progress"),
        "file_sha16s": file_sha16s,
    }
    if verify_info is not None:
        receipt.update(verify_info)
    return receipt


async def run_local_fanout(
    tasks: List[Dict[str, Any]],
    model: str = "auto",
    max_parallel: int = 4,
    timeout_s: int = 300,
) -> Dict[str, Any]:
    """Run up to min(max_parallel, 6) independent local worker tasks concurrently."""
    if not isinstance(tasks, list) or not tasks:
        return {
            "timestamp_utc": _utc_now(),
            "error": "tasks must be a non-empty list of task objects",
            "summary": {"total": 0, "done": 0, "failed": 0, "max_parallel": 0},
            "results": [],
            "markdown_table": "",
        }

    t0 = time.perf_counter()
    conc = max(1, min(int(max_parallel), MAX_FANOUT_CONCURRENCY))
    default_timeout = max(5, min(int(timeout_s), 1800))
    # Share one fresh engine probe snapshot across the wave so we don't spam /v1/models
    shared_snap = await asyncio.to_thread(probe_all_engines, 1.0, False)
    sem = asyncio.Semaphore(conc)

    async def _run_one(idx: int, item: Dict[str, Any]) -> Dict[str, Any]:
        tid = str(item.get("id") or f"task-{idx + 1}")
        t_prompt = str(item.get("task") or "").strip()
        if not t_prompt:
            return {"id": tid, "status": "ERROR", "error": "empty task prompt"}
        async with sem:
            receipt = await run_local_agent(
                task=t_prompt,
                model=str(item.get("model") or model or "auto"),
                cwd=str(item.get("cwd") or ""),
                verify_cmd=str(item.get("verify_cmd") or ""),
                readonly=bool(item.get("readonly", False)),
                backend=str(item.get("backend") or "pi"),
                timeout_s=int(item.get("timeout_s") or default_timeout),
                max_turns=int(item.get("max_turns") or 25),
                probe_snapshot=shared_snap,
                role=str(item.get("role") or "implementer"),
                effort=str(item.get("effort") or "auto"),
            )
            return {"id": tid, **receipt}

    results = await asyncio.gather(*(_run_one(i, t) for i, t in enumerate(tasks)))
    wall_s = round(time.perf_counter() - t0, 2)
    done_n = sum(1 for r in results if r.get("status") == "DONE")
    failed_n = len(results) - done_n

    lines = [
        f"Local Fanout Complete ({done_n}/{len(results)} DONE, wall {wall_s}s, max_parallel={conc}, $0 cloud quota):",
        "",
        "| ID | Status | Backend | Resolved Model | Elapsed | Verify RC | Preview |",
        "| :--- | :---: | :---: | :--- | ---: | :---: | :--- |",
    ]
    for r in results:
        rt = r.get("routing") or {}
        m_label = f"{rt.get('resolved_alias', '-')} ({rt.get('model_id', '-')})"
        v_rc = str(r["verify_rc"]) if "verify_rc" in r else "-"
        prev = (r.get("answer") or r.get("error") or "").replace("\n", " ").strip()[:80]
        prev = prev.replace("|", "\\|")
        lines.append(
            f"| `{r['id']}` | **{r.get('status')}** | `{r.get('backend', '-')}` | `{m_label}` | "
            f"{r.get('elapsed_s', 0)}s | {v_rc} | {prev} |"
        )
    table = "\n".join(lines)

    return {
        "timestamp_utc": _utc_now(),
        "wall_s": wall_s,
        "summary": {
            "total": len(results),
            "done": done_n,
            "failed": failed_n,
            "max_parallel": conc,
            "cloud_quota_cost": "$0 (100% local LAN)",
        },
        "results": results,
        "markdown_table": table,
    }
