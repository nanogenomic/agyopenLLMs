#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Long-Standing Cluster & Lane Gestalt + Active Skill Router + Cooperative Dual-Model Topology.

Gives every local orchestrator and subagent persistent situational awareness without ever
mutating `messages[0]` (preserving 100% radix KV prefix cache sharing on Zeta SGLang).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

try:
    from worker_exec import redact_secrets as _worker_redact_secrets
except Exception:
    _worker_redact_secrets = None

try:
    from engines import probe_all_engines as _probe_all_engines
except Exception:
    _probe_all_engines = None

try:
    from live_registry import (
        get_gestalt_discipline_snippet as _get_gestalt_discipline_snippet,
        get_live_registry_snapshot as _get_live_registry_snapshot,
    )
except Exception:
    _get_gestalt_discipline_snippet = None
    _get_live_registry_snapshot = None

DEFAULT_STATE_DIR = Path(str(Path.home() / ".local" / "state" / "local-llm-swarm-mcp"))
DEFAULT_GESTALT_DIR = Path(
    os.environ.get("LOCAL_SWARM_GESTALT_DIR", str(DEFAULT_STATE_DIR / "gestalt"))
)
DEFAULT_JOBS_PATH = DEFAULT_STATE_DIR / "jobs.json"
DEFAULT_AGY_BRAIN_DIR = Path(
    os.environ.get("AGY_BRAIN_DIR", str(Path.home() / ".gemini" / "antigravity" / "brain"))
)
DEFAULT_AGY_SUMMARIES_DB = Path.home() / ".gemini" / "antigravity" / "conversation_summaries.db"
DEFAULT_SKILL_DIRS: Tuple[Path, ...] = (
    Path.home() / ".agents" / "skills",
    Path.home() / ".gemini" / "config" / "skills",
)

CLUSTER_TTL_SECONDS = 30.0
LANE_TTL_SECONDS = 30.0
SKILLS_CACHE_TTL_SECONDS = 120.0
DEFAULT_PACKET_MAX_TOKENS = 2200

_SECRET_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bxai-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|authorization|x-api-key|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._/+=-]{12,}['\"]?"),
)

_SYS_BOILERPLATE_RE = re.compile(
    r"The following is a <SYSTEM_MESSAGE> not actually sent by the user\.\s*"
    r"It is provided by the system as important information to pay attention to\.\s*",
    re.IGNORECASE,
)
_USER_META_RE = re.compile(
    r"<(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>.*?</(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>",
    re.DOTALL | re.IGNORECASE,
)
_TAG_STRIP_RE = re.compile(r"</?(?:USER_REQUEST|SYSTEM_MESSAGE|ADDITIONAL_METADATA)>", re.IGNORECASE)
_LANE_ID_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_TOKEN_SPLIT_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for", "from",
    "get", "has", "have", "how", "if", "in", "into", "is", "it", "its", "may",
    "not", "of", "on", "or", "our", "out", "run", "set", "so", "that", "the",
    "their", "them", "then", "there", "these", "this", "to", "up", "use", "used",
    "using", "via", "we", "what", "when", "where", "which", "who", "will", "with",
    "you", "your",
})

SWARM_TOPOLOGIES: Dict[str, Dict[str, Any]] = {
    "cooperative_dual": {
        "id": "cooperative_dual",
        "title": "Cooperative Dual-Model (Recommended)",
        "recommended": True,
        "orchestrator": {
            "model": "flash-next",
            "endpoint": "127.0.0.1:8012",
            "effort": "medium",
            "slots": 8,
            "context": "2M + Vision",
            "non_blocking": True,
        },
        "workers": {
            "model": "qwen4",
            "endpoint": "127.0.0.1:8014",
            "effort": "high",
            "slots": 32,
            "context": "1M DFlash2 B=8",
        },
        "summary": (
            "Non-blocking Flash-Next (:8012 medium, 2M+Vision) orchestrator spawns, steers, "
            "and synthesizes parallel Qwen4 (:8014 high, 32-slot) execution & verification workers."
        ),
    },
    "qwen4_primary": {
        "id": "qwen4_primary",
        "title": "Qwen4 Primary + Vision/2M Specialists",
        "recommended": False,
        "orchestrator": {
            "model": "qwen4",
            "endpoint": "127.0.0.1:8014",
            "effort": "high",
            "slots": 32,
            "context": "1M DFlash2 B=8",
            "non_blocking": True,
        },
        "workers": {
            "model": "qwen4",
            "endpoint": "127.0.0.1:8014",
            "effort": "high",
            "specialist_model": "flash-next",
            "specialist_endpoint": "127.0.0.1:8012",
        },
        "summary": (
            "Qwen4 (:8014 high) primary orchestrator managing parallel Qwen4 workers "
            "plus Flash-Next (:8012 medium) vision and >512K long-context specialists."
        ),
    },
    "multi_card_spread": {
        "id": "multi_card_spread",
        "title": "Multi-Card Proportional Spread (N-GPU Scale)",
        "recommended": False,
        "orchestrator": {
            "model": "auto",
            "endpoint": "least-loaded capable card",
            "effort": "high",
            "non_blocking": True,
        },
        "workers": {
            "model": "auto",
            "placement": "proportional free-slot & KV-pressure load balancing across all healthy N GPU cards",
            "cross_card_verify": True,
        },
        "summary": (
            "Weighted least-loaded placement spreading orchestrator waves, parallel workers, "
            "and cross-card independent verifiers across all healthy GPU cards (built-in + fleet.json)."
        ),
    },
    "hybrid_external": {
        "id": "hybrid_external",
        "title": "Hybrid Local + External Handoffs",
        "recommended": False,
        "orchestrator": {
            "model": "flash-next",
            "endpoint": "127.0.0.1:8012",
            "effort": "medium",
            "non_blocking": True,
        },
        "workers": {
            "model": "qwen4",
            "external_backends": ["codex", "grok", "claude", "custom-api"],
        },
        "summary": (
            "Local primary orchestrator combining Qwen4/Flash-Next workers with on-demand "
            "handoffs to codex, grok, claude, or custom-api endpoints."
        ),
    },
}

_SKILLS_CACHE_LOCK = threading.Lock()
_SKILLS_CACHE: Dict[Tuple[str, ...], Tuple[float, List[Dict[str, str]]]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact_secrets(text: str) -> str:
    """Scrub secret/key/bearer patterns from any text before persisting or returning."""
    if not text:
        return ""
    out = _worker_redact_secrets(text) if _worker_redact_secrets is not None else str(text)
    for pat in _SECRET_RES:
        out = pat.sub("[REDACTED]", out)
    return out


def estimate_tokens(text: str) -> int:
    """Conservative token estimator (~3.4 chars/token) used to enforce strict prompt budgets."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4 + len(text) // 28)


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    char_budget = max(80, int(max_tokens * 3.35))
    if len(text) <= char_budget:
        return text
    clipped = text[: max(0, char_budget - 24)].rstrip()
    nl = clipped.rfind("\n")
    if nl > int(len(clipped) * 0.6):
        clipped = clipped[:nl].rstrip()
    return clipped + "\n... [gestalt trimmed]"


def _resolve_gestalt_dir(gestalt_dir: Optional[Path | str] = None) -> Path:
    if gestalt_dir is not None:
        p = Path(gestalt_dir)
    else:
        env_d = os.environ.get("LOCAL_SWARM_GESTALT_DIR")
        p = Path(env_d) if env_d else DEFAULT_GESTALT_DIR
    p.mkdir(parents=True, exist_ok=True)
    return p


@contextmanager
def _locked_path(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.parent / f".{target.name}.lock"
    clean = redact_secrets(content)
    with _locked_path(lock_path):
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(clean)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


def _locked_read_text(target: Path) -> str:
    if not target.is_file():
        return ""
    lock_path = target.parent / f".{target.name}.lock"
    with _locked_path(lock_path):
        try:
            return target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""


def _read_tail_lines(path: Path, max_bytes: int = 524288) -> List[str]:
    if not path.is_file():
        return []
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()  # discard partial first line
            data = fh.read().decode("utf-8", errors="replace")
        return [ln for ln in data.splitlines() if ln.strip()]
    except OSError:
        return []


def _load_jobs_list(jobs_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    jp = jobs_path or DEFAULT_JOBS_PATH
    if not jp.is_file():
        return []
    try:
        raw = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
        if isinstance(raw, dict):
            jobs_val = raw.get("jobs")
            if isinstance(jobs_val, dict):
                return [v for v in jobs_val.values() if isinstance(v, dict)]
            if isinstance(jobs_val, list):
                return [v for v in jobs_val if isinstance(v, dict)]
        elif isinstance(raw, list):
            return [v for v in raw if isinstance(v, dict)]
    except Exception:
        pass
    return []


def _query_agy_lanes(
    db_path: Optional[Path] = None,
    jobs: Optional[List[Dict[str, Any]]] = None,
    limit: int = 10,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Read active/recent AGY lanes from conversation_summaries.db (read-only) + jobs.json."""
    dbp = db_path or DEFAULT_AGY_SUMMARIES_DB
    all_jobs = jobs if jobs is not None else _load_jobs_list()

    worker_counts: Dict[str, Tuple[int, int]] = {}
    for j in all_jobs:
        lane = str(j.get("agy_lane") or j.get("parent_conv_id") or "").strip()
        if not lane:
            continue
        tot, act = worker_counts.get(lane, (0, 0))
        is_act = str(j.get("status") or "").lower() in ("running", "queued", "active")
        worker_counts[lane] = (tot + 1, act + (1 if is_act else 0))

    by_id: Dict[str, Dict[str, Any]] = {}
    lanes: List[Dict[str, Any]] = []
    if dbp.is_file():
        try:
            con = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=1.0)
            rows = con.execute(
                "SELECT conversation_id, title, workspace_uris, status, step_count, "
                "last_modified_time, parent_conversation_id "
                "FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT 120"
            ).fetchall()
            con.close()
            for cid, title, ws_raw, status, steps, lmt, parent_cid in rows:
                cid_s = str(cid or "").strip()
                if not cid_s:
                    continue
                ws_list: List[str] = []
                try:
                    parsed = json.loads(ws_raw or "[]")
                    if isinstance(parsed, list):
                        ws_list = [str(u).replace("file://", "") for u in parsed if u]
                except Exception:
                    pass
                tot_w, act_w = worker_counts.get(cid_s, (0, 0))
                rec = {
                    "id": cid_s,
                    "short_id": cid_s[:8],
                    "title": redact_secrets(str(title or cid_s[:12]).strip()),
                    "cwd": ws_list[0] if ws_list else "",
                    "status": str(status or "idle"),
                    "step_count": int(steps or 0),
                    "last_modified_time": str(lmt or ""),
                    "parent_id": str(parent_cid or "").strip(),
                    "worker_total": tot_w,
                    "worker_active": act_w,
                }
                by_id[cid_s] = rec
                by_id.setdefault(cid_s[:8], rec)
                if not rec["parent_id"] and len(lanes) < limit:
                    lanes.append(rec)
        except Exception:
            pass
    return lanes, by_id


def _format_engines_section(probe_timeout: float = 1.0) -> List[str]:
    if _probe_all_engines is not None:
        try:
            snap = _probe_all_engines(timeout=probe_timeout, include_workers=False)
            lines: List[str] = []
            for e in snap.get("engines") or []:
                m = e.get("metrics") or {}
                st = "UP" if e.get("up") else ("OPT-OFF" if e.get("optional") else "DOWN")
                alias = e.get("alias") or e.get("id")
                ep = e.get("display_endpoint") or e.get("base_url")
                model = e.get("primary_model") or "-"
                ctx = e.get("ctx_human") or "-"
                r_reqs = m.get("running_reqs", "-")
                q_reqs = m.get("queued_reqs", "-")
                tok_s = f"{m['gen_throughput_tok_s']:.1f} tok/s" if "gen_throughput_tok_s" in m else "-"
                lines.append(
                    f"- `{alias}` ({st}): `{ep}` | `{model}` | ctx={ctx} | reqs={r_reqs}/{q_reqs} | {tok_s}"
                )
            if lines:
                return lines
        except Exception:
            pass
    return [
        "- `qwen4`: `127.0.0.1:8014` | `qwen4-35b-a3b` (Zeta GPU1, 32 slots, 1M DFlash2 B=8, effort: off|low|high|xhigh)",
        "- `flash-next`: `127.0.0.1:8012` | `qwen38-flash-next` (Zeta GPU2, 8 slots, 2M+Vision, effort: off|low|medium|xhigh)",
        "- `lfm3`: `127.0.0.1:8108 -> Delta :8113` | `LFM3-1.7B` (256K ctx)",
        "- `lfm3-vl`: `Delta :8000 -> :8118` | `lfm3-vl` (Vision 64K)",
        "- `cascade`: `127.0.0.1:8020` | `local-cascade-emeans64` (Alpha 3-tier E-Means 64 proxy)",
    ]


def refresh_cluster_gestalt(
    ttl_s: float = CLUSTER_TTL_SECONDS,
    force: bool = False,
    gestalt_dir: Optional[Path | str] = None,
    probe_timeout: float = 1.0,
    jobs_path: Optional[Path] = None,
    agy_db_path: Optional[Path] = None,
) -> str:
    """Build or refresh the rolling cluster_gestalt.md with 30s TTL and flock-atomic writes."""
    gdir = _resolve_gestalt_dir(gestalt_dir)
    out_path = gdir / "cluster_gestalt.md"
    if not force and out_path.is_file():
        try:
            age = time.time() - out_path.stat().st_mtime
            if age < max(0.0, float(ttl_s)):
                cached = _locked_read_text(out_path)
                if cached.strip():
                    return cached
        except OSError:
            pass

    jobs = _load_jobs_list(jobs_path)
    active_jobs = [j for j in jobs if str(j.get("status") or "").lower() in ("running", "queued", "active")]
    lanes, _ = _query_agy_lanes(db_path=agy_db_path, jobs=jobs, limit=8)
    engine_lines = _format_engines_section(probe_timeout=probe_timeout)

    lines: List[str] = [
        "# Cluster Gestalt (Live Local Swarm Map)",
        f"Updated: {_utc_now()} | Active local jobs: {len(active_jobs)} / {len(jobs)} tracked",
        "",
        "## Serving Engines & Slots",
        *engine_lines,
        "",
        "## Compute Boundaries",
        "- **Alpha** (head node): Orchee hub, Postgres, AGY App/CLI, `:8020` cascade proxy; avoid heavy CPU/GPU batch.",
        "- **Beta** (128-core EPYC): CPU batch via `~/cpusched/cpu-run --bead <id> --cores <N> -- <cmd>`.",
        "- **Delta** (`127.0.0.1`): 2x RTX PRO 6000 + PRO 4000 via `~/gpusched/gpusched advise|add` + `:8000` router.",
        "- **Zeta** (`127.0.0.1`): GPU1 `:8014` Qwen4 (32 slots), GPU2 `:8012` Flash-Next (8 slots, NEVER train on GPU2), TT `p150a` via `--placement-profile tt`.",
        "",
        "## Active AGY Lanes",
    ]
    if lanes:
        for ln in lanes[:6]:
            cwd_tag = f" | cwd=`{ln['cwd']}`" if ln["cwd"] else ""
            lines.append(
                f"- `{ln['short_id']}` ({ln['status']}, workers={ln['worker_active']} active/{ln['worker_total']} total): "
                f"{ln['title'][:72]}{cwd_tag}"
            )
    else:
        lines.append("- (No AGY lanes indexed)")

    lines.extend([
        "",
        "## Operational Rules & Tools",
        "- Memory/Tracking: `~/.local/bin/stm brief --cwd <dir> --query \"<q>\"`, `~/.local/bin/bd show|list|update`, `~/.local/bin/wiki search`.",
        "- Cluster Ops: `~/gpusched/gpusched`, `~/cpusched/cpu-run`, `fleet-pulse`, `swarm-board-append --verify-sha`.",
        "- Subagents & Handoffs: `local_subagent_{spawn,fanout,status,wait,result,send,cancel}` + `codex` / `grok` / `claude` / `custom-api`.",
        "- Security: NEVER read `~/.secrets` or print tokens/keys; keep `messages[0]` immutable (inject context in Turn-1 user message only).",
    ])

    md = redact_secrets("\n".join(lines).strip() + "\n")
    _atomic_write_text(out_path, md)
    return md


def _normalize_lane_id(lane_id: str) -> str:
    raw = (lane_id or "").strip()
    if not raw or ".." in raw or "/" in raw or "\\" in raw or "\x00" in raw:
        return ""
    if not _LANE_ID_SAFE_RE.match(raw):
        return ""
    return raw


def _resolve_lane_dir(lane_id: str, brain_dir: Optional[Path] = None) -> Optional[Path]:
    clean = _normalize_lane_id(lane_id)
    if not clean:
        return None
    root = (brain_dir or DEFAULT_AGY_BRAIN_DIR).resolve()
    if not root.is_dir():
        return None
    exact = (root / clean).resolve()
    if exact.is_dir() and exact.is_relative_to(root):
        return exact
    if len(clean) >= 6:
        for child in root.iterdir():
            if child.is_dir() and child.name.startswith(clean):
                return child.resolve()
    return None


def _clean_turn_text(raw: str) -> str:
    if not raw:
        return ""
    s = _SYS_BOILERPLATE_RE.sub("", raw)
    s = _USER_META_RE.sub(" ", s)
    s = _TAG_STRIP_RE.sub(" ", s)
    s = " ".join(s.split())
    return redact_secrets(s)


def _extract_recent_transcript_turns(lane_dir: Path, max_turns: int = 4) -> List[Tuple[str, str]]:
    tr_path = lane_dir / ".system_generated" / "logs" / "transcript.jsonl"
    if not tr_path.is_file():
        return []
    turns: List[Tuple[str, str]] = []
    for line in _read_tail_lines(tr_path, max_bytes=524288):
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        rtype = str(rec.get("type") or "").strip().lower()
        rsource = str(rec.get("source") or "").strip().lower()
        text = ""
        role = ""
        if rtype in ("user_input", "user_request") or (not rtype and rsource == "user_explicit"):
            role = "USER"
            text = _clean_turn_text(str(rec.get("content") or rec.get("text") or rec.get("message") or ""))
        elif rtype in ("planner_response", "assistant_response", "model_response"):
            role = "ASSISTANT"
            text = _clean_turn_text(str(rec.get("content") or rec.get("text") or rec.get("message") or ""))
        elif rtype == "message" and isinstance(rec.get("message"), dict):
            inner = rec["message"]
            mrole = str(inner.get("role") or "").lower()
            if mrole in ("user", "human"):
                role = "USER"
            elif mrole in ("assistant", "model", "agent"):
                role = "ASSISTANT"
            content = inner.get("content")
            if isinstance(content, list):
                text = _clean_turn_text(" ".join(str(b.get("text") or "") for b in content if isinstance(b, dict)))
            elif isinstance(content, str):
                text = _clean_turn_text(content)
        if role and text:
            if text.startswith("[Message] timestamp=") and "[swarm] new board message" in text:
                continue
            turns.append((role, text[:340] + ("..." if len(text) > 340 else "")))
    return turns[-max_turns:]


def _extract_recent_board_posts(lane_dir: Path, max_posts: int = 6) -> List[str]:
    bpath = lane_dir / ".system_generated" / "swarm" / "board.jsonl"
    if not bpath.is_file():
        return []
    posts: List[str] = []
    for line in _read_tail_lines(bpath, max_bytes=262144):
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        seq = rec.get("seq", "?")
        agent = redact_secrets(str(rec.get("agent") or "unknown"))
        ts = str(rec.get("time") or rec.get("ts") or "")[-8:]
        body = " ".join(redact_secrets(str(rec.get("text") or "")).split())
        if not body:
            continue
        posts.append(f"- `#{seq}` `{agent}` ({ts}): {body[:240]}{'...' if len(body) > 240 else ''}")
    return posts[-max_posts:]


def _receipts_path(gdir: Path, lane8: str) -> Path:
    return gdir / f"lane_{lane8}.receipts.jsonl"


def _load_lane_receipts(gdir: Path, lane8: str, limit: int = 12) -> List[Dict[str, Any]]:
    rp = _receipts_path(gdir, lane8)
    if not rp.is_file():
        return []
    by_key: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    with _locked_path(gdir / f".lane_{lane8}.receipts.lock"):
        for line in rp.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            key = str(rec.get("job_id") or f"anon-{len(order)}")
            if key not in by_key:
                order.append(key)
            by_key[key] = rec
    return [by_key[k] for k in order[-limit:]]


def _format_receipt_lines(receipts: List[Dict[str, Any]]) -> List[str]:
    if not receipts:
        return ["- (No local subagent receipts recorded yet)"]
    out: List[str] = []
    for r in receipts:
        jid = redact_secrets(str(r.get("job_id") or "-"))
        role = redact_secrets(str(r.get("role") or "worker"))
        st = redact_secrets(str(r.get("status") or "DONE"))
        ts = str(r.get("ts_utc") or "")
        summary = " ".join(redact_secrets(str(r.get("summary") or "")).split())[:260]
        ev = r.get("evidence")
        ev_str = ""
        if isinstance(ev, dict) and ev:
            pairs = [f"{k}={v}" for k, v in list(ev.items())[:4]]
            ev_str = f" | evidence: {', '.join(pairs)}"
        elif isinstance(ev, list) and ev:
            ev_str = f" | evidence: {', '.join(str(x) for x in ev[:4])}"
        elif isinstance(ev, str) and ev.strip():
            ev_str = f" | evidence: {' '.join(ev.split())[:120]}"
        ev_str = redact_secrets(ev_str)
        out.append(f"- `{jid}` [{role}/{st}] ({ts}): {summary}{ev_str}")
    return out


def refresh_lane_gestalt(
    lane_id: str,
    ttl_s: float = LANE_TTL_SECONDS,
    force: bool = False,
    gestalt_dir: Optional[Path | str] = None,
    brain_dir: Optional[Path] = None,
    jobs_path: Optional[Path] = None,
    agy_db_path: Optional[Path] = None,
) -> str:
    """Build or refresh per-AGY-lane living Gestalt (`lane_<lane_id8>.md`)."""
    clean_id = _normalize_lane_id(lane_id)
    if not clean_id:
        return ""
    lane8 = clean_id[:8]
    gdir = _resolve_gestalt_dir(gestalt_dir)
    out_path = gdir / f"lane_{lane8}.md"

    if not force and out_path.is_file():
        try:
            if (time.time() - out_path.stat().st_mtime) < max(0.0, float(ttl_s)):
                cached = _locked_read_text(out_path)
                if cached.strip():
                    return cached
        except OSError:
            pass

    jobs = _load_jobs_list(jobs_path)
    _, by_id = _query_agy_lanes(db_path=agy_db_path, jobs=jobs, limit=20)
    lane_dir = _resolve_lane_dir(clean_id, brain_dir=brain_dir)
    full_id = lane_dir.name if lane_dir else clean_id
    meta = by_id.get(full_id) or by_id.get(lane8) or {}
    title = meta.get("title") or f"AGY Lane {lane8}"
    cwd = meta.get("cwd") or ""

    siblings: List[Dict[str, Any]] = []
    for j in jobs:
        jl = str(j.get("agy_lane") or j.get("parent_conv_id") or "").strip()
        if jl == full_id or jl.startswith(lane8):
            siblings.append(j)
    siblings.sort(key=lambda x: float(x.get("started_epoch") or 0.0), reverse=True)
    if not cwd and siblings:
        cwd = str(siblings[0].get("cwd") or "")

    turns = _extract_recent_transcript_turns(lane_dir, max_turns=4) if lane_dir else []
    board_posts = _extract_recent_board_posts(lane_dir, max_posts=6) if lane_dir else []
    receipts = _load_lane_receipts(gdir, lane8, limit=12)

    lines: List[str] = [
        f"# Lane Gestalt: {title} (`{lane8}`)",
        f"Lane ID: `{full_id}` | CWD: `{cwd or 'unknown'}` | Updated: {_utc_now()}",
        "",
        "## Recent Parent Turns (Last 4)",
    ]
    if turns:
        for role, txt in turns:
            lines.append(f"- **{role}**: {txt}")
    else:
        lines.append("- (No recent transcript turns available)")

    lines.extend(["", "## Recent Swarm Board Posts (Last 6)"])
    lines.extend(board_posts if board_posts else ["- (No swarm board posts for this lane)"])

    lines.extend(["", "## Active & Recent Sibling Workers"])
    if siblings:
        for j in siblings[:8]:
            jid = redact_secrets(str(j.get("job_id") or "?"))
            jrole = redact_secrets(str(j.get("role") or "worker"))
            jmod = redact_secrets(str(j.get("model_id") or j.get("model") or "auto"))
            jst = redact_secrets(str(j.get("status") or "unknown"))
            jprev = " ".join(redact_secrets(str(j.get("task_preview") or "")).split())[:96]
            lines.append(f"- `{jid}` [{jrole} · {jmod} · {jst}]: {jprev}")
    else:
        lines.append("- (No sibling local workers recorded for this lane)")

    lines.extend(["", "## Verified Findings & Receipts"])
    lines.extend(_format_receipt_lines(receipts))

    md = redact_secrets("\n".join(lines).strip() + "\n")
    _atomic_write_text(out_path, md)
    return md


def record_gestalt_receipt(
    lane_id: str,
    job_id: str,
    role: str,
    status: str,
    summary: str,
    evidence: Any = None,
    gestalt_dir: Optional[Path | str] = None,
    brain_dir: Optional[Path] = None,
    jobs_path: Optional[Path] = None,
    agy_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Atomically append/update a verified local-agent receipt into the lane Gestalt."""
    clean_id = _normalize_lane_id(lane_id)
    if not clean_id:
        return {"ok": False, "error": f"Invalid lane_id: {lane_id!r}"}
    lane8 = clean_id[:8]
    gdir = _resolve_gestalt_dir(gestalt_dir)

    clean_summary = " ".join(redact_secrets(str(summary or "")).split())[:600]
    clean_role = redact_secrets(str(role or "worker").strip())[:64]
    clean_status = redact_secrets(str(status or "DONE").strip())[:32]
    clean_job = redact_secrets(str(job_id or "unknown").strip())[:64]

    if isinstance(evidence, dict):
        clean_ev: Any = {redact_secrets(str(k)): redact_secrets(str(v)) for k, v in list(evidence.items())[:12]}
    elif isinstance(evidence, list):
        clean_ev = [redact_secrets(str(x)) for x in evidence[:12]]
    elif evidence is not None:
        clean_ev = redact_secrets(str(evidence))[:400]
    else:
        clean_ev = None

    rec = {
        "ts_utc": _utc_now(),
        "lane_id": clean_id,
        "lane8": lane8,
        "job_id": clean_job,
        "role": clean_role,
        "status": clean_status,
        "summary": clean_summary,
        "evidence": clean_ev,
    }

    rp = _receipts_path(gdir, lane8)
    with _locked_path(gdir / f".lane_{lane8}.receipts.lock"):
        with rp.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    md = refresh_lane_gestalt(
        clean_id,
        force=True,
        gestalt_dir=gdir,
        brain_dir=brain_dir,
        jobs_path=jobs_path,
        agy_db_path=agy_db_path,
    )
    return {
        "ok": True,
        "lane8": lane8,
        "receipt": rec,
        "lane_gestalt_path": str(gdir / f"lane_{lane8}.md"),
        "receipts_path": str(rp),
        "lane_gestalt_chars": len(md),
    }


def _parse_skill_frontmatter(skill_md: Path) -> Optional[Dict[str, str]]:
    """Pure-stdlib YAML frontmatter parser for SKILL.md (`name`, `description`)."""
    try:
        with skill_md.open("r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(8192)
    except OSError:
        return None
    lines = head.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fm_lines: List[str] = []
    closed = False
    for ln in lines[1:]:
        if ln.strip() == "---":
            closed = True
            break
        fm_lines.append(ln)
    if not closed:
        return None

    fields: Dict[str, str] = {}
    i = 0
    while i < len(fm_lines):
        ln = fm_lines[i]
        m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", ln)
        if not m:
            i += 1
            continue
        key = m.group(1).strip().lower()
        val = m.group(2).strip()
        if val in ("|", ">", "|-", ">-"):
            buf: List[str] = []
            i += 1
            while i < len(fm_lines):
                nxt = fm_lines[i]
                if nxt and not nxt[0].isspace():
                    break
                buf.append(nxt.strip())
                i += 1
            fields[key] = " ".join(x for x in buf if x)
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        fields[key] = val
        i += 1

    name = (fields.get("name") or skill_md.parent.name).strip()
    desc = " ".join((fields.get("description") or "").split())
    if not name or not desc:
        return None
    return {
        "name": redact_secrets(name),
        "path": str(skill_md.resolve()),
        "description": redact_secrets(desc),
    }


def discover_skills(
    skills_dirs: Optional[Sequence[Path | str]] = None,
    ttl_s: float = SKILLS_CACHE_TTL_SECONDS,
) -> List[Dict[str, str]]:
    """Scan skill directories with 120s in-memory TTL cache."""
    dirs = tuple(str(Path(d)) for d in (skills_dirs if skills_dirs is not None else DEFAULT_SKILL_DIRS))
    now = time.monotonic()
    with _SKILLS_CACHE_LOCK:
        cached = _SKILLS_CACHE.get(dirs)
        if cached and (now - cached[0]) < max(0.0, float(ttl_s)):
            return list(cached[1])

    found: Dict[str, Dict[str, str]] = {}
    for d_str in dirs:
        root = Path(d_str)
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            sfile = entry / "SKILL.md"
            if not sfile.is_file():
                continue
            parsed = _parse_skill_frontmatter(sfile)
            if parsed and parsed["name"] not in found:
                found[parsed["name"]] = parsed

    skills = sorted(found.values(), key=lambda x: x["name"])
    with _SKILLS_CACHE_LOCK:
        _SKILLS_CACHE[dirs] = (now, skills)
    return list(skills)


def _tokenize_keywords(text: str) -> List[str]:
    return [t for t in _TOKEN_SPLIT_RE.findall((text or "").lower()) if len(t) >= 2 and t not in _STOPWORDS]


def select_relevant_skills(
    prompt: str,
    lane_title: str = "",
    role: str = "",
    max_skills: int = 6,
    skills_dirs: Optional[Sequence[Path | str]] = None,
) -> List[Dict[str, Any]]:
    """Score and select Top-K relevant skills for task + parent lane + role."""
    k = max(1, min(int(max_skills or 6), 20))
    skills = discover_skills(skills_dirs=skills_dirs)
    if not skills:
        return []

    query_text = f"{prompt or ''} {lane_title or ''}".lower()
    prompt_tokens = set(_tokenize_keywords(prompt))
    lane_tokens = set(_tokenize_keywords(lane_title))
    all_q_tokens = prompt_tokens | lane_tokens
    role_low = (role or "").strip().lower()
    is_coord = role_low in ("coordinator", "orchestrator", "general", "lead", "main")

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for sk in skills:
        name = sk["name"]
        name_low = name.lower()
        desc_low = sk["description"].lower()
        name_tokens = set(_tokenize_keywords(name_low.replace("-", " ").replace("_", " ")))
        desc_tokens = set(_tokenize_keywords(desc_low))

        score = 0.0
        if name_low in query_text or name_low.replace("-", " ") in query_text:
            score += 25.0
        score += 5.5 * len(prompt_tokens & name_tokens)
        score += 2.5 * len(lane_tokens & name_tokens)
        score += 1.6 * len(prompt_tokens & desc_tokens)
        score += 0.8 * len(lane_tokens & desc_tokens)

        if is_coord and name_low == "local-subagent-swarm":
            score += 1000.0
        if role_low in ("verifier", "auditor", "reviewer") and name_low in ("verification-protocol", "quality-gates"):
            score += 4.5
        if ("gpu" in all_q_tokens or "vram" in all_q_tokens or "gpusched" in all_q_tokens) and name_low in ("gpu-pack", "gpu-lanes"):
            score += 4.0
        if ("blackwell" in all_q_tokens or "sm120" in all_q_tokens or "kernel" in all_q_tokens) and name_low in ("ml-deep-kernel-scan", "blackwell-sm120-optimize"):
            score += 4.0

        if score > 0.0:
            scored.append((
                score,
                {
                    "name": name,
                    "path": sk["path"],
                    "description": sk["description"][:220],
                    "score": round(score, 2),
                },
            ))

    scored.sort(key=lambda item: (-item[0], item[1]["name"]))
    selected = [item[1] for item in scored[:k]]

    if is_coord and not any(s["name"] == "local-subagent-swarm" for s in selected):
        lss = next((s for s in skills if s["name"] == "local-subagent-swarm"), None)
        if lss is not None:
            selected = [
                {
                    "name": lss["name"],
                    "path": lss["path"],
                    "description": lss["description"][:220],
                    "score": 1000.0,
                }
            ] + selected[: k - 1]
    return selected[:k]


def get_topology_spec(topology: str = "cooperative_dual") -> Dict[str, Any]:
    key = (topology or "cooperative_dual").strip().lower()
    return dict(SWARM_TOPOLOGIES.get(key) or SWARM_TOPOLOGIES["cooperative_dual"])


def _compact_markdown_lines(md: str, max_lines: int) -> str:
    kept = [ln.rstrip() for ln in (md or "").splitlines() if ln.strip() and not ln.startswith("# ")]
    return "\n".join(kept[:max_lines])


def build_agent_gestalt_packet(
    prompt: str,
    *,
    role: str = "implementer",
    model: str = "auto",
    effort: str = "high",
    topology: str = "cooperative_dual",
    lane_id: str = "",
    job_id: str = "",
    parent_job_id: str = "",
    cwd: str = "",
    owned_files: Optional[Sequence[str]] = None,
    sibling_workers: Optional[Sequence[Dict[str, Any]]] = None,
    max_tokens: int = DEFAULT_PACKET_MAX_TOKENS,
    gestalt_dir: Optional[Path | str] = None,
    skills_dirs: Optional[Sequence[Path | str]] = None,
    brain_dir: Optional[Path] = None,
    jobs_path: Optional[Path] = None,
    agy_db_path: Optional[Path] = None,
) -> str:
    """Build a compact (<= 2,200 tokens) Turn-1 user-message Gestalt preamble.

    Designed for user-message injection so `messages[0]` remains byte-identical across
    workers for 100% radix KV cache reuse.
    """
    budget = max(300, min(int(max_tokens or DEFAULT_PACKET_MAX_TOKENS), DEFAULT_PACKET_MAX_TOKENS))
    topo = get_topology_spec(topology)
    gdir = _resolve_gestalt_dir(gestalt_dir)

    cluster_md = refresh_cluster_gestalt(
        gestalt_dir=gdir, jobs_path=jobs_path, agy_db_path=agy_db_path
    )
    lane_md = ""
    lane_title = ""
    if lane_id:
        lane_md = refresh_lane_gestalt(
            lane_id,
            gestalt_dir=gdir,
            brain_dir=brain_dir,
            jobs_path=jobs_path,
            agy_db_path=agy_db_path,
        )
        first_line = lane_md.splitlines()[0] if lane_md else ""
        if first_line.startswith("# Lane Gestalt:"):
            lane_title = first_line.replace("# Lane Gestalt:", "", 1).strip()

    skills = select_relevant_skills(
        prompt, lane_title=lane_title, role=role, max_skills=6, skills_dirs=skills_dirs
    )

    sib_lines: List[str] = []
    for s in list(sibling_workers or [])[:6]:
        if isinstance(s, dict):
            sjid = redact_secrets(str(s.get("job_id") or s.get("id") or "?"))
            srole = redact_secrets(str(s.get("role") or "worker"))
            sst = redact_secrets(str(s.get("status") or "running"))
            sib_lines.append(f"  - `{sjid}` ({srole}, {sst})")

    owned_str = ", ".join(f"`{redact_secrets(str(f))}`" for f in (owned_files or [])[:8]) or "(scoped to prompt)"
    lane_tag = lane_id[:8] if lane_id else "standalone"

    header = [
        "<GESTALT_CONTEXT>",
        f"## Identity & Topology (`{topo['id']}`)",
        f"- **Job/Role**: `{job_id or 'pending'}` | role=`{role}` | model=`{model}` | effort=`{effort}` | cwd=`{cwd or os.getcwd()}`",
        f"- **Parent Lineage**: agy_lane=`{lane_tag}` | parent_job=`{parent_job_id or 'none'}` | owned_files={owned_str}",
        f"- **Topology Rule**: {topo['summary']}",
        "- **Cluster Integration Contract**:",
        "  1. Never mutate system prompt (`messages[0]`); execute autonomously without polling in loops.",
        "  2. Respect sibling ownership — do not edit files owned by sibling workers.",
        "  3. Spawn non-blocking parallel Qwen4 `:8014` (`high`) subagents when work splits cleanly; keep `:8012` Flash-Next for orchestration/2M/vision.",
        "  4. End with `SUBAGENT_RECEIPT`: status, concise verified summary, exact file paths + SHA-16s, and tests/checks run.",
    ]
    if sib_lines:
        header.append("- **Active Sibling Workers**:")
        header.extend(sib_lines)

    skill_lines = ["", "## Active Relevant Skills (Read `SKILL.md` when needed)"]
    if skills:
        for sk in skills:
            skill_lines.append(f"- `{sk['name']}` (`{sk['path']}`): {sk['description'][:120]}")
    else:
        skill_lines.append("- (No domain skills matched)")

    discipline_block = ""
    if _get_gestalt_discipline_snippet is not None:
        try:
            discipline_block = _get_gestalt_discipline_snippet(max_tokens=120)
        except Exception:
            discipline_block = ""

    live_reg_block = ""
    if _get_live_registry_snapshot is not None:
        try:
            lr_snap = _get_live_registry_snapshot(ttl_s=30.0, force=False, cache_dir=gdir, max_tokens=480)
            live_reg_block = str(lr_snap.get("manifest_md") or "").strip()
        except Exception:
            live_reg_block = ""

    lane_block = ""
    if lane_md:
        lane_block = "\n## Lane Gestalt\n" + _compact_markdown_lines(lane_md, max_lines=16)

    cluster_block = "\n## Cluster Gestalt\n" + _compact_markdown_lines(cluster_md, max_lines=10)

    core_parts = list(header + skill_lines)
    if discipline_block:
        core_parts.extend(["", discipline_block])
    core_text = "\n".join(core_parts)
    remaining = budget - estimate_tokens(core_text) - 24
    if remaining > 120 and live_reg_block:
        lr_budget = min(480, int(remaining * 0.45) if (lane_block or cluster_block) else remaining)
        core_text += "\n\n" + truncate_to_tokens(live_reg_block, max(120, lr_budget))
        remaining = budget - estimate_tokens(core_text) - 20
    if remaining > 120 and lane_block:
        lane_budget = int(remaining * (0.65 if cluster_block else 1.0))
        core_text += "\n" + truncate_to_tokens(lane_block, lane_budget)
        remaining = budget - estimate_tokens(core_text) - 16
    if remaining > 80 and cluster_block:
        core_text += "\n" + truncate_to_tokens(cluster_block, remaining)

    closing = "\n</GESTALT_CONTEXT>"
    body = truncate_to_tokens(core_text, budget - estimate_tokens(closing)) + closing
    return redact_secrets(body)


def get_gestalt_snapshot(
    lane_id: str = "",
    gestalt_dir: Optional[Path | str] = None,
    refresh: bool = True,
    brain_dir: Optional[Path] = None,
    jobs_path: Optional[Path] = None,
    agy_db_path: Optional[Path] = None,
    skills_dirs: Optional[Sequence[Path | str]] = None,
) -> Dict[str, Any]:
    """Return live Cluster + Lane Gestalt snapshot for AGY Plugin & Electron App UIs."""
    gdir = _resolve_gestalt_dir(gestalt_dir)
    cluster_path = gdir / "cluster_gestalt.md"
    cluster_md = (
        refresh_cluster_gestalt(gestalt_dir=gdir, jobs_path=jobs_path, agy_db_path=agy_db_path)
        if refresh or not cluster_path.is_file()
        else _locked_read_text(cluster_path)
    )

    clean_lane = _normalize_lane_id(lane_id)
    lane_md = ""
    lane_path = ""
    receipts: List[Dict[str, Any]] = []
    if clean_lane:
        lane8 = clean_lane[:8]
        lp = gdir / f"lane_{lane8}.md"
        lane_path = str(lp)
        lane_md = (
            refresh_lane_gestalt(
                clean_lane,
                gestalt_dir=gdir,
                brain_dir=brain_dir,
                jobs_path=jobs_path,
                agy_db_path=agy_db_path,
            )
            if refresh or not lp.is_file()
            else _locked_read_text(lp)
        )
        receipts = _load_lane_receipts(gdir, lane8, limit=20)

    lanes, _ = _query_agy_lanes(db_path=agy_db_path, jobs=_load_jobs_list(jobs_path), limit=12)
    skills = discover_skills(skills_dirs=skills_dirs)

    live_reg: Dict[str, Any] = {}
    live_reg_md = ""
    discipline_md = ""
    if _get_live_registry_snapshot is not None:
        try:
            live_reg = _get_live_registry_snapshot(ttl_s=30.0, force=False, cache_dir=gdir, max_tokens=480)
            live_reg_md = str(live_reg.get("manifest_md") or "")
        except Exception:
            live_reg = {}
    if _get_gestalt_discipline_snippet is not None:
        try:
            discipline_md = _get_gestalt_discipline_snippet(max_tokens=120)
        except Exception:
            discipline_md = ""

    return {
        "ok": True,
        "updated_utc": _utc_now(),
        "gestalt_dir": str(gdir),
        "cluster_gestalt_path": str(cluster_path),
        "cluster_gestalt_md": redact_secrets(cluster_md),
        "lane_id": clean_lane,
        "lane8": clean_lane[:8] if clean_lane else "",
        "lane_gestalt_path": lane_path,
        "lane_gestalt_md": redact_secrets(lane_md),
        "lane_receipts": receipts,
        "topologies": SWARM_TOPOLOGIES,
        "active_lanes": lanes,
        "skills_count": len(skills),
        "live_registry": live_reg,
        "live_registry_md": redact_secrets(live_reg_md),
        "gestalt_discipline_md": redact_secrets(discipline_md),
    }


def update_gestalt_document(
    scope: str,
    content: str,
    lane_id: str = "",
    gestalt_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Safely persist user/UI edits to `cluster` or `lane` Gestalt markdown."""
    gdir = _resolve_gestalt_dir(gestalt_dir)
    sc = (scope or "").strip().lower()
    clean_content = redact_secrets(str(content or "").strip())
    if not clean_content:
        return {"ok": False, "error": "Gestalt content cannot be empty"}
    if sc == "cluster":
        target = gdir / "cluster_gestalt.md"
    elif sc == "lane":
        clean_id = _normalize_lane_id(lane_id)
        if not clean_id:
            return {"ok": False, "error": f"Valid lane_id required for lane scope (got {lane_id!r})"}
        target = gdir / f"lane_{clean_id[:8]}.md"
    else:
        return {"ok": False, "error": f"Invalid scope: {scope!r} (expected 'cluster' or 'lane')"}

    _atomic_write_text(target, clean_content + "\n")
    return {"ok": True, "scope": sc, "path": str(target), "chars": len(clean_content), "updated_utc": _utc_now()}
