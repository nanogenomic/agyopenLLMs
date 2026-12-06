#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Live 1s parallel engine discovery, Prometheus metrics parser, and active pi worker probe.

Configurable local / LAN SGLang & router endpoints (defaults to 127.0.0.1):
  - SWARM_SECONDARY_URL (default http://127.0.0.1:8012/v1) : qwen38-flash-next (2M + Vision)
  - SWARM_PRIMARY_URL   (default http://127.0.0.1:8014/v1) : qwen4-35b-a3b (DFlash2 B=8, 1M)
  - SWARM_TIER1_URL     (default http://127.0.0.1:8108/v1) : LFM3-1.7B (256K)
  - SWARM_ROUTER_URL    (default http://127.0.0.1:8000/v1) : lfm3-vl Vision Router (:8118)
  - SWARM_CASCADE_URL   (default http://127.0.0.1:8020/v1) : optional 3-tier cascade proxy
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from router import route_prompt

ALLOWED_LAN_HOSTS = {"127.0.0.1", "localhost"} | {h.strip() for h in os.environ.get("SWARM_ALLOWED_HOSTS", "").split(",") if h.strip()}

ENGINE_SPECS: List[Dict[str, Any]] = [
    {
        "id": "gpu2-8012",
        "alias": "flash-next",
        "pi_provider": "gpu2",
        "tier": "tier3",
        "role": "Heavy Specialist / 2M YaRN + Vision",
        "host": os.environ.get("SWARM_HOST", "127.0.0.1"),
        "port": 8012,
        "display_endpoint": os.environ.get("SWARM_SECONDARY_LABEL", "127.0.0.1:8012"),
        "base_url": os.environ.get("SWARM_SECONDARY_URL", "http://127.0.0.1:8012/v1"),
        "metrics_url": os.environ.get("SWARM_SECONDARY_URL", "http://127.0.0.1:8012/v1").removesuffix("/v1") + "/metrics",
        "default_model": "qwen38-flash-next",
        "default_ctx": 2097152,
        "node": "Local-Host",
        "gpu": "GPU2 RTX PRO 6000",
        "engine_hint": "sglang",
        "optional": False,
    },
    {
        "id": "gpu1-8014",
        "alias": "qwen4",
        "pi_provider": "gpu1",
        "tier": "tier2",
        "role": "Mid-Tier Fast MoE / 1M SGLang DFlash2 B=8",
        "host": os.environ.get("SWARM_HOST", "127.0.0.1"),
        "port": 8014,
        "display_endpoint": os.environ.get("SWARM_PRIMARY_LABEL", "127.0.0.1:8014"),
        "base_url": os.environ.get("SWARM_PRIMARY_URL", "http://127.0.0.1:8014/v1"),
        "metrics_url": os.environ.get("SWARM_PRIMARY_URL", "http://127.0.0.1:8014/v1").removesuffix("/v1") + "/metrics",
        "default_model": "qwen4-35b-a3b",
        "default_ctx": 1048576,
        "node": "Local-Host",
        "gpu": "GPU1 RTX PRO 6000",
        "engine_hint": "sglang",
        "optional": False,
    },
    {
        "id": "tier1-8113",
        "alias": "lfm3",
        "pi_provider": "lfm3",
        "tier": "tier1",
        "role": "Fast Routine Tier-1 / LFM3-1.7B",
        "host": "127.0.0.1",
        "port": 8108,
        "display_endpoint": "127.0.0.1:8108",
        "base_url": os.environ.get("SWARM_TIER1_URL", "http://127.0.0.1:8108/v1"),
        "fallback_base_url": os.environ.get("SWARM_TIER1_FALLBACK_URL", "http://127.0.0.1:8113/v1"),
        "metrics_url": os.environ.get("SWARM_TIER1_URL", "http://127.0.0.1:8108/v1").removesuffix("/v1") + "/metrics",
        "default_model": "LFM3-1.7B",
        "default_ctx": 262144,
        "node": "Local-Router",
        "gpu": "GPU2 RTX PRO 4000",
        "engine_hint": "sglang",
        "optional": False,
    },
    {
        "id": "vision-8118",
        "alias": "lfm3-vl",
        "pi_provider": "router",
        "tier": "vision",
        "role": "Vision Specialist / lfm3-vl (:8118 via :8000)",
        "host": os.environ.get("SWARM_HOST", "127.0.0.1"),
        "port": 8118,
        "display_endpoint": "127.0.0.1:8000 -> :8118",
        "base_url": os.environ.get("SWARM_ROUTER_URL", "http://127.0.0.1:8000/v1"),
        "direct_probe_urls": [
            "http://127.0.0.1:8118/v1/models",
            "http://127.0.0.1:8118/v1/models",
        ],
        "router_models_url": os.environ.get("SWARM_ROUTER_URL", "http://127.0.0.1:8000/v1") + "/models",
        "metrics_url": None,
        "default_model": "lfm3-vl",
        "default_ctx": 65536,
        "node": "Local-Router",
        "gpu": "Local Vision Router :8000 -> :8118",
        "engine_hint": "router-vl",
        "optional": False,
    },
    {
        "id": "cascade-8020",
        "alias": "cascade",
        "pi_provider": "cascade",
        "tier": "cascade",
        "role": "Optional 3-Tier Heuristic Cascade Proxy",
        "host": "127.0.0.1",
        "port": 8020,
        "display_endpoint": "127.0.0.1:8020",
        "base_url": os.environ.get("SWARM_CASCADE_URL", "http://127.0.0.1:8020/v1"),
        "metrics_url": os.environ.get("SWARM_CASCADE_URL", "http://127.0.0.1:8020/v1").removesuffix("/v1") + "/metrics",
        "health_url": os.environ.get("SWARM_CASCADE_URL", "http://127.0.0.1:8020/v1").removesuffix("/v1") + "/health",
        "default_model": "local-cascade",
        "default_ctx": 2097152,
        "node": "Local-Host",
        "gpu": "CPU Cascade Proxy",
        "engine_hint": "cascade-proxy",
        "optional": True,
    },
]

ALIAS_MAP: Dict[str, str] = {
    "flash-next": "flash-next",
    "flashnext": "flash-next",
    "qwen38": "flash-next",
    "qwen38-flash-next": "flash-next",
    "gpu2": "flash-next",
    "tier3": "flash-next",
    "qwen4": "qwen4",
    "qwen4-sglang": "qwen4",
    "qwen4-35b-a3b": "qwen4",
    "gpu1": "qwen4",
    "tier2": "qwen4",
    "qwen4-alt": "qwen4",
    
    
    "lfm3": "lfm3",
    "lfm3-1.7b": "lfm3",
    "tier1": "lfm3",
    "lfm3-vl": "lfm3-vl",
    "vision": "lfm3-vl",
    "cascade": "cascade",
    "local-cascade": "cascade",
}

FAILOVER_LADDERS: Dict[str, List[str]] = {
    "lfm3": ["lfm3", "qwen4", "flash-next"],
    "qwen4": ["qwen4", "flash-next", "lfm3"],
    
    "flash-next": ["flash-next", "qwen4", "lfm3"],
    "lfm3-vl": ["lfm3-vl", "flash-next"],
    "auto": ["qwen4", "flash-next", "lfm3"],
}

_VISION_OR_LONG_CTX_RE = re.compile(
    r"(?:512k|1m\b|2m\b|yarn|vision|screenshot|\.(?:png|jpe?g|webp|gif|pdf)\b|see-image|multimodal)",
    re.I,
)

_PROM_RE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|NaN|Inf|-Inf)$')
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="([^"]*)"')


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_ctx(n: Optional[int]) -> str:
    if not n or n <= 0:
        return "-"
    n = int(n)
    if n >= 1_000_000:
        if n % (1024 * 1024) == 0:
            return f"{n // (1024 * 1024)}M"
        return f"{n / 1e6:.2f}".rstrip("0").rstrip(".") + "M"
    if n >= 1024 and n % 1024 == 0:
        return f"{n // 1024}K"
    if n >= 1000 and n % 1000 == 0:
        return f"{n // 1000}K"
    if n >= 1024:
        return f"{round(n / 1024)}K"
    return str(n)


def _http_get_text(url: str, timeout: float = 1.0, max_bytes: int = 262144) -> Tuple[Optional[str], Optional[str], float]:
    t0 = time.perf_counter()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "local-llm-swarm-mcp/1.0", "Accept": "application/json, text/plain;q=0.9"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(max_bytes).decode("utf-8", "replace")
            return body, None, round((time.perf_counter() - t0) * 1000.0, 2)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:100]}", round((time.perf_counter() - t0) * 1000.0, 2)


def parse_prometheus_metrics(text: str) -> Dict[str, Any]:
    """Extract key live serving metrics from SGLang Prometheus metrics text."""
    if not text:
        return {}
    # Check if JSON metrics (e.g., local-cascade-proxy :8020)
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return {"json_metrics": obj}
        except Exception:
            pass

    wanted = {
        "sglang:gen_throughput": "gen_throughput_tok_s",
        "sglang:num_running_reqs": "running_reqs",
        "sglang:num_queue_reqs": "queued_reqs",
        "sglang:cache_hit_rate": "cache_hit_rate",
        "sglang:token_usage": "token_usage",
        "sglang:full_token_usage": "full_token_usage",
        "sglang:kv_used_tokens": "kv_used_tokens",
        "sglang:num_used_tokens": "num_used_tokens",
        "sglang:kv_available_tokens": "kv_available_tokens",
        "sglang:kv_evictable_tokens": "kv_evictable_tokens",
        "sglang:max_total_num_tokens": "kv_total_tokens",
        "sglang:kv_cache_memory_usage_gb": "kv_memory_gb",
        "sglang:weight_memory_usage_gb": "weight_memory_gb",
        "sglang:context_len": "context_len",
        "sglang:spec_num_draft_tokens": "spec_draft_tokens",
        "sglang:utilization": "utilization",
    }

    parsed: Dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = _PROM_RE.match(line.strip())
        if not m:
            continue
        metric_name, labels_raw, val_s = m.group(1), m.group(2) or "", m.group(3)
        out_key = wanted.get(metric_name)
        if not out_key:
            continue
        labels = dict(_LABEL_RE.findall(labels_raw)) if labels_raw else {}
        # SGLang emits aggregate gauge with priority="" plus per-priority slices; prefer aggregate!
        prio = labels.get("priority", "")
        if prio not in ("", None):
            continue
        try:
            val = float(val_s)
        except ValueError:
            continue
        if val != val:  # NaN
            continue
        parsed[out_key] = val

    out: Dict[str, Any] = {}
    if "gen_throughput_tok_s" in parsed:
        out["gen_throughput_tok_s"] = round(parsed["gen_throughput_tok_s"], 1)
    if "running_reqs" in parsed:
        out["running_reqs"] = int(round(parsed["running_reqs"]))
    if "queued_reqs" in parsed:
        out["queued_reqs"] = int(round(parsed["queued_reqs"]))
    if "cache_hit_rate" in parsed:
        out["cache_hit_rate_pct"] = round(parsed["cache_hit_rate"] * 100.0, 1)

    kv_used = parsed.get("kv_used_tokens", parsed.get("num_used_tokens"))
    kv_total = parsed.get("kv_total_tokens")
    if kv_used is not None:
        out["kv_used_tokens"] = int(round(kv_used))
    if kv_total is not None and kv_total > 0:
        out["kv_total_tokens"] = int(round(kv_total))
        out["kv_total_human"] = fmt_ctx(int(round(kv_total)))
    if "token_usage" in parsed:
        out["kv_usage_pct"] = round(parsed["token_usage"] * 100.0, 2)
    elif kv_used is not None and kv_total and kv_total > 0:
        out["kv_usage_pct"] = round((kv_used / kv_total) * 100.0, 2)
    if "kv_memory_gb" in parsed:
        out["kv_memory_gb"] = round(parsed["kv_memory_gb"], 2)
    if "weight_memory_gb" in parsed:
        out["weight_memory_gb"] = round(parsed["weight_memory_gb"], 2)
    if "context_len" in parsed:
        out["context_len"] = int(round(parsed["context_len"]))
    if "spec_draft_tokens" in parsed:
        out["spec_draft_tokens"] = int(round(parsed["spec_draft_tokens"]))
    return out


def _probe_lfm3_vl(spec: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """Probe local lfm3-vl via router :8000 (and direct :8118 fallback)."""
    t0 = time.perf_counter()
    # First check Delta Router :8000 /v1/models (which embeds live health for port 8118 lfm3-vl)
    body, err, ms = _http_get_text(spec["router_models_url"], timeout=timeout)
    if body:
        try:
            data = json.loads(body)
            vl_model = next((x for x in (data.get("data") or []) if x.get("id") == "lfm3-vl"), None)
            vl_health = next((x for x in (data.get("health") or []) if x.get("name") == "lfm3-vl"), None)
            if vl_model:
                is_up = bool(vl_health.get("up", True)) if isinstance(vl_health, dict) else True
                ctx = int(vl_model.get("max_model_len") or spec["default_ctx"])
                h_ms = float(vl_health.get("latency_ms", ms)) if isinstance(vl_health, dict) else ms
                return {
                    **{k: spec[k] for k in ("id", "alias", "pi_provider", "tier", "role", "node", "gpu", "display_endpoint", "base_url", "optional")},
                    "up": is_up,
                    "status": "up" if is_up else "down",
                    "models": ["lfm3-vl"] if is_up else [],
                    "primary_model": "lfm3-vl",
                    "engine": "local-router->sglang",
                    "max_model_len": ctx,
                    "ctx_human": fmt_ctx(ctx),
                    "probe_ms": round(h_ms, 2),
                    "metrics": {},
                    "error": None if is_up else (vl_health.get("reason") if isinstance(vl_health, dict) else "router reported down"),
                }
        except Exception as exc:
            err = f"JSONError: {exc}"

    # Fallback: direct :8118
    for url in spec.get("direct_probe_urls") or []:
        dbody, derr, dms = _http_get_text(url, timeout=min(timeout, 0.6))
        if dbody:
            try:
                ddata = json.loads(dbody)
                mids = [str(item["id"]) for item in (ddata.get("data") or []) if isinstance(item, dict) and item.get("id")]
                ctx = next((int(item["max_model_len"]) for item in (ddata.get("data") or []) if item.get("max_model_len")), spec["default_ctx"])
                if mids:
                    return {
                        **{k: spec[k] for k in ("id", "alias", "pi_provider", "tier", "role", "node", "gpu", "display_endpoint", "optional")},
                        "base_url": url.rsplit("/models", 1)[0],
                        "up": True,
                        "status": "up",
                        "models": mids,
                        "primary_model": mids[0],
                        "engine": "direct-8118",
                        "max_model_len": ctx,
                        "ctx_human": fmt_ctx(ctx),
                        "probe_ms": dms,
                        "metrics": {},
                        "error": None,
                    }
            except Exception:
                pass

    return {
        **{k: spec[k] for k in ("id", "alias", "pi_provider", "tier", "role", "node", "gpu", "display_endpoint", "base_url", "optional")},
        "up": False,
        "status": "down",
        "models": [],
        "primary_model": spec["default_model"],
        "engine": spec["engine_hint"],
        "max_model_len": spec["default_ctx"],
        "ctx_human": fmt_ctx(spec["default_ctx"]),
        "probe_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "metrics": {},
        "error": err or "unreachable",
    }


def _probe_single_engine(spec: Dict[str, Any], timeout: float = 1.0) -> Dict[str, Any]:
    if spec["alias"] == "lfm3-vl":
        return _probe_lfm3_vl(spec, timeout)

    models_url = f"{spec['base_url']}/models"
    body, err, ms = _http_get_text(models_url, timeout=timeout)
    active_base = spec["base_url"]

    # Optional fallback direct URL (e.g., fallback URL if tunnel is offline)
    if not body and spec.get("fallback_base_url"):
        fbody, ferr, fms = _http_get_text(f"{spec['fallback_base_url']}/models", timeout=min(timeout, 0.5))
        if fbody:
            body, err, ms = fbody, None, fms
            active_base = spec["fallback_base_url"]

    models: List[str] = []
    max_len: Optional[int] = None
    engine_owned: str = spec["engine_hint"]
    up = False

    if body:
        try:
            payload = json.loads(body)
            for item in (payload.get("data") or []):
                if isinstance(item, dict) and item.get("id"):
                    models.append(str(item["id"]))
                    if max_len is None and item.get("max_model_len"):
                        max_len = int(item["max_model_len"])
                    if item.get("owned_by"):
                        engine_owned = str(item["owned_by"])
            up = bool(models)
        except Exception as exc:
            err = f"JSONError: {exc}"

    metrics: Dict[str, Any] = {}
    if up and spec.get("metrics_url"):
        mbody, _, _ = _http_get_text(spec["metrics_url"], timeout=min(timeout, 0.9), max_bytes=524288)
        if mbody:
            metrics = parse_prometheus_metrics(mbody)

    ctx_val = max_len or metrics.get("context_len") or spec["default_ctx"]
    return {
        "id": spec["id"],
        "alias": spec["alias"],
        "pi_provider": spec["pi_provider"],
        "tier": spec["tier"],
        "role": spec["role"],
        "node": spec["node"],
        "gpu": spec["gpu"],
        "display_endpoint": spec["display_endpoint"],
        "base_url": active_base,
        "optional": spec["optional"],
        "up": up,
        "status": "up" if up else ("optional_offline" if spec["optional"] else "down"),
        "models": models,
        "primary_model": models[0] if models else spec["default_model"],
        "engine": engine_owned,
        "max_model_len": int(ctx_val) if ctx_val else None,
        "ctx_human": fmt_ctx(int(ctx_val)) if ctx_val else "-",
        "probe_ms": ms,
        "metrics": metrics,
        "error": None if up else (err or "no models returned"),
    }


def list_active_pi_workers(limit: int = 24) -> List[Dict[str, Any]]:
    """Read-only snapshot of active local `pi` / `pi-local` processes (never leaks secrets)."""
    bindings_dir = Path.home() / ".local" / "state" / "pi-thread-bridge" / "bindings"
    workers: List[Dict[str, Any]] = []
    my_pid = os.getpid()
    try:
        proc = subprocess.run(
            ["ps", "-eo", "pid=,ppid=,etime=,pcpu=,rss=,comm=,args="],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode != 0:
            return []
        for raw in proc.stdout.splitlines():
            parts = raw.strip().split(None, 6)
            if len(parts) < 7:
                continue
            pid_s, ppid_s, etime, pcpu, rss_kb, comm, args = parts
            try:
                pid = int(pid_s)
                ppid = int(ppid_s)
                rss_mb = round(int(rss_kb) / 1024.0, 1)
                cpu_pct = float(pcpu)
            except ValueError:
                continue
            if pid == my_pid:
                continue
            # Strictly match `pi` or `pi-local` binaries
            is_pi = comm in ("pi", "pi-local") or bool(re.search(r'(?:^|/)(?:pi|pi-local)(?:\s|$)', args))
            if not is_pi or "local-llm-swarm-mcp" in args or "pgrep" in args:
                continue

            model_hint = "auto"
            m_mod = re.search(r'--model(?:\s+|=)([^\s]+)', args)
            if m_mod:
                model_hint = m_mod.group(1)
            m_prov = re.search(r'--provider(?:\s+|=)([^\s]+)', args)
            prov_hint = m_prov.group(1) if m_prov else ""
            is_worker = ("--worker" in args) or ("--no-session" in args) or ("-p " in args)

            parent_badge = ""
            cwd_hint = ""
            bfile = bindings_dir / f"{pid}.json"
            if bfile.is_file():
                try:
                    bdata = json.loads(bfile.read_text(encoding="utf-8"))
                    if bdata.get("bound"):
                        kind = str(bdata.get("kind") or "")
                        tid = str(bdata.get("target_id") or bdata.get("id") or "")
                        parent_badge = f"{kind}:{tid[:8]}" if kind == "app" else f"{kind}:{tid}"
                    if bdata.get("cwd"):
                        cwd_hint = str(bdata["cwd"])
                except Exception:
                    pass

            workers.append({
                "pid": pid,
                "ppid": ppid,
                "elapsed": etime,
                "cpu_pct": cpu_pct,
                "rss_mb": rss_mb,
                "mode": "worker" if is_worker else "interactive",
                "provider": prov_hint,
                "model": model_hint,
                "parent_badge": parent_badge,
                "cwd": cwd_hint,
            })
            if len(workers) >= limit:
                break
    except Exception:
        return []
    return workers


def probe_all_engines(timeout: float = 1.0, include_workers: bool = True) -> Dict[str, Any]:
    """Parallel 1s probe across all local serving engines."""
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(ENGINE_SPECS) + 1) as ex:
        fut_engines = [ex.submit(_probe_single_engine, spec, timeout) for spec in ENGINE_SPECS]
        fut_workers = ex.submit(list_active_pi_workers) if include_workers else None
        engines = [f.result() for f in fut_engines]
        workers = fut_workers.result() if fut_workers else []

    up_required = sum(1 for e in engines if e["up"] and not e["optional"])
    total_required = sum(1 for e in engines if not e["optional"])
    up_all = sum(1 for e in engines if e["up"])
    agg_tok_s = round(
        sum(float((e.get("metrics") or {}).get("gen_throughput_tok_s") or 0.0) for e in engines if e["up"]),
        1,
    )
    total_running_reqs = sum(
        int((e.get("metrics") or {}).get("running_reqs") or 0) for e in engines if e["up"]
    )
    total_queued_reqs = sum(
        int((e.get("metrics") or {}).get("queued_reqs") or 0) for e in engines if e["up"]
    )

    return {
        "timestamp_utc": _utc_now(),
        "probe_wall_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "summary": {
            "up_required": up_required,
            "total_required": total_required,
            "up_total": up_all,
            "total_endpoints": len(engines),
            "aggregate_gen_tok_s": agg_tok_s,
            "running_reqs": total_running_reqs,
            "queued_reqs": total_queued_reqs,
            "active_pi_workers": len(workers),
        },
        "engines": engines,
        "active_pi_workers": workers,
    }


def format_models_text(snapshot: Dict[str, Any]) -> str:
    """Concise text table for the LLM model context (paired with structuredContent for MCP App UI)."""
    s = snapshot["summary"]
    lines = [
        f"Local LLM Swarm ({snapshot['timestamp_utc']}, probe {snapshot['probe_wall_ms']} ms): "
        f"{s['up_required']}/{s['total_required']} core endpoints UP | "
        f"agg decode {s['aggregate_gen_tok_s']} tok/s | "
        f"reqs {s['running_reqs']} running / {s['queued_reqs']} queued | "
        f"{s['active_pi_workers']} active pi processes",
        "",
        "| Alias | State | Endpoint | Model | Ctx | Decode tok/s | Reqs (R/Q) | KV % | Probe |",
        "| :--- | :---: | :--- | :--- | ---: | ---: | :---: | ---: | ---: |",
    ]
    for e in snapshot["engines"]:
        m = e.get("metrics") or {}
        st = "UP" if e["up"] else ("OPT-OFF" if e["optional"] else "DOWN")
        tok_s = f"{m['gen_throughput_tok_s']:.1f}" if "gen_throughput_tok_s" in m else "-"
        reqs = f"{m.get('running_reqs', '-')}/{m.get('queued_reqs', '-')}" if ("running_reqs" in m or "queued_reqs" in m) else "-"
        kv = f"{m['kv_usage_pct']:.1f}%" if "kv_usage_pct" in m else "-"
        lines.append(
            f"| `{e['alias']}` | {st} | `{e['display_endpoint']}` | `{e['primary_model']}` | "
            f"{e['ctx_human']} | {tok_s} | {reqs} | {kv} | {e['probe_ms']:.1f} ms |"
        )
    return "\n".join(lines)


def resolve_target_model(
    model: str = "auto",
    prompt: str = "",
    snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve model alias / auto / cascade against live endpoints with automatic failover."""
    req = (model or "auto").strip()
    low = req.lower()
    snap = snapshot or probe_all_engines(timeout=1.0, include_workers=False)
    by_alias = {e["alias"]: e for e in snap["engines"]}

    cascade_decision: Optional[Dict[str, Any]] = None
    desired_alias: str

    if low == "cascade":
        cascade_decision = route_prompt(prompt)
        desired_alias = cascade_decision["recommended_model"]
    elif low in ("", "auto"):
        desired_alias = "auto"
    elif low in ALIAS_MAP:
        desired_alias = ALIAS_MAP[low]
    elif "/" in req:
        prov, mid = req.split("/", 1)
        matched = next((e for e in snap["engines"] if e["pi_provider"] == prov), None)
        return {
            "requested": req,
            "resolved_alias": matched["alias"] if matched else prov,
            "pi_provider": prov,
            "pi_model_arg": f"{prov}/{mid}",
            "model_id": mid,
            "base_url": matched["base_url"] if matched else os.environ.get("SWARM_SECONDARY_URL", "http://127.0.0.1:8012/v1"),
            "up": bool(matched and matched["up"]),
            "failover_from": None,
            "cascade_decision": None,
        }
    else:
        # Try matching exact served model ID on live engines
        for e in snap["engines"]:
            if e["up"] and any(m.lower() == low for m in e["models"]):
                return {
                    "requested": req,
                    "resolved_alias": e["alias"],
                    "pi_provider": e["pi_provider"],
                    "pi_model_arg": e["alias"],
                    "model_id": next(m for m in e["models"] if m.lower() == low),
                    "base_url": e["base_url"],
                    "up": True,
                    "failover_from": None,
                    "cascade_decision": None,
                }
        desired_alias = "auto"

    # Load-balanced Qwen4-first routing for `auto` (40 total slots: 32 Qwen4 :8014 + 8 Flash-Next :8012):
    # - Vision / >512K long-ctx tasks prefer `flash-next` (:8012)
    # - Default/orchestrator/worker tasks prefer `qwen4` (:8014, DFlash2 B=8, 32 slots) while running < 24
    # - Automatically overflow to `flash-next` (:8012) when `:8014` has >= 24 running reqs
    ladder = FAILOVER_LADDERS.get(desired_alias, FAILOVER_LADDERS["auto"])
    if desired_alias == "auto":
        q4_eng = by_alias.get("qwen4") or {}
        fn_eng = by_alias.get("flash-next") or {}
        q4_up = bool(q4_eng.get("up"))
        fn_up = bool(fn_eng.get("up"))
        q4_reqs = int((q4_eng.get("metrics") or {}).get("running_reqs") or 0)
        if _VISION_OR_LONG_CTX_RE.search(prompt or ""):
            ladder = ["flash-next", "qwen4", "lfm3"]
        elif q4_up and (q4_reqs < 24 or not fn_up):
            ladder = ["qwen4", "flash-next", "lfm3"]
        else:
            ladder = ["flash-next", "qwen4", "lfm3"]

    chosen: Optional[Dict[str, Any]] = None
    for cand in ladder:
        e = by_alias.get(cand)
        if e and e["up"]:
            chosen = e
            break

    if chosen is None:
        # All probed engines down — return primary target honestly marked up=False
        fallback_alias = "flash-next" if desired_alias == "auto" else desired_alias
        chosen = by_alias.get(fallback_alias) or by_alias["flash-next"]

    failover_from = None
    if desired_alias != "auto" and chosen["alias"] != desired_alias:
        failover_from = desired_alias

    return {
        "requested": req,
        "resolved_alias": chosen["alias"],
        "pi_provider": chosen["pi_provider"],
        "pi_model_arg": chosen["alias"],
        "model_id": chosen["primary_model"],
        "base_url": chosen["base_url"],
        "up": bool(chosen["up"]),
        "failover_from": failover_from,
        "cascade_decision": cascade_decision,
    }
