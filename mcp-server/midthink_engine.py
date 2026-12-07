#!/usr/bin/env python3
"""Production Mid-Thinking Streaming Subagent Fork & Cross-Card Verifier Engine (`midthink_engine.py`).

Intercepts live SSE `reasoning_content` (`<think>`) streams from local OpenAI-compatible
SGLang engines (`qwen4-35b-a3b` up to 256K output / 128K thinking, `qwen38-flash-next`
up to 128K output / 2M context) and dispatches concurrent async subagents, cross-card
verifiers, and isolated Python computation workers WHILE the parent model is still
actively generating thinking tokens on its GPU.

Key primitives:
  - `MidThinkForkParser`: incremental, chunk-boundary-safe tag scanner detecting
    `<fork type="python|verify|subagent" [model="..."] [effort="..."] [role="..."]>...</fork>`
    directives mid-stream in <1ms.
  - `run_midthink_session`: multi-round streaming orchestrator with SGLang
    `chat_template_kwargs={"reasoning_effort": ..., "preserve_thinking": True}` and
    `stop=["<join/>", "</join>"]`, measuring exact `overlap_s` (work hidden behind
    parent thinking) and continuation SGLang KV prefix cache hit ratio.
"""
from __future__ import annotations

import concurrent.futures
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

_FORK_TAG_RE = re.compile(
    r"<fork(?P<short>_(?:python|verify|subagent))?(?P<attrs>[^>]*)>(?P<body>[\s\S]*?)</fork(?:_(?:python|verify|subagent))?>",
    re.I,
)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'>]+))')

_QWEN4_EFFORTS = ("off", "low", "high", "xhigh")
_FLASH_EFFORTS = ("off", "low", "medium", "xhigh")

DEFAULT_MIDTHINK_SYSTEM_PROMPT = (
    "You are running inside Mid-Think Fork Mode with concurrent local compute and cross-card "
    "verification available WHILE you think.\n"
    "Inside your thinking (or response), whenever a subtask, calculation, symbolic check, brute-force "
    "search, or independent verification would save reasoning tokens or eliminate arithmetic errors, "
    "emit one or more inline fork tags IMMEDIATELY and keep reasoning while they execute in parallel:\n"
    "  <fork type=\"python\">...self-contained Python 3 script printing exact results...</fork>\n"
    "  <fork type=\"verify\" model=\"cross\" effort=\"low\">...concise claim/solution to verify independently...</fork>\n"
    "  <fork type=\"subagent\" model=\"auto\" effort=\"low\" role=\"explorer\">...independent subtask...</fork>\n"
    "When you want the results of all forks emitted so far before continuing, emit `<join/>` and STOP.\n"
    "The engine will immediately inject `[MID-THINK FORK RESULTS]` and resume your session with "
    "`preserve_thinking=true` (preserving ~90%+ KV prefix cache). Once verified, output your final "
    "concise, exact answer with NO further `<fork>` or `<join/>` tags."
)


def normalize_effort_for_alias(alias: str, effort: str) -> str:
    """Clamp requested effort onto the valid thinking-effort set for each serving engine."""
    al = (alias or "").strip().lower()
    ef = (effort or "auto").strip().lower()
    if "qwen4" in al:
        if ef in ("", "auto"):
            return "high"
        if ef == "medium":
            return "high"
        return ef if ef in _QWEN4_EFFORTS else "high"
    if "flash" in al or "qwen38" in al:
        if ef in ("", "auto"):
            return "medium"
        if ef == "high":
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
    fork_type: str  # python | verify | subagent
    body: str
    model: str = "auto"
    effort: str = "low"
    role: str = "explorer"
    source_channel: str = "thinking"  # thinking | content
    char_offset: int = 0


class MidThinkForkParser:
    """Incremental streaming parser that emits completed `<fork ...>...</fork>` directives mid-stream."""

    def __init__(self, max_forks: int = 8) -> None:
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
                v = (am.group(2) if am.group(2) is not None else (am.group(3) if am.group(3) is not None else (am.group(4) or ""))).strip()
                attrs[k] = v
            ftype = (attrs.get("type") or short_t or "subagent").strip().lower()
            if ftype not in ("python", "verify", "subagent"):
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
                    model=(attrs.get("model") or ("cross" if ftype == "verify" else "auto")).strip(),
                    effort=(attrs.get("effort") or "low").strip().lower(),
                    role=(attrs.get("role") or ("verifier" if ftype == "verify" else "explorer")).strip().lower(),
                    source_channel=ch,
                    char_offset=m.start(),
                )
            )
        return out


def _execute_python_sandbox(code: str, timeout_s: float = 15.0) -> Dict[str, Any]:
    """Run an isolated Python 3 snippet inside a fresh temp directory with strict timeout."""
    t0 = time.monotonic()
    clean = code.strip()
    if clean.startswith("```"):
        lines = clean.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        clean = "\n".join(lines).strip()
    if not clean:
        return {"ok": False, "rc": -1, "output": "empty python block", "elapsed_s": 0.0}

    with tempfile.TemporaryDirectory(prefix="midthink_py_") as tmpd:
        script_p = Path(tmpd) / "snippet.py"
        script_p.write_text(clean + "\n", encoding="utf-8")
        safe_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": tmpd,
            "TMPDIR": tmpd,
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script_p)],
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
        except Exception as exc:
            return {
                "ok": False,
                "rc": -1,
                "output": f"Python fork error: {type(exc).__name__}: {exc}",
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
                "User-Agent": "local-llm-swarm-midthink/1.0",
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
            except Exception:
                continue
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _call_child_llm(
    *,
    base_url: str,
    model_id: str,
    alias: str,
    effort: str,
    role: str,
    task_body: str,
    is_verify: bool = False,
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
        "temperature": 0.0,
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


def _emit_log_event(log_fh: Any, log_lock: threading.Lock, obj: Dict[str, Any]) -> None:
    if log_fh is None:
        return
    with log_lock:
        try:
            log_fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
            log_fh.flush()
        except Exception:
            pass


def _strip_fork_markup(text: str) -> str:
    """Clean trailing control tags from final answer text."""
    s = _FORK_TAG_RE.sub("", text or "")
    s = re.sub(r"</?join\s*/?>", "", s, flags=re.I)
    return s.strip()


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
    max_forks_per_round: int = 6,
    max_tokens: Optional[int] = None,
    allow_python: bool = True,
    python_timeout_s: float = 15.0,
    timeout_s: float = 480.0,
    log_path: Optional[Path] = None,
    stream_fn: Callable[[str, Dict[str, Any], float], Iterable[Dict[str, Any]]] = _stream_chat_completion_sse,
    python_fn: Callable[[str, float], Dict[str, Any]] = _execute_python_sandbox,
) -> Dict[str, Any]:
    """Run a full multi-round Mid-Think Fork session with real concurrent overlap & KV telemetry."""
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
        sys_txt += "\nNOTE: Python sandbox execution is disabled for this session; use `<fork type=\"verify\">` or `<fork type=\"subagent\">`."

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
        except Exception:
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
    final_answer = ""
    all_tool_names: List[str] = []

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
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
                        res["finished_rel_s"] = round(time.monotonic() - round_t0, 4)
                        _emit_log_event(log_fh, log_lock, {"type": "tool_execution_end", "toolName": tool_label})
                        return res

                    fut = pool.submit(_runner)
                    inflight.append((d, spawned_rel_s, fut))

                payload: Dict[str, Any] = {
                    "model": primary_model_id,
                    "messages": messages,
                    "max_tokens": req_mt,
                    "temperature": 0.2 if r_idx == 1 else 0.1,
                    "stop": ["<join/>", "</join>"],
                    "stream": True,
                    "stream_options": {"include_usage": True},
                    "chat_template_kwargs": {
                        "reasoning_effort": eff_primary,
                        "preserve_thinking": True,
                    },
                }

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
                        }
                    fin_rel_s = float(fres.get("finished_rel_s") or (spawned_rel_s + float(fres.get("elapsed_s") or 0.0)))
                    overlap_s = round(max(0.0, min(fin_rel_s, parent_turn_end_s) - spawned_rel_s), 4)
                    extra_wait_s = round(max(0.0, fin_rel_s - parent_turn_end_s), 4)
                    total_overlap_s += overlap_s
                    total_fork_wall_s += float(fres.get("elapsed_s") or 0.0)
                    rec = {
                        "round": r_idx,
                        "index": d.index,
                        "type": d.fork_type,
                        "source_channel": d.source_channel,
                        "target": fres.get("target_alias") or d.model,
                        "role": d.role,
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
            except Exception:
                pass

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
