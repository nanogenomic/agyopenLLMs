#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Official Antigravity MCP Server + SEP-1865 MCP App (`local-llm-swarm-mcp`).

Exposes 11 native MCP tools over stdio + interactive dark-theme MCP App dashboard
(`ui://local-swarm/dashboard.html`, MIME `text/html;profile=mcp-app`):

Core 4 tools (100% backward-compatible):
  1. local_models           (aux_pane + global entrypoints, `{}` safe)
  2. local_cascade_route    (~150 us zero-backbone E-Means 64 3-tier pre-router)
  3. local_agent_run        (pi-local --worker or google-antigravity LocalOpenAIAgentConfig)
  4. local_agent_fanout     (concurrent bounded P<=6 local worker fanout)

Oh-My-Pi-style Async Local Subagent Manager (7 new tools, flock-atomic jobs.json):
  5. local_subagent_spawn   (detached setsid worker <200ms, pi / agy-sdk / omp, role presets)
  6. local_subagent_fanout  (up to 32 tasks, P<=24 bounded concurrency, optional verify=True)
  7. local_subagent_status  (live PID reconciliation, elapsed_s, SHA-16, last 3 lines)
  8. local_subagent_wait    (async wait up to timeout_s across job_ids or batch_id)
  9. local_subagent_result  (full structured answer, log tail, session_path, disk SHA-16)
 10. local_subagent_send    (follow-up turn reusing persisted session / Zeta KV prefix cache)
 11. local_subagent_cancel  (SIGTERM -> SIGKILL process group teardown, status='cancelled')

App-only Interactive AGY-Clone Workspace Tools (`visibility: ["app"]`):
 12. local_swarm_threads
 13. local_swarm_thread_detail
 14. local_swarm_outputs
 15. local_swarm_stream_to_agy
 16. local_swarm_gestalt
 17. local_swarm_gestalt_update
"""
from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

LIB_DIR = Path(__file__).resolve().parent
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from mcp import types
from mcp.server.mcpserver import MCPServer

from engines import _VISION_OR_LONG_CTX_RE, format_models_text, probe_all_engines, resolve_effort_for_alias, resolve_target_model
from fleet_scheduler import compute_fleet_concurrency_budget
from midthink_engine import run_hyperthink_session, run_midthink_session
from orchestrator_engine import (
    DEFAULT_MAX_CHILDREN,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_WAVES,
    build_ephemeral_goal_gestalt_anchor,
    build_job_tree,
    build_orchestrator_protocol_block,
    build_pending_children_followup_prompt,
    check_child_budget,
    collect_subtree_job_ids,
    compute_in_flight_reservations,
    detect_raw_tool_call_leak,
    detect_verifier_theater,
    format_job_tree_markdown,
    is_trivial_done_check,
    resolve_execution_mode,
)
from gestalt import (
    build_agent_gestalt_packet,
    get_gestalt_snapshot,
    get_topology_spec,
    record_gestalt_receipt,
    select_relevant_skills,
    update_gestalt_document,
)
from handoff_backends import (
    SecretPolicyError,
    compute_thread_tok_s,
    list_handoff_backends,
    parse_live_stream_log,
    run_claude_handoff,
    run_codex_handoff,
    run_custom_api_handoff,
    run_grok_handoff,
    validate_custom_api_auth_spec,
)
from router import get_router, route_prompt
from worker_exec import (
    PiEventTracker,
    _clean_assistant_text,
    _collect_file_sha16s,
    _extract_pi_assistant_text,
    _git_status_snapshot,
    _sanitized_worker_env,
    _sha16_file,
    classify_timeout_reason,
    format_partial_progress_summary,
    redact_secrets,
    run_local_agent,
    run_local_fanout,
)

APP_URI = "ui://local-swarm/dashboard.html"
APP_MIME = "text/html;profile=mcp-app"
ROOT_UI_HTML_PATH = LIB_DIR / "dashboard.html"
FALLBACK_UI_HTML_PATH = LIB_DIR / "ui" / "dist" / "dashboard.html"

STATE_DIR = Path(str(Path.home() / ".local" / "state" / "local-llm-swarm-mcp"))
JOBS_PATH = STATE_DIR / "jobs.json"
JOBS_LOCK_PATH = STATE_DIR / ".jobs.lock"
LOGS_DIR = STATE_DIR / "logs"
SESSIONS_DIR = STATE_DIR / "sessions"
SPECS_DIR = STATE_DIR / "specs"
COMPLETIONS_LOG_PATH = Path(str(Path.home() / ".local" / "state" / "local-llm-swarm" / "completions.jsonl"))
COMPLETIONS_LOCK_PATH = Path(str(Path.home() / ".local" / "state" / "local-llm-swarm" / ".completions.lock"))
AGY_INBOX_PATH = Path(str(Path.home() / ".local" / "state" / "agy-app-handoff" / "INBOX.md"))

PI_LOCAL_BIN = Path(str(Path.home() / ".local" / "bin" / "pi-local"))
OMP_BIN = Path(str(Path.home() / ".local" / "bin" / "omp"))

MAX_ASYNC_FANOUT_TASKS = 64
MAX_ASYNC_FANOUT_CONCURRENCY = 48
MAX_JOBS_RETAINED = 500
LOCAL_SWARM_UI_BASE = os.environ.get("LOCAL_SWARM_UI_URL", "http://127.0.0.1:8791").rstrip("/")
TERMINAL_STATUSES = {"done", "done_empty", "turn_cap", "timeout", "cancelled", "error"}
VALID_BACKENDS = {"pi", "agy-sdk", "omp", "codex", "grok", "claude", "custom-api"}
VALID_EFFORTS = {"off", "minimal", "low", "medium", "high", "xhigh", "max"}
_TOPOLOGY_ALIASES = {
    "": "qwen4_primary",
    "auto": "cooperative_dual",
    "qwen4-first": "qwen4_primary",
    "qwen4_primary": "qwen4_primary",
    "cooperative": "cooperative_dual",
    "cooperative_dual": "cooperative_dual",
    "qwen4-orch-fn-subs": "multi_card_spread",
    "custom": "multi_card_spread",
    "multi-card": "multi_card_spread",
    "multi_card": "multi_card_spread",
    "spread": "multi_card_spread",
    "multi_card_spread": "multi_card_spread",
    "hybrid-external": "hybrid_external",
    "hybrid_external": "hybrid_external",
}
_SMOKE_TEST_RE = re.compile(
    r"(?:ZETA_OMP_PI_42|FANOUT_ASYNC_|ASYNC_AGY_SDK_OK|OMP_KEY_88|OMP_SPAWN_OK|COORD_AUTOROUTE_OK|SDK_FOLLOWUP_55|__SMOKE__|smoke[_ -]?test|pytest)",
    re.I,
)

ROLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "explorer": {
        "read_only": True,
        "tier_pref": "worker",
        "default_effort": "low",
        "default_timeout_s": 180,
        "default_max_turns": 10,
        "gestalt_max_tokens": 650,
        "pi_tools": "read,grep,find,ls",
        "omp_tools": "read,grep,glob",
        "prompt_prefix": (
            "Role: explorer (fast-scout, strictly read-only, no write/edit tools). "
            "Fast-scout discipline: stay within <= 8 tool calls. Inspect directory structure with `ls` or targeted `rg --files --max-depth 3` first; "
            "NEVER run unbounded `find` over `/workspace` or `~` root trees. Read only needed line ranges (`offset`/`limit`). "
            "Return your concise Markdown report directly as soon as key paths/facts are confirmed — never loop calling read/find."
        ),
    },
    "verifier": {
        "read_only": True,
        "allow_verify_bash": True,
        "tier_pref": "judge",
        "default_effort": "high",
        "default_timeout_s": 360,
        "default_max_turns": 20,
        "gestalt_max_tokens": 1100,
        "pi_tools": "read,bash,grep,find,ls",
        "omp_tools": "read,bash,grep,glob",
        "prompt_prefix": (
            "Role: verifier (read-only runtime verifier: read + bash tools enabled, NO edit/write tools, NEVER modify/create/delete repo files). "
            "You MUST independently execute concrete runtime verification commands via `bash` (e.g., `pytest --cache-clear`, `python3 -c ...`, `sha256sum`, `git diff`) "
            "before emitting `VERIFY_PASS` — never infer test results from `.pytest_cache` or hand-estimated math! "
            "If runtime verification cannot be executed, explicitly emit `STATIC_REVIEW_ONLY` instead of `VERIFY_PASS`. "
            "Return your complete PASS/FAIL report directly in Markdown."
        ),
    },
    "auditor": {
        "read_only": True,
        "allow_verify_bash": True,
        "tier_pref": "judge",
        "default_effort": "high",
        "default_timeout_s": 360,
        "default_max_turns": 20,
        "gestalt_max_tokens": 1100,
        "pi_tools": "read,bash,grep,find,ls",
        "omp_tools": "read,bash,grep,glob",
        "prompt_prefix": (
            "Role: auditor (read-only runtime auditor: read + bash tools enabled, NO edit/write tools, NEVER modify/create/delete repo files). "
            "Perform a rigorous audit of correctness, invariants, security, and edge cases using targeted reads and read-only `bash` checks "
            "(`pytest --cache-clear`, `python3`, `sha256sum`; never unbounded root `find`), and emit `STATIC_REVIEW_ONLY` if runtime checks were not executed."
        ),
    },
    "implementer": {
        "read_only": False,
        "tier_pref": "worker",
        "default_effort": "high",
        "default_timeout_s": 600,
        "default_max_turns": 36,
        "gestalt_max_tokens": 2200,
        "pi_tools": "read,bash,edit,write,grep,find,ls",
        "omp_tools": "read,bash,edit,write,grep,glob",
        "prompt_prefix": (
            "Role: implementer (scoped write + done-check). Make minimal, clean edits within your "
            "scoped files/workspace and verify your work before finishing."
        ),
    },
    "researcher": {
        "read_only": True,
        "tier_pref": "worker",
        "default_effort": "low",
        "default_timeout_s": 240,
        "default_max_turns": 16,
        "gestalt_max_tokens": 1100,
        "pi_tools": "read,grep,find,ls",
        "omp_tools": "read,grep,glob",
        "prompt_prefix": (
            "Role: researcher (strictly read-only, no write/edit tools). Gather facts from targeted local files, logs, or docs "
            "(never unbounded root `find`), synthesize concisely, and return your complete report directly in your Markdown response — "
            "never loop calling read when ready to answer."
        ),
    },
    "coordinator": {
        "read_only": False,
        "tier_pref": "main",
        "default_effort": "high",
        "default_timeout_s": 600,
        "default_max_turns": 36,
        "gestalt_max_tokens": 2200,
        "pi_tools": "read,bash,edit,write,grep,find,ls",
        "omp_tools": "read,bash,edit,write,grep,glob",
        "prompt_prefix": (
            "Role: coordinator (non-blocking cooperative orchestrator). You have full read/write/bash tools. "
            "Decompose objectives, write plans/artifacts when requested, run commands/checks, and spawn parallel child subagents "
            "for independent tasks without blocking on long-running children. Synthesize verified findings clearly."
        ),
    },
    "orchestrator": {
        "read_only": False,
        "tier_pref": "main",
        "default_effort": "high",
        "default_timeout_s": 600,
        "default_max_turns": 36,
        "gestalt_max_tokens": 2200,
        "pi_tools": "read,bash,edit,write,grep,find,ls",
        "omp_tools": "read,bash,edit,write,grep,glob",
        "prompt_prefix": (
            "Role: orchestrator (non-blocking cooperative orchestrator). You have full read/write/bash tools. "
            "Coordinate multi-step plans, write artifacts, run verification commands, and delegate parallel sub-tasks "
            "without blocking on long children. Synthesize verified findings clearly."
        ),
    },
    "general": {
        "read_only": False,
        "tier_pref": "main",
        "default_effort": "high",
        "default_timeout_s": 600,
        "default_max_turns": 36,
        "gestalt_max_tokens": 2200,
        "pi_tools": "read,bash,edit,write,grep,find,ls",
        "omp_tools": "read,bash,edit,write,grep,glob",
        "prompt_prefix": (
            "Role: general (autonomous local assistant). Answer clearly or execute scoped edits and checks "
            "end-to-end without asking unnecessary questions."
        ),
    },
    "reviewer": {
        "read_only": True,
        "tier_pref": "judge",
        "default_effort": "high",
        "default_timeout_s": 300,
        "default_max_turns": 16,
        "gestalt_max_tokens": 1100,
        "pi_tools": "read,grep,find,ls",
        "omp_tools": "read,grep,glob",
        "prompt_prefix": (
            "Role: reviewer (strictly read-only, no write/edit tools). Review diffs, code, or proposals for bugs, "
            "regressions, and edge cases using targeted reads, and return your complete report directly in your Markdown response — "
            "never loop calling read when ready to answer."
        ),
    },
}

PANE_META: Dict[str, Any] = {
    "ui": {"resourceUri": APP_URI, "visibility": ["model", "app"]},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Local LLM Swarm"},
            {"type": "global", "title": "Local LLM Swarm"},
        ]
    },
}

STATUS_UI_META: Dict[str, Any] = {
    "ui": {"resourceUri": APP_URI, "visibility": ["model", "app"]},
}

APP_CALLABLE_META: Dict[str, Any] = {
    "ui": {"visibility": ["model", "app"]},
}

APP_ONLY_META: Dict[str, Any] = {
    "ui": {"visibility": ["app"]},
}

mcp = MCPServer(
    name="local-llm-swarm",
    instructions=(
        "Local LLM Swarm MCP Server (Multi-Card Local GPU Fleet (N-GPU), $0 cloud quota). "
        "Use `local_models` for live engine telemetry & dashboard, `local_cascade_route` for ~150 us "
        "E-Means 64 3-tier prompt classification, `local_agent_run` / `local_agent_fanout` for synchronous "
        "local execution, and `local_subagent_spawn` / `local_subagent_fanout` / `local_subagent_status` / "
        "`local_subagent_wait` / `local_subagent_result` / `local_subagent_send` / `local_subagent_cancel` "
        "for Oh-My-Pi-style async local subagent orchestration across pi, omp, and agy-sdk."
    ),
)

# In-process registry of child Popen handles spawned by this server so we can reap them cleanly.
_SPAWNED_PROCS: Dict[int, subprocess.Popen[bytes]] = {}
_PROBE_CACHE: Tuple[float, Optional[Dict[str, Any]]] = (0.0, None)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_state_dirs() -> None:
    for d in (STATE_DIR, LOGS_DIR, SESSIONS_DIR, SPECS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _reap_spawned_procs() -> None:
    finished_pids: List[int] = []
    for pid, proc in list(_SPAWNED_PROCS.items()):
        try:
            if proc.poll() is not None:
                finished_pids.append(pid)
        except Exception:
            finished_pids.append(pid)
    for pid in finished_pids:
        _SPAWNED_PROCS.pop(pid, None)


@contextmanager
def _jobs_flock() -> Iterator[None]:
    _ensure_state_dirs()
    with JOBS_LOCK_PATH.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _read_jobs_unlocked() -> Dict[str, Any]:
    if not JOBS_PATH.is_file():
        return {"version": 1, "jobs": {}, "batches": {}}
    try:
        raw = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("version", 1)
            raw.setdefault("jobs", {})
            raw.setdefault("batches", {})
            return raw
    except Exception:
        pass
    return {"version": 1, "jobs": {}, "batches": {}}


def _write_jobs_unlocked(data: Dict[str, Any]) -> None:
    jobs = data.get("jobs") or {}
    if len(jobs) > MAX_JOBS_RETAINED:
        # Keep active jobs + most recent terminal jobs
        active = {k: v for k, v in jobs.items() if v.get("status") not in TERMINAL_STATUSES}
        terminal = [
            (k, v) for k, v in jobs.items() if v.get("status") in TERMINAL_STATUSES
        ]
        terminal.sort(key=lambda kv: float(kv[1].get("started_epoch") or 0.0), reverse=True)
        keep_n = max(50, MAX_JOBS_RETAINED - len(active))
        trimmed = dict(active)
        for k, v in terminal[:keep_n]:
            trimmed[k] = v
        data["jobs"] = trimmed

    tmp_path = JOBS_PATH.with_name(f".jobs.json.tmp.{os.getpid()}.{uuid.uuid4().hex[:6]}")
    tmp_path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, JOBS_PATH)


def _mutate_jobs(fn: Callable[[Dict[str, Any]], Any]) -> Any:
    with _jobs_flock():
        data = _read_jobs_unlocked()
        res = fn(data)
        _write_jobs_unlocked(data)
        return res


def _read_jobs_snapshot() -> Dict[str, Any]:
    with _jobs_flock():
        return _read_jobs_unlocked()


def _cached_probe(timeout: float = 0.35) -> Dict[str, Any]:
    global _PROBE_CACHE
    now = time.monotonic()
    ts, snap = _PROBE_CACHE
    if snap is not None and (now - ts) < 3.0:
        return snap
    fresh = probe_all_engines(timeout=timeout, include_workers=False)
    _PROBE_CACHE = (now, fresh)
    return fresh


def _check_http_200(url: str, timeout: float = 0.35) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "local-llm-swarm-mcp/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except Exception:
        return False


def _list_omp_models_cached() -> Optional[List[Dict[str, Any]]]:
    try:
        p = subprocess.run(
            [str(OMP_BIN), "models", "--json"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if p.returncode == 0 and p.stdout.strip().startswith("{"):
            data = json.loads(p.stdout)
            models = data.get("models")
            if isinstance(models, list):
                return models
    except Exception:
        pass
    return None


def _normalize_topology(topology: Optional[str]) -> str:
    raw = (topology or "").strip().lower()
    if raw in _TOPOLOGY_ALIASES:
        return _TOPOLOGY_ALIASES[raw]
    spec = get_topology_spec(raw)
    return str(spec.get("id") or "cooperative_dual")


def _resolve_subagent_route(
    role: str,
    model: str,
    effort: str,
    task: str,
    backend: str,
    snapshot: Optional[Dict[str, Any]] = None,
    topology: str = "",
    custom_api: Optional[Dict[str, Any]] = None,
    *,
    mode: str = "single",
    files: Optional[List[str]] = None,
    reserved_by_card: Optional[Dict[str, int]] = None,
    exclude_card_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Resolve role-preset model + effort + backend target with live multi-card load balancing."""
    preset = ROLE_PRESETS[role]
    topo_id = _normalize_topology(topology)
    req_model = (model or "auto").strip()
    low_model = req_model.lower()
    req_effort = (effort or "auto").strip().lower()

    if backend == "custom-api":
        ca = custom_api or {}
        ca_model = str(ca.get("model") or "").strip() or (req_model if low_model not in ("", "auto") else "custom-model")
        ca_proto = str(ca.get("protocol") or "openai").strip().lower()
        eff = req_effort if req_effort in VALID_EFFORTS else preset["default_effort"]
        return {
            "requested": req_model or "auto",
            "card_id": f"custom-api:{ca_model}",
            "resolved_alias": f"custom-api:{ca_model}",
            "pi_provider": f"custom-{ca_proto}",
            "pi_model_arg": ca_model,
            "omp_model_arg": ca_model,
            "model_id": ca_model,
            "base_url": str(ca.get("base_url") or ""),
            "effort": eff,
            "topology": topo_id,
            "reason": f"custom-api SSE ({ca_proto})",
        }

    if backend in ("codex", "grok", "claude"):
        explicit = req_model if low_model not in ("", "auto", backend) else ""
        default_id = f"{backend}-default"
        eff = req_effort if req_effort in VALID_EFFORTS else preset["default_effort"]
        return {
            "requested": req_model or "auto",
            "card_id": f"external:{backend}",
            "resolved_alias": explicit or backend,
            "pi_provider": backend,
            "pi_model_arg": explicit or default_id,
            "omp_model_arg": explicit or default_id,
            "model_id": explicit or default_id,
            "base_url": f"cli://{backend}",
            "effort": eff,
            "topology": topo_id,
            "reason": f"external handoff backend `{backend}`",
        }

    snap = snapshot or _cached_probe(timeout=0.35)
    # Multi-card, topology-aware, reservation-balanced routing across all healthy N GPU cards:
    # - `qwen4_primary`: Qwen4 / high-slot cards first up to ~70% load, spilling cleanly to all healthy cards
    # - `cooperative_dual`: long-ctx orchestrator card + parallel high-slot worker cards + cross-card verifiers
    # - `multi_card_spread`: proportional free-slot + KV-pressure distribution across ALL healthy cards
    # - `hybrid_external`: balanced local placement when external CLI not explicitly chosen
    if reserved_by_card is None:
        try:
            reserved_by_card = compute_in_flight_reservations((_read_jobs_unlocked() or {}).get("jobs") or {})
        except Exception:
            reserved_by_card = {}

    resolved = resolve_target_model(
        "auto" if low_model in ("", "auto") else req_model,
        task,
        snap,
        role=role,
        mode=mode,
        topology=topo_id,
        files=files,
        reserved_by_card=reserved_by_card,
        exclude_card_ids=exclude_card_ids,
    )
    resolved["topology"] = topo_id
    resolved["mode"] = mode

    # Effort resolution respecting per-engine strict effort constraints & role discipline:
    # - Qwen4 (:8014): accepts {off, low, high, xhigh} (rejects medium!)
    # - Flash-Next (:8012): accepts {off, low, medium, xhigh} (rejects high!)
    # - explorer/researcher default to fast-scout `low`; orchestrator/verifier/implementer default to `high` (`medium` on flash-next)
    alias = str(resolved.get("resolved_alias") or "")
    eff = resolve_effort_for_alias(alias, role=role, requested_effort=req_effort)

    # Map model selector for omp (`provider/model_id`) against omp's registered models
    omp_selector = f"{resolved['pi_provider']}/{resolved['model_id']}"
    if backend == "omp":
        omp_models = _list_omp_models_cached()
        if omp_models is not None:
            selectors = {str(m.get("selector") or "") for m in omp_models}
            if omp_selector not in selectors:
                if "zeta-gpu2/qwen38-flash-next" in selectors and resolved.get("resolved_alias") != "lfm3":
                    resolved["omp_failover_from"] = omp_selector
                    omp_selector = "zeta-gpu2/qwen38-flash-next"
                elif "lfm3/LFM3-1.7B" in selectors and resolved.get("resolved_alias") == "lfm3":
                    omp_selector = "lfm3/LFM3-1.7B"
                elif "router/qwen38-flash-next" in selectors:
                    resolved["omp_failover_from"] = omp_selector
                    omp_selector = "router/qwen38-flash-next"
    resolved["omp_model_arg"] = omp_selector
    resolved["effort"] = eff
    return resolved


def _build_worker_prompt(
    task: str,
    role: str,
    files: Optional[List[str]] = None,
    prior_turns: Optional[List[Dict[str, str]]] = None,
    done_check: str = "",
) -> str:
    preset = ROLE_PRESETS[role]
    parts: List[str] = [preset["prompt_prefix"]]
    if files:
        cleaned = [str(f).strip() for f in files if str(f).strip()]
        if cleaned:
            parts.append("Scoped files:\n" + "\n".join(f"- {f}" for f in cleaned[:40]))
    if prior_turns:
        hist_lines = ["Prior conversation context:"]
        for i, turn in enumerate(prior_turns[-12:], start=1):
            u = (turn.get("user") or "").strip()
            a = (turn.get("assistant") or "").strip()
            if u:
                hist_lines.append(f"[Turn {i} User]\n{u[:4000]}")
            if a:
                hist_lines.append(f"[Turn {i} Assistant]\n{a[:8000]}")
        parts.append("\n\n".join(hist_lines))
    contract_lines = [
        "Autonomous execution contract:",
        "- Execute end-to-end immediately; never pause to ask for confirmation or user input unless genuinely blocked by missing credentials/permissions.",
        "- Verify edits and claims with concrete commands or file checks before finishing.",
    ]
    if done_check and done_check.strip():
        contract_lines.append(f"- Required done-check (will be auto-verified on exit): `{done_check.strip()}`")
    contract_lines.append(
        "- Always end your final message with: SUBAGENT_RECEIPT: status=DONE|BLOCKED|NEEDS_DECISION evidence=<paths/checks> next=<none|action>"
    )
    parts.append("\n".join(contract_lines))
    parts.append(f"Task:\n{task.strip()}")
    return "\n\n".join(parts)


def _pid_alive(pid: Optional[int]) -> bool:
    if not pid or pid <= 0:
        return False
    _reap_spawned_procs()
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def _last_nonempty_lines(path: Path, count: int = 3, max_bytes: int = 16384) -> List[str]:
    if not path.is_file():
        return []
    try:
        sz = path.stat().st_size
        with path.open("rb") as fh:
            if sz > max_bytes:
                fh.seek(sz - max_bytes)
            raw = fh.read().decode("utf-8", "replace")
        lines = [redact_secrets(ln.strip()) for ln in raw.splitlines() if ln.strip()]
        # Skip raw JSON event lines if plain readable summary lines exist, otherwise truncate
        readable = [ln for ln in lines if not (ln.startswith("{") and '"type":' in ln)]
        picked = readable[-count:] if readable else lines[-count:]
        return [ln[:240] for ln in picked]
    except Exception:
        return []


def _canonicalize_agy_lane(
    parent_lane: Optional[str],
    env_conv_id: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    """Return `(canonical_lane8, full_conv_id)` preventing split-brain 8-char vs 36-char lane buckets."""
    raw = (str(parent_lane or "").strip() or str(env_conv_id or "").strip())
    if not raw:
        return None, None
    # Match UUID / hex prefix (e.g. `1132201c`, `1132201c-7bd`, or full 36-char UUID)
    m = re.match(r"^([0-9a-f]{8})(?:-[0-9a-f-]*)?$", raw, re.I)
    if not m:
        return raw, raw
    lane8 = m.group(1).lower()
    full_id: Optional[str] = raw.lower() if len(raw) >= 32 else None
    if full_id is None and env_conv_id and str(env_conv_id).lower().startswith(lane8) and len(str(env_conv_id)) >= 32:
        full_id = str(env_conv_id).strip().lower()
    if full_id is None:
        brain_root = Path.home() / ".gemini" / "antigravity" / "brain"
        if brain_root.is_dir():
            matches = sorted(p.name for p in brain_root.glob(f"{lane8}*") if p.is_dir())
            if len(matches) == 1:
                full_id = matches[0]
    return lane8, (full_id or lane8)


def _reconcile_job_record(
    job: Dict[str, Any],
    persist_updates: Optional[Dict[str, Dict[str, Any]]] = None,
    all_jobs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Reconcile a job dict against live PID, parent inline PID, meta file, and log file."""
    j = dict(job)
    job_id = str(j.get("job_id") or "")
    status = str(j.get("status") or "unknown")
    pid = j.get("pid")
    meta_path = Path(j["meta_path"]) if j.get("meta_path") else (LOGS_DIR / f"{job_id}.meta.json")
    log_path = Path(j["log_path"]) if j.get("log_path") else (LOGS_DIR / f"{job_id}.log")
    cancel_marker = SPECS_DIR / f"{job_id}.cancelled"

    if status in ("running", "queued"):
        # 1. Check if runner wrote completion meta_path
        if meta_path.is_file():
            try:
                mdata = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(mdata, dict) and mdata.get("status"):
                    j.update(mdata)
                    status = str(j["status"])
                    if persist_updates is not None:
                        persist_updates[job_id] = dict(j)
            except Exception:
                pass

    alive = _pid_alive(pid) if status == "running" else False
    # Inline children (e.g. verify=True cross-card verifier running inside parent PID) may briefly
    # have pid=None before registering os.getpid(): check parent_job_id's live PID before marking dead!
    if status == "running" and not alive and pid is None:
        pjid = str(j.get("parent_job_id") or "").strip()
        if pjid and isinstance(all_jobs, dict):
            pjob = all_jobs.get(pjid)
            if isinstance(pjob, dict) and _pid_alive(pjob.get("pid")):
                alive = True
        # Also allow a brief 3s startup grace window before pid is written to jobs.json
        if not alive and j.get("started_epoch") and (time.time() - float(j["started_epoch"])) < 3.0:
            alive = True
    if status == "running" and not alive:
        # Process exited before/without meta update or cancel won the race
        if cancel_marker.is_file():
            j["status"] = "cancelled"
        elif meta_path.is_file():
            try:
                mdata = json.loads(meta_path.read_text(encoding="utf-8"))
                j.update(mdata)
            except Exception:
                j["status"] = "error"
                j["error"] = j.get("error") or "worker exited without valid metadata"
        else:
            j["status"] = "error"
            j["error"] = j.get("error") or "worker process exited unexpectedly (no meta receipt)"
        if not j.get("finished_at"):
            j["finished_at"] = _utc_now()
        if j.get("started_epoch") and not j.get("elapsed_s"):
            j["elapsed_s"] = round(max(0.0, time.time() - float(j["started_epoch"])), 2)
        if persist_updates is not None:
            persist_updates[job_id] = dict(j)

    # Live elapsed calculation
    if j.get("status") == "running" and j.get("started_epoch"):
        j["elapsed_s"] = round(max(0.0, time.time() - float(j["started_epoch"])), 2)
    j["alive"] = bool(alive)

    # Fresh output SHA-16 + tail lines
    out_sha = _sha16_file(log_path)
    if out_sha:
        j["output_sha16"] = out_sha
    j["last_lines"] = _last_nonempty_lines(log_path, count=3)
    return j


def _reconcile_all_jobs(
    job_id: Optional[str] = None,
    batch_id: Optional[str] = None,
    include_finished: bool = True,
    limit: int = 25,
) -> Dict[str, Any]:
    _reap_spawned_procs()
    snap = _read_jobs_snapshot()
    raw_jobs = snap.get("jobs") or {}
    updates: Dict[str, Dict[str, Any]] = {}
    reconciled: List[Dict[str, Any]] = []

    for jid, job in raw_jobs.items():
        if job_id and jid != job_id:
            continue
        if batch_id and job.get("batch_id") != batch_id:
            continue
        rj = _reconcile_job_record(job, persist_updates=updates, all_jobs=raw_jobs)
        if not include_finished and rj.get("status") in TERMINAL_STATUSES:
            continue
        reconciled.append(rj)

    if updates:
        def _apply(data: Dict[str, Any]) -> None:
            for k, v in updates.items():
                cur = (data.get("jobs") or {}).get(k)
                # Never overwrite an explicit cancelled status with anything else
                if cur and cur.get("status") == "cancelled" and v.get("status") != "cancelled":
                    continue
                data["jobs"][k] = v
        _mutate_jobs(_apply)

    reconciled.sort(key=lambda x: float(x.get("started_epoch") or 0.0), reverse=True)
    lim = max(1, min(int(limit), 200))
    reconciled = reconciled[:lim]

    counts: Dict[str, int] = {
        "total": len(reconciled),
        "running": 0,
        "queued": 0,
        "done": 0,
        "error": 0,
        "cancelled": 0,
        "timeout": 0,
    }
    for j in reconciled:
        st = str(j.get("status") or "error")
        if st in ("done", "done_empty", "turn_cap"):
            counts["done"] += 1
        elif st in counts:
            counts[st] += 1
        else:
            counts["error"] += 1

    return {
        "timestamp_utc": _utc_now(),
        "counts": counts,
        "jobs": reconciled,
        "batches": snap.get("batches") or {},
    }


def _kill_pid_or_pgid(pid: Optional[int], pgid: Optional[int], grace_s: float = 1.5) -> None:
    targets: List[Tuple[bool, int]] = []
    if pgid and pgid > 0:
        targets.append((True, int(pgid)))
    if pid and pid > 0:
        targets.append((False, int(pid)))
    if not targets:
        return

    for is_pg, tid in targets:
        try:
            if is_pg:
                os.killpg(tid, signal.SIGTERM)
            else:
                os.kill(tid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except Exception:
            pass

    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline:
        _reap_spawned_procs()
        if not _pid_alive(pid):
            return
        time.sleep(0.1)

    for is_pg, tid in targets:
        try:
            if is_pg:
                os.killpg(tid, signal.SIGKILL)
            else:
                os.kill(tid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            pass
    _reap_spawned_procs()


def _parse_jsonl_events(raw_text: str) -> Dict[str, Any]:
    """Parse pi / omp `--mode json` JSONL stdout into answer, turns, tool_calls, usage, stop_reason, partial_progress."""
    tracker = PiEventTracker()
    for raw_line in (raw_text or "").splitlines():
        tracker.feed_line(raw_line)
    return tracker.finalize(answer_limit=32_000)


def _find_omp_session_file(omp_sess_dir: Path, session_uuid: str) -> Optional[Path]:
    if not omp_sess_dir.is_dir():
        return None
    matches = sorted(omp_sess_dir.glob(f"*{session_uuid}*.jsonl"))
    if matches:
        return matches[-1]
    all_jsonl = sorted(omp_sess_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    return all_jsonl[-1] if all_jsonl else None


_WAIT_FOR_INPUT_RE = re.compile(
    r"(shall i proceed|would you like me to|waiting for (?:your )?input|let me know if you want|please confirm before|do you want me to proceed)",
    re.I,
)
_SUBAGENT_RECEIPT_DONE_RE = re.compile(r"SUBAGENT_RECEIPT:\s*status=(DONE|BLOCKED)\b", re.I)


def _append_completion_receipt(spec: Dict[str, Any], result_meta: Dict[str, Any]) -> None:
    """Atomically record terminal subagent receipt to completions.jsonl & AGY handoff INBOX."""
    try:
        COMPLETIONS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        AGY_INBOX_PATH.parent.mkdir(parents=True, exist_ok=True)
        ans_clean = (result_meta.get("answer") or "").replace("\n", " ").strip()
        status_s = str(result_meta.get("status") or "error")
        err_s = redact_secrets(str(result_meta.get("error") or "").strip())
        to_reason = redact_secrets(str(result_meta.get("timeout_reason") or "").strip())
        partial_prog = result_meta.get("partial_progress")
        if status_s in ("error", "timeout", "done_empty", "cancelled", "turn_cap") and not err_s:
            err_s = to_reason or f"status={status_s} (rc={result_meta.get('exit_code')})"
        if status_s == "timeout" and not to_reason:
            to_reason = err_s
        preview_s = ans_clean
        if not preview_s and isinstance(partial_prog, dict):
            pp_sum = format_partial_progress_summary(partial_prog)
            if pp_sum:
                preview_s = f"[partial] {pp_sum}"
        if not preview_s and err_s:
            preview_s = f"[{status_s}] {err_s}"

        rec = {
            "ts_utc": result_meta.get("finished_at") or _utc_now(),
            "job_id": result_meta.get("job_id"),
            "batch_id": spec.get("batch_id"),
            "parent_lane": spec.get("agy_lane") or spec.get("parent_conv_id"),
            "role": spec.get("role"),
            "backend": spec.get("backend"),
            "model": result_meta.get("effective_model_alias") or (spec.get("routing") or {}).get("resolved_alias"),
            "model_id": result_meta.get("effective_model_id") or (spec.get("routing") or {}).get("model_id"),
            "effort": result_meta.get("effective_effort") or spec.get("effort"),
            "status": status_s,
            "exit_code": result_meta.get("exit_code"),
            "stop_reason": result_meta.get("stop_reason"),
            "turns": result_meta.get("turns"),
            "tool_calls_count": len(result_meta.get("tool_calls") or []),
            "done_check_passed": result_meta.get("done_check_passed"),
            "continuations": result_meta.get("continuations", 0),
            "elapsed_s": result_meta.get("elapsed_s"),
            "output_sha16": result_meta.get("output_sha16"),
            "file_sha16s": result_meta.get("file_sha16s") or {},
            "error": err_s or None,
            "timeout_reason": to_reason or None,
            "partial_progress": partial_prog if status_s != "done" else None,
            "answer_preview": preview_s[:280],
        }
        with COMPLETIONS_LOCK_PATH.open("a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                with COMPLETIONS_LOG_PATH.open("a", encoding="utf-8") as cf:
                    cf.write(json.dumps(rec) + "\n")
                dc_tag = ""
                if rec["done_check_passed"] is not None:
                    dc_tag = f" done_check={'PASS' if rec['done_check_passed'] else 'FAIL'}"
                inbox_line = (
                    f"- [{rec['ts_utc']}] `{rec['job_id']}` (`{rec['role']}` / `{rec['model']}` "
                    f"parent=`{rec['parent_lane'] or '-'}`) -> **{rec['status']}** "
                    f"({rec['elapsed_s']}s{dc_tag}, sha16=`{rec['output_sha16'] or '-'}`): "
                    f"{preview_s[:140]}\n"
                )
                with AGY_INBOX_PATH.open("a", encoding="utf-8") as inf:
                    inf.write(inbox_line)
                # Direct per-conversation AGY delivery: append to `<brain>/<full_conv_id>/LOCAL_SWARM_UPDATES.md`
                full_conv = str(spec.get("parent_conv_id") or "").strip()
                if full_conv and len(full_conv) >= 32:
                    conv_dir = Path.home() / ".gemini" / "antigravity" / "brain" / full_conv
                    if conv_dir.is_dir():
                        with (conv_dir / "LOCAL_SWARM_UPDATES.md").open("a", encoding="utf-8") as cf_conv:
                            cf_conv.write(inbox_line)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass


def _stream_subprocess_to_log(
    cmd: List[str],
    work_dir: Path,
    env: Dict[str, str],
    log_path: Path,
    turn_timeout_s: int,
    max_turns: int = 0,
) -> Tuple[int, str, str, bool, bool]:
    """Run subprocess while streaming stdout lines to log_path in real time (no communicate() buffering)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        cmd,
        cwd=str(work_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    out_chunks: List[str] = []
    err_chunks: List[str] = []
    log_lock = threading.Lock()
    turn_capped = False

    def _drain_stdout() -> None:
        nonlocal turn_capped
        if proc.stdout is None:
            return
        turn_count = 0
        last_stop_reason = ""
        with log_path.open("a", encoding="utf-8") as lf:
            while True:
                raw_ln = proc.stdout.readline()
                if not raw_ln:
                    break
                dec = redact_secrets(raw_ln.decode("utf-8", "replace"))
                out_chunks.append(dec)
                with log_lock:
                    lf.write(dec)
                    if not dec.endswith("\n"):
                        lf.write("\n")
                    lf.flush()
                if max_turns > 0 and dec.lstrip().startswith("{"):
                    if '"message_end"' in dec or '"turn_end"' in dec:
                        try:
                            ev = json.loads(dec)
                        except Exception:
                            ev = None
                        if isinstance(ev, dict):
                            et = ev.get("type")
                            if et == "message_end":
                                msg = ev.get("message") or {}
                                if isinstance(msg, dict) and msg.get("role") == "assistant" and msg.get("stopReason"):
                                    last_stop_reason = str(msg["stopReason"])
                            elif et == "turn_end":
                                turn_count += 1
                                if turn_count >= max_turns and last_stop_reason == "toolUse":
                                    turn_capped = True
                                    _kill_pid_or_pgid(proc.pid, proc.pid, grace_s=1.0)
                                    break

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        while True:
            raw_ln = proc.stderr.readline()
            if not raw_ln:
                break
            err_chunks.append(redact_secrets(raw_ln.decode("utf-8", "replace")))

    t_out = threading.Thread(target=_drain_stdout, daemon=True)
    t_err = threading.Thread(target=_drain_stderr, daemon=True)
    t_out.start()
    t_err.start()

    timed_out = False
    try:
        exit_code = int(proc.wait(timeout=turn_timeout_s))
    except subprocess.TimeoutExpired:
        if not turn_capped:
            timed_out = True
        _kill_pid_or_pgid(proc.pid, proc.pid)
        try:
            proc.wait(timeout=2.0)
        except Exception:
            pass
        exit_code = 124 if timed_out else (proc.returncode if proc.returncode is not None else -15)

    t_out.join(timeout=2.0)
    t_err.join(timeout=2.0)
    out_s = "".join(out_chunks)
    err_s = "".join(err_chunks)
    if err_s:
        with log_path.open("a", encoding="utf-8") as lf:
            lf.write("\n[stderr]\n" + err_s + ("\n" if not err_s.endswith("\n") else ""))
            lf.flush()
    return exit_code, out_s, err_s, timed_out, turn_capped


def _finalize_cli_backend_turn(
    *,
    backend_name: str,
    exit_code: int,
    out_s: str,
    err_s: str,
    timed_out: bool,
    turn_capped: bool,
    turn_timeout_s: int,
    cancel_marker: Path,
) -> Dict[str, Any]:
    """Shared JSONL parser, partial-progress extractor, and non-empty error builder for pi/omp turns."""
    parsed = _parse_jsonl_events(out_s)
    answer = parsed["answer"]
    turns = parsed["turns"]
    tool_calls = parsed["tool_calls"]
    usage = parsed["usage"]
    stop_reason = parsed["stop_reason"]
    upstream_error = (parsed["upstream_error"] or "").strip()
    partial_progress = parsed.get("partial_progress")
    err_tail = redact_secrets(err_s[-800:].strip()) if err_s else ""
    tool_err = str((partial_progress or {}).get("last_tool_error") or "").strip()

    status = "error"
    err_msg: Optional[str] = None
    timeout_reason: Optional[str] = None

    if cancel_marker.is_file():
        status = "cancelled"
        err_msg = "cancelled by user"
    elif timed_out:
        status = "timeout"
        timeout_reason = classify_timeout_reason(turn_timeout_s, partial_progress)
        err_msg = timeout_reason
    elif turn_capped:
        if answer and stop_reason != "toolUse":
            status = "done"
        else:
            status = "turn_cap"
            err_msg = (
                f"turn_cap: reached max_turns after {turns} turns, "
                f"{parsed.get('tool_calls_total', len(tool_calls))} tool calls"
            )
    elif upstream_error or stop_reason == "error":
        status = "error"
        err_msg = redact_secrets(
            upstream_error
            or err_tail
            or tool_err
            or f"{backend_name} failed (rc={exit_code}, stop_reason={stop_reason or 'error'})"
        )
    elif exit_code == 0 and answer:
        status = "done"
    elif exit_code == 0:
        status = "done_empty"
        err_msg = f"{backend_name} returned empty answer (turns={turns}, stop_reason={stop_reason or 'unknown'})"
    else:
        status = "error"
        err_msg = redact_secrets(
            err_tail
            or upstream_error
            or tool_err
            or f"{backend_name} exited rc={exit_code} (stop_reason={stop_reason or 'unknown'})"
        )

    return {
        "status": status,
        "exit_code": exit_code,
        "answer": answer,
        "turns": turns,
        "tool_calls": tool_calls,
        "usage": usage,
        "stop_reason": stop_reason,
        "err_msg": err_msg,
        "timeout_reason": timeout_reason,
        "partial_progress": partial_progress if status != "done" else None,
        "turn_capped": turn_capped,
    }


def _execute_single_backend_turn(
    *,
    spec: Dict[str, Any],
    prompt_text: str,
    turn_timeout_s: int,
    work_dir: Path,
    log_path: Path,
    session_path: str,
    omp_resume_override: Optional[str],
    cancel_marker: Path,
    env: Dict[str, str],
) -> Dict[str, Any]:
    job_id = str(spec["job_id"])
    role = str(spec["role"])
    mode = str(spec.get("mode") or "single")
    depth = int(spec.get("depth") or 0)
    max_depth = int(spec.get("max_depth") if spec.get("max_depth") is not None else DEFAULT_MAX_DEPTH)
    max_children = int(spec.get("max_children") or DEFAULT_MAX_CHILDREN)
    backend = str(spec["backend"])
    read_only = bool(spec["read_only"])
    effort = str(spec["effort"])
    routing = dict(spec["routing"])
    preset = ROLE_PRESETS[role]
    no_tools = bool(spec.get("no_tools"))
    max_turns = 1 if no_tools else max(1, int(spec.get("max_turns") or preset.get("default_max_turns") or 36))

    # Propagate execution mode & recursion bounds cleanly into child process env
    env = dict(env)
    env["PI_SWARM_MODE"] = mode
    env["PI_SWARM_DEPTH"] = str(depth)
    env["PI_SWARM_MAX_DEPTH"] = str(max_depth)
    env["PI_SWARM_PARENT_JOB_ID"] = job_id
    env["PI_SWARM_MAX_CHILDREN"] = str(max_children)
    env["PI_SWARM_TOPOLOGY"] = str(spec.get("topology") or "qwen4_primary")
    env["PI_SWARM_SUBAGENT_MODEL"] = str(spec.get("subagent_model") or "auto")
    env["PI_SWARM_SUBAGENT_EFFORT"] = str(spec.get("subagent_effort") or "auto")
    env["PI_SWARM_SUBAGENT_BACKEND"] = str(spec.get("subagent_backend") or "auto")
    if spec.get("agy_lane"):
        env["PI_SWARM_PARENT_LANE"] = str(spec["agy_lane"])
    env["LOCAL_SUBAGENT_CTL_BIN"] = str(Path.home() / ".local" / "bin" / "local-subagent-ctl")
    if mode == "orchestrate":
        env["PI_SGLANG_PRIORITY"] = "75"
        env["PI_SGLANG_ROLE"] = "orchestrator"
        # Allow local-swarm.ts to register recursive multi-card orchestration tools!
        env.pop("PI_SWARM_WORKER", None)
    else:
        env["PI_SGLANG_PRIORITY"] = "50"
        env["PI_SGLANG_ROLE"] = "worker"

    status = "error"
    exit_code = -1
    answer = ""
    turns = 0
    tool_calls: List[str] = []
    usage: Dict[str, Any] = {}
    stop_reason = ""
    err_msg: Optional[str] = None
    timeout_reason: Optional[str] = None
    partial_progress: Optional[Dict[str, Any]] = None
    turn_capped = False
    resolved_session_path = session_path
    next_omp_resume = omp_resume_override

    if cancel_marker.is_file():
        status = "cancelled"
        exit_code = -15
        err_msg = "cancelled before start"
    elif mode == "midthink":
        try:
            snap_m = _cached_probe(timeout=0.35) or {}
            engs_m = [e for e in (snap_m.get("engines") or []) if e.get("up")]
            p_alias = str(routing.get("resolved_alias") or "flash-next")
            req_cross = str(spec.get("cross_model") or "auto").strip().lower()
            cross_e = None
            if req_cross and req_cross != "auto":
                cross_e = next((e for e in engs_m if str(e.get("alias") or "").lower() == req_cross), None)
            if cross_e is None:
                want_other = "qwen4" if p_alias == "flash-next" else "flash-next"
                cross_e = next((e for e in engs_m if str(e.get("alias") or "").lower() == want_other), None)
            if cross_e is None and engs_m:
                cross_e = next((e for e in engs_m if str(e.get("alias") or "").lower() != p_alias), engs_m[0])
            mt_res = run_midthink_session(
                task=prompt_text,
                primary_base_url=str(routing.get("base_url") or ""),
                primary_model_id=str(routing.get("model_id") or ""),
                primary_alias=p_alias,
                effort=effort,
                cross_base_url=str((cross_e or {}).get("base_url") or routing.get("base_url") or ""),
                cross_model_id=str((cross_e or {}).get("model") or (cross_e or {}).get("default_model") or routing.get("model_id") or ""),
                cross_alias=str((cross_e or {}).get("alias") or p_alias),
                max_rounds=int(spec.get("max_rounds") or 5),
                allow_python=bool(spec.get("allow_python", True)),
                allow_bash=bool(spec.get("allow_bash", False)),
                allow_lean4=bool(spec.get("allow_lean4", False)),
                cwd=str(work_dir),
                log_path=log_path,
                timeout_s=float(turn_timeout_s),
            )
            status = "done" if mt_res.get("ok") else ("cancelled" if mt_res.get("stop_reason") == "cancelled" else "error")
            exit_code = 0 if mt_res.get("ok") else 1
            answer = str(mt_res.get("answer") or "")
            turns = int(mt_res.get("rounds") or 1)
            tool_calls = list(mt_res.get("tool_calls") or [])
            usage = dict(mt_res.get("usage") or {})
            stop_reason = str(mt_res.get("stop_reason") or "stop")
            err_msg = mt_res.get("error")
        except Exception as exc:
            status = "error"
            exit_code = 1
            err_msg = f"midthink error: {type(exc).__name__}: {exc}"
    elif mode == "hyperthink":
        try:
            snap_h = _cached_probe(timeout=0.35) or {}
            engs_h = [e for e in (snap_h.get("engines") or []) if e.get("up")]
            s_alias = str(routing.get("resolved_alias") or "qwen4")
            req_critic = str(spec.get("cross_model") or "auto").strip().lower()
            critic_e = None
            if req_critic and req_critic != "auto":
                critic_e = next((e for e in engs_h if str(e.get("alias") or "").lower() == req_critic), None)
            if critic_e is None:
                want_other = "flash-next" if s_alias == "qwen4" else "qwen4"
                critic_e = next((e for e in engs_h if str(e.get("alias") or "").lower() == want_other), None)
            if critic_e is None and engs_h:
                critic_e = next((e for e in engs_h if str(e.get("alias") or "").lower() != s_alias), engs_h[0])
            ht_res = run_hyperthink_session(
                task=prompt_text,
                swarm_base_url=str(routing.get("base_url") or ""),
                swarm_model_id=str(routing.get("model_id") or ""),
                swarm_alias=s_alias,
                swarm_effort=effort,
                critic_base_url=str((critic_e or {}).get("base_url") or routing.get("base_url") or ""),
                critic_model_id=str((critic_e or {}).get("model") or (critic_e or {}).get("default_model") or routing.get("model_id") or ""),
                critic_alias=str((critic_e or {}).get("alias") or s_alias),
                critic_effort=str(spec.get("critic_effort") or "medium"),
                k_branches=int(spec.get("k_branches") or 4),
                max_rounds_per_branch=int(spec.get("max_rounds") or 4),
                allow_python=bool(spec.get("allow_python", True)),
                allow_bash=bool(spec.get("allow_bash", False)),
                allow_lean4=bool(spec.get("allow_lean4", False)),
                cwd=str(work_dir),
                force_critic=bool(spec.get("force_critic", False)),
                log_path=log_path,
                timeout_s=float(turn_timeout_s),
            )
            status = "done" if ht_res.get("ok") else "error"
            exit_code = 0 if ht_res.get("ok") else 1
            answer = str(ht_res.get("answer") or "")
            turns = int(ht_res.get("k_branches") or 4)
            tool_calls = list(ht_res.get("tool_calls") or [])
            usage = dict(ht_res.get("usage") or {})
            stop_reason = "hyperthink_critic" if ht_res.get("escalated_to_critic") else "hyperthink_consensus"
            err_msg = None if ht_res.get("ok") else "hyperthink returned empty answer"
        except Exception as exc:
            status = "error"
            exit_code = 1
            err_msg = f"hyperthink error: {type(exc).__name__}: {exc}"
    elif backend == "pi":
        if not PI_LOCAL_BIN.is_file() or not os.access(PI_LOCAL_BIN, os.X_OK):
            err_msg = f"pi-local executable not found at {PI_LOCAL_BIN}"
        else:
            cmd = [
                str(PI_LOCAL_BIN),
                *(["--priority", "75"] if mode == "orchestrate" else ["--worker"]),
                "--model",
                str(routing["pi_model_arg"]),
                "--effort",
                effort,
                "--cwd",
                str(work_dir),
                "--session",
                session_path,
                "--no-extensions",
                "--offline",
                "-p",
                "--mode",
                "json",
            ]
            if no_tools:
                cmd.append("--no-tools")
            elif read_only and preset.get("pi_tools"):
                cmd.extend(["--tools", str(preset["pi_tools"])])
            for ext_name in ("local-swarm.ts", "sglang-native.ts"):
                ext_path = Path.home() / ".pi" / "agent" / "extensions" / ext_name
                if ext_path.is_file():
                    cmd.extend(["-e", str(ext_path)])
            role_compat_ext = LIB_DIR / "pi_role_compat.ts"
            if role_compat_ext.is_file():
                cmd.extend(["-e", str(role_compat_ext)])
            cmd.extend(["--", prompt_text])

            try:
                exit_code, out_s, err_s, timed_out, turn_capped = _stream_subprocess_to_log(
                    cmd, work_dir, env, log_path, turn_timeout_s, max_turns=max_turns
                )
                fin = _finalize_cli_backend_turn(
                    backend_name="pi",
                    exit_code=exit_code,
                    out_s=out_s,
                    err_s=err_s,
                    timed_out=timed_out,
                    turn_capped=turn_capped,
                    turn_timeout_s=turn_timeout_s,
                    cancel_marker=cancel_marker,
                )
                status = fin["status"]
                answer = fin["answer"]
                turns = fin["turns"]
                tool_calls = fin["tool_calls"]
                usage = fin["usage"]
                stop_reason = fin["stop_reason"]
                err_msg = fin["err_msg"]
                timeout_reason = fin["timeout_reason"]
                partial_progress = fin["partial_progress"]
                turn_capped = fin["turn_capped"]
            except Exception as exc:
                err_msg = f"pi spawn error: {type(exc).__name__}: {exc}"
                status = "error"

    elif backend == "omp":
        if not OMP_BIN.is_file() or not os.access(OMP_BIN, os.X_OK):
            err_msg = f"omp executable not found at {OMP_BIN}"
        else:
            omp_sess_dir = Path(str(spec["omp_session_dir"]))
            omp_sess_dir.mkdir(parents=True, exist_ok=True)
            omp_sess_uuid = str(spec["omp_session_uuid"])
            resume_file = next_omp_resume or spec.get("omp_resume_file")
            omp_tools = "" if no_tools else str(
                preset.get("omp_tools") or ("read,grep,glob" if read_only else "read,edit,write,bash,grep,glob")
            )

            cmd = [
                str(OMP_BIN),
                "--model",
                str(routing.get("omp_model_arg") or f"{routing['pi_provider']}/{routing['model_id']}"),
                "--thinking",
                effort,
                "--cwd",
                str(work_dir),
                "--allow-home",
                "--session-dir",
                str(omp_sess_dir),
            ]
            if resume_file and Path(str(resume_file)).is_file():
                cmd.extend(["-r", str(resume_file)])
            else:
                cmd.extend(["--session-id", omp_sess_uuid])
            cmd.extend([
                "--no-lsp",
                "--no-pty",
                "--no-extensions",
                "--no-skills",
                "--no-rules",
                "--no-context-files",
                "--only-mcp",
                "__none__",
                "--auto-approve",
                "--tools",
                omp_tools,
                "--mode",
                "json",
                "-p",
                prompt_text,
            ])

            try:
                exit_code, out_s, err_s, timed_out, turn_capped = _stream_subprocess_to_log(
                    cmd, work_dir, env, log_path, turn_timeout_s, max_turns=max_turns
                )
                found_sf = _find_omp_session_file(omp_sess_dir, omp_sess_uuid)
                if found_sf is not None:
                    resolved_session_path = str(found_sf)
                    next_omp_resume = str(found_sf)

                fin = _finalize_cli_backend_turn(
                    backend_name="omp",
                    exit_code=exit_code,
                    out_s=out_s,
                    err_s=err_s,
                    timed_out=timed_out,
                    turn_capped=turn_capped,
                    turn_timeout_s=turn_timeout_s,
                    cancel_marker=cancel_marker,
                )
                status = fin["status"]
                answer = fin["answer"]
                turns = fin["turns"]
                tool_calls = fin["tool_calls"]
                usage = fin["usage"]
                stop_reason = fin["stop_reason"]
                err_msg = fin["err_msg"]
                timeout_reason = fin["timeout_reason"]
                partial_progress = fin["partial_progress"]
                turn_capped = fin["turn_capped"]
            except Exception as exc:
                err_msg = f"omp spawn error: {type(exc).__name__}: {exc}"
                status = "error"

    elif backend == "agy-sdk":
        async def _run_sdk() -> Dict[str, Any]:
            import google.antigravity as ga  # type: ignore

            disabled_tools = None
            if read_only:
                disabled_tools = [
                    ga.BuiltinTools.CREATE_FILE,
                    ga.BuiltinTools.EDIT_FILE,
                    ga.BuiltinTools.SCHEDULE,
                    ga.BuiltinTools.INVOKE_SUBAGENT,
                    ga.BuiltinTools.RUN_WORKFLOW,
                    ga.BuiltinTools.GENERATE_IMAGE,
                ]
                if not preset.get("allow_verify_bash"):
                    disabled_tools.append(ga.BuiltinTools.RUN_COMMAND)
            cfg = ga.LocalOpenAIAgentConfig(
                model=str(routing["model_id"]),
                base_url=str(routing["base_url"]),
                workspaces=[str(work_dir)],
                capabilities=ga.CapabilitiesConfig(
                    enable_subagents=(mode == "orchestrate" and depth < max_depth),
                    disabled_tools=disabled_tools,
                ),
                budget_config=ga.types.BudgetConfig(max_model_calls=40 if mode == "orchestrate" else 25),
                env={"OPENAI_API_KEY": "local-llm-swarm-no-key"},
            )
            async with ga.Agent(cfg) as ag:
                resp = await ag.chat(prompt_text)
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
                return {
                    "text": "".join(text_parts),
                    "tool_calls": tcalls,
                    "usage": u_dict,
                    "stop_reason": str(resp.stop_reason),
                    "conversation_id": str(getattr(ag, "conversation_id", "")),
                }

        try:
            sdk_res = asyncio.run(asyncio.wait_for(_run_sdk(), timeout=turn_timeout_s))
            answer = _clean_assistant_text(sdk_res["text"])
            tool_calls = sdk_res["tool_calls"][:50]
            turns = max(1, len(tool_calls) + 1) if answer else 0
            usage = sdk_res["usage"]
            stop_reason = sdk_res["stop_reason"]
            exit_code = 0
            status = "done" if answer else "done_empty"
            if not answer:
                err_msg = "agy-sdk returned empty assistant text"

            sess_p = Path(session_path)
            sess_p.parent.mkdir(parents=True, exist_ok=True)
            with sess_p.open("a", encoding="utf-8") as sf:
                sf.write(json.dumps({
                    "timestamp_utc": _utc_now(),
                    "job_id": job_id,
                    "conversation_id": sdk_res.get("conversation_id"),
                    "user": str(spec.get("raw_task") or prompt_text),
                    "assistant": answer,
                }) + "\n")

            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"[agy-sdk] model={routing['model_id']} base_url={routing['base_url']} stop={stop_reason}\n")
                lf.write(answer + "\n")
        except asyncio.TimeoutError:
            status = "timeout"
            exit_code = 124
            timeout_reason = f"wall_clock_timeout: agy-sdk exceeded timeout_s={turn_timeout_s}"
            err_msg = timeout_reason
            partial_progress = {"turns_completed": 0, "tool_calls_count": 0, "unique_tools": [], "active_tool": None, "last_tool": None}
        except Exception as exc:
            status = "error"
            exit_code = -1
            err_msg = f"agy-sdk error: {type(exc).__name__}: {redact_secrets(str(exc))[:600]}"
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"[agy-sdk error] {err_msg}\n")

    elif backend in ("codex", "grok", "claude", "custom-api"):
        try:
            ext_model = None if str(routing.get("resolved_alias") or "") == backend else str(routing.get("model_id") or "")
            if backend == "codex":
                hres = asyncio.run(
                    run_codex_handoff(
                        prompt_text,
                        cwd=work_dir,
                        model=ext_model,
                        readonly=read_only,
                        timeout_s=turn_timeout_s,
                        log_path=log_path,
                    )
                )
            elif backend == "grok":
                geff = effort if effort in ("low", "medium", "high") else None
                hres = asyncio.run(
                    run_grok_handoff(
                        prompt_text,
                        cwd=work_dir,
                        model=ext_model,
                        readonly=read_only,
                        effort=geff,
                        timeout_s=turn_timeout_s,
                        log_path=log_path,
                    )
                )
            elif backend == "claude":
                hres = asyncio.run(
                    run_claude_handoff(
                        prompt_text,
                        cwd=work_dir,
                        model=ext_model,
                        readonly=read_only,
                        timeout_s=turn_timeout_s,
                        log_path=log_path,
                    )
                )
            else:
                ca = spec.get("custom_api") or {}
                hres = asyncio.run(
                    run_custom_api_handoff(
                        prompt_text,
                        base_url=str(ca.get("base_url") or routing.get("base_url") or ""),
                        model=str(ca.get("model") or routing.get("model_id") or ""),
                        protocol=str(ca.get("protocol") or "openai"),
                        api_key_env=str(ca.get("api_key_env") or ""),
                        orchee_secret_name=str(ca.get("orchee_secret_name") or ""),
                        extra_headers=ca.get("extra_headers") if isinstance(ca.get("extra_headers"), dict) else None,
                        timeout_s=turn_timeout_s,
                        log_path=log_path,
                    )
                )

            st_raw = str(hres.get("status") or "ERROR").lower()
            status = st_raw if st_raw in ("done", "done_empty", "timeout", "error", "cancelled") else "error"
            exit_code = int(hres.get("exit_code") if hres.get("exit_code") is not None else (0 if status in ("done", "done_empty") else 1))
            answer = _clean_assistant_text(str(hres.get("answer") or ""))
            tool_calls = list(hres.get("tool_calls") or [])[:50]
            turns = max(1, len(tool_calls) + 1) if answer else 0
            usage = dict(hres.get("usage") or {})
            stop_reason = status
            err_msg = hres.get("error")
            if status == "done" and answer:
                sess_p = Path(session_path)
                sess_p.parent.mkdir(parents=True, exist_ok=True)
                with sess_p.open("a", encoding="utf-8") as sf:
                    sf.write(json.dumps({
                        "timestamp_utc": _utc_now(),
                        "job_id": job_id,
                        "backend": backend,
                        "model": str(hres.get("model") or routing.get("model_id") or backend),
                        "user": str(spec.get("raw_task") or prompt_text),
                        "assistant": answer,
                        "thinking": str(hres.get("thinking") or "")[:4000],
                    }) + "\n")
        except SecretPolicyError as exc:
            status = "error"
            exit_code = -1
            err_msg = f"Secret policy error: {redact_secrets(str(exc))[:400]}"
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"[{backend} secret_policy_error] {err_msg}\n")
        except Exception as exc:
            status = "error"
            exit_code = -1
            err_msg = f"{backend} error: {type(exc).__name__}: {redact_secrets(str(exc))[:600]}"
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(f"[{backend} error] {err_msg}\n")
    else:
        err_msg = f"Unsupported backend '{backend}'"
        status = "error"

    return {
        "status": status,
        "exit_code": exit_code,
        "answer": answer,
        "turns": turns,
        "tool_calls": tool_calls,
        "usage": usage,
        "stop_reason": stop_reason,
        "error": err_msg,
        "timeout_reason": timeout_reason,
        "partial_progress": partial_progress,
        "turn_capped": turn_capped,
        "session_path": resolved_session_path,
        "next_omp_resume": next_omp_resume,
    }


_VERIFIER_MUTATION_EXEMPT_RE = re.compile(r"(?:^|/)\.hermes/(?:fleet|cron)/")
_IMPLEMENTER_EDIT_TASK_RE = re.compile(
    r"\b(?:edit|patch|fix|implement|write|create|update|modify|refactor|add|remove|replace|migrate|wire|build)\b",
    re.I,
)


def _is_git_repo(work_dir: Path) -> bool:
    """Fast walk up parents to detect whether work_dir is inside a git repository."""
    try:
        for parent in (work_dir, *work_dir.parents):
            if (parent / ".git").exists():
                return True
    except Exception:
        pass
    return False


def _find_verifier_mutated_files(
    git_before: Optional[Dict[str, str]],
    git_after: Optional[Dict[str, str]],
) -> List[str]:
    """Return workspace paths mutated during a read-only verifier run, excluding .hermes runtime logs."""
    if git_before is None:
        return []
    mutated: List[str] = []
    for p_k, st_after in (git_after or {}).items():
        if _VERIFIER_MUTATION_EXEMPT_RE.search(str(p_k)):
            continue
        if git_before.get(p_k) != st_after:
            mutated.append(p_k)
    return mutated


def _check_implementer_zero_edit(
    *,
    role: str,
    read_only: bool,
    status: str,
    git_before: Optional[Dict[str, str]],
    file_sha16s: Optional[Dict[str, Any]],
    answer: Optional[str],
    is_git_repo: bool = True,
    task: str = "",
) -> tuple[str, Optional[str], Optional[str]]:
    """Convert an empty-edit implementer `done` claim into `done_no_edit` unless `NO_CHANGES_NEEDED` is cited."""
    if (
        not read_only
        and role == "implementer"
        and status == "done"
        and is_git_repo
        and git_before is not None
        and not file_sha16s
        and "NO_CHANGES_NEEDED" not in (answer or "").upper()
        and (not (task or "").strip() or bool(_IMPLEMENTER_EDIT_TASK_RE.search(task)))
    ):
        return (
            "done_no_edit",
            "implementer_zero_edit_claim",
            "implementer claimed done with 0 file edits (no file_sha16s and no NO_CHANGES_NEEDED marker)",
        )
    return status, None, None


def _execute_job_spec_sync(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Executed inside `--run-job <job_id>` with Hermes-grade autonomous continuation + done_check."""
    job_id = str(spec["job_id"])
    role = str(spec["role"])
    mode = str(spec.get("mode") or "single")
    max_waves = max(1, min(int(spec.get("max_waves") or DEFAULT_MAX_WAVES), 12))
    backend = str(spec["backend"])
    read_only = bool(spec["read_only"])
    work_dir = Path(str(spec["cwd"]))
    log_path = Path(str(spec["log_path"]))
    meta_path = Path(str(spec["meta_path"]))
    session_path = str(spec["session_path"])
    timeout_s = int(spec["timeout_s"])
    prompt = str(spec["prompt"])
    done_check = str(spec.get("done_check") or "").strip()
    default_mc = max(int(spec.get("max_continuations", 2) or 0), max_waves if mode == "orchestrate" else (4 if done_check else 0))
    max_cont = max(0, min(default_mc, 8 if mode == "orchestrate" else 4))
    cancel_marker = SPECS_DIR / f"{job_id}.cancelled"
    t0 = time.perf_counter()
    tool_leak_recoveries = 0
    reported_child_ids: set[str] = set()

    # Stamp live runner PID immediately (crucial for inline verify=True children spawned with launch_detached=False!)
    cur_pid = os.getpid()
    try:
        cur_pgid = os.getpgrp()
    except OSError:
        cur_pgid = cur_pid

    def _stamp_inline_pid(data: Dict[str, Any]) -> None:
        cur = (data.get("jobs") or {}).get(job_id)
        if isinstance(cur, dict) and cur.get("pid") is None and cur.get("status") not in TERMINAL_STATUSES:
            cur["pid"] = cur_pid
            cur["pgid"] = cur_pgid

    _mutate_jobs(_stamp_inline_pid)

    preset = ROLE_PRESETS.get(role, {})
    allow_verify_bash = bool(preset.get("allow_verify_bash"))
    git_before: Optional[Dict[str, str]] = None
    if not read_only or allow_verify_bash:
        git_before = _git_status_snapshot(work_dir)

    warnings: List[str] = []
    if read_only and not allow_verify_bash and done_check:
        warnings.append(
            f"read_only role `{role}` has no write/bash tools; done_check `{done_check[:80]}` may fail if it expects `{role}` to create files."
        )

    env = _sanitized_worker_env(readonly=read_only)
    env["OMP_LOCAL_SUBAGENT_JOB_ID"] = job_id
    env["OMP_LOCAL_SUBAGENT_ROLE"] = role

    # Enriched PATH for done_check subprocesses (prevents rc=127 on pytest/uv/python3 under non-login env)
    done_check_env = dict(os.environ)
    extra_bins = [
        str(Path.home() / ".local" / "bin"),
        str(Path.home() / "anaconda3" / "bin"),
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ]
    cur_path_parts = [p for p in (done_check_env.get("PATH") or "").split(":") if p]
    for b in reversed(extra_bins):
        if Path(b).is_dir() and b not in cur_path_parts:
            cur_path_parts.insert(0, b)
    done_check_env["PATH"] = ":".join(cur_path_parts)

    _TRANSIENT_UPSTREAM_RE = re.compile(
        r"(?:ECONNREFUSED|ECONNRESET|ETIMEDOUT|Connection refused|Connection reset|"
        r"fetch failed|Server disconnected|socket hang up|Premature close|"
        r"Bad Gateway|Service Unavailable|Gateway Timeout|\b502\b|\b503\b|\b504\b|"
        r"Cannot connect to host|connect ECONN|upstream.*unavailable)",
        re.I,
    )

    active_spec: Dict[str, Any] = dict(spec)
    active_spec["routing"] = dict(spec["routing"])
    failover_used = False
    failover_from: Optional[str] = None
    omp_resume_cur: Optional[str] = spec.get("omp_resume_file")
    cur_prompt = prompt
    total_turns = 0
    all_tool_calls: List[str] = []
    continuations = 0
    done_check_passed: Optional[bool] = None
    done_check_rc: Optional[int] = None
    last_turn: Dict[str, Any] = {}
    partial_progress: Optional[Dict[str, Any]] = None
    timeout_reason: Optional[str] = None
    wrapup_used = False

    for attempt in range(max_cont + 1):
        remaining_s = int(timeout_s - (time.perf_counter() - t0))
        if remaining_s < 5:
            if not last_turn:
                last_turn = {
                    "status": "error",
                    "exit_code": -1,
                    "answer": "",
                    "turns": 0,
                    "tool_calls": [],
                    "usage": {},
                    "stop_reason": "insufficient_timeout",
                    "error": f"insufficient remaining time ({remaining_s}s) before turn start",
                    "timeout_reason": None,
                    "partial_progress": None,
                }
            elif last_turn.get("status") not in ("done", "turn_cap"):
                timeout_reason = timeout_reason or f"continuation_budget_exhausted: <5s left of timeout_s={timeout_s} after attempt {attempt}"
                last_turn["status"] = "timeout"
                last_turn["exit_code"] = 124
                last_turn["timeout_reason"] = timeout_reason
                last_turn["error"] = last_turn.get("error") or timeout_reason
            break
        last_turn = _execute_single_backend_turn(
            spec=active_spec,
            prompt_text=cur_prompt,
            turn_timeout_s=remaining_s,
            work_dir=work_dir,
            log_path=log_path,
            session_path=session_path,
            omp_resume_override=omp_resume_cur,
            cancel_marker=cancel_marker,
            env=env,
        )
        active_spec.pop("no_tools", None)
        omp_resume_cur = last_turn.get("next_omp_resume") or omp_resume_cur
        total_turns += int(last_turn.get("turns") or 0)
        all_tool_calls.extend(last_turn.get("tool_calls") or [])
        if last_turn.get("partial_progress"):
            partial_progress = last_turn["partial_progress"]
        if last_turn.get("timeout_reason"):
            timeout_reason = last_turn["timeout_reason"]

        st = str(last_turn.get("status") or "error")
        ans = str(last_turn.get("answer") or "")
        err_txt = str(last_turn.get("error") or "")

        # Automatic 1-shot failover (:8014 qwen4 <-> :8012 flash-next) on transient engine restart / 5xx
        remaining_after = int(timeout_s - (time.perf_counter() - t0))
        if (
            not cancel_marker.is_file()
            and not failover_used
            and attempt < max_cont
            and st == "error"
            and backend in ("pi", "omp", "agy-sdk")
            and remaining_after > 25
            and _TRANSIENT_UPSTREAM_RE.search(err_txt)
        ):
            cur_alias = str((active_spec.get("routing") or {}).get("resolved_alias") or "")
            raw_task_s = str(spec.get("raw_task") or prompt)
            if cur_alias == "qwen4":
                alt_alias = "flash-next"
            elif cur_alias == "flash-next" and not _VISION_OR_LONG_CTX_RE.search(raw_task_s):
                alt_alias = "qwen4"
            else:
                alt_alias = ""
            if alt_alias:
                try:
                    alt_probes = probe_all_engines(timeout=1.5, include_workers=False)
                    alt_probe_check = resolve_target_model(
                        alt_alias,
                        prompt=raw_task_s,
                        snapshot=alt_probes,
                        allow_failover=False,
                    )
                    if alt_probe_check.get("up") and alt_probe_check.get("resolved_alias") == alt_alias:
                        alt_resolved = _resolve_subagent_route(
                            role=role,
                            model=alt_alias,
                            effort=str(spec.get("effort") or "auto"),
                            task=raw_task_s,
                            backend=backend,
                            snapshot=alt_probes,
                            topology=str(active_spec.get("topology") or ""),
                        )
                        if alt_resolved.get("resolved_alias") == alt_alias:
                            failover_used = True
                            failover_from = cur_alias
                            new_eff = str(alt_resolved.get("effort") or "auto")
                            active_spec["routing"] = dict(alt_resolved)
                            active_spec["effort"] = new_eff
                            with log_path.open("a", encoding="utf-8") as lf:
                                lf.write(
                                    f"\n[auto-failover] {cur_alias} -> {alt_alias} (effort={new_eff}) "
                                    f"after transient error: {redact_secrets(err_txt[:240])}\n"
                                )
                            continuations += 1
                            continue
                except Exception as _fexc:
                    with log_path.open("a", encoding="utf-8") as lf:
                        lf.write(f"\n[auto-failover skipped] {cur_alias} -> {alt_alias}: {redact_secrets(str(_fexc))}\n")

        if cancel_marker.is_file() or st in ("cancelled", "timeout", "error"):
            break

        # Self-heal raw leaked `<tool_call><function=...>` text when zero real tools fired:
        # fail over to an alternate healthy card (excluding the leaking card) or retry cleanly!
        if (
            not cancel_marker.is_file()
            and tool_leak_recoveries < 2
            and attempt < max_cont
            and remaining_after > 30
            and backend in ("pi", "omp", "agy-sdk")
            and detect_raw_tool_call_leak(ans, last_turn.get("tool_calls") or [], allow_mid_session=True)
        ):
            tool_leak_recoveries += 1
            cur_card_id = str((active_spec.get("routing") or {}).get("card_id") or (active_spec.get("routing") or {}).get("resolved_alias") or "")
            cur_alias = str((active_spec.get("routing") or {}).get("resolved_alias") or "")
            raw_task_s = str(spec.get("raw_task") or prompt)
            try:
                alt_probes = probe_all_engines(timeout=1.2, include_workers=False)
                alt_resolved = _resolve_subagent_route(
                    role=role,
                    model="auto",
                    effort=str(spec.get("effort") or "auto"),
                    task=raw_task_s,
                    backend=backend,
                    snapshot=alt_probes,
                    topology=str(active_spec.get("topology") or "qwen4_primary"),
                    mode=mode,
                    files=spec.get("files"),
                    exclude_card_ids=[cur_card_id, cur_alias] if cur_card_id else None,
                )
                if alt_resolved.get("up"):
                    failover_used = True
                    failover_from = cur_alias or cur_card_id
                    active_spec["routing"] = dict(alt_resolved)
                    active_spec["effort"] = str(alt_resolved.get("effort") or active_spec["effort"])
                    with log_path.open("a", encoding="utf-8") as lf:
                        lf.write(
                            f"\n[tool-leak-recovery] detected raw <tool_call> text on `{cur_alias}` with 0 tool calls; "
                            f"re-routing to `{alt_resolved.get('resolved_alias')}` (card=`{alt_resolved.get('card_id')}`, "
                            f"effort={active_spec['effort']})\n"
                        )
            except Exception as _lexc:
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(f"\n[tool-leak-recovery] keeping current card after probe error: {_lexc}\n")
            continuations += 1
            cur_prompt = (
                "Your previous response printed raw `<tool_call>` markup as text instead of invoking tools natively. "
                "Do NOT emit `<tool_call>` XML text. Invoke your registered tools directly using native tool calls, "
                "complete the entire task, verify your work, and end with SUBAGENT_RECEIPT."
            )
            continue

        # Multi-turn recursive orchestrator persistence: if an `orchestrate`-mode agent spawned
        # child subagents that are still running/queued or finished without being synthesized,
        # wait for them and feed their structured receipts back into the SAME KV-cached session so it KEEPS GOING!
        if (
            mode == "orchestrate"
            and not cancel_marker.is_file()
            and attempt < max_cont
            and remaining_after > 35
            and st in ("done", "done_empty", "turn_cap")
        ):
            snap_children = _reconcile_all_jobs(None, None, True, 200)
            direct_kids = [
                j for j in (snap_children.get("jobs") or [])
                if str(j.get("parent_job_id") or "") == job_id
            ]
            active_kids = [j for j in direct_kids if j.get("status") not in TERMINAL_STATUSES]
            unreported_kids = [j for j in direct_kids if str(j.get("job_id")) not in reported_child_ids]
            if active_kids:
                wait_budget = min(180, max(15, remaining_after - 25))
                t_wait0 = time.perf_counter()
                while active_kids and (time.perf_counter() - t_wait0) < wait_budget and not cancel_marker.is_file():
                    time.sleep(1.0)
                    snap_children = _reconcile_all_jobs(None, None, True, 200)
                    direct_kids = [
                        j for j in (snap_children.get("jobs") or [])
                        if str(j.get("parent_job_id") or "") == job_id
                    ]
                    active_kids = [j for j in direct_kids if j.get("status") not in TERMINAL_STATUSES]
                unreported_kids = [j for j in direct_kids if str(j.get("job_id")) not in reported_child_ids]

            if unreported_kids and not _SUBAGENT_RECEIPT_DONE_RE.search(ans):
                for ck in unreported_kids:
                    reported_child_ids.add(str(ck.get("job_id")))
                continuations += 1
                cur_prompt = build_pending_children_followup_prompt(
                    job_id,
                    unreported_kids,
                    objective=str(spec.get("raw_task") or ""),
                    done_check=done_check,
                    wave_idx=continuations + 1,
                )
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(
                        f"\n[orchestrate-wave-continue] feeding {len(unreported_kids)} completed child receipt(s) "
                        f"back to `{job_id}` (attempt {attempt + 2}/{max_cont + 1})\n"
                    )
                continue

        if (
            st == "turn_cap"
            and not wrapup_used
            and backend in ("pi", "omp")
            and (not ans or last_turn.get("stop_reason") == "toolUse")
            and attempt < max_cont
            and remaining_after > 15
        ):
            wrapup_used = True
            continuations += 1
            active_spec["no_tools"] = True
            cur_prompt = (
                "Turn budget reached. Do NOT call any more tools. Immediately synthesize your complete final "
                "Markdown report from what you already observed, and end with: "
                "SUBAGENT_RECEIPT: status=DONE|BLOCKED evidence=<paths/checks> next=<none|action>"
            )
            continue

        if done_check and st in ("done", "done_empty", "turn_cap"):
            if is_trivial_done_check(done_check):
                done_check_passed = False
                done_check_rc = 2
                warnings.append("trivial_done_check_rejected")
                last_turn["status"] = "error"
                last_turn["exit_code"] = 2
                last_turn["error"] = f"done_check `{done_check}` is trivial (proves nothing); provide a real test/artifact verification check"
                break
            try:
                chk = subprocess.run(
                    ["bash", "-lc", done_check],
                    cwd=str(work_dir),
                    env=done_check_env,
                    capture_output=True,
                    text=True,
                    timeout=min(180, max(5, remaining_after)),
                    check=False,
                )
                done_check_rc = int(chk.returncode)
                done_check_passed = (done_check_rc == 0)
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(f"\n[done_check attempt={attempt + 1}] rc={done_check_rc}\n")
                    if chk.stdout:
                        lf.write(chk.stdout[-1500:] + "\n")
                    if chk.stderr:
                        lf.write("[done_check stderr]\n" + chk.stderr[-1500:] + "\n")
                if done_check_passed:
                    break
                if attempt < max_cont and remaining_after > 25:
                    continuations += 1
                    fail_tail = redact_secrets(((chk.stderr or "") + "\n" + (chk.stdout or ""))[-1500:])
                    anchor = build_ephemeral_goal_gestalt_anchor(
                        objective=str(spec.get("raw_task") or ""),
                        done_check=done_check,
                        role=role,
                        wave_idx=continuations + 1,
                        last_status=f"done_check failed rc={done_check_rc}",
                    )
                    cur_prompt = (
                        f"Your required done_check `{done_check}` failed with rc={done_check_rc}.\n"
                        f"Output:\n{fail_tail}\n\n"
                        "Fix the remaining issue now without asking for input, re-verify, and end with SUBAGENT_RECEIPT.\n\n"
                        f"{anchor}"
                    )
                    continue
                last_turn["status"] = "error"
                last_turn["exit_code"] = done_check_rc
                last_turn["error"] = f"done_check failed (rc={done_check_rc})"
                break
            except Exception as exc:
                done_check_passed = False
                last_turn["status"] = "error"
                last_turn["error"] = f"done_check exception: {exc}"
                break

        # Anti-verifier-theater guard: never accept unexecuted `VERIFY_PASS` from a verifier/auditor
        if (
            not cancel_marker.is_file()
            and st in ("done", "done_empty", "turn_cap")
            and attempt < max_cont
            and remaining_after > 25
            and detect_verifier_theater(role, ans, all_tool_calls, done_check_passed=done_check_passed)
        ):
            continuations += 1
            warnings.append("verifier_theater_recovery_triggered")
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(
                    f"\n[verifier-theater-guard] `{job_id}` ({role}) claimed VERIFY_PASS with 0 bash executions; requesting runtime verification\n"
                )
            cur_prompt = (
                "VERIFIER GUARD: You emitted `VERIFY_PASS` or claimed tests/checks passed WITHOUT running any `bash` verification command! "
                "Do NOT infer runtime results from `.pytest_cache` or static reading alone. "
                "Execute concrete read-only verification commands via `bash` now (`pytest --cache-clear`, `python3 -c ...`, `sha256sum`) "
                "without modifying any files, OR explicitly emit `STATIC_REVIEW_ONLY` if runtime verification is not applicable."
            )
            continue

        needs_auto_cont = (
            st == "done_empty"
            or (
                bool(_WAIT_FOR_INPUT_RE.search(ans))
                and not _SUBAGENT_RECEIPT_DONE_RE.search(ans)
            )
        )
        if needs_auto_cont and attempt < max_cont and remaining_after > 25:
            continuations += 1
            anchor = build_ephemeral_goal_gestalt_anchor(
                objective=str(spec.get("raw_task") or ""),
                done_check=done_check,
                role=role,
                wave_idx=continuations + 1,
                last_status=f"auto-continue from {st}",
            )
            cur_prompt = (
                "Do not pause, hedge, or wait for user input. Complete the full task autonomously now, "
                "run any needed checks, and end with: SUBAGENT_RECEIPT: status=DONE|BLOCKED evidence=<...> next=<none|action>\n\n"
                f"{anchor}"
            )
            continue
        break

    status = str(last_turn.get("status") or "error")
    exit_code = int(last_turn.get("exit_code") if last_turn.get("exit_code") is not None else -1)
    answer = str(last_turn.get("answer") or "")
    turns = total_turns
    tool_calls = all_tool_calls[:80]
    usage = last_turn.get("usage") or {}
    stop_reason = str(last_turn.get("stop_reason") or status)
    err_msg = redact_secrets(str(last_turn.get("error") or "").strip()) or None
    timeout_reason = redact_secrets(str(last_turn.get("timeout_reason") or timeout_reason or "").strip()) or None
    if last_turn.get("partial_progress"):
        partial_progress = last_turn["partial_progress"]
    if status == "timeout" and not timeout_reason:
        timeout_reason = classify_timeout_reason(timeout_s, partial_progress)
    if status in ("error", "timeout", "done_empty", "cancelled") and not err_msg:
        err_msg = timeout_reason or f"job ended with status={status} (exit_code={exit_code}, stop_reason={stop_reason or 'unknown'})"
    if status == "done":
        partial_progress = None
        timeout_reason = None

    resolved_session_path = str(last_turn.get("session_path") or session_path)

    elapsed_s = round(time.perf_counter() - t0, 2)
    file_sha16s = _collect_file_sha16s(work_dir, answer, git_before, read_only)
    output_sha16 = _sha16_file(log_path)

    # Enforce read-only workspace integrity for bash-enabled verifiers/auditors
    verifier_mutated_files: List[str] = []
    if read_only and allow_verify_bash and git_before is not None:
        verifier_mutated_files = _find_verifier_mutated_files(git_before, _git_status_snapshot(work_dir))
        if verifier_mutated_files:
            warnings.append(f"verifier_mutated_workspace:{verifier_mutated_files[:5]}")
            if status == "done":
                status = "error"
                err_msg = f"read-only verifier mutated workspace files: {verifier_mutated_files[:5]}"

    verifier_unexecuted_pass = detect_verifier_theater(role, answer, tool_calls, done_check_passed=done_check_passed)
    if verifier_unexecuted_pass:
        warnings.append("verifier_unexecuted_pass_claim")

    # Enforce real diff or explicit NO_CHANGES_NEEDED on implementer edits
    next_status, zero_edit_warn, zero_edit_err = _check_implementer_zero_edit(
        role=role,
        read_only=read_only,
        status=status,
        git_before=git_before,
        file_sha16s=file_sha16s,
        answer=answer,
        is_git_repo=_is_git_repo(work_dir),
        task=str(spec.get("raw_task") or prompt),
    )
    if zero_edit_warn:
        warnings.append(zero_edit_warn)
        status = next_status
        err_msg = zero_edit_err

    result_meta: Dict[str, Any] = {
        "job_id": job_id,
        "status": status,
        "exit_code": exit_code,
        "stop_reason": stop_reason or status,
        "elapsed_s": elapsed_s,
        "finished_at": _utc_now(),
        "turns": turns,
        "tool_calls": tool_calls,
        "usage": usage,
        "answer": answer,
        "error": err_msg,
        "warnings": warnings or None,
        "verifier_mutated_files": verifier_mutated_files or None,
        "verifier_unexecuted_pass": verifier_unexecuted_pass if role in ("verifier", "auditor") else None,
        "timeout_reason": timeout_reason,
        "partial_progress": partial_progress,
        "session_path": resolved_session_path,
        "output_sha16": output_sha16,
        "file_sha16s": file_sha16s,
        "done_check": done_check or None,
        "done_check_passed": done_check_passed,
        "done_check_rc": done_check_rc,
        "continuations": continuations,
        "failover_from": failover_from,
        "effective_model_alias": str((active_spec.get("routing") or {}).get("resolved_alias") or ""),
        "effective_model_id": str((active_spec.get("routing") or {}).get("model_id") or ""),
        "effective_effort": str(active_spec.get("effort") or ""),
    }

    # Optional two-stage read-only cross-card independent verifier when verify=True
    if bool(spec.get("verify")) and status in ("done", "done_empty", "turn_cap") and not cancel_marker.is_file():
        worker_card_id = str((active_spec.get("routing") or {}).get("card_id") or (active_spec.get("routing") or {}).get("resolved_alias") or "")
        worker_alias = str((active_spec.get("routing") or {}).get("resolved_alias") or "")
        v_excl = [x for x in (worker_card_id, worker_alias) if x]
        v_async = bool(spec.get("verify_async"))
        v_job = _spawn_job_record_and_spec(
            task=(
                f"Independently verify the result of job `{job_id}` (role={role}, mode={mode}, backend={backend}, card={worker_card_id or worker_alias}).\n"
                f"Original task: {str(spec.get('raw_task') or '')[:2000]}\n"
                f"Worker status: {status} (exit_code={exit_code})\n"
                f"Worker answer:\n{answer[:6000]}\n"
                f"File SHA-16s: {json.dumps(file_sha16s)}\n\n"
                "Check any cited files or claims in cwd using read-only bash checks (`pytest --cache-clear`, `python3`, `sha256sum`) without modifying files. End with VERIFY_PASS, VERIFY_FAIL, or STATIC_REVIEW_ONLY."
            ),
            role="verifier",
            mode="single",
            model="auto",
            effort="auto",
            backend=backend if backend in ("pi", "omp", "agy-sdk") else "pi",
            cwd=str(work_dir),
            files=spec.get("files"),
            read_only=True,
            verify=False,
            session_id=None,
            timeout_s=min(360 if role in ("auditor", "orchestrator", "coordinator") else 300, timeout_s),
            batch_id=spec.get("batch_id"),
            parent_job_id=job_id,
            parent_lane=spec.get("agy_lane"),
            topology=str(active_spec.get("topology") or "qwen4_primary"),
            exclude_card_ids=v_excl or None,
            launch_detached=v_async,
        )
        result_meta["verifier_job_id"] = v_job["job"]["job_id"]
        if v_async:
            result_meta["verification"] = {
                "verifier_job_id": v_job["job"]["job_id"],
                "status": "running_async",
                "card_id": v_job["job"].get("card_id"),
                "model": v_job["job"].get("model"),
            }
        else:
            v_res = _execute_job_spec_sync(v_job["spec"])
            result_meta["verification"] = {
                "verifier_job_id": v_job["job"]["job_id"],
                "status": v_res["status"],
                "exit_code": v_res["exit_code"],
                "elapsed_s": v_res["elapsed_s"],
                "output_sha16": v_res.get("output_sha16"),
                "answer": (v_res.get("answer") or "")[:4000],
                "error": v_res.get("error"),
            }

    meta_path.write_text(json.dumps(result_meta, indent=2) + "\n", encoding="utf-8")

    def _update_final(data: Dict[str, Any]) -> None:
        cur = (data.get("jobs") or {}).get(job_id) or {}
        if cur.get("status") == "cancelled":
            return
        cur.update(result_meta)
        data["jobs"][job_id] = cur

    _mutate_jobs(_update_final)
    _append_completion_receipt(spec, result_meta)
    try:
        g_lane = str(spec.get("agy_lane") or spec.get("parent_conv_id") or "").strip()
        raw_t = str(spec.get("raw_task") or "")
        if g_lane and not _SMOKE_TEST_RE.search(raw_t):
            record_gestalt_receipt(
                lane_id=g_lane,
                job_id=job_id,
                role=role,
                status=status.upper(),
                summary=(answer or err_msg or status)[:600],
                evidence={"file_sha16s": file_sha16s, "output_sha16": output_sha16},
            )
    except Exception:
        pass
    return result_meta


def _spawn_job_record_and_spec(
    *,
    task: str,
    role: str,
    model: str,
    effort: str,
    backend: str,
    cwd: str,
    files: Optional[List[str]],
    read_only: Optional[bool],
    verify: bool,
    session_id: Optional[str],
    timeout_s: int,
    max_turns: Optional[int] = None,
    batch_id: Optional[str] = None,
    parent_job_id: Optional[str] = None,
    parent_lane: Optional[str] = None,
    done_check: str = "",
    max_continuations: int = 2,
    verify_async: bool = False,
    prior_turns: Optional[List[Dict[str, str]]] = None,
    omp_resume_file: Optional[str] = None,
    omp_session_dir_override: Optional[str] = None,
    omp_session_uuid_override: Optional[str] = None,
    initial_status: str = "running",
    launch_detached: bool = True,
    probe_snapshot: Optional[Dict[str, Any]] = None,
    topology: str = "",
    include_gestalt: bool = True,
    custom_api: Optional[Dict[str, Any]] = None,
    mode: str = "auto",
    depth: Optional[int] = None,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_children: int = DEFAULT_MAX_CHILDREN,
    max_waves: int = DEFAULT_MAX_WAVES,
    exclude_card_ids: Optional[List[str]] = None,
    reserved_by_card: Optional[Dict[str, int]] = None,
    enforce_child_budget: bool = True,
    subagent_model: str = "auto",
    subagent_effort: str = "auto",
    subagent_backend: str = "auto",
    cross_model: str = "auto",
    max_rounds: int = 5,
    allow_python: bool = True,
    allow_bash: bool = False,
    allow_lean4: bool = False,
    k_branches: int = 4,
    critic_effort: str = "medium",
    force_critic: bool = False,
) -> Dict[str, Any]:
    _ensure_state_dirs()
    job_id = f"sub-{uuid.uuid4().hex[:10]}"
    preset = ROLE_PRESETS[role]
    eff_ro = preset["read_only"] if read_only is None else bool(read_only)
    topo_id = _normalize_topology(topology)

    snap_jobs = _read_jobs_unlocked()
    jobs_map = snap_jobs.get("jobs") or {}

    # Derive depth from parent_job_id & inherit orchestrator subagent defaults when child asks for auto
    derived_depth = int(depth) if depth is not None else 0
    derived_max_depth = int(max_depth)
    eff_sub_model = (subagent_model or "auto").strip() or "auto"
    eff_sub_effort = (subagent_effort or "auto").strip().lower() or "auto"
    eff_sub_backend = (subagent_backend or "auto").strip().lower() or "auto"
    if eff_sub_backend not in ("auto",) and eff_sub_backend not in VALID_BACKENDS:
        eff_sub_backend = "auto"

    if parent_job_id and isinstance(jobs_map.get(parent_job_id), dict):
        pjob = jobs_map[parent_job_id]
        if depth is None:
            derived_depth = int(pjob.get("depth") or 0) + 1
        if pjob.get("max_depth") is not None:
            derived_max_depth = min(derived_max_depth, int(pjob["max_depth"]))
        # Inherit parent's configured subagent defaults when child uses "auto"
        p_sub_model = str(pjob.get("subagent_model") or "auto").strip()
        p_sub_effort = str(pjob.get("subagent_effort") or "auto").strip()
        p_sub_backend = str(pjob.get("subagent_backend") or "auto").strip().lower()
        if (model or "auto").strip().lower() == "auto" and p_sub_model and p_sub_model.lower() != "auto":
            model = p_sub_model
        if (effort or "auto").strip().lower() == "auto" and p_sub_effort and p_sub_effort.lower() != "auto":
            effort = p_sub_effort
        if (backend or "auto").strip().lower() == "auto":
            backend = p_sub_backend if p_sub_backend in VALID_BACKENDS else "pi"
        # Propagate subagent policy down multi-wave sub-orchestrators when unset
        if eff_sub_model.lower() == "auto" and p_sub_model and p_sub_model.lower() != "auto":
            eff_sub_model = p_sub_model
        if eff_sub_effort == "auto" and p_sub_effort and p_sub_effort.lower() != "auto":
            eff_sub_effort = p_sub_effort.lower()
        if eff_sub_backend == "auto" and p_sub_backend in VALID_BACKENDS:
            eff_sub_backend = p_sub_backend
        # Verifier children bypass child_budget slightly if spawned by verify=True; regular children enforce strictly
        if enforce_child_budget and role != "verifier":
            ok_budget, budget_err = check_child_budget(jobs_map, parent_job_id)
            if not ok_budget:
                raise ValueError(budget_err)

    if (backend or "auto").strip().lower() == "auto":
        backend = "pi"

    eff_mode, eff_depth, eff_max_depth = resolve_execution_mode(
        role,
        mode,
        depth=derived_depth,
        max_depth=derived_max_depth,
        read_only=eff_ro,
    )
    eff_max_children = max(1, min(int(max_children), 64))
    eff_max_waves = max(1, min(int(max_waves), 12))

    # Automatic cross-card independence for verifier/auditor/reviewer children:
    # if sibling implementers (or the parent orchestrator) all ran on a single card,
    # exclude that card so verification runs on a different healthy card/model when available!
    eff_exclude_cards: Optional[List[str]] = list(exclude_card_ids) if exclude_card_ids else None
    if eff_exclude_cards is None and parent_job_id and role in ("verifier", "auditor", "reviewer"):
        sib_cards = {
            str(sj.get("card_id") or "")
            for sj in jobs_map.values()
            if isinstance(sj, dict)
            and str(sj.get("parent_job_id") or "") == parent_job_id
            and str(sj.get("role") or "") in ("implementer", "general", "coordinator", "orchestrator")
            and str(sj.get("card_id") or "")
        }
        if len(sib_cards) == 1:
            eff_exclude_cards = list(sib_cards)
        elif not sib_cards and isinstance(jobs_map.get(parent_job_id), dict):
            pcid = str(jobs_map[parent_job_id].get("card_id") or "")
            if pcid:
                eff_exclude_cards = [pcid]

    live_res = dict(reserved_by_card) if reserved_by_card is not None else compute_in_flight_reservations(jobs_map)
    snap_probe = probe_snapshot or _cached_probe(timeout=0.35)
    resolved = _resolve_subagent_route(
        role,
        model,
        effort,
        task,
        backend,
        snapshot=snap_probe,
        topology=topo_id,
        custom_api=custom_api,
        mode=eff_mode,
        files=files,
        reserved_by_card=live_res,
        exclude_card_ids=eff_exclude_cards,
    )

    log_path = LOGS_DIR / f"{job_id}.log"
    meta_path = LOGS_DIR / f"{job_id}.meta.json"

    # Session path handling (reused for local_subagent_send -> Zeta KV prefix cache)
    omp_sess_dir = Path(omp_session_dir_override) if omp_session_dir_override else (SESSIONS_DIR / f"omp-{job_id}")
    omp_sess_uuid = omp_session_uuid_override or str(uuid.uuid4())
    if session_id and str(session_id).strip():
        raw_sid = str(session_id).strip()
        cand_p = Path(raw_sid)
        if cand_p.is_file() or "/" in raw_sid:
            session_path = str(cand_p)
            if backend == "omp" and cand_p.is_file():
                omp_resume_file = str(cand_p)
                omp_sess_dir = cand_p.parent
        else:
            safe_sid = re.sub(r"[^A-Za-z0-9._-]", "_", raw_sid)[:80]
            session_path = str(SESSIONS_DIR / f"{safe_sid}.jsonl")
            if backend == "omp":
                try:
                    omp_sess_uuid = str(uuid.UUID(raw_sid))
                except Exception:
                    pass
    else:
        session_path = str(SESSIONS_DIR / f"{job_id}.jsonl")

    env_conv_id = str(os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip() or None
    eff_parent_lane, eff_parent_conv = _canonicalize_agy_lane(parent_lane, env_conv_id)

    prompt = _build_worker_prompt(task, role, files=files, prior_turns=prior_turns, done_check=done_check)
    if eff_mode == "orchestrate" and not prior_turns:
        fleet_b = (snap_probe or {}).get("fleet_budget") or compute_fleet_concurrency_budget(
            (snap_probe or {}).get("engines") or [], live_res
        )
        orch_block = build_orchestrator_protocol_block(
            job_id=job_id,
            parent_lane=str(eff_parent_conv or ""),
            depth=eff_depth,
            max_depth=eff_max_depth,
            max_children=eff_max_children,
            max_waves=eff_max_waves,
            topology=topo_id,
            fleet_budget=fleet_b,
            subagent_model=eff_sub_model,
            subagent_effort=eff_sub_effort,
            subagent_backend=eff_sub_backend,
        )
        prompt = f"{orch_block}\n\n{prompt}"

    gestalt_included = False
    is_smoke_task = bool(_SMOKE_TEST_RE.search(task))
    if bool(include_gestalt) and not is_smoke_task and not prior_turns:
        try:
            sibs: List[Dict[str, Any]] = []
            for sjid, sj in jobs_map.items():
                if not isinstance(sj, dict):
                    continue
                if str(sj.get("status") or "") in ("running", "queued"):
                    same_lane = eff_parent_conv and str(sj.get("agy_lane") or sj.get("parent_conv_id") or "") == eff_parent_conv
                    same_batch = batch_id and sj.get("batch_id") == batch_id
                    same_parent = parent_job_id and sj.get("parent_job_id") == parent_job_id
                    if same_lane or same_batch or same_parent:
                        sibs.append({"job_id": sjid, "role": sj.get("role"), "status": sj.get("status")})
            g_pkt = build_agent_gestalt_packet(
                task,
                role=role,
                model=str(resolved.get("resolved_alias") or model),
                effort=str(resolved.get("effort") or effort),
                topology=topo_id,
                lane_id=str(eff_parent_conv or ""),
                job_id=job_id,
                parent_job_id=str(parent_job_id or ""),
                cwd=cwd,
                owned_files=files,
                sibling_workers=sibs[:6],
                max_tokens=int(preset.get("gestalt_max_tokens") or 2200),
            )
            if g_pkt:
                prompt = f"{g_pkt}\n\n{prompt}"
                gestalt_included = True
        except Exception:
            pass

    eff_max_turns = max(
        1,
        min(
            int(
                max_turns
                if max_turns is not None
                else (60 if eff_mode == "orchestrate" else (preset.get("default_max_turns") or 36))
            ),
            120,
        ),
    )
    resolved_card_id = str(resolved.get("card_id") or resolved.get("resolved_alias") or "")

    spec: Dict[str, Any] = {
        "job_id": job_id,
        "batch_id": batch_id,
        "parent_job_id": parent_job_id,
        "parent_conv_id": eff_parent_conv,
        "agy_lane": eff_parent_lane or env_conv_id,
        "role": role,
        "mode": eff_mode,
        "depth": eff_depth,
        "max_depth": eff_max_depth,
        "max_children": eff_max_children,
        "max_waves": eff_max_waves,
        "card_id": resolved_card_id,
        "backend": backend,
        "topology": topo_id,
        "subagent_model": eff_sub_model,
        "subagent_effort": eff_sub_effort,
        "subagent_backend": eff_sub_backend,
        "cross_model": str(cross_model or "auto"),
        "max_rounds": max(1, min(int(max_rounds or 5), 12)),
        "allow_python": bool(allow_python),
        "allow_bash": bool(allow_bash),
        "allow_lean4": bool(allow_lean4),
        "k_branches": max(2, min(int(k_branches or 4), 16)),
        "critic_effort": str(critic_effort or "medium"),
        "force_critic": bool(force_critic),
        "gestalt_included": gestalt_included,
        "custom_api": custom_api,
        "read_only": eff_ro,
        "verify": bool(verify),
        "verify_async": bool(verify_async),
        "done_check": (done_check or "").strip(),
        "max_continuations": max(0, min(max(int(max_continuations), 4 if (done_check or "").strip() else 0), 8 if eff_mode == "orchestrate" else 4)),
        "max_turns": eff_max_turns,
        "cwd": cwd,
        "files": files or [],
        "raw_task": task,
        "prompt": prompt,
        "effort": resolved["effort"],
        "routing": resolved,
        "timeout_s": timeout_s,
        "log_path": str(log_path),
        "meta_path": str(meta_path),
        "session_path": session_path,
        "omp_session_dir": str(omp_sess_dir),
        "omp_session_uuid": omp_sess_uuid,
        "omp_resume_file": omp_resume_file,
    }
    spec_path = SPECS_DIR / f"{job_id}.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")

    started_epoch = time.time()
    job_rec: Dict[str, Any] = {
        "job_id": job_id,
        "batch_id": batch_id,
        "parent_job_id": parent_job_id,
        "parent_conv_id": eff_parent_conv,
        "agy_lane": eff_parent_lane or env_conv_id,
        "task_preview": task.strip().replace("\n", " ")[:180],
        "role": role,
        "mode": eff_mode,
        "depth": eff_depth,
        "max_depth": eff_max_depth,
        "max_children": eff_max_children,
        "max_waves": eff_max_waves,
        "card_id": resolved_card_id,
        "backend": backend,
        "topology": topo_id,
        "subagent_model": eff_sub_model,
        "subagent_effort": eff_sub_effort,
        "subagent_backend": eff_sub_backend,
        "cross_model": str(cross_model or "auto"),
        "max_rounds": max(1, min(int(max_rounds or 5), 12)),
        "allow_python": bool(allow_python),
        "allow_bash": bool(allow_bash),
        "allow_lean4": bool(allow_lean4),
        "k_branches": max(2, min(int(k_branches or 4), 16)),
        "critic_effort": str(critic_effort or "medium"),
        "force_critic": bool(force_critic),
        "gestalt_included": gestalt_included,
        "custom_api": custom_api,
        "model": resolved["resolved_alias"],
        "requested_model": model,
        "model_id": resolved["model_id"],
        "base_url": resolved["base_url"],
        "effort": resolved["effort"],
        "read_only": eff_ro,
        "verify": bool(verify),
        "cwd": cwd,
        "pid": None,
        "pgid": None,
        "status": initial_status,
        "started_at": _utc_now(),
        "started_epoch": started_epoch,
        "finished_at": None,
        "elapsed_s": 0.0,
        "log_path": str(log_path),
        "meta_path": str(meta_path),
        "session_path": session_path,
        "omp_session_dir": str(omp_sess_dir),
        "omp_session_uuid": omp_sess_uuid,
        "routing": resolved,
        "exit_code": None,
        "output_sha16": None,
        "error": None,
    }

    def _insert(data: Dict[str, Any]) -> None:
        data["jobs"][job_id] = job_rec

    _mutate_jobs(_insert)

    if launch_detached:
        log_fh = log_path.open("ab")
        try:
            proc = subprocess.Popen(
                [sys.executable, "-u", str(Path(__file__).resolve()), "--run-job", job_id],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        finally:
            log_fh.close()
        _SPAWNED_PROCS[proc.pid] = proc
        pid = int(proc.pid)
        pgid = pid
        try:
            pgid = int(os.getpgid(pid))
        except Exception:
            pass

        def _set_pid(data: Dict[str, Any]) -> None:
            cur = (data.get("jobs") or {}).get(job_id)
            if cur is not None:
                cur["pid"] = pid
                cur["pgid"] = pgid
                if cur.get("status") == "queued":
                    cur["status"] = "running"

        _mutate_jobs(_set_pid)
        job_rec["pid"] = pid
        job_rec["pgid"] = pgid

    return {"job": job_rec, "spec": spec}


def _launch_existing_job_detached(job_id: str) -> Optional[int]:
    spec_path = SPECS_DIR / f"{job_id}.json"
    if not spec_path.is_file():
        return None
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    log_path = Path(str(spec["log_path"]))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = log_path.open("ab")
    try:
        proc = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), "--run-job", job_id],
            cwd=str(spec["cwd"]),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    finally:
        log_fh.close()

    pid = int(proc.pid)
    pgid = pid
    try:
        pgid = int(os.getpgid(pid))
    except Exception:
        pass

    def _mark_running(data: Dict[str, Any]) -> None:
        cur = (data.get("jobs") or {}).get(job_id)
        if cur is not None and cur.get("status") != "cancelled":
            cur["pid"] = pid
            cur["pgid"] = pgid
            cur["status"] = "running"
            cur["started_at"] = _utc_now()
            cur["started_epoch"] = time.time()

    _mutate_jobs(_mark_running)
    return pid


def _run_batch_supervisor_sync(batch_id: str) -> int:
    """Detached batch supervisor executing queued jobs with bounded concurrency P<=24."""
    batch_path = SPECS_DIR / f"{batch_id}.batch.json"
    if not batch_path.is_file():
        return 1
    bcfg = json.loads(batch_path.read_text(encoding="utf-8"))
    job_ids: List[str] = list(bcfg.get("job_ids") or [])
    concurrency = max(1, min(int(bcfg.get("concurrency") or 4), MAX_ASYNC_FANOUT_CONCURRENCY))

    pending = list(job_ids)
    active: Dict[str, int] = {}  # job_id -> runner pid

    while pending or active:
        snap = _read_jobs_snapshot()
        jobs = snap.get("jobs") or {}

        # Reap finished active jobs
        for jid in list(active.keys()):
            pid = active[jid]
            try:
                wpid, _ = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                wpid = pid
            jdata = jobs.get(jid) or {}
            meta_p = Path(jdata.get("meta_path") or (LOGS_DIR / f"{jid}.meta.json"))
            if wpid != 0 or meta_p.is_file() or jdata.get("status") in TERMINAL_STATUSES:
                active.pop(jid, None)

        # Launch up to concurrency slots
        while pending and len(active) < concurrency:
            next_jid = pending.pop(0)
            jdata = jobs.get(next_jid) or {}
            if jdata.get("status") == "cancelled" or (SPECS_DIR / f"{next_jid}.cancelled").is_file():
                continue
            pid = _launch_existing_job_detached(next_jid)
            if pid:
                active[next_jid] = pid

        if pending or active:
            time.sleep(0.15)

    def _mark_batch_done(data: Dict[str, Any]) -> None:
        b = (data.get("batches") or {}).get(batch_id)
        if b is not None:
            b["status"] = "done"
            b["finished_at"] = _utc_now()

    _mutate_jobs(_mark_batch_done)
    try:
        final_snap = _read_jobs_snapshot()
        jobs_map = final_snap.get("jobs") or {}
        statuses = [(jobs_map.get(jid) or {}).get("status", "unknown") for jid in job_ids]
        done_cnt = sum(1 for s in statuses if s in ("done", "turn_cap"))
        with COMPLETIONS_LOCK_PATH.open("a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                AGY_INBOX_PATH.parent.mkdir(parents=True, exist_ok=True)
                with AGY_INBOX_PATH.open("a", encoding="utf-8") as inf:
                    inf.write(
                        f"- [{_utc_now()}] BATCH `{batch_id}` complete: "
                        f"{done_cnt}/{len(job_ids)} done ({', '.join(job_ids)})\n"
                    )
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    return 0


@mcp.resource(
    APP_URI,
    name="Local LLM Swarm Dashboard",
    title="Local LLM Swarm Dashboard",
    description=(
        "Interactive dark-theme SEP-1865 MCP App showing live Zeta/Delta GPU engines, tok/s, "
        "KV cache, active pi workers, E-Means 64 cascade router tester, and async local subagents."
    ),
    mime_type=APP_MIME,
    meta={"ui": {"prefersBorder": False}},
)
def dashboard_html() -> str:
    override = os.environ.get("LOCAL_LLM_SWARM_APP_HTML", "").strip()
    if override:
        html_path = Path(override)
    elif ROOT_UI_HTML_PATH.is_file():
        html_path = ROOT_UI_HTML_PATH
    else:
        html_path = FALLBACK_UI_HTML_PATH
    if not html_path.is_file():
        return (
            "<!doctype html><html><body style='background:#0b101b;color:#e6edf7;font-family:system-ui;padding:16px'>"
            f"<h3>Local LLM Swarm Dashboard bundle missing</h3><p>Expected: {html_path}</p></body></html>"
        )
    return html_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Existing 4 Tools (100% Backward-Compatible)
# ---------------------------------------------------------------------------

@mcp.tool(
    name="local_models",
    title="Local LLM Swarm",
    description=(
        "Probe all local Zeta & Delta serving endpoints (:8012 Flash-Next, :8014 Qwen4 SGLang DFlash2 B=8, "
        ":8108->:8113 LFM3-1.7B, :8118 lfm3-vl, optional :8020 local-cascade-proxy) "
        "plus live Prometheus tok/s, KV usage, and active pi workers. Opens the Local LLM Swarm dashboard."
    ),
    meta=PANE_META,
)
async def local_models(
    include_workers: bool = True,
    timeout_s: float = 1.0,
) -> types.CallToolResult:
    clamped = max(0.2, min(float(timeout_s), 5.0))
    snapshot = await asyncio.to_thread(probe_all_engines, clamped, bool(include_workers))
    text = format_models_text(snapshot)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content=snapshot,
    )


@mcp.tool(
    name="local_cascade_route",
    title="E-Means 64 Cascade Pre-Router",
    description=(
        "Classify a prompt in ~150 us using the verified zero-backbone S66/S67 E-Means 64 Boltzmann router "
        "into Tier 1 (lfm3), Tier 2 (qwen4), or Tier 3 (flash-next). Returns tier, score, route_us, "
        "recommended_model, and reason."
    ),
    meta=APP_CALLABLE_META,
)
def local_cascade_route(prompt: str) -> types.CallToolResult:
    decision = route_prompt(prompt)
    summary = (
        f"Cascade Route -> **{decision['tier'].upper()}** (`{decision['recommended_model']}` / "
        f"`{decision['recommended_model_id']}`) | score=`{decision['score']:.4f}` | "
        f"route=`{decision['route_us']:.1f} us` | {decision['reason']}"
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structured_content=decision,
    )


@mcp.tool(
    name="local_agent_run",
    title="Run Local LLM Agent Worker",
    description=(
        "Execute an autonomous local worker task on Zeta/Delta at $0 cloud quota. "
        "Supports model='auto'|'cascade'|'flash-next'|'qwen4'|'qwen4-qwengine'|'lfm3'|'lfm3-vl', "
        "backend='pi' (default, pi-local --worker) or backend='agy-sdk' (google-antigravity LocalOpenAIAgentConfig), "
        "optional readonly=True guard, and post-run verify_cmd with SHA-16 file provenance."
    ),
    meta=APP_CALLABLE_META,
)
async def local_agent_run(
    task: str,
    model: str = "auto",
    cwd: str = "",
    verify_cmd: str = "",
    readonly: bool = False,
    backend: str = "pi",
    timeout_s: int = 240,
    max_turns: int = 25,
) -> types.CallToolResult:
    receipt = await run_local_agent(
        task=task,
        model=model,
        cwd=cwd,
        verify_cmd=verify_cmd,
        readonly=readonly,
        backend=backend,
        timeout_s=timeout_s,
        max_turns=max_turns,
    )
    rt = receipt.get("routing") or {}
    lines = [
        f"[{receipt.get('status')}] backend=`{receipt.get('backend')}` "
        f"model=`{rt.get('resolved_alias', model)}` (`{rt.get('model_id', '-')}`) "
        f"elapsed={receipt.get('elapsed_s', 0)}s turns={receipt.get('turns', 0)} "
        f"readonly={receipt.get('readonly', False)}",
    ]
    if rt.get("failover_from"):
        lines.append(f"Failover: `{rt['failover_from']}` -> `{rt['resolved_alias']}`")
    if "verify_rc" in receipt:
        lines.append(f"Verify (`{receipt.get('verify_cmd')}`): rc={receipt['verify_rc']}")
    if receipt.get("file_sha16s"):
        lines.append("SHA-16s: " + ", ".join(f"{Path(p).name}={h}" for p, h in list(receipt["file_sha16s"].items())[:8]))
    if receipt.get("error"):
        lines.append(f"Error: {receipt['error']}")
    if receipt.get("answer"):
        lines.append("")
        lines.append(receipt["answer"])

    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(lines))],
        structured_content=receipt,
        is_error=(receipt.get("status") == "ERROR"),
    )


@mcp.tool(
    name="local_agent_fanout",
    title="Parallel Local LLM Agent Fanout",
    description=(
        "Execute up to min(max_parallel, 6) independent local worker tasks concurrently across Zeta/Delta "
        "at $0 cloud quota. Each task item accepts {id, task, cwd?, model?, verify_cmd?, readonly?, backend?}. "
        "Returns per-task verified JSON receipts and a summary markdown table."
    ),
    meta=APP_CALLABLE_META,
)
async def local_agent_fanout(
    tasks: List[Dict[str, Any]],
    model: str = "auto",
    max_parallel: int = 4,
    timeout_s: int = 300,
) -> types.CallToolResult:
    result = await run_local_fanout(
        tasks=tasks,
        model=model,
        max_parallel=max_parallel,
        timeout_s=timeout_s,
    )
    text = result.get("markdown_table") or json.dumps(result.get("summary", {}), indent=2)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content=result,
        is_error=bool(result.get("error")),
    )


# ---------------------------------------------------------------------------
# New 7 Oh-My-Pi-Style Async Local Subagent Manager Tools
# ---------------------------------------------------------------------------

def _sanitize_custom_api_spec(
    backend_norm: str,
    custom_api: Optional[Dict[str, Any]],
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    if backend_norm != "custom-api":
        return None, None
    if not isinstance(custom_api, dict):
        return "backend='custom-api' requires a `custom_api` object ({base_url, model, api_type?, api_key_env?|orchee_secret_name?})", None
    base_url = str(custom_api.get("base_url") or "").strip()
    model = str(custom_api.get("model") or "").strip()
    if not base_url:
        return "custom_api.base_url must be a non-empty URL", None
    if not model:
        return "custom_api.model must be a non-empty model id", None
    protocol = str(custom_api.get("api_type") or custom_api.get("protocol") or "openai").strip().lower()
    if protocol not in ("openai", "anthropic"):
        return f"custom_api.api_type must be 'openai' or 'anthropic', got {protocol!r}", None
    api_key_env = str(custom_api.get("api_key_env") or "").strip()
    orchee_secret_name = str(custom_api.get("orchee_secret_name") or "").strip()
    extra_headers = custom_api.get("extra_headers") if isinstance(custom_api.get("extra_headers"), dict) else None

    reserved = {"base_url", "model", "api_type", "protocol", "api_key_env", "orchee_secret_name", "extra_headers"}
    extra_kwargs = {k: v for k, v in custom_api.items() if k not in reserved}
    try:
        auth = validate_custom_api_auth_spec(
            base_url=base_url,
            api_key_env=api_key_env,
            orchee_secret_name=orchee_secret_name,
            extra_headers=extra_headers,
            **extra_kwargs,
        )
    except SecretPolicyError as exc:
        return str(exc), None

    return None, {
        "base_url": base_url,
        "model": model,
        "protocol": protocol,
        "api_type": protocol,
        "api_key_env": auth["ref"] if auth["mode"] == "env" else "",
        "orchee_secret_name": auth["ref"] if auth["mode"] == "orchee" else "",
        "extra_headers": {str(k): str(v) for k, v in extra_headers.items()} if extra_headers else None,
    }


def _validate_spawn_args(
    task: str,
    role: str,
    backend: str,
    cwd: Optional[str],
    timeout_s: Optional[int],
) -> Tuple[Optional[str], str, str, str, Path, int]:
    task_s = (task or "").strip()
    if not task_s:
        return "task must be a non-empty string", "", "", "", Path("."), 0
    role_norm = (role or "implementer").strip().lower()
    if role_norm not in ROLE_PRESETS:
        return f"Invalid role '{role}'. Valid roles: {sorted(ROLE_PRESETS.keys())}", "", "", "", Path("."), 0
    backend_norm = (backend or "auto").strip().lower()
    if backend_norm not in ("auto",) and backend_norm not in VALID_BACKENDS:
        return f"Invalid backend '{backend}'. Valid backends: {sorted(VALID_BACKENDS | {'auto'})}", "", "", "", Path("."), 0
    if cwd and str(cwd).strip():
        work_dir = Path(str(cwd).strip()).expanduser()
        if not work_dir.is_dir():
            return f"cwd does not exist or is not a directory: {work_dir}", "", "", "", Path("."), 0
        work_dir = work_dir.resolve()
    else:
        work_dir = Path.cwd().resolve()
    raw_to = int(timeout_s) if (timeout_s is not None and int(timeout_s) > 0) else int(ROLE_PRESETS[role_norm].get("default_timeout_s") or 600)
    t_clamped = max(5, min(raw_to, 3600))
    return None, task_s, role_norm, backend_norm, work_dir, t_clamped


@mcp.tool(
    name="local_subagent_spawn",
    title="Spawn Async Local Subagent",
    description=(
        "Oh-My-Pi-style async local subagent spawner (<200ms return, $0 cloud quota). "
        "Spawns a detached worker (`pi`, `omp`, `agy-sdk`, `codex`, `grok`, `claude`, or `custom-api`) with role presets "
        "(`explorer`, `verifier`, `auditor`, `implementer`, `researcher`, `coordinator`, `orchestrator`, `general`, `reviewer`), "
        "topology-aware Qwen4-first/cooperative routing, optional Gestalt Turn-1 context injection (`include_gestalt=True`), "
        "optional `custom_api` SSE config (`api_key_env`/`orchee_secret_name` only), optional parent_job_id / parent_lane nesting, "
        "persisted session for KV prefix cache reuse, and flock-atomic job tracking."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_spawn(
    task: str,
    role: str = "implementer",
    model: str = "auto",
    effort: str = "auto",
    backend: str = "pi",
    cwd: Optional[str] = None,
    files: Optional[List[str]] = None,
    read_only: Optional[bool] = None,
    verify: bool = False,
    verify_async: bool = False,
    session_id: Optional[str] = None,
    timeout_s: Optional[int] = None,
    parent_job_id: Optional[str] = None,
    parent_lane: Optional[str] = None,
    done_check: str = "",
    max_continuations: int = 2,
    max_turns: Optional[int] = None,
    topology: str = "",
    include_gestalt: bool = True,
    custom_api: Optional[Dict[str, Any]] = None,
    mode: str = "auto",
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_children: int = DEFAULT_MAX_CHILDREN,
    max_waves: int = DEFAULT_MAX_WAVES,
    exclude_card_ids: Optional[List[str]] = None,
    subagent_model: str = "auto",
    subagent_effort: str = "auto",
    subagent_backend: str = "auto",
    cross_model: str = "auto",
    max_rounds: int = 5,
    allow_python: bool = True,
    allow_bash: bool = False,
    allow_lean4: bool = False,
    k_branches: int = 4,
    critic_effort: str = "medium",
    force_critic: bool = False,
) -> types.CallToolResult:
    t0 = time.perf_counter()
    err, task_s, role_norm, backend_norm, work_dir, t_clamped = _validate_spawn_args(
        task, role, backend, cwd, timeout_s
    )
    if err:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )

    ca_err, safe_custom_api = _sanitize_custom_api_spec(backend_norm, custom_api)
    if ca_err:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {ca_err}")],
            structured_content={"status": "error", "error": ca_err},
            is_error=True,
        )

    clean_parent_jid = (str(parent_job_id or "").strip() or None)
    try:
        spawned = await asyncio.to_thread(
            _spawn_job_record_and_spec,
            task=task_s,
            role=role_norm,
            model=model,
            effort=effort,
            backend=backend_norm,
            cwd=str(work_dir),
            files=files,
            read_only=read_only,
            verify=bool(verify),
            verify_async=bool(verify_async),
            session_id=session_id,
            timeout_s=t_clamped,
            max_turns=max_turns,
            parent_job_id=clean_parent_jid,
            parent_lane=parent_lane,
            done_check=done_check,
            max_continuations=max_continuations,
            launch_detached=True,
            topology=topology,
            include_gestalt=bool(include_gestalt),
            custom_api=safe_custom_api,
            mode=mode,
            max_depth=max_depth,
            max_children=max_children,
            max_waves=max_waves,
            exclude_card_ids=exclude_card_ids,
            subagent_model=subagent_model,
            subagent_effort=subagent_effort,
            subagent_backend=subagent_backend,
            cross_model=cross_model,
            max_rounds=max_rounds,
            allow_python=allow_python,
            allow_bash=allow_bash,
            allow_lean4=allow_lean4,
            k_branches=k_branches,
            critic_effort=critic_effort,
            force_critic=force_critic,
        )
    except ValueError as vexc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {vexc}")],
            structured_content={"status": "error", "error": str(vexc)},
            is_error=True,
        )
    j = spawned["job"]
    spawn_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    out = {
        "job_id": j["job_id"],
        "parent_job_id": j.get("parent_job_id"),
        "parent_lane": j.get("agy_lane"),
        "status": j["status"],
        "role": j["role"],
        "mode": j.get("mode", "single"),
        "depth": j.get("depth", 0),
        "max_depth": j.get("max_depth", DEFAULT_MAX_DEPTH),
        "card_id": j.get("card_id", j["model"]),
        "backend": j["backend"],
        "topology": j.get("topology"),
        "subagent_model": j.get("subagent_model", "auto"),
        "subagent_effort": j.get("subagent_effort", "auto"),
        "subagent_backend": j.get("subagent_backend", "auto"),
        "gestalt_included": bool(j.get("gestalt_included")),
        "model": j["model"],
        "model_id": j["model_id"],
        "base_url": j["base_url"],
        "effort": j["effort"],
        "read_only": j["read_only"],
        "verify": j["verify"],
        "pid": j["pid"],
        "pgid": j["pgid"],
        "cwd": j["cwd"],
        "started_at": j["started_at"],
        "log_path": j["log_path"],
        "session_path": j["session_path"],
        "spawn_ms": spawn_ms,
        "cloud_quota_cost": "$0 (100% local LAN)" if j["backend"] in ("pi", "omp", "agy-sdk") else f"external/handoff ({j['backend']})",
    }
    summary = (
        f"Spawned `{j['job_id']}` (`status={j['status']}`) | role=`{j['role']}` mode=`{out['mode']}` "
        f"d={out['depth']}/{out['max_depth']} card=`{out['card_id']}` backend=`{j['backend']}` "
        f"model=`{j['model']}` (`{j['model_id']}`) effort=`{j['effort']}` read_only={j['read_only']} pid={j['pid']} ({spawn_ms} ms)"
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structured_content=out,
    )


async def _wait_for_jobs_impl(
    job_ids: Optional[List[str]] = None,
    batch_id: Optional[str] = None,
    timeout_s: int = 120,
    poll_interval_s: float = 1.0,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    t_limit = max(1.0, min(float(timeout_s), 3600.0))
    poll_s = max(0.1, min(float(poll_interval_s), 10.0))
    target_ids = [str(x).strip() for x in (job_ids or []) if str(x).strip()]

    while True:
        snap = await asyncio.to_thread(_reconcile_all_jobs, None, batch_id, True, 200)
        all_jobs_map = {j["job_id"]: j for j in snap["jobs"]}

        # If neither job_ids nor batch_id was specified, track all currently non-terminal jobs
        if not target_ids and not batch_id:
            target_ids = [
                j["job_id"] for j in snap["jobs"] if j.get("status") not in TERMINAL_STATUSES
            ]

        matched: List[Dict[str, Any]] = []
        missing_ids: List[str] = []
        if target_ids:
            for tid in target_ids:
                if tid in all_jobs_map:
                    matched.append(all_jobs_map[tid])
                else:
                    missing_ids.append(tid)
        elif batch_id:
            matched = list(snap["jobs"])

        batch_pending = False
        if batch_id:
            bmeta = (snap.get("batches") or {}).get(batch_id) or {}
            # Wait until every primary job + any spawned verifier job in the batch is terminal
            if not matched and bmeta.get("job_ids"):
                batch_pending = True

        all_terminal = (not batch_pending) and all(
            (j.get("status") in TERMINAL_STATUSES) for j in matched
        )
        # Also ensure if any job has verify=True and spawned a verifier_job_id, that verifier is terminal too
        for j in matched:
            v_jid = j.get("verifier_job_id")
            if v_jid and v_jid in all_jobs_map:
                if all_jobs_map[v_jid].get("status") not in TERMINAL_STATUSES:
                    all_terminal = False

        elapsed = round(time.perf_counter() - t0, 2)
        if all_terminal or elapsed >= t_limit:
            done_n = sum(1 for j in matched if j.get("status") in ("done", "done_empty", "turn_cap"))
            return {
                "timestamp_utc": _utc_now(),
                "timed_out": not all_terminal,
                "all_done": all_terminal,
                "elapsed_s": elapsed,
                "batch_id": batch_id,
                "missing_ids": missing_ids,
                "summary": {
                    "total": len(matched),
                    "done": done_n,
                    "incomplete": sum(1 for j in matched if j.get("status") not in TERMINAL_STATUSES),
                    "failed": sum(1 for j in matched if j.get("status") in ("error", "timeout", "cancelled")),
                },
                "results": [
                    {
                        "job_id": j["job_id"],
                        "batch_id": j.get("batch_id"),
                        "parent_job_id": j.get("parent_job_id"),
                        "role": j.get("role"),
                        "backend": j.get("backend"),
                        "model": j.get("model"),
                        "model_id": j.get("model_id"),
                        "effort": j.get("effort"),
                        "status": j.get("status"),
                        "exit_code": j.get("exit_code"),
                        "elapsed_s": j.get("elapsed_s"),
                        "output_sha16": j.get("output_sha16"),
                        "file_sha16s": j.get("file_sha16s") or {},
                        "session_path": j.get("session_path"),
                        "log_path": j.get("log_path"),
                        "answer": j.get("answer") or "",
                        "error": j.get("error"),
                        "timeout_reason": j.get("timeout_reason"),
                        "partial_progress": j.get("partial_progress"),
                        "verifier_job_id": j.get("verifier_job_id"),
                        "verification": j.get("verification"),
                    }
                    for j in matched
                ],
            }
        await asyncio.sleep(poll_s)


@mcp.tool(
    name="local_subagent_fanout",
    title="Async Batch Local Subagent Fanout",
    description=(
        "Spawn a batch (up to 32 tasks, bounded concurrency P<=24 across 32 Qwen4 + 8 Flash-Next slots) of async local/handoff subagents. "
        "Each task item accepts {task, role?, model?, effort?, backend?, cwd?, files?, read_only?, verify?, session_id?, timeout_s?, parent_job_id?, parent_lane?, topology?, include_gestalt?, custom_api?} "
        "or a plain string prompt. Returns immediately when wait=False (default) or awaits completion when wait=True."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_fanout(
    tasks: List[Any],
    concurrency: int = 4,
    default_model: str = "auto",
    default_effort: str = "auto",
    default_backend: str = "auto",
    verify: bool = False,
    verify_async: bool = False,
    wait: bool = False,
    timeout_s: Optional[int] = None,
    parent_job_id: Optional[str] = None,
    parent_lane: Optional[str] = None,
    topology: str = "",
    include_gestalt: bool = True,
    custom_api: Optional[Dict[str, Any]] = None,
) -> types.CallToolResult:
    if not isinstance(tasks, list) or not tasks:
        err = f"tasks must be a non-empty list of up to {MAX_ASYNC_FANOUT_TASKS} task objects or strings"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )
    if len(tasks) > MAX_ASYNC_FANOUT_TASKS:
        err = f"tasks length {len(tasks)} exceeds maximum of {MAX_ASYNC_FANOUT_TASKS}"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )

    shared_snap = await asyncio.to_thread(_cached_probe, 0.35)
    fleet_b = (shared_snap or {}).get("fleet_budget") or compute_fleet_concurrency_budget(
        (shared_snap or {}).get("engines") or []
    )
    req_conc = int(concurrency)
    if req_conc <= 0:
        req_conc = int(fleet_b.get("recommended_concurrency") or 8)
    conc = max(1, min(req_conc, MAX_ASYNC_FANOUT_CONCURRENCY))
    t0 = time.perf_counter()
    batch_id = f"batch-{uuid.uuid4().hex[:8]}"
    clean_default_pjid = (str(parent_job_id or "").strip() or None)

    # Anti-stampede live reservation map updated after EVERY task placement across all cards!
    running_reservations = compute_in_flight_reservations((_read_jobs_unlocked() or {}).get("jobs") or {})

    created_jobs: List[Dict[str, Any]] = []
    for idx, raw_item in enumerate(tasks):
        if isinstance(raw_item, str):
            item: Dict[str, Any] = {"task": raw_item}
        elif isinstance(raw_item, dict):
            item = raw_item
        else:
            err = f"Task #{idx + 1} must be an object or string"
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"Error: {err}")],
                structured_content={"status": "error", "error": err},
                is_error=True,
            )

        item_to = item.get("timeout_s") if item.get("timeout_s") is not None else timeout_s
        err, task_s, role_norm, backend_norm, work_dir, t_clamped = _validate_spawn_args(
            str(item.get("task") or ""),
            str(item.get("role") or "implementer"),
            str(item.get("backend") or default_backend or "auto"),
            item.get("cwd"),
            int(item_to) if item_to is not None else None,
        )
        if err:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"Error in task #{idx + 1}: {err}")],
                structured_content={"status": "error", "error": f"task #{idx + 1}: {err}"},
                is_error=True,
            )

        ca_err, safe_ca = _sanitize_custom_api_spec(
            backend_norm,
            item.get("custom_api") if isinstance(item.get("custom_api"), dict) else custom_api,
        )
        if ca_err:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"Error in task #{idx + 1}: {ca_err}")],
                structured_content={"status": "error", "error": f"task #{idx + 1}: {ca_err}"},
                is_error=True,
            )

        item_pjid = (str(item.get("parent_job_id") or "").strip() or clean_default_pjid)
        try:
            res = await asyncio.to_thread(
                _spawn_job_record_and_spec,
                task=task_s,
                role=role_norm,
                model=str(item.get("model") or default_model or "auto"),
                effort=str(item.get("effort") or default_effort or "auto"),
                backend=backend_norm,
                cwd=str(work_dir),
                files=item.get("files"),
                read_only=item.get("read_only"),
                verify=bool(item.get("verify", verify)),
                verify_async=bool(item.get("verify_async", verify_async)),
                session_id=item.get("session_id"),
                timeout_s=t_clamped,
                max_turns=(int(item["max_turns"]) if item.get("max_turns") is not None else None),
                batch_id=batch_id,
                parent_job_id=item_pjid,
                parent_lane=item.get("parent_lane") or parent_lane,
                done_check=str(item.get("done_check") or ""),
                max_continuations=int(item.get("max_continuations", 2) or 0),
                initial_status="queued",
                launch_detached=False,
                probe_snapshot=shared_snap,
                topology=str(item.get("topology") or topology or "multi_card_spread"),
                include_gestalt=bool(item.get("include_gestalt", include_gestalt)),
                custom_api=safe_ca,
                mode=str(item.get("mode") or "single"),
                exclude_card_ids=item.get("exclude_card_ids"),
                reserved_by_card=dict(running_reservations),
            )
        except ValueError as vexc:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=f"Error in task #{idx + 1}: {vexc}")],
                structured_content={"status": "error", "error": f"task #{idx + 1}: {vexc}"},
                is_error=True,
            )
        job_obj = res["job"]
        placed_cid = str(job_obj.get("card_id") or "")
        placed_alias = str(job_obj.get("model") or "")
        if placed_cid:
            running_reservations[placed_cid] = running_reservations.get(placed_cid, 0) + 1
        if placed_alias and placed_alias != placed_cid:
            running_reservations[placed_alias] = running_reservations.get(placed_alias, 0) + 1
        created_jobs.append(job_obj)

    job_ids = [j["job_id"] for j in created_jobs]
    batch_cfg = {
        "batch_id": batch_id,
        "concurrency": conc,
        "verify": bool(verify),
        "job_ids": job_ids,
        "status": "running",
        "created_at": _utc_now(),
    }
    _ensure_state_dirs()
    (SPECS_DIR / f"{batch_id}.batch.json").write_text(json.dumps(batch_cfg, indent=2) + "\n", encoding="utf-8")

    def _save_batch(data: Dict[str, Any]) -> None:
        data["batches"][batch_id] = batch_cfg

    _mutate_jobs(_save_batch)

    batch_log = LOGS_DIR / f"{batch_id}.supervisor.log"
    bfh = batch_log.open("ab")
    try:
        sup_proc = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), "--run-batch", batch_id],
            stdin=subprocess.DEVNULL,
            stdout=bfh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    finally:
        bfh.close()
    _SPAWNED_PROCS[sup_proc.pid] = sup_proc

    if not wait:
        spawn_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        payload = {
            "batch_id": batch_id,
            "parent_job_id": clean_default_pjid,
            "status": "running",
            "concurrency": conc,
            "verify": bool(verify),
            "wait": False,
            "job_ids": job_ids,
            "jobs": [
                {
                    "job_id": j["job_id"],
                    "parent_job_id": j.get("parent_job_id"),
                    "role": j["role"],
                    "mode": j.get("mode", "single"),
                    "card_id": j.get("card_id", j["model"]),
                    "backend": j["backend"],
                    "model": j["model"],
                    "effort": j["effort"],
                    "status": j["status"],
                }
                for j in created_jobs
            ],
            "spawn_ms": spawn_ms,
            "cloud_quota_cost": "$0 (100% local LAN)",
        }
        txt = (
            f"Spawned async batch `{batch_id}` ({len(job_ids)} jobs, concurrency={conc}, "
            f"verify={bool(verify)}, {spawn_ms} ms): " + ", ".join(f"`{jid}`" for jid in job_ids)
        )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=txt)],
            structured_content=payload,
        )

    wait_res = await _wait_for_jobs_impl(
        job_ids=job_ids,
        batch_id=batch_id,
        timeout_s=max(10, min(int(timeout_s), 3600)),
        poll_interval_s=0.5,
    )
    wait_res["batch_id"] = batch_id
    wait_res["concurrency"] = conc
    wait_res["verify"] = bool(verify)
    wait_res["wait"] = True
    wait_res["job_ids"] = job_ids
    s = wait_res["summary"]
    lines = [
        f"Batch `{batch_id}` finished: {s['done']}/{s['total']} done, {s['failed']} failed, wall={wait_res['elapsed_s']}s",
        "",
        "| Job ID | Role | Backend | Model | Status | Elapsed | SHA-16 |",
        "| :--- | :--- | :---: | :--- | :---: | ---: | :--- |",
    ]
    for r in wait_res["results"]:
        lines.append(
            f"| `{r['job_id']}` | `{r['role']}` | `{r['backend']}` | `{r['model']}` | "
            f"**{r['status']}** | {r.get('elapsed_s', 0)}s | `{r.get('output_sha16') or '-'}` |"
        )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(lines))],
        structured_content=wait_res,
    )


@mcp.tool(
    name="local_subagent_status",
    title="Local Subagent Status",
    description=(
        "Reconcile live PIDs, elapsed time, output SHA-16, and last 3 non-empty lines for async local "
        "subagent jobs (optionally filtered by job_id or batch_id)."
    ),
    meta=STATUS_UI_META,
)
async def local_subagent_status(
    job_id: Optional[str] = None,
    batch_id: Optional[str] = None,
    include_finished: bool = True,
    limit: int = 25,
) -> types.CallToolResult:
    res = await asyncio.to_thread(_reconcile_all_jobs, job_id, batch_id, bool(include_finished), int(limit))
    c = res["counts"]
    lines = [
        f"Local Subagents ({res['timestamp_utc']}): {c['total']} shown | "
        f"running={c['running']} queued={c['queued']} done={c['done']} "
        f"error={c['error']} cancelled={c['cancelled']} timeout={c['timeout']}",
    ]
    if res["jobs"]:
        lines.extend([
            "",
            "| Job ID | Role | Backend | Model | Effort | Status | Elapsed | SHA-16 | Tail |",
            "| :--- | :--- | :---: | :--- | :---: | :---: | ---: | :--- | :--- |",
        ])
        for j in res["jobs"]:
            tail = " / ".join(j.get("last_lines") or [])[:70].replace("|", "\\|")
            lines.append(
                f"| `{j['job_id']}` | `{j.get('role')}` | `{j.get('backend')}` | `{j.get('model')}` | "
                f"`{j.get('effort')}` | **{j.get('status')}** | {j.get('elapsed_s', 0)}s | "
                f"`{j.get('output_sha16') or '-'}` | {tail or '-'} |"
            )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(lines))],
        structured_content=res,
    )


@mcp.tool(
    name="local_subagent_wait",
    title="Wait for Local Subagents",
    description=(
        "Wait cleanly (up to timeout_s) until specified job_ids or batch_id finish, "
        "returning structured results, exit codes, elapsed_s, and output SHA-16s."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_wait(
    job_ids: Optional[List[str]] = None,
    batch_id: Optional[str] = None,
    timeout_s: int = 120,
    poll_interval_s: float = 1.0,
) -> types.CallToolResult:
    res = await _wait_for_jobs_impl(
        job_ids=job_ids,
        batch_id=batch_id,
        timeout_s=timeout_s,
        poll_interval_s=poll_interval_s,
    )
    s = res["summary"]
    lines = [
        f"Wait {'TIMED OUT' if res['timed_out'] else 'COMPLETE'} ({res['elapsed_s']}s): "
        f"{s['done']}/{s['total']} done, {s['incomplete']} incomplete, {s['failed']} failed",
    ]
    for r in res["results"]:
        prev = (r.get("answer") or r.get("error") or "").replace("\n", " ")[:120]
        lines.append(
            f"- `{r['job_id']}` [{r['status']}] rc={r.get('exit_code')} ({r.get('elapsed_s')}s) "
            f"sha16={r.get('output_sha16') or '-'}: {prev}"
        )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(lines))],
        structured_content=res,
        is_error=bool(res["missing_ids"] and not res["results"]),
    )


@mcp.tool(
    name="local_subagent_result",
    title="Get Local Subagent Result",
    description=(
        "Return full structured result, stdout/stderr tail, exit code, elapsed_s, session_path, "
        "and verified disk SHA-16 of the log/output artifact for a local subagent job."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_result(
    job_id: str,
    max_chars: int = 16000,
) -> types.CallToolResult:
    jid = (job_id or "").strip()
    snap = await asyncio.to_thread(_reconcile_all_jobs, jid, None, True, 1)
    if not snap["jobs"]:
        err = f"Unknown job_id '{jid}'"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"job_id": jid, "status": "not_found", "error": err},
            is_error=True,
        )

    j = snap["jobs"][0]
    cap = max(500, min(int(max_chars), 100_000))
    log_path = Path(str(j.get("log_path") or (LOGS_DIR / f"{jid}.log")))
    log_tail = ""
    if log_path.is_file():
        try:
            raw_log = redact_secrets(log_path.read_text(encoding="utf-8", errors="replace"))
            log_tail = raw_log[-cap:]
        except Exception:
            log_tail = ""
    output_sha16 = _sha16_file(log_path)
    answer = str(j.get("answer") or "")[:cap]

    payload = {
        "job_id": jid,
        "batch_id": j.get("batch_id"),
        "parent_job_id": j.get("parent_job_id"),
        "status": j.get("status"),
        "role": j.get("role"),
        "backend": j.get("backend"),
        "model": j.get("model"),
        "model_id": j.get("model_id"),
        "base_url": j.get("base_url"),
        "effort": j.get("effort"),
        "read_only": j.get("read_only"),
        "cwd": j.get("cwd"),
        "exit_code": j.get("exit_code"),
        "stop_reason": j.get("stop_reason"),
        "elapsed_s": j.get("elapsed_s"),
        "started_at": j.get("started_at"),
        "finished_at": j.get("finished_at"),
        "turns": j.get("turns"),
        "tool_calls": j.get("tool_calls") or [],
        "usage": j.get("usage") or {},
        "session_path": j.get("session_path"),
        "log_path": str(log_path),
        "output_sha16": output_sha16,
        "file_sha16s": j.get("file_sha16s") or {},
        "answer": answer,
        "log_tail": log_tail,
        "error": j.get("error"),
        "timeout_reason": j.get("timeout_reason"),
        "partial_progress": j.get("partial_progress"),
        "verifier_job_id": j.get("verifier_job_id"),
        "verification": j.get("verification"),
    }
    text_lines = [
        f"[{payload['status']}] `{jid}` | role=`{payload['role']}` backend=`{payload['backend']}` "
        f"model=`{payload['model']}` rc={payload['exit_code']} elapsed={payload['elapsed_s']}s "
        f"sha16={payload['output_sha16'] or '-'}",
    ]
    if payload["session_path"]:
        text_lines.append(f"Session: `{payload['session_path']}`")
    if payload["error"]:
        text_lines.append(f"Error: {payload['error']}")
    if answer:
        text_lines.extend(["", answer])
    elif log_tail:
        text_lines.extend(["", log_tail[-2000:]])

    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(text_lines))],
        structured_content=payload,
    )


def _load_agy_sdk_prior_turns(session_path: str) -> List[Dict[str, str]]:
    p = Path(session_path)
    if not p.is_file():
        return []
    turns: List[Dict[str, str]] = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict) and ("user" in obj or "assistant" in obj):
                turns.append({"user": str(obj.get("user") or ""), "assistant": str(obj.get("assistant") or "")})
        except Exception:
            continue
    return turns


@mcp.tool(
    name="local_subagent_send",
    title="Send Follow-up to Local Subagent",
    description=(
        "Send a follow-up turn reusing a prior job's persisted session/context (hits Zeta 6.4M KV prefix cache!) "
        "and returning a linked child job_id immediately (<200ms)."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_send(
    job_id: str,
    message: str,
    timeout_s: int = 600,
) -> types.CallToolResult:
    parent_jid = (job_id or "").strip()
    msg_s = (message or "").strip()
    if not msg_s:
        err = "message must be a non-empty string"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )

    snap = await asyncio.to_thread(_reconcile_all_jobs, parent_jid, None, True, 1)
    if not snap["jobs"]:
        err = f"Unknown parent job_id '{parent_jid}'"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )

    parent = snap["jobs"][0]
    if parent.get("status") not in TERMINAL_STATUSES:
        err = f"Parent job '{parent_jid}' is still {parent.get('status')}; wait or cancel before sending follow-up."
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "error", "error": err},
            is_error=True,
        )

    backend = str(parent.get("backend") or "pi")
    prior_session_path = str(parent.get("session_path") or "")
    prior_turns: Optional[List[Dict[str, str]]] = None
    omp_resume_file: Optional[str] = None
    omp_sess_dir_override: Optional[str] = None
    omp_sess_uuid_override: Optional[str] = None

    if backend == "omp":
        if prior_session_path and Path(prior_session_path).is_file():
            omp_resume_file = prior_session_path
            omp_sess_dir_override = str(Path(prior_session_path).parent)
        else:
            omp_sess_dir_override = parent.get("omp_session_dir")
        omp_sess_uuid_override = parent.get("omp_session_uuid")
    elif backend in ("agy-sdk", "codex", "grok", "claude", "custom-api"):
        prior_turns = _load_agy_sdk_prior_turns(prior_session_path)
        if not prior_turns and parent.get("answer"):
            prior_turns = [{"user": str(parent.get("task_preview") or ""), "assistant": str(parent.get("answer") or "")}]

    spawned = await asyncio.to_thread(
        _spawn_job_record_and_spec,
        task=msg_s,
        role=str(parent.get("role") or "implementer"),
        model=str(parent.get("model") or "auto"),
        effort=str(parent.get("effort") or "auto"),
        backend=backend,
        cwd=str(parent.get("cwd") or Path.cwd().resolve()),
        files=None,
        read_only=bool(parent.get("read_only")),
        verify=False,
        session_id=prior_session_path if prior_session_path else None,
        timeout_s=max(5, min(int(timeout_s), 3600)),
        parent_job_id=parent_jid,
        prior_turns=prior_turns,
        omp_resume_file=omp_resume_file,
        omp_session_dir_override=omp_sess_dir_override,
        omp_session_uuid_override=omp_sess_uuid_override,
        launch_detached=True,
        topology=str(parent.get("topology") or ""),
        include_gestalt=False,
        custom_api=parent.get("custom_api") if isinstance(parent.get("custom_api"), dict) else None,
    )
    child = spawned["job"]
    out = {
        "job_id": child["job_id"],
        "parent_job_id": parent_jid,
        "status": child["status"],
        "role": child["role"],
        "backend": child["backend"],
        "model": child["model"],
        "effort": child["effort"],
        "session_path": child["session_path"],
        "pid": child["pid"],
        "log_path": child["log_path"],
    }
    txt = (
        f"Spawned follow-up `{child['job_id']}` (parent=`{parent_jid}`, backend=`{child['backend']}`, "
        f"model=`{child['model']}`, session=`{child['session_path']}`)"
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=out,
    )


@mcp.tool(
    name="local_subagent_cancel",
    title="Cancel Local Subagent",
    description=(
        "Cleanly terminate a running/queued local subagent process group (SIGTERM -> SIGKILL fallback) "
        "and mark status='cancelled'. With cascade=True (default), also cancels all running/queued descendant children."
    ),
    meta=APP_CALLABLE_META,
)
async def local_subagent_cancel(job_id: str, cascade: bool = True) -> types.CallToolResult:
    jid = (job_id or "").strip()
    snap = await asyncio.to_thread(_reconcile_all_jobs, None, None, True, 500)
    jobs_by_id = {str(x["job_id"]): x for x in (snap.get("jobs") or []) if isinstance(x, dict)}
    if jid not in jobs_by_id:
        err = f"Unknown job_id '{jid}'"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"job_id": jid, "status": "not_found", "error": err},
            is_error=True,
        )

    target_ids = collect_subtree_job_ids(jobs_by_id, jid) if cascade else [jid]
    j = jobs_by_id[jid]
    active_targets = [tid for tid in target_ids if (jobs_by_id.get(tid) or {}).get("status") not in TERMINAL_STATUSES]

    if not active_targets:
        out = {
            "job_id": jid,
            "status": j["status"],
            "already_finished": True,
            "cancelled_ids": [],
            "elapsed_s": j.get("elapsed_s"),
        }
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Job `{jid}` already finished with status `{j['status']}`.")],
            structured_content=out,
        )

    _ensure_state_dirs()
    now_iso = _utc_now()
    for tid in active_targets:
        (SPECS_DIR / f"{tid}.cancelled").write_text(now_iso + "\n", encoding="utf-8")

    def _mark_cancelled(data: Dict[str, Any]) -> None:
        for tid in active_targets:
            cur = (data.get("jobs") or {}).get(tid)
            if cur is not None and cur.get("status") not in TERMINAL_STATUSES:
                cur["status"] = "cancelled"
                cur["finished_at"] = now_iso
                if cur.get("started_epoch"):
                    cur["elapsed_s"] = round(max(0.0, time.time() - float(cur["started_epoch"])), 2)
                cur["error"] = (
                    "cancelled by local_subagent_cancel"
                    if tid == jid
                    else f"cascade-cancelled from parent `{jid}`"
                )

    _mutate_jobs(_mark_cancelled)
    for tid in active_targets:
        tj = jobs_by_id.get(tid) or {}
        await asyncio.to_thread(_kill_pid_or_pgid, tj.get("pid"), tj.get("pgid"), 1.5)

    out = {
        "job_id": jid,
        "status": "cancelled",
        "already_finished": False,
        "cascade": bool(cascade),
        "cancelled_ids": active_targets,
        "pid": j.get("pid"),
        "pgid": j.get("pgid"),
    }
    return types.CallToolResult(
        content=[
            types.TextContent(
                type="text",
                text=f"Cancelled `{jid}` ({len(active_targets)} job(s): {', '.join(f'`{x}`' for x in active_targets)}).",
            )
        ],
        structured_content=out,
    )


@mcp.tool(
    name="local_swarm_orchestrate",
    title="Launch Multi-Wave Multi-Card Local Orchestrator",
    description=(
        "Launch a persistent autonomous orchestrator (`mode='orchestrate'`, $0 cloud quota) that decomposes a complex "
        "objective into focused execution subagents spread across all healthy GPU cards, reacts to child results across "
        "multiple waves, runs cross-card independent verification, and keeps going until verified completion."
    ),
    meta=APP_CALLABLE_META,
)
async def local_swarm_orchestrate(
    objective: str,
    cwd: Optional[str] = None,
    topology: str = "cooperative_dual",
    model: str = "auto",
    effort: str = "auto",
    backend: str = "pi",
    subagent_model: str = "auto",
    subagent_effort: str = "auto",
    subagent_backend: str = "auto",
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_children: int = DEFAULT_MAX_CHILDREN,
    max_waves: int = DEFAULT_MAX_WAVES,
    verify: bool = True,
    done_check: str = "",
    timeout_s: int = 900,
    wait: bool = False,
    parent_lane: Optional[str] = None,
    files: Optional[List[str]] = None,
    include_gestalt: bool = True,
) -> types.CallToolResult:
    spawn_res = await local_subagent_spawn(
        task=objective,
        role="orchestrator",
        mode="orchestrate",
        model=model,
        effort=effort,
        backend=backend,
        subagent_model=subagent_model,
        subagent_effort=subagent_effort,
        subagent_backend=subagent_backend,
        cwd=cwd,
        files=files,
        read_only=False,
        verify=bool(verify),
        timeout_s=timeout_s,
        parent_lane=parent_lane,
        done_check=done_check,
        max_continuations=max(2, min(int(max_waves), 8)),
        max_depth=max_depth,
        max_children=max_children,
        max_waves=max_waves,
        topology=topology,
        include_gestalt=bool(include_gestalt),
    )
    if spawn_res.is_error or not wait:
        return spawn_res

    jid = str((spawn_res.structured_content or {}).get("job_id") or "")
    wait_res = await _wait_for_jobs_impl(
        job_ids=[jid],
        timeout_s=max(30, min(int(timeout_s), 3600)),
        poll_interval_s=1.0,
    )
    snap = await asyncio.to_thread(_reconcile_all_jobs, None, None, True, 300)
    jobs_by_id = {str(x["job_id"]): x for x in (snap.get("jobs") or []) if isinstance(x, dict)}
    tree = build_job_tree(jobs_by_id, root_job_id=jid)
    wait_res["tree"] = tree
    tree_md = format_job_tree_markdown(tree)
    final_ans = ((wait_res.get("results") or [{}])[0]).get("answer") or ""
    txt = f"{tree_md}\n\n{final_ans[:8000]}"
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=wait_res,
    )


@mcp.tool(
    name="local_swarm_midthink",
    title="Launch Mid-Think Streaming Fork & Cross-Card Verifier",
    description=(
        "Launch a Mid-Think Fork session (`mode='midthink'`, $0 cloud quota) that streams primary reasoning "
        "over SSE and concurrently executes `<fork type='python|sympy|bash|lean4|verify|subagent|fanout'>` calls on the OTHER healthy "
        "local GPU card while the primary model keeps thinking, preserving 99%+ SGLang KV prefix cache across `<join/>` rounds."
    ),
    meta=APP_CALLABLE_META,
)
async def local_swarm_midthink(
    task: str,
    model: str = "flash-next",
    effort: str = "low",
    cross_model: str = "auto",
    max_rounds: int = 5,
    allow_python: bool = True,
    allow_bash: bool = True,
    allow_lean4: bool = False,
    cwd: Optional[str] = None,
    parent_lane: Optional[str] = None,
    wait: bool = False,
    timeout_s: int = 600,
) -> types.CallToolResult:
    spawn_res = await local_subagent_spawn(
        task=task,
        role="orchestrator",
        mode="midthink",
        model=model,
        effort=effort,
        backend="pi",
        cwd=cwd,
        read_only=False,
        verify=False,
        timeout_s=timeout_s,
        parent_lane=parent_lane,
        cross_model=cross_model,
        max_rounds=max_rounds,
        allow_python=allow_python,
        allow_bash=allow_bash,
        allow_lean4=allow_lean4,
    )
    if spawn_res.is_error or not wait:
        return spawn_res
    jid = str((spawn_res.structured_content or {}).get("job_id") or "")
    wait_res = await _wait_for_jobs_impl(
        job_ids=[jid],
        timeout_s=max(30, min(int(timeout_s), 3600)),
        poll_interval_s=1.0,
    )
    final_ans = ((wait_res.get("results") or [{}])[0]).get("answer") or ""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=f"Mid-Think Fork `{jid}` finished.\n\n{final_ans[:8000]}")],
        structured_content=wait_res,
    )


@mcp.tool(
    name="local_swarm_hyperthink",
    title="Launch 3-Tier Parallel Hyper-Think Swarm + Cross-Card Critic",
    description=(
        "Launch Hyper-Think v2 (`mode='hyperthink'`, $0 cloud quota): K prefix-shared parallel fast "
        "branches armed with live mid-`<think>` Python/SymPy/Bash/Lean4 deterministic oracles, "
        "followed by oracle-weighted consensus or escalation to a cross-card adversarial critic."
    ),
    meta=APP_CALLABLE_META,
)
async def local_swarm_hyperthink(
    task: str,
    k_branches: int = 4,
    swarm_model: str = "qwen4",
    swarm_effort: str = "low",
    critic_model: str = "flash-next",
    critic_effort: str = "medium",
    max_rounds: int = 4,
    allow_python: bool = True,
    allow_bash: bool = True,
    allow_lean4: bool = False,
    force_critic: bool = False,
    cwd: Optional[str] = None,
    parent_lane: Optional[str] = None,
    wait: bool = False,
    timeout_s: int = 600,
) -> types.CallToolResult:
    spawn_res = await local_subagent_spawn(
        task=task,
        role="orchestrator",
        mode="hyperthink",
        model=swarm_model,
        effort=swarm_effort,
        backend="pi",
        cwd=cwd,
        read_only=False,
        verify=False,
        timeout_s=timeout_s,
        parent_lane=parent_lane,
        cross_model=critic_model,
        max_rounds=max_rounds,
        allow_python=allow_python,
        allow_bash=allow_bash,
        allow_lean4=allow_lean4,
        k_branches=k_branches,
        critic_effort=critic_effort,
        force_critic=force_critic,
    )
    if spawn_res.is_error or not wait:
        return spawn_res
    jid = str((spawn_res.structured_content or {}).get("job_id") or "")
    wait_res = await _wait_for_jobs_impl(
        job_ids=[jid],
        timeout_s=max(30, min(int(timeout_s), 3600)),
        poll_interval_s=1.0,
    )
    final_ans = ((wait_res.get("results") or [{}])[0]).get("answer") or ""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=f"Hyper-Think v2 `{jid}` finished.\n\n{final_ans[:8000]}")],
        structured_content=wait_res,
    )


@mcp.tool(
    name="local_subagent_tree",
    title="Inspect Multi-Card Subagent Execution Tree",
    description=(
        "Inspect the live recursive parent->child->grandchild execution tree across GPU cards "
        "(optionally rooted at job_id), showing mode, depth, card placement, status, and done_check."
    ),
    meta=STATUS_UI_META,
)
async def local_subagent_tree(
    job_id: Optional[str] = None,
    limit: int = 25,
) -> types.CallToolResult:
    snap = await asyncio.to_thread(_reconcile_all_jobs, None, None, True, 300)
    jobs_by_id = {str(x["job_id"]): x for x in (snap.get("jobs") or []) if isinstance(x, dict)}
    root_id = (job_id or "").strip() or None
    tree = build_job_tree(jobs_by_id, root_job_id=root_id, limit=limit)
    if root_id and tree["total_nodes"] == 0:
        err = f"Unknown job_id '{root_id}'"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"Error: {err}")],
            structured_content={"status": "not_found", "error": err},
            is_error=True,
        )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=format_job_tree_markdown(tree))],
        structured_content=tree,
    )


# ---------------------------------------------------------------------------
# App-Only Interactive AGY-Clone Workspace Tools (`visibility: ["app"]`)
# ---------------------------------------------------------------------------

_LOCAL_SWARM_UI_MOD: Any = None
_LOCAL_SWARM_UI_MOD_MTIME: float = 0.0
_SAFE_THREAD_ID_RE = re.compile(r"^[A-Za-z0-9._:@-]{1,180}$")
_VALID_THREAD_SOURCES = {"mcp", "omp", "pi", "tmux", "agy", "claude", "codex", "gemini"}


def _http_get_json_local(url: str, timeout: float = 2.5) -> Tuple[int, Optional[Dict[str, Any]], Optional[str]]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "local-llm-swarm-mcp/3.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            return code, data if isinstance(data, dict) else {"data": data}, None
    except urllib.error.HTTPError as he:
        try:
            body = he.read().decode("utf-8", errors="replace")
            data = json.loads(body) if body.strip().startswith("{") else {"error": body}
        except Exception:
            data = {"error": str(he)}
        return int(he.code), data, str(he)
    except Exception as exc:
        return 0, None, f"{type(exc).__name__}: {exc}"


def _load_local_swarm_ui_mod() -> Any:
    global _LOCAL_SWARM_UI_MOD, _LOCAL_SWARM_UI_MOD_MTIME
    candidates = [
        Path("~/.local/bin/local-swarm-ui").expanduser(),
        Path(__file__).resolve().parent.parent / "viewer-server" / "local-swarm-ui",
    ]
    ui_script = next((p for p in candidates if p.is_file()), None)
    if ui_script is None:
        return None
    try:
        cur_mtime = float(ui_script.stat().st_mtime)
    except OSError:
        cur_mtime = 0.0
    if _LOCAL_SWARM_UI_MOD is not None and _LOCAL_SWARM_UI_MOD_MTIME == cur_mtime:
        return _LOCAL_SWARM_UI_MOD
    loader = importlib.machinery.SourceFileLoader("local_swarm_ui_fallback", str(ui_script))
    spec = importlib.util.spec_from_loader("local_swarm_ui_fallback", loader)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _LOCAL_SWARM_UI_MOD = mod
    _LOCAL_SWARM_UI_MOD_MTIME = cur_mtime
    return mod


def _is_smoke_job_or_thread(row: Dict[str, Any]) -> bool:
    if row.get("is_smoke_test"):
        return True
    blob = " ".join(
        str(row.get(k) or "")
        for k in ("title", "prompt_preview", "task_preview", "id", "job_id")
    )
    return bool(_SMOKE_TEST_RE.search(blob))


def _mcp_job_to_thread_row(j: Dict[str, Any]) -> Dict[str, Any]:
    jid = str(j.get("job_id") or "")
    role = str(j.get("role") or "implementer")
    backend = str(j.get("backend") or "pi")
    preview = str(j.get("task_preview") or "").strip()
    title = f"{jid} · {role} ({backend})"
    if preview:
        short_prev = preview[:52] + ("…" if len(preview) > 52 else "")
        title = f"{short_prev} · {role}"
    agy_lane = j.get("agy_lane") or j.get("parent_conv_id")
    cwd_s = str(j.get("cwd") or "")
    proj = Path(cwd_s).name if cwd_s else ""
    t_epoch = float(j.get("started_epoch") or time.time())
    u = j.get("usage") if isinstance(j.get("usage"), dict) else {}
    out_tok = int(u.get("output") or u.get("output_tokens") or u.get("completion_tokens") or 0) + int(u.get("reasoning") or u.get("reasoning_tokens") or 0)
    if out_tok <= 0 and j.get("answer"):
        out_tok = max(1, len(str(j["answer"])) // 4)
    el_s = j.get("elapsed_s")
    tok_s = round(out_tok / float(el_s), 1) if (out_tok > 0 and isinstance(el_s, (int, float)) and el_s > 0.15) else None
    return {
        "id": jid,
        "source": "mcp",
        "title": redact_secrets(title),
        "status": str(j.get("status") or "running"),
        "pid_alive": bool(j.get("alive")),
        "role": role,
        "backend": backend,
        "model": str(j.get("model_id") or j.get("model") or "auto"),
        "model_alias": str(j.get("model") or "auto"),
        "effort": str(j.get("effort") or "auto"),
        "tok_s": tok_s,
        "batch_id": j.get("batch_id"),
        "parent_job_id": j.get("parent_job_id"),
        "elapsed_s": j.get("elapsed_s") or 0.0,
        "exit_code": j.get("exit_code"),
        "output_sha16": j.get("output_sha16"),
        "turn_count": int(j.get("turns") or (1 if j.get("answer") else 0)),
        "tool_calls_count": len(j.get("tool_calls") or []),
        "prompt_preview": redact_secrets(preview),
        "cwd": cwd_s,
        "project_slug": proj,
        "tmux_session": None,
        "tmux_pane": None,
        "tmux_attach": None,
        "agy_conv_id": j.get("parent_conv_id") or agy_lane,
        "agy_conv_title": None,
        "agy_lane_id": agy_lane,
        "agy_lane_title": None,
        "is_smoke_test": _is_smoke_job_or_thread(j),
        "artifacts": [],
        "mtime": t_epoch,
        "updated_utc": str(j.get("finished_at") or j.get("started_at") or _utc_now()),
        "session_file": j.get("session_path"),
        "log_file": j.get("log_path"),
    }


def _collect_child_jobs_for_thread(
    thread_id: str,
    jobs_snap: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    snap = jobs_snap or _reconcile_all_jobs(limit=200)
    children: List[Dict[str, Any]] = []
    for j in snap.get("jobs") or []:
        jid = str(j.get("job_id") or "")
        if not jid or jid == thread_id:
            continue
        pjid = str(j.get("parent_job_id") or "")
        plane = str(j.get("agy_lane") or "")
        pconv = str(j.get("parent_conv_id") or "")
        if thread_id in (pjid, plane, pconv):
            ans_prev = redact_secrets(str(j.get("answer") or j.get("error") or "")).replace("\n", " ").strip()
            if not ans_prev and j.get("last_lines"):
                ans_prev = " / ".join(j.get("last_lines") or [])
            children.append({
                "job_id": jid,
                "parent_job_id": j.get("parent_job_id"),
                "agy_lane_id": j.get("agy_lane") or j.get("parent_conv_id"),
                "batch_id": j.get("batch_id"),
                "role": j.get("role") or "implementer",
                "backend": j.get("backend") or "pi",
                "model": j.get("model") or "auto",
                "model_id": j.get("model_id") or "",
                "effort": j.get("effort") or "auto",
                "status": j.get("status") or "unknown",
                "alive": bool(j.get("alive")),
                "elapsed_s": j.get("elapsed_s") or 0.0,
                "task_preview": redact_secrets(str(j.get("task_preview") or ""))[:140],
                "summary": ans_prev[:160],
                "output_sha16": j.get("output_sha16"),
            })
    return children


def _synthesize_mcp_detail_from_disk(job: Dict[str, Any], max_messages: int = 160) -> Dict[str, Any]:
    jid = str(job.get("job_id") or "")
    t_row = _mcp_job_to_thread_row(job)
    messages: List[Dict[str, Any]] = []
    spec_p = SPECS_DIR / f"{jid}.json"
    raw_task = str(job.get("task_preview") or "")
    if spec_p.is_file():
        try:
            sp = json.loads(spec_p.read_text(encoding="utf-8"))
            raw_task = str(sp.get("raw_task") or sp.get("prompt") or raw_task)
        except Exception:
            pass
    if raw_task:
        messages.append({
            "index": 1,
            "role": "user",
            "ts": str(job.get("started_at") or _utc_now()),
            "title": "Prompt",
            "text": redact_secrets(raw_task),
        })

    sess_p = Path(str(job.get("session_path") or ""))
    if sess_p.is_file():
        try:
            idx = len(messages) + 1
            for ln in sess_p.read_text(encoding="utf-8", errors="replace").splitlines()[-max_messages:]:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    ev = json.loads(ln)
                except Exception:
                    continue
                if not isinstance(ev, dict):
                    continue
                # Handle pi JSONL message events or agy-sdk turn records
                if ev.get("type") == "message" and isinstance(ev.get("message"), dict):
                    msg = ev["message"]
                    role = str(msg.get("role") or "assistant")
                    parts = msg.get("content")
                    txt_bits: List[str] = []
                    think_bits: List[str] = []
                    tcalls: List[str] = []
                    if isinstance(parts, list):
                        for p in parts:
                            if not isinstance(p, dict):
                                continue
                            ptype = p.get("type")
                            if ptype == "text" and p.get("text"):
                                txt_bits.append(str(p["text"]))
                            elif ptype == "thinking" and p.get("thinking"):
                                think_bits.append(str(p["thinking"]))
                            elif ptype == "toolCall":
                                tcalls.append(str(p.get("name") or "tool"))
                    elif isinstance(parts, str):
                        txt_bits.append(parts)
                    if think_bits:
                        th = redact_secrets("\n".join(think_bits))
                        messages.append({"index": idx, "role": "thinking", "ts": str(ev.get("timestamp") or ""), "title": "Thinking", "text": th, "chars": len(th)})
                        idx += 1
                    if tcalls:
                        messages.append({
                            "index": idx,
                            "role": "tool",
                            "is_tool_batch": True,
                            "tool_count": len(tcalls),
                            "tool_summary": ", ".join(tcalls[:6]),
                            "tool_calls": [{"name": n, "args": ""} for n in tcalls],
                            "tool_outputs": [],
                            "ts": str(ev.get("timestamp") or ""),
                            "title": f"{len(tcalls)} tool call(s)",
                            "text": ", ".join(tcalls),
                        })
                        idx += 1
                    if txt_bits and role != "user":
                        messages.append({
                            "index": idx,
                            "role": role if role in ("assistant", "system") else "assistant",
                            "ts": str(ev.get("timestamp") or ""),
                            "title": "Assistant" if role == "assistant" else role.title(),
                            "text": redact_secrets("\n".join(txt_bits)),
                        })
                        idx += 1
                elif "assistant" in ev and ev.get("assistant"):
                    messages.append({
                        "index": idx,
                        "role": "assistant",
                        "ts": str(ev.get("timestamp_utc") or ""),
                        "title": "Assistant",
                        "text": redact_secrets(str(ev["assistant"])),
                    })
                    idx += 1
        except Exception:
            pass

    if len(messages) <= 1 and job.get("answer"):
        messages.append({
            "index": len(messages) + 1,
            "role": "assistant",
            "ts": str(job.get("finished_at") or _utc_now()),
            "title": "Assistant",
            "text": redact_secrets(str(job.get("answer") or "")),
            "stop_reason": job.get("stop_reason"),
        })

    log_p = Path(str(job.get("log_path") or (LOGS_DIR / f"{jid}.log")))
    raw_tail = ""
    if log_p.is_file():
        try:
            raw_tail = redact_secrets(log_p.read_text(encoding="utf-8", errors="replace")[-16384:])
        except Exception:
            pass

    return {
        "ok": True,
        "source": "mcp",
        "id": jid,
        "thread": t_row,
        "messages": messages[-max_messages:],
        "raw_log_tail": raw_tail,
        "meta": {"synthesized_from_disk": True, "output_sha16": job.get("output_sha16")},
        "updated_utc": _utc_now(),
    }


def _fetch_threads_sync(source: str, limit: int, include_tests: bool) -> Dict[str, Any]:
    src = (source or "all").strip().lower()
    if src != "all" and src not in _VALID_THREAD_SOURCES:
        src = "all"
    lim = max(1, min(int(limit or 120), 400))
    fetch_lim = max(lim, 200)

    qs = urllib.parse.urlencode({"source": src, "limit": fetch_lim})
    code, payload, err = _http_get_json_local(f"{LOCAL_SWARM_UI_BASE}/api/threads?{qs}", timeout=10.0)
    if code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("threads"), list):
        mod = _load_local_swarm_ui_mod()
        if mod is not None and hasattr(mod, "collect_threads"):
            payload = mod.collect_threads(source=src, limit=fetch_lim)
        else:
            payload = {"ok": False, "error": err or "local-swarm-ui unavailable", "threads": [], "counts": {}}

    threads: List[Dict[str, Any]] = list(payload.get("threads") or [])
    jobs_snap = _reconcile_all_jobs(limit=200)

    # Merge live/recent MCP jobs so newly spawned chats or child subagents appear immediately
    by_key = {(str(t.get("source") or ""), str(t.get("id") or "")): idx for idx, t in enumerate(threads)}
    child_counts: Dict[str, int] = {}
    active_child_counts: Dict[str, int] = {}
    for j in jobs_snap.get("jobs") or []:
        pjid = str(j.get("parent_job_id") or "").strip()
        plane = str(j.get("agy_lane") or j.get("parent_conv_id") or "").strip()
        is_active = str(j.get("status") or "") in ("running", "queued", "active")
        for pid_key in {p for p in (pjid, plane) if p}:
            child_counts[pid_key] = child_counts.get(pid_key, 0) + 1
            if is_active:
                active_child_counts[pid_key] = active_child_counts.get(pid_key, 0) + 1

        if src in ("all", "mcp"):
            jid = str(j.get("job_id") or "")
            k = ("mcp", jid)
            fresh_row = _mcp_job_to_thread_row(j)
            if k in by_key:
                cur = threads[by_key[k]]
                cur["status"] = fresh_row["status"]
                cur["pid_alive"] = fresh_row["pid_alive"]
                cur["elapsed_s"] = fresh_row["elapsed_s"]
                cur["parent_job_id"] = cur.get("parent_job_id") or fresh_row.get("parent_job_id")
                cur["agy_lane_id"] = cur.get("agy_lane_id") or fresh_row.get("agy_lane_id")
                cur["output_sha16"] = fresh_row.get("output_sha16") or cur.get("output_sha16")
            else:
                by_key[k] = len(threads)
                threads.append(fresh_row)

    # Fetch AGY lanes cleanly (even when filtered to a non-agy source) so tree sidebar works
    agy_source_threads = [t for t in threads if t.get("source") == "agy"]
    if src != "all" and src != "agy" and not agy_source_threads:
        agy_code, agy_payload, _ = _http_get_json_local(f"{LOCAL_SWARM_UI_BASE}/api/threads?source=agy&limit=40", timeout=6.0)
        if agy_code == 200 and isinstance(agy_payload, dict):
            agy_source_threads = list(agy_payload.get("threads") or [])

    # Also count non-MCP children (e.g. omp/pi threads linked to agy_lane_id or parent_job_id)
    for t in threads:
        tid = str(t.get("id") or "")
        t_is_active = str(t.get("status") or "") in ("running", "queued", "active")
        if t.get("source") != "mcp":
            for parent_ref in {str(t.get("parent_job_id") or ""), str(t.get("agy_lane_id") or "")}:
                if parent_ref and parent_ref != tid:
                    child_counts[parent_ref] = child_counts.get(parent_ref, 0) + 1
                    if t_is_active:
                        active_child_counts[parent_ref] = active_child_counts.get(parent_ref, 0) + 1

    filtered: List[Dict[str, Any]] = []
    for t in threads:
        tid = str(t.get("id") or "")
        is_act = str(t.get("status") or "") in ("running", "queued", "active")
        if not include_tests and not is_act and _is_smoke_job_or_thread(t):
            continue
        t["child_count"] = child_counts.get(tid, 0)
        t["active_child_count"] = active_child_counts.get(tid, 0)
        filtered.append(t)

    filtered.sort(key=lambda x: (1 if str(x.get("status") or "") in ("running", "queued", "active") else 0, float(x.get("mtime") or 0.0)), reverse=True)
    filtered = filtered[:lim]

    agy_lanes: List[Dict[str, Any]] = []
    seen_lanes = set()
    for a in agy_source_threads:
        aid = str(a.get("id") or "")
        if not aid or aid in seen_lanes:
            continue
        seen_lanes.add(aid)
        agy_lanes.append({
            "id": aid,
            "title": str(a.get("title") or aid[:12]),
            "agent_label": str(a.get("agent_label") or f"Coordinator · {a.get('title') or aid[:12]}"),
            "model": str(a.get("model") or "agy-app"),
            "status": str(a.get("status") or "idle"),
            "turn_count": int(a.get("turn_count") or 0),
            "child_count": child_counts.get(aid, 0),
            "active_child_count": active_child_counts.get(aid, 0),
            "swarm_board_count": int(a.get("swarm_board_count") or 0),
            "swarm_last_ts": a.get("swarm_last_ts"),
            "agy_subagents_total": int(a.get("agy_subagents_total") or 0),
            "agy_subagents_active": int(a.get("agy_subagents_active") or 0),
            "agy_subagents": list(a.get("agy_subagents") or [])[:12],
            "mtime": float(a.get("mtime") or 0.0),
            "updated_utc": str(a.get("updated_utc") or ""),
        })

    counts: Dict[str, int] = {"mcp": 0, "omp": 0, "pi": 0, "tmux": 0, "agy": 0, "claude": 0, "codex": 0, "gemini": 0}
    for t in filtered:
        s_k = str(t.get("source") or "")
        if s_k in counts:
            counts[s_k] += 1
    if isinstance(payload.get("counts"), dict) and src == "all":
        for k, v in payload["counts"].items():
            if k in counts and isinstance(v, int):
                counts[k] = max(counts[k], v)

    return {
        "ok": True,
        "source": src,
        "limit": lim,
        "include_tests": bool(include_tests),
        "total": len(filtered),
        "counts": counts,
        "agy_lanes": agy_lanes,
        "threads": filtered,
        "updated_utc": str(payload.get("updated_utc") or _utc_now()),
    }


def _fetch_thread_detail_sync(source: str, thread_id: str, limit: int) -> Dict[str, Any]:
    src = (source or "").strip().lower()
    tid = (thread_id or "").strip()
    if src not in _VALID_THREAD_SOURCES or not _SAFE_THREAD_ID_RE.match(tid) or ".." in tid:
        return {"ok": False, "error": f"Invalid source/thread_id: {src}/{tid}", "messages": [], "child_jobs": []}

    lim = max(10, min(int(limit or 160), 500))
    url = f"{LOCAL_SWARM_UI_BASE}/api/threads/{urllib.parse.quote(src, safe='')}/{urllib.parse.quote(tid, safe='')}?limit={lim}"
    code, payload, err = _http_get_json_local(url, timeout=12.0)
    if code != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        mod = _load_local_swarm_ui_mod()
        if mod is not None and hasattr(mod, "collect_thread_detail"):
            mcode, mpay = mod.collect_thread_detail(src, tid, max_messages=lim)
            if mcode == 200 and isinstance(mpay, dict):
                code, payload = mcode, mpay

    jobs_snap = _reconcile_all_jobs(limit=200)
    live_job = next((j for j in (jobs_snap.get("jobs") or []) if j.get("job_id") == tid), None)

    if (code != 200 or not isinstance(payload, dict) or not payload.get("ok")) and src == "mcp" and live_job:
        payload = _synthesize_mcp_detail_from_disk(live_job, max_messages=lim)
        code = 200

    if not isinstance(payload, dict) or not payload.get("ok"):
        return {
            "ok": False,
            "source": src,
            "id": tid,
            "error": (payload or {}).get("error") if isinstance(payload, dict) else (err or "Thread not found"),
            "thread": None,
            "messages": [],
            "raw_log_tail": "",
            "meta": {},
            "child_jobs": _collect_child_jobs_for_thread(tid, jobs_snap),
            "updated_utc": _utc_now(),
        }

    # Enrich live MCP thread metadata from freshly reconciled jobs.json
    th = dict(payload.get("thread") or {})
    if src == "mcp" and live_job:
        th["status"] = live_job.get("status") or th.get("status")
        th["pid_alive"] = bool(live_job.get("alive"))
        th["elapsed_s"] = live_job.get("elapsed_s") if live_job.get("elapsed_s") is not None else th.get("elapsed_s")
        th["parent_job_id"] = th.get("parent_job_id") or live_job.get("parent_job_id")
        th["agy_lane_id"] = th.get("agy_lane_id") or live_job.get("agy_lane") or live_job.get("parent_conv_id")
        th["output_sha16"] = live_job.get("output_sha16") or th.get("output_sha16")
        th["agent_label"] = th.get("agent_label") or f"{live_job.get('role') or 'worker'} · {live_job.get('backend') or 'pi'}"
        has_final_asst = any(
            m.get("role") == "assistant"
            and not (isinstance(m.get("tool_calls"), list) and len(m["tool_calls"]) > 0)
            and str(m.get("text") or "").strip()
            for m in (payload.get("messages") or [])
        )
        if live_job.get("answer") and not has_final_asst:
            msgs = list(payload.get("messages") or [])
            msgs.append({
                "index": len(msgs) + 1,
                "role": "assistant",
                "ts": str(live_job.get("finished_at") or _utc_now()),
                "title": "Assistant",
                "agent_label": th["agent_label"],
                "model": str(th.get("model") or ""),
                "text": redact_secrets(str(live_job["answer"])),
                "tool_calls": [],
            })
            payload["messages"] = msgs

    child_jobs = _collect_child_jobs_for_thread(tid, jobs_snap)

    # Merge live jobs.json into local_workers (so AGY detail shows fresh statuses, parent_job_id & outputs)
    local_workers: List[Dict[str, Any]] = [dict(w) for w in (payload.get("local_workers") or [])]
    if src == "agy":
        lw_by_key = {(str(w.get("source") or ""), str(w.get("id") or "")): idx for idx, w in enumerate(local_workers)}
        known_lane_jids = {str(w.get("id") or "") for w in local_workers if w.get("source") == "mcp"}
        for j in jobs_snap.get("jobs") or []:
            jid = str(j.get("job_id") or "")
            if not jid:
                continue
            j_lane = str(j.get("agy_lane") or j.get("parent_conv_id") or "").strip()
            j_pjid = str(j.get("parent_job_id") or "").strip()
            belongs = (j_lane == tid) or (j_pjid and j_pjid in known_lane_jids)
            if not belongs:
                continue
            if _is_smoke_job_or_thread(j) and str(j.get("status") or "") not in ("running", "queued", "active"):
                continue
            known_lane_jids.add(jid)
            latest_out = redact_secrets(str(j.get("answer") or j.get("error") or "")).strip()[:1600]
            if not latest_out and j.get("last_lines"):
                latest_out = redact_secrets(" / ".join(j.get("last_lines") or [])).strip()[:1600]
            is_j_run = str(j.get("status") or "").lower() in ("running", "queued", "active")
            j_ls = None
            if is_j_run and j.get("log_path"):
                try:
                    parsed_wls = parse_live_stream_log(j.get("log_path"), started_epoch=j.get("started_epoch"))
                    parsed_wls["is_streaming"] = True
                    j_ls = parsed_wls
                    if not latest_out:
                        if parsed_wls.get("text"):
                            latest_out = str(parsed_wls["text"])[:1600]
                        elif parsed_wls.get("thinking"):
                            latest_out = f"[Thinking] {str(parsed_wls['thinking'])[-600:]}"
                        elif parsed_wls.get("active_tool"):
                            latest_out = f"[Tool] {parsed_wls['active_tool']}"
                except Exception:
                    j_ls = None
            k = ("mcp", jid)
            if k in lw_by_key:
                cur = local_workers[lw_by_key[k]]
                cur["status"] = str(j.get("status") or cur.get("status") or "running")
                cur["parent_job_id"] = cur.get("parent_job_id") or j.get("parent_job_id")
                cur["model"] = str(j.get("model_id") or j.get("model") or cur.get("model") or "")
                cur["effort"] = str(j.get("effort") or cur.get("effort") or "")
                if j_ls is not None:
                    cur["live_stream"] = j_ls
                    if j_ls.get("live_tok_s") is not None:
                        cur["tok_s"] = j_ls["live_tok_s"]
                if latest_out:
                    cur["latest_output"] = latest_out
                if j.get("finished_at") or j.get("started_at"):
                    cur["updated_utc"] = str(j.get("finished_at") or j.get("started_at"))
            else:
                row = _mcp_job_to_thread_row(j)
                lw_by_key[k] = len(local_workers)
                local_workers.append({
                    "id": jid,
                    "source": "mcp",
                    "title": row["title"],
                    "status": row["status"],
                    "role": row["role"],
                    "backend": row["backend"],
                    "model": row["model"],
                    "effort": row["effort"],
                    "tok_s": (j_ls.get("live_tok_s") if isinstance(j_ls, dict) else None) or row.get("tok_s"),
                    "tmux_session": None,
                    "parent_job_id": row.get("parent_job_id"),
                    "mtime": float(row.get("mtime") or time.time()),
                    "updated_utc": row["updated_utc"],
                    "latest_output": latest_out or str(row.get("prompt_preview") or ""),
                    "live_stream": j_ls,
                })
        local_workers.sort(
            key=lambda r: (
                1 if str(r.get("status") or "").lower() in ("running", "queued", "active") else 0,
                float(r.get("mtime") or 0.0),
            ),
            reverse=True,
        )

    live_stream = payload.get("live_stream")
    tok_s_val = payload.get("tok_s") if payload.get("tok_s") is not None else th.get("tok_s")
    if src == "mcp" and live_job:
        is_run = str(live_job.get("status") or "").lower() in ("running", "queued", "active")
        log_p = live_job.get("log_path")
        if (not isinstance(live_stream, dict) or not live_stream.get("is_streaming")) and log_p:
            try:
                parsed_ls = parse_live_stream_log(log_p, started_epoch=live_job.get("started_epoch"))
                if parsed_ls.get("thinking") or parsed_ls.get("text") or parsed_ls.get("active_tool"):
                    parsed_ls["is_streaming"] = bool(is_run)
                    live_stream = parsed_ls
            except Exception:
                pass
        if tok_s_val is None:
            try:
                tok_res = compute_thread_tok_s(th, live_job)
                if isinstance(tok_res, dict) and tok_res.get("tok_s") is not None:
                    tok_s_val = tok_res["tok_s"]
                elif isinstance(live_stream, dict) and live_stream.get("live_tok_s") is not None:
                    tok_s_val = live_stream["live_tok_s"]
            except Exception:
                pass

    active_worker_streams: List[Dict[str, Any]] = []
    seen_aws: set[str] = set()
    for lw in local_workers:
        wls = lw.get("live_stream")
        wid = str(lw.get("id") or "")
        if not wid or wid in seen_aws:
            continue
        is_lw_run = str(lw.get("status") or "").lower() in ("running", "queued", "active")
        if is_lw_run or (isinstance(wls, dict) and wls.get("is_streaming")):
            seen_aws.add(wid)
            wls_d = wls if isinstance(wls, dict) else {}
            active_worker_streams.append({
                "id": wid,
                "source": lw.get("source"),
                "title": lw.get("title"),
                "role": lw.get("role"),
                "backend": lw.get("backend"),
                "model": lw.get("model"),
                "effort": lw.get("effort"),
                "status": lw.get("status"),
                "is_streaming": bool(wls_d.get("is_streaming") or is_lw_run),
                "thinking": str(wls_d.get("thinking") or ""),
                "text": str(wls_d.get("text") or ""),
                "active_tool": str(wls_d.get("active_tool") or ""),
                "tokens_est": int(wls_d.get("tokens_est") or 0),
                "live_tok_s": wls_d.get("live_tok_s") or lw.get("tok_s"),
            })
    for aws in payload.get("active_worker_streams") or []:
        wid = str(aws.get("id") or "")
        if wid and wid not in seen_aws:
            seen_aws.add(wid)
            active_worker_streams.append(aws)

    return {
        "ok": True,
        "source": src,
        "id": tid,
        "thread": th,
        "messages": list(payload.get("messages") or []),
        "live_stream": live_stream or {"is_streaming": False, "thinking": "", "text": "", "active_tool": "", "tokens_est": 0, "live_tok_s": None},
        "active_worker_streams": active_worker_streams,
        "tok_s": tok_s_val,
        "swarm_board": list(payload.get("swarm_board") or []),
        "swarm_board_total": int(payload.get("swarm_board_total") or len(payload.get("swarm_board") or [])),
        "swarm_info": payload.get("swarm_info"),
        "agy_subagents": list(payload.get("agy_subagents") or []),
        "local_workers": local_workers,
        "lane_rollup": payload.get("lane_rollup"),
        "raw_log_tail": str(payload.get("raw_log_tail") or ""),
        "meta": payload.get("meta") or {},
        "child_jobs": child_jobs,
        "updated_utc": str(payload.get("updated_utc") or _utc_now()),
    }


def _fetch_outputs_sync(lane: str, limit: int) -> Dict[str, Any]:
    ln = (lane or "all").strip() or "all"
    lim = max(1, min(int(limit or 100), 300))
    qs = urllib.parse.urlencode({"lane": ln, "limit": lim})
    code, payload, err = _http_get_json_local(f"{LOCAL_SWARM_UI_BASE}/api/outputs?{qs}", timeout=10.0)
    if code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("outputs"), list):
        mod = _load_local_swarm_ui_mod()
        if mod is not None and hasattr(mod, "collect_consolidated_outputs"):
            payload = mod.collect_consolidated_outputs(lane_id=ln, limit=lim)
        else:
            return {"ok": False, "lane": ln, "outputs": [], "count": 0, "error": err or "outputs unavailable"}
    outs = list(payload.get("outputs") or [])
    return {
        "ok": True,
        "lane": ln,
        "outputs": outs,
        "count": len(outs),
        "updated_utc": str(payload.get("updated_utc") or _utc_now()),
    }


@mcp.tool(
    name="local_swarm_threads",
    title="List Local Swarm & Multi-CLI Threads",
    description="Returns unified agent threads (AGY, Claude Code, Codex CLI, Gemini CLI, MCP, omp, pi, tmux) plus nested child counts and lanes.",
    meta=APP_CALLABLE_META,
)
async def local_swarm_threads(
    source: str = "all",
    limit: int = 120,
    include_tests: bool = False,
) -> types.CallToolResult:
    res = await asyncio.to_thread(_fetch_threads_sync, source, int(limit), bool(include_tests))
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=f"{res.get('total', 0)} threads ({res.get('source', 'all')})")],
        structured_content=res,
        is_error=not bool(res.get("ok")),
    )


@mcp.tool(
    name="local_swarm_thread_detail",
    title="Read Local Swarm Thread Detail & Unified Lane Stream",
    description="Returns parsed conversation turns, unified lane_rollup across subagents/workers, raw log tail, and nested child_jobs for any CLI thread.",
    meta=APP_CALLABLE_META,
)
async def local_swarm_thread_detail(
    source: str,
    thread_id: str,
    limit: int = 160,
) -> types.CallToolResult:
    res = await asyncio.to_thread(_fetch_thread_detail_sync, source, thread_id, int(limit))
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=f"Detail {source}/{thread_id}: {len(res.get('messages') or [])} msgs, {len(res.get('child_jobs') or [])} child jobs")],
        structured_content=res,
        is_error=not bool(res.get("ok")),
    )


def _fetch_lanes_rollup_sync(limit: int = 20, source: str = "all") -> Dict[str, Any]:
    lim = max(1, min(int(limit or 20), 60))
    src = (source or "all").strip().lower()
    qs = urllib.parse.urlencode({"limit": lim, "source": src})
    code, payload, err = _http_get_json_local(f"{LOCAL_SWARM_UI_BASE}/api/lanes-rollup?{qs}", timeout=18.0)
    if code != 200 or not isinstance(payload, dict) or not isinstance(payload.get("lanes"), list):
        mod = _load_local_swarm_ui_mod()
        if mod is not None and hasattr(mod, "collect_all_lanes_rollup"):
            try:
                payload = mod.collect_all_lanes_rollup(limit=lim, source=src)
            except TypeError:
                payload = mod.collect_all_lanes_rollup(limit=lim)
        else:
            return {"ok": False, "lanes": [], "lane_count": 0, "error": err or "lanes rollup unavailable"}
    return {
        "ok": True,
        "lane_count": int(payload.get("lane_count") or len(payload.get("lanes") or [])),
        "total_agents": int(payload.get("total_agents") or 0),
        "total_active": int(payload.get("total_active") or 0),
        "total_local_tok_s": float(payload.get("total_local_tok_s") or 0.0),
        "source_counts": dict(payload.get("source_counts") or {}),
        "lanes": list(payload.get("lanes") or []),
        "updated_utc": str(payload.get("updated_utc") or _utc_now()),
    }


@mcp.tool(
    name="local_swarm_lanes_rollup",
    title="All Lanes Executive Swarm Roll-Up (Any CLI + App)",
    description="Returns a unified executive summary across all lanes (AGY App, Claude Code, Codex CLI, Gemini CLI, MCP Swarm, Pi) and their active/recent subagents and workers.",
    meta=APP_CALLABLE_META,
)
async def local_swarm_lanes_rollup(
    limit: int = 20,
    source: str = "all",
) -> types.CallToolResult:
    res = await asyncio.to_thread(_fetch_lanes_rollup_sync, int(limit), str(source or "all"))
    lanes = res.get("lanes") or []
    lines = [
        f"{res.get('lane_count', 0)} lanes · {res.get('total_agents', 0)} agents ({res.get('total_active', 0)} active)"
    ]
    for ln in lanes[:12]:
        c = ln.get("counts") or {}
        lines.append(
            f"- [{ln.get('cli_badge') or ln.get('source')}] {ln.get('title')} ({ln.get('model') or '?'}) "
            f"| agents={c.get('total_agents', 1)} active={c.get('active', 0)} err={c.get('error', 0)} "
            f"| {str(ln.get('coord_headline') or '')[:100]}"
        )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="\n".join(lines))],
        structured_content=res,
        is_error=not bool(res.get("ok")),
    )


@mcp.tool(
    name="local_swarm_outputs",
    title="List Consolidated Local Agent Outputs (App)",
    description="App-only tool returning consolidated readable assistant/board/handoff outputs across all local agent lanes.",
    meta=APP_ONLY_META,
)
async def local_swarm_outputs(
    lane: str = "all",
    limit: int = 100,
) -> types.CallToolResult:
    res = await asyncio.to_thread(_fetch_outputs_sync, lane, int(limit))
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=f"{res.get('count', 0)} consolidated outputs (lane={res.get('lane', 'all')})")],
        structured_content=res,
        is_error=not bool(res.get("ok")),
    )


_STRICT_CONV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _stream_to_agy_sync(
    target_conv_id: str,
    title: str,
    content: str,
    source: str = "",
    thread_id: str = "",
    model: str = "",
) -> Dict[str, Any]:
    cid = (target_conv_id or "").strip()
    if not cid or ".." in cid or "/" in cid or "\\" in cid or "\x00" in cid or not _STRICT_CONV_ID_RE.match(cid):
        return {"ok": False, "error": f"Invalid target_conv_id: {cid!r}"}

    brain_root = Path(os.environ.get("AGY_BRAIN_DIR", str(Path.home() / ".gemini" / "antigravity" / "brain"))).resolve()
    if not brain_root.is_dir():
        return {"ok": False, "error": f"AGY brain root missing: {brain_root}"}

    try:
        target_dir = (brain_root / cid).resolve()
    except Exception as exc:
        return {"ok": False, "error": f"Invalid target path: {exc}"}

    if not target_dir.is_relative_to(brain_root) or target_dir == brain_root or not target_dir.is_dir():
        return {"ok": False, "error": f"Target AGY conversation directory does not exist under brain root: {cid}"}

    clean_title = redact_secrets(str(title or "Local Swarm Output").strip())[:240] or "Local Swarm Output"
    clean_content = redact_secrets(str(content or "").strip())
    if not clean_content:
        return {"ok": False, "error": "Content cannot be empty"}
    clean_source = redact_secrets(str(source or "local-swarm").strip())[:64] or "local-swarm"
    clean_thread_id = redact_secrets(str(thread_id or "").strip())[:160]
    clean_model = redact_secrets(str(model or "").strip())[:120]

    ts_utc = _utc_now()
    entry_sha16 = hashlib.sha256(clean_content.encode("utf-8")).hexdigest()[:16]
    meta_bits = [f"**Source:** `{clean_source}`"]
    if clean_thread_id:
        meta_bits.append(f"**Thread:** `{clean_thread_id}`")
    if clean_model:
        meta_bits.append(f"**Model:** `{clean_model}`")
    meta_bits.append(f"**Entry SHA-16:** `{entry_sha16}`")
    block = f"\n## [{ts_utc}] {clean_title}\n- " + " | ".join(meta_bits) + f"\n\n{clean_content}\n\n---\n"
    block_bytes = block.encode("utf-8")

    md_path = target_dir / "LOCAL_SWARM_STREAM.md"
    jsonl_path = target_dir / "LOCAL_SWARM_STREAM.jsonl"
    lock_path = target_dir / ".local_swarm_stream.lock"

    with lock_path.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            with md_path.open("ab") as mf:
                mf.write(block_bytes)
                mf.flush()
                os.fsync(mf.fileno())
            file_sha16 = hashlib.sha256(md_path.read_bytes()).hexdigest()[:16]
            rec = {
                "ts_utc": ts_utc,
                "target_conv_id": cid,
                "title": clean_title,
                "source": clean_source,
                "thread_id": clean_thread_id,
                "model": clean_model,
                "entry_sha16": entry_sha16,
                "sha16": file_sha16,
                "bytes_written": len(block_bytes),
            }
            with jsonl_path.open("a", encoding="utf-8") as jf:
                jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                jf.flush()
                os.fsync(jf.fileno())
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    return {
        "ok": True,
        "path": str(md_path),
        "jsonl_path": str(jsonl_path),
        "sha16": file_sha16,
        "entry_sha16": entry_sha16,
        "target_conv_id": cid,
        "bytes_written": len(block_bytes),
        "ts_utc": ts_utc,
    }


@mcp.tool(
    name="local_swarm_stream_to_agy",
    title="Stream Local Swarm Output to AGY Lane (App)",
    description=(
        "App-only tool that validates target_conv_id under AGY brain dir, redacts secrets, "
        "and atomically appends a SHA-16-verified Markdown entry to LOCAL_SWARM_STREAM.md and LOCAL_SWARM_STREAM.jsonl."
    ),
    meta=APP_ONLY_META,
)
async def local_swarm_stream_to_agy(
    target_conv_id: str,
    title: str,
    content: str,
    source: str = "",
    thread_id: str = "",
    model: str = "",
) -> types.CallToolResult:
    res = await asyncio.to_thread(
        _stream_to_agy_sync,
        target_conv_id,
        title,
        content,
        source,
        thread_id,
        model,
    )
    ok = bool(res.get("ok"))
    txt = (
        f"Streamed {res.get('bytes_written', 0)}B to {res.get('path')} (sha16={res.get('sha16')})"
        if ok
        else f"Stream failed: {res.get('error', 'unknown error')}"
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=res,
        is_error=not ok,
    )


@mcp.tool(
    name="local_swarm_gestalt",
    title="Read Cluster & Lane Gestalt Snapshot (App)",
    description=(
        "App-only tool returning the persistent Cluster Gestalt, selected Lane Gestalt, lane receipts, "
        "auto-matched active skills for the lane, topologies, and live handoff backend availability."
    ),
    meta=APP_ONLY_META,
)
async def local_swarm_gestalt(lane_id: str = "", query: str = "") -> types.CallToolResult:
    def _build() -> Dict[str, Any]:
        snap = get_gestalt_snapshot(lane_id=lane_id or "")
        lane_md = str(snap.get("lane_gestalt_md") or "")
        lane_title = ""
        first_ln = lane_md.splitlines()[0] if lane_md else ""
        if first_ln.startswith("# Lane Gestalt:"):
            lane_title = first_ln.replace("# Lane Gestalt:", "", 1).strip()
        q_text = (query or "").strip() or lane_title or lane_md[:400] or "cluster swarm orchestration"
        snap["matched_skills"] = select_relevant_skills(
            q_text, lane_title=lane_title, role="coordinator", max_skills=8
        )
        snap["handoff_backends"] = list_handoff_backends()
        return snap

    res = await asyncio.to_thread(_build)
    ok = bool(res.get("ok"))
    lr = res.get("live_registry") or {}
    lr_toks = lr.get("manifest_tokens", 0)
    lr_sdks = (lr.get("sdks") or {}).get("sdk_count", 0)
    lr_runs = (lr.get("training_gpu") or {}).get("running_count", 0)
    lr_md = str(res.get("live_registry_md") or "").strip()
    txt = (
        f"Gestalt loaded (lane={res.get('lane8') or 'cluster'}, "
        f"skills={res.get('skills_count', 0)}, matched={len(res.get('matched_skills') or [])}, "
        f"backends={len(res.get('handoff_backends') or [])}, "
        f"live_registry={lr_toks}tok/{lr_sdks}sdks/{lr_runs}gpu_runs)"
    )
    if lr_md:
        txt = f"{txt}\n\n{lr_md}"
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=res,
        is_error=not ok,
    )


@mcp.tool(
    name="local_swarm_gestalt_update",
    title="Update Cluster or Lane Gestalt Document (App)",
    description=(
        "App-only tool that atomically persists secret-redacted edits to `cluster` or `lane` Gestalt Markdown."
    ),
    meta=APP_ONLY_META,
)
async def local_swarm_gestalt_update(scope: str, content: str, lane_id: str = "") -> types.CallToolResult:
    res = await asyncio.to_thread(update_gestalt_document, scope, content, lane_id)
    ok = bool(res.get("ok"))
    txt = (
        f"Saved {res.get('scope')} Gestalt ({res.get('chars', 0)} chars) to {res.get('path')}"
        if ok
        else f"Gestalt update failed: {res.get('error', 'unknown error')}"
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=res,
        is_error=not ok,
    )


def _run_adaptive_routing_action(
    action: str = "status",
    lane: str = "",
    parent_mode: str = "neon",
    task: str = "",
    preset: str = "",
) -> Dict[str, Any]:
    """Query or mutate fleet-route adaptive routing priors & session policy (fail-open)."""
    route_bin = os.environ.get("OPENSWARM_FLEET_ROUTE_BIN", "fleet-route")
    priors_path = Path(
        os.environ.get(
            "OPENSWARM_PRIORS_PATH",
            str(Path.home() / ".local" / "state" / "openswarm" / "adaptive_priors.json"),
        )
    )
    lane8 = (str(lane or "").strip() or "default")[:8]
    act = str(action or "status").strip().lower()
    available_presets = [
        "optimal_adaptive",
        "neon_collaborative",
        "pure_local_cooperative",
        "interleaved_midthink",
        "hyperthink_rigorous",
        "fast_scout",
    ]
    out: Dict[str, Any] = {
        "ok": True,
        "action": act,
        "lane": lane8,
        "available_presets": available_presets,
    }
    resolved_bin = route_bin if ("/" in route_bin and Path(route_bin).is_file()) else shutil.which(route_bin)

    if act == "status":
        if priors_path.is_file():
            try:
                pdata = json.loads(priors_path.read_text(encoding="utf-8", errors="replace"))
                out["priors_updated_utc"] = pdata.get("updated_utc") or pdata.get("generated_utc")
                out["priors_jobs_mined"] = (
                    pdata.get("total_jobs_scanned") or pdata.get("total_jobs") or pdata.get("jobs_mined")
                )
                out["degraded_buckets"] = pdata.get("degraded_buckets") or []
                out["priors_summary"] = pdata.get("buckets") or pdata.get("summary") or {}
            except Exception as exc:
                out["priors_error"] = str(exc)
        if resolved_bin:
            try:
                p = subprocess.run(
                    [resolved_bin, "policy", "show", "--lane", lane8],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    check=False,
                )
                if p.returncode == 0 and p.stdout.strip():
                    out["policy"] = json.loads(p.stdout.strip())
            except Exception as exc:
                out["policy_error"] = str(exc)
        return out

    if not resolved_bin:
        return {"ok": False, "error": f"fleet-route binary not found ({route_bin})", "action": act, "lane": lane8}

    if act == "decide":
        cmd = [
            resolved_bin,
            "decide",
            "--lane",
            lane8,
            "--parent-mode",
            "local" if str(parent_mode).strip().lower() == "local" else "neon",
            "--task",
            (str(task or "").strip() or "Execute task autonomously with verification")[:1000],
            "--json",
        ]
    elif act == "preset":
        p_val = str(preset or "optimal_adaptive").strip()
        if p_val not in available_presets:
            return {"ok": False, "error": f"Unknown preset: {p_val}", "available_presets": available_presets}
        cmd = [resolved_bin, "policy", "preset", "--lane", lane8, "--preset", p_val, "--sync-gestalt"]
    elif act == "reset":
        cmd = [resolved_bin, "policy", "reset", "--lane", lane8]
    else:
        return {"ok": False, "error": f"Unsupported action: {act}"}

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12, check=False)
        raw = (proc.stdout or "").strip()
        if proc.returncode != 0:
            return {"ok": False, "error": (proc.stderr or raw or f"rc={proc.returncode}")[:500], "action": act}
        parsed = json.loads(raw) if raw else {}
        if isinstance(parsed, dict):
            parsed.setdefault("ok", True)
            parsed["action"] = act
            parsed["available_presets"] = available_presets
            return parsed
        return {"ok": True, "action": act, "output": raw[:1000]}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "action": act}


@mcp.tool(
    name="local_swarm_adaptive_routing",
    title="Adaptive Routing Priors, Decide WHY & Session Behavior Controls (App)",
    description=(
        "App-only tool wrapping fleet-route to read adaptive_priors.json, compute live route + WHY trace, "
        "or switch/reset per-session behavior presets."
    ),
    meta=APP_ONLY_META,
)
async def local_swarm_adaptive_routing(
    action: str = "status",
    lane: str = "",
    parent_mode: str = "neon",
    task: str = "",
    preset: str = "",
) -> types.CallToolResult:
    res = await asyncio.to_thread(_run_adaptive_routing_action, action, lane, parent_mode, task, preset)
    ok = bool(res.get("ok"))
    txt = json.dumps(res, ensure_ascii=True)[:2400]
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=txt)],
        structured_content=res,
        is_error=not ok,
    )


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--run-job", dest="run_job", default=None)
    parser.add_argument("--run-batch", dest="run_batch", default=None)
    args, _ = parser.parse_known_args()

    if args.run_job:
        spec_path = SPECS_DIR / f"{args.run_job}.json"
        if not spec_path.is_file():
            print(f"Missing spec file for job {args.run_job}: {spec_path}", file=sys.stderr)
            sys.exit(2)
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        _execute_job_spec_sync(spec)
        return

    if args.run_batch:
        rc = _run_batch_supervisor_sync(args.run_batch)
        sys.exit(rc)

    # Pre-warm E-Means 64 zero-backbone router at server startup (~5ms) so first call is ~100us
    try:
        get_router()
    except Exception as exc:
        print(f"local-llm-swarm-mcp: warning: router warmup failed: {exc}", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
