#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Reusable Multi-Wave, Multi-Card Four-Track Local Swarm Harness (`four_track_harness.py`).

Encodes production-tested local Qwen4 (:8014) + Flash-Next (:8012) orchestration
best practices into one zero-cloud-quota reusable recipe callable from ANY lane
(AGY, Pi, Codex, Claude, Hermes, or CI):

1. Manifest / file-safe prompts (`--spec` / `prompt_file` / `@file`) — zero bash backtick mangling.
2. Pre-flight Kahn DAG wave planner — validates acyclicity and builds parallel Wave 0..K schedules.
3. Disjoint `owned_files` collision guard — blocks concurrent writable tracks from clobbering files.
4. Effort legality guard — enforces model-specific reasoning efforts (`qwen4`: off|low|high|xhigh;
   `flash-next`: off|low|medium|xhigh).
5. Capability-aware role routing — auto-upgrades read-only `explorer` tracks needing shell/network
   tools (`needs_shell` or shell verbs) to `auditor` (read-only + real non-mutating bash).
6. Automatic cross-card verification (`exclude_card_ids`) + upstream receipt handoff.
7. Bounded 1-shot self-healing retry on raw `<tool_call>` leaks, verifier theater, or empty answers,
   with optional cross-card failover.
8. Optional Gestalt v3 Gate-4 (`gestalt-check prove`) post-run lock & unified SHA-256 receipt +
   Markdown synthesis report (`four_track_receipt.json`, `four_track_summary.md`).
"""
from __future__ import annotations

import argparse
import asyncio
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

LIB_DIR = Path(os.environ.get("LOCAL_LLM_SWARM_LIB_DIR", str(Path(__file__).resolve().parent)))
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import orchestrator_engine as oe  # noqa: E402

SCHEMA_VERSION = "four_track_harness.v1"

# Valid per-model reasoning efforts (prevents HTTP 400 on strict SGLang endpoints).
VALID_EFFORTS_BY_MODEL: Dict[str, Set[str]] = {
    "auto": {"auto", "off", "low", "medium", "high", "xhigh"},
    "qwen4": {"auto", "off", "low", "high", "xhigh"},
    "flash-next": {"auto", "off", "low", "medium", "xhigh"},
    "cascade": {"auto", "off", "low", "medium", "high"},
    "lfm3": {"auto", "off"},
}

READ_ONLY_DEFAULT_ROLES = frozenset({"explorer", "researcher", "verifier", "auditor", "reviewer"})
VERIFIER_LIKE_ROLES = frozenset({"verifier", "auditor", "reviewer"})
VALID_TRACK_MODES = frozenset({"auto", "single", "orchestrate", "midthink", "hyperthink"})

# Heuristic detector for explorer prompts that actually need shell execution (curl, pytest, git, ssh, etc.)
_SHELL_NEEDED_RE = re.compile(
    r"(?i)(?:\b(?:curl|wget|pytest|python3?|git\s+(?:status|log|diff|show|rev-parse)|ssh\s+|"
    r"systemctl|nvidia-smi|ss\s+-|lsof|sha256sum|npm\s+(?:run|test)|cargo\s+test|go\s+test|"
    r"docker\s+|http://|https://)\b)"
)

_RETRYABLE_STATUSES = frozenset({"done_empty", "error", "timeout"})
_TERMINAL_GOOD_STATUSES = frozenset({"done", "turn_cap"})


def sha16_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def sha16_file(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _detect_parent_lane(parent_lane: Optional[str] = None, parent_conv_id: Optional[str] = None) -> Optional[str]:
    for cand in (parent_conv_id, parent_lane):
        if cand and str(cand).strip():
            return str(cand).strip()
    for env_k in (
        "PI_SWARM_PARENT_LANE",
        "ANTIGRAVITY_CONVERSATION_ID",
        "CLAUDE_SESSION_ID",
        "CODEX_THREAD_ID",
        "GEMINI_SESSION_ID",
        "OPENCODE_SESSION_ID",
    ):
        v = os.environ.get(env_k)
        if v and v.strip():
            return v.strip()
    return None


def _resolve_task_text(track: Dict[str, Any], base_dir: Path) -> str:
    """Resolve task prompt from `prompt_file`, `@path`, or inline `task`/`prompt` string."""
    pf = track.get("prompt_file")
    if pf:
        p = Path(str(pf))
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        if not p.is_file():
            raise ValueError(f"Track '{track.get('id')}' prompt_file not found: {p}")
        return p.read_text(encoding="utf-8").strip()

    raw = str(track.get("task") or track.get("prompt") or "").strip()
    if raw.startswith("@") and len(raw) > 1:
        p = Path(raw[1:].strip())
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        if not p.is_file():
            raise ValueError(f"Track '{track.get('id')}' @prompt file not found: {p}")
        return p.read_text(encoding="utf-8").strip()
    return raw


def _normalize_owned_pattern(raw_path: str, cwd: Path) -> Tuple[str, bool]:
    """Return `(normalized_str, is_glob)` for collision comparison."""
    s = str(raw_path or "").strip()
    is_glob = any(ch in s for ch in ("*", "?", "["))
    if is_glob:
        p = Path(s)
        if not p.is_absolute():
            s = os.path.normpath(str(cwd / s))
        else:
            s = os.path.normpath(s)
        return s, True
    p = Path(s)
    if not p.is_absolute():
        p = cwd / p
    return os.path.normpath(str(p)), False


def _patterns_overlap(p1: str, g1: bool, p2: str, g2: bool) -> bool:
    """Return True if two normalized paths or globs can match a common file."""
    if p1 == p2:
        return True
    if not g1 and not g2:
        # Directory containment check: `src` overlaps `src/foo.py`
        s1 = p1.rstrip(os.sep) + os.sep
        s2 = p2.rstrip(os.sep) + os.sep
        return p2.startswith(s1) or p1.startswith(s2)
    if g1 and not g2:
        if fnmatch.fnmatch(p2, p1):
            return True
        prefix1 = re.split(r"[*?[]", p1, maxsplit=1)[0].rstrip(os.sep)
        if prefix1 and (p2 == prefix1 or p2.startswith(prefix1 + os.sep)):
            return True
        return False
    if g2 and not g1:
        return _patterns_overlap(p2, g2, p1, g1)
    # Both globs: check exact match or overlapping non-glob directory prefixes
    prefix1 = re.split(r"[*?[]", p1, maxsplit=1)[0].rstrip(os.sep)
    prefix2 = re.split(r"[*?[]", p2, maxsplit=1)[0].rstrip(os.sep)
    if not prefix1 or not prefix2:
        return True
    return (
        prefix1 == prefix2
        or prefix1.startswith(prefix2 + os.sep)
        or prefix2.startswith(prefix1 + os.sep)
    )


def _compute_ancestors(tracks_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Set[str]]:
    memo: Dict[str, Set[str]] = {}

    def _walk(tid: str) -> Set[str]:
        if tid in memo:
            return memo[tid]
        anc: Set[str] = set()
        for dep in tracks_by_id[tid]["depends_on"]:
            anc.add(dep)
            anc.update(_walk(dep))
        memo[tid] = anc
        return anc

    for tid in tracks_by_id:
        _walk(tid)
    return memo


def _topological_waves(tracks: List[Dict[str, Any]]) -> List[List[str]]:
    """Group tracks into deterministic parallel waves via Kahn's topological sort."""
    by_id = {t["id"]: t for t in tracks}
    order_idx = {t["id"]: i for i, t in enumerate(tracks)}
    indeg: Dict[str, int] = {t["id"]: len(t["depends_on"]) for t in tracks}
    children: Dict[str, List[str]] = {t["id"]: [] for t in tracks}
    for t in tracks:
        for dep in t["depends_on"]:
            children[dep].append(t["id"])

    ready = sorted([tid for tid, d in indeg.items() if d == 0], key=lambda x: order_idx[x])
    waves: List[List[str]] = []
    visited = 0

    while ready:
        wave = list(ready)
        waves.append(wave)
        next_ready: List[str] = []
        for tid in wave:
            visited += 1
            for ch in children[tid]:
                indeg[ch] -= 1
                if indeg[ch] == 0:
                    next_ready.append(ch)
        ready = sorted(next_ready, key=lambda x: order_idx[x])

    if visited != len(tracks):
        stuck = [tid for tid, d in indeg.items() if d > 0]
        raise ValueError(f"Dependency cycle detected among tracks: {stuck}")
    return waves


def validate_manifest(
    manifest: Dict[str, Any],
    *,
    base_dir: Optional[Path] = None,
    default_cwd: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and normalize a four-track manifest into an executable wave plan.

    Raises `ValueError` on schema errors, dependency cycles, illegal model/effort pairs,
    or overlapping `owned_files` between concurrent writable tracks.
    """
    if not isinstance(manifest, dict):
        raise ValueError("Manifest must be a JSON object")

    raw_tracks = manifest.get("tracks")
    if not isinstance(raw_tracks, list) or not raw_tracks:
        raise ValueError("Manifest must contain a non-empty 'tracks' list")
    if len(raw_tracks) > 16:
        raise ValueError(f"Manifest has {len(raw_tracks)} tracks; maximum supported is 16")

    cwd_str = str(manifest.get("cwd") or default_cwd or os.getcwd()).strip()
    cwd_path = Path(cwd_str).expanduser().resolve()
    bdir = (base_dir or cwd_path).resolve()

    default_topology = str(manifest.get("topology") or "multi_card_spread").strip()
    default_backend = str(manifest.get("backend") or "pi").strip()
    default_timeout = int(manifest.get("timeout_s") or 420)
    default_max_retries = max(0, min(int(manifest.get("max_retries", 1)), 3))
    failover_on_retry = bool(manifest.get("failover_card_on_retry", True))
    allow_role_upgrade = bool(manifest.get("allow_role_upgrade", True))
    include_gestalt = bool(manifest.get("include_gestalt", True))

    norm_tracks: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    warnings: List[str] = []

    for idx, raw in enumerate(raw_tracks):
        if not isinstance(raw, dict):
            raise ValueError(f"tracks[{idx}] must be an object")
        tid = str(raw.get("id") or f"track_{idx + 1}").strip()
        if not tid or not re.match(r"^[a-zA-Z0-9._-]+$", tid):
            raise ValueError(f"Invalid track id '{tid}' (use alphanumeric, _, -, .)")
        if tid in seen_ids:
            raise ValueError(f"Duplicate track id '{tid}'")
        seen_ids.add(tid)

        task_txt = _resolve_task_text(raw, bdir)
        if not task_txt:
            raise ValueError(f"Track '{tid}' has an empty 'task' / 'prompt_file'")

        role = str(raw.get("role") or "explorer").strip().lower()
        mode = str(raw.get("mode") or "single").strip().lower()
        if mode not in VALID_TRACK_MODES:
            raise ValueError(f"Track '{tid}' invalid mode '{mode}' (expected one of {sorted(VALID_TRACK_MODES)})")

        model = str(raw.get("model") or ("flash-next" if mode == "midthink" else "qwen4")).strip().lower()
        effort = str(raw.get("effort") or ("low" if mode == "midthink" else ("low" if role == "explorer" else "high"))).strip().lower()
        # Normalize default effort when flash-next is chosen without explicit effort
        if "effort" not in raw and model == "flash-next" and mode != "midthink":
            effort = "medium"

        allowed_efforts = VALID_EFFORTS_BY_MODEL.get(model)
        if allowed_efforts is not None and effort not in allowed_efforts:
            raise ValueError(
                f"Track '{tid}' has illegal effort '{effort}' for model '{model}'. "
                f"Allowed efforts for '{model}': {sorted(allowed_efforts)}."
            )

        t_cwd = str(raw.get("cwd") or cwd_path).strip()
        t_cwd_path = Path(t_cwd).expanduser()
        if not t_cwd_path.is_absolute():
            t_cwd_path = (cwd_path / t_cwd_path).resolve()
        else:
            t_cwd_path = t_cwd_path.resolve()

        raw_ro = raw.get("read_only")
        if raw_ro is None:
            read_only = role in READ_ONLY_DEFAULT_ROLES
        else:
            read_only = bool(raw_ro)

        owned_files = [str(f).strip() for f in (raw.get("owned_files") or raw.get("files") or []) if str(f).strip()]
        done_check = str(raw.get("done_check") or "").strip()
        needs_shell = bool(raw.get("needs_shell", False))

        # Capability-aware role routing: pure `explorer` lacks bash; upgrade to `auditor` when shell is needed
        role_upgraded_from: Optional[str] = None
        role_upgrade_reason: Optional[str] = None
        if role == "explorer" and mode != "midthink":
            shell_match = _SHELL_NEEDED_RE.search(task_txt)
            if needs_shell or bool(done_check) or shell_match is not None:
                reason = (
                    "needs_shell=true"
                    if needs_shell
                    else ("done_check specified" if done_check else f"prompt references shell/tool '{shell_match.group(0)}'")
                )
                if allow_role_upgrade and bool(raw.get("allow_role_upgrade", True)):
                    role_upgraded_from = role
                    role = "auditor"
                    read_only = True
                    role_upgrade_reason = f"Auto-upgraded read-only explorer -> auditor (read-only + non-mutating bash) because {reason}"
                    warnings.append(f"[{tid}] {role_upgrade_reason}")
                else:
                    warnings.append(
                        f"[{tid}] role='explorer' has no bash tool, yet {reason}; consider role='auditor' or needs_shell=true"
                    )

        deps = [str(d).strip() for d in (raw.get("depends_on") or []) if str(d).strip()]
        cross_from = [str(d).strip() for d in (raw.get("cross_card_from") or []) if str(d).strip()]
        auto_cross_card = bool(raw.get("auto_cross_card", role in VERIFIER_LIKE_ROLES))

        norm_tracks.append(
            {
                "id": tid,
                "label": str(raw.get("label") or tid),
                "task": task_txt,
                "role": role,
                "role_upgraded_from": role_upgraded_from,
                "role_upgrade_reason": role_upgrade_reason,
                "mode": mode,
                "model": model,
                "effort": effort,
                "backend": str(raw.get("backend") or default_backend).strip(),
                "cwd": str(t_cwd_path),
                "owned_files": owned_files,
                "read_only": read_only,
                "done_check": done_check,
                "verify": bool(raw.get("verify", False)),
                "required": bool(raw.get("required", True)),
                "depends_on": deps,
                "cross_card_from": cross_from,
                "auto_cross_card": auto_cross_card,
                "exclude_card_ids": [str(x).strip() for x in (raw.get("exclude_card_ids") or []) if str(x).strip()],
                "timeout_s": int(raw.get("timeout_s") or default_timeout),
                "max_continuations": int(raw.get("max_continuations", 1)),
                "max_retries": max(0, min(int(raw.get("max_retries", default_max_retries)), 3)),
                "topology": str(raw.get("topology") or default_topology).strip(),
                "include_gestalt": bool(raw.get("include_gestalt", include_gestalt)),
                "cross_model": str(raw.get("cross_model") or "auto").strip(),
                "max_rounds": int(raw.get("max_rounds") or 5),
                "allow_python": bool(raw.get("allow_python", True)),
            }
        )

    by_id = {t["id"]: t for t in norm_tracks}
    for t in norm_tracks:
        for dep in t["depends_on"]:
            if dep not in by_id:
                raise ValueError(f"Track '{t['id']}' depends_on unknown track '{dep}'")
            if dep == t["id"]:
                raise ValueError(f"Track '{t['id']}' cannot depend on itself")
        for cf in t["cross_card_from"]:
            if cf not in by_id:
                raise ValueError(f"Track '{t['id']}' cross_card_from unknown track '{cf}'")

    waves = _topological_waves(norm_tracks)
    wave_of: Dict[str, int] = {}
    for w_idx, w_tids in enumerate(waves):
        for tid in w_tids:
            wave_of[tid] = w_idx
            by_id[tid]["wave"] = w_idx

    # Disjoint owned_files collision check across concurrent writable tracks
    ancestors = _compute_ancestors(by_id)
    writable = [t for t in norm_tracks if not t["read_only"]]
    for i in range(len(writable)):
        t1 = writable[i]
        c1 = Path(t1["cwd"])
        pats1 = [_normalize_owned_pattern(p, c1) for p in t1["owned_files"]]
        for j in range(i + 1, len(writable)):
            t2 = writable[j]
            # Sequential dependency edge means t1 and t2 never execute concurrently
            if t1["id"] in ancestors[t2["id"]] or t2["id"] in ancestors[t1["id"]]:
                continue
            c2 = Path(t2["cwd"])
            pats2 = [_normalize_owned_pattern(p, c2) for p in t2["owned_files"]]
            if not pats1 or not pats2:
                warnings.append(
                    f"Concurrent writable tracks '{t1['id']}' and '{t2['id']}' should both declare explicit disjoint 'owned_files'"
                )
                continue
            for p1, g1 in pats1:
                for p2, g2 in pats2:
                    if _patterns_overlap(p1, g1, p2, g2):
                        raise ValueError(
                            f"Disjoint owned_files collision between concurrent writable tracks "
                            f"'{t1['id']}' ({p1}) and '{t2['id']}' ({p2}). "
                            f"Split file ownership or add an explicit 'depends_on' edge."
                        )

    return {
        "schema_version": SCHEMA_VERSION,
        "name": str(manifest.get("name") or "local-four-track-run").strip(),
        "objective": str(manifest.get("objective") or "").strip(),
        "cwd": str(cwd_path),
        "topology": default_topology,
        "failover_card_on_retry": failover_on_retry,
        "gestalt_prove_paths": [str(x).strip() for x in (manifest.get("gestalt_prove_paths") or []) if str(x).strip()],
        "gestalt_prove_all": bool(manifest.get("gestalt_prove_all", False)),
        "tracks": norm_tracks,
        "waves": waves,
        "warnings": warnings,
    }


def _build_upstream_context(
    track: Dict[str, Any],
    completed_by_id: Dict[str, Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Build `<UPSTREAM_TRACK_RECEIPTS>` addendum and cross-card `exclude_card_ids`."""
    deps = list(track["depends_on"])
    cross_sources = list(track["cross_card_from"])
    if track["auto_cross_card"] and not cross_sources:
        cross_sources = list(deps)

    exclude_cards: List[str] = list(track["exclude_card_ids"])
    for src_id in cross_sources:
        rec = completed_by_id.get(src_id)
        if not rec:
            continue
        cid = str(rec.get("card_id") or "").strip()
        if cid and cid not in exclude_cards:
            exclude_cards.append(cid)

    if not deps:
        return track["task"], exclude_cards

    lines = [track["task"], "", "<UPSTREAM_TRACK_RECEIPTS>"]
    for dep_id in deps:
        rec = completed_by_id.get(dep_id)
        if not rec:
            continue
        ans_excerpt = str(rec.get("answer") or "").strip()[:2400]
        files_s = json.dumps(rec.get("file_sha16s") or {}, sort_keys=True)
        lines.append(
            f"- Track `{dep_id}` | job_id={rec.get('job_id')} | role={rec.get('role')} | "
            f"model={rec.get('model')} | card={rec.get('card_id')} | status={rec.get('status')} | "
            f"exit={rec.get('exit_code')} | done_check={rec.get('done_check_passed')} | "
            f"sha16={rec.get('output_sha16')} | files={files_s}"
        )
        if ans_excerpt:
            lines.append(f"  Summary:\n  {ans_excerpt.replace(chr(10), chr(10) + '  ')}")
    lines.append("</UPSTREAM_TRACK_RECEIPTS>")
    return "\n".join(lines), exclude_cards


def _detect_track_quality_issue(
    track: Dict[str, Any],
    result_payload: Dict[str, Any],
) -> Tuple[bool, bool, Optional[str]]:
    """Inspect a completed job result for raw `<tool_call>` leaks, verifier theater, or empty/error failure."""
    status = str(result_payload.get("status") or "error")
    answer = str(result_payload.get("answer") or "").strip()
    tool_calls = list(result_payload.get("tool_calls") or [])
    dc_passed = result_payload.get("done_check_passed")

    leak = oe.detect_raw_tool_call_leak(answer, tool_calls, allow_mid_session=True)
    theater = oe.detect_verifier_theater(
        track["role"],
        answer,
        tool_calls,
        done_check_passed=dc_passed,
    )

    if leak:
        return True, theater, "raw_tool_call_leak"
    if theater:
        return leak, True, "verifier_theater"
    if status in _RETRYABLE_STATUSES:
        return leak, theater, f"status_{status}"
    if status in _TERMINAL_GOOD_STATUSES and not answer:
        return leak, theater, "empty_answer"
    if dc_passed is False:
        return leak, theater, "done_check_failed"
    return leak, theater, None


def _build_retry_prompt(base_prompt: str, reason: str, prev_error: Optional[str]) -> str:
    if reason == "raw_tool_call_leak":
        note = (
            "Your previous attempt emitted raw `<tool_call>` / `<function=...>` XML markup in assistant text "
            "instead of invoking native tools cleanly. Invoke native tools properly, do NOT emit raw XML tool markup, "
            "and finish with a concise, verified `SUBAGENT_RECEIPT`."
        )
    elif reason == "verifier_theater":
        note = (
            "Your previous verification attempt claimed PASS without executing real bash verification commands. "
            "Run real non-mutating bash verification commands (`pytest`, `python3`, `sha256sum`, etc.) and report "
            "exact exit codes, OR explicitly report `STATIC_REVIEW_ONLY` if execution is impossible."
        )
    elif reason == "done_check_failed":
        note = (
            "Your previous attempt did not satisfy the required `done_check` command. "
            "Re-inspect the failure, fix the root cause within your owned files, and verify the exact `done_check` passes."
        )
    else:
        err_ctx = f" ({prev_error})" if prev_error else ""
        note = (
            f"Your previous attempt ended with `{reason}`{err_ctx}. "
            "Complete the task cleanly and return a concrete, self-contained final answer with exact evidence."
        )
    return f"{base_prompt}\n\n<SELF_HEAL_RETRY reason=\"{reason}\">\n{note}\n</SELF_HEAL_RETRY>"


def _extract_sc(res: Any) -> Dict[str, Any]:
    if isinstance(res, dict):
        return res
    sc = getattr(res, "structured_content", None)
    if isinstance(sc, dict):
        return sc
    return {}


class DefaultSwarmRuntime:
    """Live runtime delegating directly to `local-llm-swarm-mcp`'s `server.py` async tools."""

    def __init__(self, srv_module: Optional[Any] = None) -> None:
        if srv_module is None:
            import server as srv  # noqa: E402
            self._srv = srv
        else:
            self._srv = srv_module

    async def spawn(self, **kwargs: Any) -> Dict[str, Any]:
        res = await self._srv.local_subagent_spawn(**kwargs)
        sc = _extract_sc(res)
        if getattr(res, "is_error", False) and not sc.get("error"):
            sc["error"] = "spawn_error"
            sc["status"] = "error"
        return sc

    async def midthink(self, **kwargs: Any) -> Dict[str, Any]:
        res = await self._srv.local_swarm_midthink(**kwargs)
        sc = _extract_sc(res)
        if getattr(res, "is_error", False) and not sc.get("error"):
            sc["error"] = "midthink_error"
            sc["status"] = "error"
        return sc

    async def wait(self, job_ids: List[str], timeout_s: int = 300) -> Dict[str, Any]:
        res = await self._srv.local_subagent_wait(job_ids=job_ids, timeout_s=timeout_s)
        return _extract_sc(res)

    async def result(self, job_id: str, max_chars: int = 24000) -> Dict[str, Any]:
        res = await self._srv.local_subagent_result(job_id=job_id, max_chars=max_chars)
        return _extract_sc(res)


def run_gestalt_prove(
    *,
    path_ids: Sequence[str] = (),
    prove_all: bool = False,
    gestalt_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Run Gestalt v3 Gate-4 deterministic proof checks and return structured receipt."""
    if not prove_all and not path_ids:
        return {"ran": False, "passed": True, "skipped_reason": "not_requested"}

    gbin = gestalt_bin or os.environ.get("GESTALT_CHECK_BIN") or shutil.which("gestalt-check")
    if not gbin:
        cand = Path.home() / ".local" / "bin" / "gestalt-check"
        if cand.is_file():
            gbin = str(cand)
    if not gbin:
        return {
            "ran": False,
            "passed": False,
            "error": "gestalt-check binary not found on PATH (set GESTALT_CHECK_BIN or install gestalt-check)",
        }

    cmd: List[str] = [gbin, "prove"]
    if prove_all:
        cmd.append("--all")
    else:
        for pid in path_ids:
            cmd.extend(["--id", str(pid)])
    cmd.append("--json")

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[four_track_harness] gestalt-check execution failed: {exc}", file=sys.stderr)
        return {
            "ran": True,
            "passed": False,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "cmd": cmd,
            "error": str(exc),
        }

    elapsed_s = round(time.perf_counter() - t0, 2)
    parsed: Any = None
    parse_error: Optional[str] = None
    raw_out = (proc.stdout or "").strip()
    if raw_out:
        try:
            parsed = json.loads(raw_out)
        except (json.JSONDecodeError, ValueError) as parse_exc:
            parse_error = str(parse_exc)
            print(f"[four_track_harness] gestalt-check stdout JSON parse failed: {parse_error}", file=sys.stderr)

    return {
        "ran": True,
        "passed": proc.returncode == 0,
        "returncode": proc.returncode,
        "elapsed_s": elapsed_s,
        "cmd": cmd,
        "parsed": parsed,
        "parse_error": parse_error,
        "stdout_tail": (proc.stdout or "")[-1200:],
        "stderr_tail": (proc.stderr or "")[-600:],
    }


def render_markdown_summary(receipt: Dict[str, Any]) -> str:
    """Render a concise, copy-pasteable Markdown summary report for Beads/PRs/chat."""
    lines = [
        f"# Four-Track Local Swarm Receipt — `{receipt['name']}`",
        "",
        f"- **Status:** `{'PASS' if receipt['all_passed'] else 'FAIL'}` (`{receipt['tracks_passed']}/{receipt['tracks_total']}` tracks passed, `{receipt['required_passed']}/{receipt['required_total']}` required)",
        f"- **Wall Time:** `{receipt['wall_s']:.2f}s` · **Sum Track Time:** `{receipt['sum_track_s']:.2f}s` · **DAG Speedup:** **`{receipt['parallel_speedup']:.2f}x`** · **Peak Wave Compute Speedup:** **`{receipt.get('max_wave_compute_speedup', 1.0):.2f}x`**",
        f"- **Cards Used:** `{json.dumps(receipt['cards_used'], sort_keys=True)}` · **Retries:** `{receipt['total_retries']}` · **Cloud Quota Cost:** `$0.00`",
    ]
    if receipt.get("objective"):
        lines.append(f"- **Objective:** {receipt['objective']}")
    if receipt.get("receipt_sha16"):
        lines.append(f"- **Receipt SHA-16:** `{receipt['receipt_sha16']}`")
    lines.extend([
        "",
        "| Wave | Track | Role | Model / Card | Effort | Status | Elapsed | Retries | Leak/Theater | SHA-16 |",
        "|---:|---|---|---|---|---|---:|---:|---|---|",
    ])
    for tr in receipt["tracks"]:
        role_col = tr["role"]
        if tr.get("role_upgraded_from"):
            role_col = f"{tr['role']} (from {tr['role_upgraded_from']})"
        flags = []
        if tr.get("leak_detected"):
            flags.append("LEAK")
        if tr.get("theater_detected"):
            flags.append("THEATER")
        flag_s = ",".join(flags) if flags else "clean"
        lines.append(
            f"| {tr['wave']} | `{tr['id']}` | {role_col} | `{tr.get('model') or '?'}` / `{tr.get('card_id') or '?'}` | "
            f"`{tr.get('effort') or '?'}` | `{tr.get('status')}` | {float(tr.get('elapsed_s') or 0.0):.2f}s | "
            f"{tr.get('retries', 0)} | {flag_s} | `{tr.get('output_sha16') or '-'}` |"
        )

    gg = receipt.get("gestalt_gate4") or {}
    if gg.get("ran"):
        lines.extend([
            "",
            f"## Gestalt v3 Gate-4 Proof: `{'PASS' if gg.get('passed') else 'FAIL'}` (rc={gg.get('returncode')}, {gg.get('elapsed_s')}s)",
        ])

    if receipt.get("warnings"):
        lines.extend(["", "## Pre-Flight Notes & Automatic Routing Upgrades"])
        for w in receipt["warnings"]:
            lines.append(f"- {w}")

    lines.extend(["", "## Track Answers"])
    for tr in receipt["tracks"]:
        lines.append(f"\n### `{tr['id']}` (`{tr.get('job_id')}` · `{tr.get('status')}`)")
        prev = str(tr.get("answer") or tr.get("error") or "(empty)").strip()
        lines.append(prev[:1600])

    return "\n".join(lines).rstrip() + "\n"


async def run_four_track_manifest(
    manifest: Dict[str, Any],
    *,
    base_dir: Optional[Path] = None,
    default_cwd: Optional[str] = None,
    out_dir: Optional[Path] = None,
    parent_lane: Optional[str] = None,
    parent_conv_id: Optional[str] = None,
    runtime: Optional[Any] = None,
    gestalt_prove_paths: Sequence[str] = (),
    gestalt_prove_all: bool = False,
    gestalt_bin: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Validate and execute a multi-wave four-track manifest on local Zeta/Delta GPUs."""
    plan = validate_manifest(manifest, base_dir=base_dir, default_cwd=default_cwd)
    eff_parent_lane = _detect_parent_lane(parent_lane, parent_conv_id)

    prove_paths = list(gestalt_prove_paths) or list(plan["gestalt_prove_paths"])
    prove_all = bool(gestalt_prove_all or plan["gestalt_prove_all"])

    if dry_run:
        return {
            "schema_version": SCHEMA_VERSION,
            "dry_run": True,
            "ok": True,
            "plan": plan,
            "parent_lane": eff_parent_lane,
            "gestalt_prove_paths": prove_paths,
            "gestalt_prove_all": prove_all,
        }

    rt = runtime or DefaultSwarmRuntime()
    tracks_by_id = {t["id"]: t for t in plan["tracks"]}
    completed_by_id: Dict[str, Dict[str, Any]] = {}
    t_wall_start = time.perf_counter()

    async def _launch_one(
        track: Dict[str, Any],
        prompt_text: str,
        exclude_cards: List[str],
    ) -> Dict[str, Any]:
        if track["mode"] == "midthink":
            return await rt.midthink(
                task=prompt_text,
                model=track["model"] if track["model"] != "auto" else "flash-next",
                effort=track["effort"] if track["effort"] != "auto" else "low",
                cross_model=track["cross_model"],
                max_rounds=track["max_rounds"],
                allow_python=track["allow_python"],
                cwd=track["cwd"],
                parent_lane=eff_parent_lane,
                wait=False,
                timeout_s=track["timeout_s"],
            )
        return await rt.spawn(
            task=prompt_text,
            role=track["role"],
            mode=track["mode"],
            model=track["model"],
            effort=track["effort"],
            backend=track["backend"],
            cwd=track["cwd"],
            files=track["owned_files"] or None,
            read_only=track["read_only"],
            verify=track["verify"],
            timeout_s=track["timeout_s"],
            parent_lane=eff_parent_lane,
            done_check=track["done_check"],
            max_continuations=track["max_continuations"],
            topology=track["topology"],
            include_gestalt=track["include_gestalt"],
            exclude_card_ids=exclude_cards or None,
        )

    for wave_idx, wave_tids in enumerate(plan["waves"]):
        # Prepare wave launches (skip tracks whose required upstream dependency failed)
        active_wave: Dict[str, Dict[str, Any]] = {}
        for tid in wave_tids:
            tr = tracks_by_id[tid]
            failed_deps = [
                d for d in tr["depends_on"]
                if completed_by_id.get(d, {}).get("passed") is not True
            ]
            if failed_deps:
                completed_by_id[tid] = {
                    "id": tid,
                    "label": tr["label"],
                    "wave": wave_idx,
                    "role": tr["role"],
                    "role_upgraded_from": tr["role_upgraded_from"],
                    "mode": tr["mode"],
                    "model": tr["model"],
                    "card_id": None,
                    "effort": tr["effort"],
                    "required": tr["required"],
                    "job_id": None,
                    "status": "skipped_upstream_failed",
                    "passed": False,
                    "exit_code": None,
                    "elapsed_s": 0.0,
                    "started_offset_s": round(time.perf_counter() - t_wall_start, 3),
                    "finished_offset_s": round(time.perf_counter() - t_wall_start, 3),
                    "retries": 0,
                    "attempt_history": [],
                    "leak_detected": False,
                    "theater_detected": False,
                    "done_check_passed": None,
                    "output_sha16": None,
                    "file_sha16s": {},
                    "answer": "",
                    "error": f"Skipped because upstream track(s) failed: {failed_deps}",
                }
                continue

            base_prompt, excl_cards = _build_upstream_context(tr, completed_by_id)
            active_wave[tid] = {
                "track": tr,
                "base_prompt": base_prompt,
                "prompt": base_prompt,
                "exclude_cards": list(excl_cards),
                "attempt": 0,
                "attempt_history": [],
                "started_offset_s": round(time.perf_counter() - t_wall_start, 3),
                "t0": time.perf_counter(),
            }

        # Execute wave with bounded self-healing retries
        pending_tids = list(active_wave.keys())
        while pending_tids:
            spawn_coros = [
                _launch_one(
                    active_wave[tid]["track"],
                    active_wave[tid]["prompt"],
                    active_wave[tid]["exclude_cards"],
                )
                for tid in pending_tids
            ]
            spawn_results = await asyncio.gather(*spawn_coros, return_exceptions=True)

            job_to_tid: Dict[str, str] = {}
            spawn_info_by_tid: Dict[str, Dict[str, Any]] = {}
            immediate_failures: List[str] = []

            for tid, sres in zip(pending_tids, spawn_results):
                if isinstance(sres, Exception):
                    spawn_info_by_tid[tid] = {"status": "error", "error": str(sres)}
                    immediate_failures.append(tid)
                else:
                    spawn_info_by_tid[tid] = sres
                    jid = str(sres.get("job_id") or "").strip()
                    if jid:
                        job_to_tid[jid] = tid
                    else:
                        immediate_failures.append(tid)

            if job_to_tid:
                max_to = max(active_wave[tid]["track"]["timeout_s"] for tid in job_to_tid.values())
                await rt.wait(list(job_to_tid.keys()), timeout_s=max_to + 30)
                res_list = await asyncio.gather(
                    *(rt.result(jid) for jid in job_to_tid.keys()),
                    return_exceptions=True,
                )
            else:
                res_list = []

            fetched_by_tid: Dict[str, Dict[str, Any]] = {}
            for jid, rres in zip(job_to_tid.keys(), res_list):
                tid = job_to_tid[jid]
                if isinstance(rres, Exception):
                    fetched_by_tid[tid] = {"job_id": jid, "status": "error", "error": str(rres)}
                else:
                    fetched_by_tid[tid] = rres
            for tid in immediate_failures:
                fetched_by_tid[tid] = spawn_info_by_tid[tid]

            next_retry_tids: List[str] = []
            for tid in pending_tids:
                st = active_wave[tid]
                tr = st["track"]
                sinfo = spawn_info_by_tid[tid]
                rinfo = fetched_by_tid[tid]
                merged_card = str(
                    rinfo.get("card_id")
                    or sinfo.get("card_id")
                    or rinfo.get("model")
                    or sinfo.get("model")
                    or tr["model"]
                )
                merged_model = str(rinfo.get("model") or sinfo.get("model") or tr["model"])
                merged_effort = str(rinfo.get("effort") or sinfo.get("effort") or tr["effort"])

                leak, theater, issue = _detect_track_quality_issue(tr, rinfo)
                attempt_rec = {
                    "attempt": st["attempt"] + 1,
                    "job_id": rinfo.get("job_id") or sinfo.get("job_id"),
                    "model": merged_model,
                    "card_id": merged_card,
                    "effort": merged_effort,
                    "status": rinfo.get("status"),
                    "exit_code": rinfo.get("exit_code"),
                    "elapsed_s": rinfo.get("elapsed_s"),
                    "leak_detected": leak,
                    "theater_detected": theater,
                    "issue": issue,
                    "output_sha16": rinfo.get("output_sha16"),
                }
                st["attempt_history"].append(attempt_rec)

                if issue is not None and st["attempt"] < tr["max_retries"]:
                    st["attempt"] += 1
                    st["prompt"] = _build_retry_prompt(st["base_prompt"], issue, rinfo.get("error"))
                    if plan["failover_card_on_retry"] and merged_card and merged_card not in st["exclude_cards"]:
                        st["exclude_cards"].append(merged_card)
                    next_retry_tids.append(tid)
                    continue

                passed = issue is None and str(rinfo.get("status") or "") in _TERMINAL_GOOD_STATUSES
                fin_off = round(time.perf_counter() - t_wall_start, 3)
                wall_track_s = round(time.perf_counter() - st["t0"], 2)
                reported_el = rinfo.get("elapsed_s")
                eff_elapsed = float(reported_el) if isinstance(reported_el, (int, float)) and reported_el > 0 else wall_track_s

                completed_by_id[tid] = {
                    "id": tid,
                    "label": tr["label"],
                    "wave": wave_idx,
                    "role": str(rinfo.get("role") or tr["role"]),
                    "requested_role": tr["role"],
                    "role_upgraded_from": tr["role_upgraded_from"],
                    "role_upgrade_reason": tr["role_upgrade_reason"],
                    "mode": tr["mode"],
                    "model": merged_model,
                    "model_id": rinfo.get("model_id") or sinfo.get("model_id"),
                    "card_id": merged_card,
                    "effort": merged_effort,
                    "required": tr["required"],
                    "exclude_card_ids_used": list(st["exclude_cards"]),
                    "job_id": rinfo.get("job_id") or sinfo.get("job_id"),
                    "status": rinfo.get("status") or "error",
                    "passed": passed,
                    "issue": issue,
                    "exit_code": rinfo.get("exit_code"),
                    "elapsed_s": round(eff_elapsed, 2),
                    "wall_track_s": wall_track_s,
                    "started_offset_s": st["started_offset_s"],
                    "finished_offset_s": fin_off,
                    "retries": st["attempt"],
                    "attempt_history": st["attempt_history"],
                    "leak_detected": leak,
                    "theater_detected": theater,
                    "done_check_passed": rinfo.get("done_check_passed"),
                    "turns": rinfo.get("turns"),
                    "tool_calls": rinfo.get("tool_calls") or [],
                    "output_sha16": rinfo.get("output_sha16"),
                    "file_sha16s": rinfo.get("file_sha16s") or {},
                    "log_path": rinfo.get("log_path") or sinfo.get("log_path"),
                    "session_path": rinfo.get("session_path") or sinfo.get("session_path"),
                    "answer": str(rinfo.get("answer") or ""),
                    "answer_preview": str(rinfo.get("answer") or "").replace("\n", " ")[:240],
                    "error": rinfo.get("error"),
                }

            pending_tids = next_retry_tids

    wall_s = round(max(0.001, time.perf_counter() - t_wall_start), 2)
    ordered_tracks = [completed_by_id[t["id"]] for t in plan["tracks"]]
    sum_track_s = round(sum(float(tr.get("elapsed_s") or 0.0) for tr in ordered_tracks), 2)
    speedup = round(sum_track_s / wall_s, 2) if wall_s > 0 else 1.0

    # Per-wave parallel speedup metrics (isolates Wave-0 concurrency from sequential Wave-1 barriers)
    wave_metrics: List[Dict[str, Any]] = []
    for w_idx, w_tids in enumerate(plan["waves"]):
        w_tracks = [completed_by_id[tid] for tid in w_tids if tid in completed_by_id]
        if not w_tracks:
            continue
        w_sum = round(sum(float(tr.get("elapsed_s") or 0.0) for tr in w_tracks), 2)
        w_start = min(float(tr.get("started_offset_s") or 0.0) for tr in w_tracks)
        w_end = max(float(tr.get("finished_offset_s") or 0.0) for tr in w_tracks)
        w_max_el = max(float(tr.get("elapsed_s") or 0.0) for tr in w_tracks)
        w_wall = round(max(w_end - w_start, w_max_el, 0.001), 2)
        w_compute_speedup = round(w_sum / max(w_max_el, 0.001), 2)
        w_wall_speedup = round(w_sum / w_wall, 2)
        wave_metrics.append({
            "wave": w_idx,
            "tracks": list(w_tids),
            "track_count": len(w_tracks),
            "wave_wall_s": w_wall,
            "wave_max_track_s": round(w_max_el, 2),
            "wave_sum_track_s": w_sum,
            "wave_wall_speedup": w_wall_speedup,
            "wave_compute_speedup": w_compute_speedup,
        })

    cards_used: Dict[str, int] = {}
    for tr in ordered_tracks:
        cid = str(tr.get("card_id") or "unknown")
        cards_used[cid] = cards_used.get(cid, 0) + 1

    gestalt_gate4 = await asyncio.to_thread(
        run_gestalt_prove,
        path_ids=prove_paths,
        prove_all=prove_all,
        gestalt_bin=gestalt_bin,
    )

    tracks_passed = sum(1 for tr in ordered_tracks if tr["passed"])
    required_tracks = [tr for tr in ordered_tracks if tr["required"]]
    required_passed = sum(1 for tr in required_tracks if tr["passed"])
    all_passed = (required_passed == len(required_tracks)) and bool(gestalt_gate4.get("passed", True))

    receipt: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "timestamp_utc": _utc_now(),
        "name": plan["name"],
        "objective": plan["objective"],
        "cwd": plan["cwd"],
        "topology": plan["topology"],
        "parent_lane": eff_parent_lane,
        "all_passed": all_passed,
        "tracks_total": len(ordered_tracks),
        "tracks_passed": tracks_passed,
        "tracks_failed": len(ordered_tracks) - tracks_passed,
        "required_total": len(required_tracks),
        "required_passed": required_passed,
        "waves": plan["waves"],
        "wave_metrics": wave_metrics,
        "wall_s": wall_s,
        "sum_track_s": sum_track_s,
        "parallel_speedup": speedup,
        "max_wave_compute_speedup": max((wm["wave_compute_speedup"] for wm in wave_metrics), default=1.0),
        "total_retries": sum(int(tr.get("retries") or 0) for tr in ordered_tracks),
        "cards_used": cards_used,
        "cloud_quota_usd": 0.0,
        "warnings": plan["warnings"],
        "gestalt_gate4": gestalt_gate4,
        "tracks": ordered_tracks,
    }

    if out_dir is not None:
        od = Path(out_dir).expanduser().resolve()
        od.mkdir(parents=True, exist_ok=True)
        receipt_path = od / "four_track_receipt.json"
        summary_path = od / "four_track_summary.md"
        raw_json = json.dumps(receipt, indent=2) + "\n"
        receipt_path.write_text(raw_json, encoding="utf-8")
        r_sha16 = sha16_file(receipt_path)
        receipt["receipt_path"] = str(receipt_path)
        receipt["receipt_sha16"] = r_sha16
        # Re-write once with self-referencing path/hash metadata excluded from hash? Keep receipt_path + md clean
        md_text = render_markdown_summary(receipt)
        summary_path.write_text(md_text, encoding="utf-8")
        receipt["summary_path"] = str(summary_path)
        receipt["summary_sha16"] = sha16_file(summary_path)
    else:
        receipt["receipt_sha16"] = sha16_bytes(json.dumps(receipt, sort_keys=True).encode("utf-8"))

    return receipt


def build_preset_manifest(
    preset: str,
    *,
    cwd: str,
    objective: str = "",
) -> Dict[str, Any]:
    """Generate a ready-to-run 4-track JSON manifest template for other lanes."""
    obj = objective or "Execute 4 parallel local tracks on Qwen4 (:8014) + Flash-Next (:8012) at $0 cloud quota"
    if preset == "audit-only":
        return {
            "schema_version": SCHEMA_VERSION,
            "name": "four-track-audit",
            "objective": obj,
            "cwd": cwd,
            "topology": "multi_card_spread",
            "max_retries": 1,
            "tracks": [
                {
                    "id": "track_1_architecture",
                    "role": "explorer",
                    "model": "qwen4",
                    "effort": "low",
                    "task": "Map module boundaries, entrypoints, and key invariants in this repository. Return exact file paths and line numbers.",
                },
                {
                    "id": "track_2_tests_and_gates",
                    "role": "auditor",
                    "model": "qwen4",
                    "effort": "high",
                    "needs_shell": True,
                    "task": "Run the project test suite cleanly (non-mutating) and report exact pass/fail counts and exit codes.",
                },
                {
                    "id": "track_3_risks_and_edges",
                    "role": "explorer",
                    "model": "qwen4",
                    "effort": "high",
                    "task": "Audit error handling, concurrency/locking, timeout paths, and potential silent failure modes with file:line citations.",
                },
                {
                    "id": "track_4_cross_card_synthesis",
                    "role": "verifier",
                    "model": "flash-next",
                    "effort": "low",
                    "depends_on": ["track_1_architecture", "track_2_tests_and_gates", "track_3_risks_and_edges"],
                    "auto_cross_card": True,
                    "task": "Cross-check all three upstream audit receipts, verify any disputed claims with non-mutating commands, and synthesize a prioritized action list.",
                },
            ],
        }
    if preset == "midthink-quad":
        return {
            "schema_version": SCHEMA_VERSION,
            "name": "four-track-midthink-quad",
            "objective": obj,
            "cwd": cwd,
            "topology": "multi_card_spread",
            "max_retries": 1,
            "tracks": [
                {
                    "id": "track_1_scout",
                    "role": "explorer",
                    "model": "qwen4",
                    "effort": "low",
                    "task": "Locate relevant source files, interfaces, and existing benchmarks.",
                },
                {
                    "id": "track_2_midthink_derivation",
                    "role": "researcher",
                    "mode": "midthink",
                    "model": "flash-next",
                    "effort": "low",
                    "cross_model": "qwen4",
                    "max_rounds": 4,
                    "allow_python": True,
                    "task": "Derive and computationally check the core mathematical/algorithmic invariant using mid-think Python + cross-card forks.",
                },
                {
                    "id": "track_3_runtime_audit",
                    "role": "auditor",
                    "model": "qwen4",
                    "effort": "high",
                    "needs_shell": True,
                    "task": "Verify live tests, environment health, and baseline measurements with real commands.",
                },
                {
                    "id": "track_4_cross_card_verify",
                    "role": "verifier",
                    "model": "qwen4",
                    "effort": "high",
                    "depends_on": ["track_1_scout", "track_2_midthink_derivation", "track_3_runtime_audit"],
                    "auto_cross_card": True,
                    "task": "Independently verify all upstream findings and produce a single PASS/FAIL readiness verdict.",
                },
            ],
        }
    # Default: research-impl-verify-prove (4 tracks: 2 Wave-0 parallel, 1 Wave-1 impl/or parallel, 1 Wave-2 cross-card verify)
    return {
        "schema_version": SCHEMA_VERSION,
        "name": "four-track-default",
        "objective": obj,
        "cwd": cwd,
        "topology": "multi_card_spread",
        "max_retries": 1,
        "gestalt_prove_paths": [],
        "tracks": [
            {
                "id": "track_1_scout",
                "role": "explorer",
                "model": "qwen4",
                "effort": "low",
                "task": "Inspect the target repository structure, locate exact files and line numbers relevant to the objective, and list constraints.",
            },
            {
                "id": "track_2_impl_a",
                "role": "implementer",
                "model": "qwen4",
                "effort": "high",
                "owned_files": ["path/to/file_a.py"],
                "done_check": "python3 -m pytest -q",
                "task": "Implement scoped change A strictly inside your owned_files and ensure done_check passes.",
            },
            {
                "id": "track_3_impl_b",
                "role": "implementer",
                "model": "qwen4",
                "effort": "high",
                "owned_files": ["path/to/file_b.py"],
                "done_check": "python3 -m pytest -q",
                "task": "Implement scoped change B strictly inside your owned_files (disjoint from track_2_impl_a) and ensure done_check passes.",
            },
            {
                "id": "track_4_cross_card_verify",
                "role": "verifier",
                "model": "flash-next",
                "effort": "low",
                "depends_on": ["track_1_scout", "track_2_impl_a", "track_3_impl_b"],
                "auto_cross_card": True,
                "task": "Independently verify all upstream changes using non-mutating bash commands (git diff, pytest --cache-clear, sha256sum) and emit VERIFY_PASS or exact failure diagnostics.",
            },
        ],
    }


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="local-four-track",
        description="Reusable Four-Track Local Qwen4 (:8014) + Flash-Next (:8012) Parallel Swarm Harness ($0 cloud quota)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("init-spec", help="Write a starter 4-track JSON manifest template")
    pi.add_argument("--out", required=True, help="Output JSON manifest path")
    pi.add_argument("--preset", default="default", choices=["default", "audit-only", "midthink-quad"])
    pi.add_argument("--cwd", default=".")
    pi.add_argument("--objective", default="")

    pv = sub.add_parser("validate", help="Validate manifest schema, DAG waves, disjoint owned_files, efforts & role upgrades")
    pv.add_argument("--spec", required=True, help="Path to JSON manifest")
    pv.add_argument("--json", action="store_true", default=False)

    pr = sub.add_parser("run", help="Execute a validated multi-wave 4-track manifest on Zeta/Delta local GPUs")
    pr.add_argument("--spec", required=True, help="Path to JSON manifest")
    pr.add_argument("--out-dir", default="", help="Directory to write four_track_receipt.json & four_track_summary.md")
    pr.add_argument("--parent-lane", default=None)
    pr.add_argument("--parent-conv-id", default=None)
    pr.add_argument("--prove-paths", default="", help="Comma-separated Gestalt v3 golden path IDs to prove after run")
    pr.add_argument("--prove-all", action="store_true", default=False, help="Run `gestalt-check prove --all` after run")
    pr.add_argument("--dry-run", action="store_true", default=False)
    pr.add_argument("--json", action="store_true", default=False)

    pq = sub.add_parser("quick", help="Zero-ceremony 4-track parallel fanout (supports @file prompts)")
    pq.add_argument("--name", default="quick-four-track")
    pq.add_argument("--objective", default="")
    pq.add_argument("--cwd", default=".")
    pq.add_argument("--t1", required=True, help="Track 1 prompt (or @path/to/prompt.txt)")
    pq.add_argument("--t2", required=True, help="Track 2 prompt (or @path/to/prompt.txt)")
    pq.add_argument("--t3", default="", help="Track 3 prompt (or @path/to/prompt.txt)")
    pq.add_argument("--t4", default="", help="Track 4 prompt (or @path/to/prompt.txt)")
    pq.add_argument("--t1-role", default="explorer")
    pq.add_argument("--t2-role", default="explorer")
    pq.add_argument("--t3-role", default="auditor")
    pq.add_argument("--t4-role", default="verifier")
    pq.add_argument("--t4-depends-all", action="store_true", default=False, help="Run Track 4 in Wave 1 as cross-card verifier of Tracks 1-3")
    pq.add_argument("--model", default="qwen4")
    pq.add_argument("--verifier-model", default="flash-next")
    pq.add_argument("--out-dir", default="")
    pq.add_argument("--parent-lane", default=None)
    pq.add_argument("--parent-conv-id", default=None)
    pq.add_argument("--prove-all", action="store_true", default=False)
    pq.add_argument("--dry-run", action="store_true", default=False)
    pq.add_argument("--json", action="store_true", default=False)

    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = _build_parser()
    args = ap.parse_args(list(argv) if argv is not None else None)

    if args.cmd == "init-spec":
        cwd_abs = str(Path(args.cwd).expanduser().resolve())
        spec = build_preset_manifest(args.preset, cwd=cwd_abs, objective=args.objective)
        out_p = Path(args.out).expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {args.preset} 4-track manifest -> {out_p} ({len(spec['tracks'])} tracks)")
        return 0

    if args.cmd == "validate":
        spec_p = Path(args.spec).expanduser().resolve()
        manifest = json.loads(spec_p.read_text(encoding="utf-8"))
        try:
            plan = validate_manifest(manifest, base_dir=spec_p.parent)
        except ValueError as exc:
            if args.json:
                print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                print(f"VALIDATION_ERROR: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({"ok": True, "plan": plan}, indent=2))
        else:
            print(f"VALID: {plan['name']} | {len(plan['tracks'])} tracks across {len(plan['waves'])} wave(s)")
            for wi, w in enumerate(plan["waves"]):
                print(f"  Wave {wi}: {', '.join(w)}")
            for w in plan["warnings"]:
                print(f"  NOTE: {w}")
        return 0

    if args.cmd == "run":
        spec_p = Path(args.spec).expanduser().resolve()
        manifest = json.loads(spec_p.read_text(encoding="utf-8"))
        prove_ids = [x.strip() for x in (args.prove_paths or "").split(",") if x.strip()]
        out_d = Path(args.out_dir).expanduser().resolve() if args.out_dir else None
        try:
            receipt = asyncio.run(
                run_four_track_manifest(
                    manifest,
                    base_dir=spec_p.parent,
                    out_dir=out_d,
                    parent_lane=args.parent_lane,
                    parent_conv_id=args.parent_conv_id,
                    gestalt_prove_paths=prove_ids,
                    gestalt_prove_all=args.prove_all,
                    dry_run=args.dry_run,
                )
            )
        except ValueError as exc:
            print(f"VALIDATION_ERROR: {exc}", file=sys.stderr)
            return 2

        if args.json or args.dry_run:
            print(json.dumps(receipt, indent=2))
        else:
            print(render_markdown_summary(receipt))
            if receipt.get("receipt_path"):
                print(f"Receipt JSON: {receipt['receipt_path']} (sha16={receipt.get('receipt_sha16')})")
                print(f"Summary MD:   {receipt['summary_path']} (sha16={receipt.get('summary_sha16')})")
        return 0 if (args.dry_run or receipt.get("all_passed")) else 1

    if args.cmd == "quick":
        cwd_abs = str(Path(args.cwd).expanduser().resolve())
        tracks: List[Dict[str, Any]] = []
        raw_defs = [
            ("track_1", args.t1, args.t1_role, args.model),
            ("track_2", args.t2, args.t2_role, args.model),
        ]
        if args.t3:
            raw_defs.append(("track_3", args.t3, args.t3_role, args.model))
        if args.t4:
            raw_defs.append(("track_4", args.t4, args.t4_role, args.verifier_model if args.t4_depends_all else args.model))

        for tid, prompt, role, mod in raw_defs:
            t_obj: Dict[str, Any] = {
                "id": tid,
                "role": role,
                "model": mod,
                "task": prompt,
            }
            if tid == "track_4" and args.t4_depends_all:
                t_obj["depends_on"] = [x[0] for x in raw_defs if x[0] != "track_4"]
                t_obj["auto_cross_card"] = True
            tracks.append(t_obj)

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "name": args.name,
            "objective": args.objective,
            "cwd": cwd_abs,
            "topology": "multi_card_spread",
            "max_retries": 1,
            "tracks": tracks,
        }
        out_d = Path(args.out_dir).expanduser().resolve() if args.out_dir else None
        receipt = asyncio.run(
            run_four_track_manifest(
                manifest,
                base_dir=Path.cwd(),
                out_dir=out_d,
                parent_lane=args.parent_lane,
                parent_conv_id=args.parent_conv_id,
                gestalt_prove_all=args.prove_all,
                dry_run=args.dry_run,
            )
        )
        if args.json or args.dry_run:
            print(json.dumps(receipt, indent=2))
        else:
            print(render_markdown_summary(receipt))
        return 0 if (args.dry_run or receipt.get("all_passed")) else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
