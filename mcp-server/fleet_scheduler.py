#!/usr/bin/env python3
"""Dynamic N-Card Fleet Registry & Weighted Least-Loaded Multi-Card Scheduler.

Fixes single-card stampeding and hardcoded 2-GPU routing by combining:
  1. Built-in cards + optional user-configured N-card fleet (`SWARM_FLEET_CONFIG` /
     `~/.config/local-llm-swarm/fleet.json` / `SWARM_EXTRA_CARDS` JSON env);
  2. Live Prometheus telemetry (`running_reqs`, `queued_reqs`, `kv_usage_pct`,
     `gen_throughput_tok_s`) merged with flock-tracked in-flight reservations
     (`reserved_by_card`) so parallel fanouts never stampede a single card;
  3. Accurate task capability detection (no false positives on `"1m"`/`"2m"` prose);
  4. Topology-aware role affinity (`qwen4_primary`, `cooperative_dual`,
     `multi_card_spread`, `hybrid_external`);
  5. Automatic cross-card independent verifier placement (`exclude_card_ids`).
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse

DEFAULT_FLEET_CONFIG_PATH = Path.home() / ".config" / "local-llm-swarm" / "fleet.json"

DEFAULT_CARD_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "qwen4": {
        "max_slots": 32,
        "capabilities": ["reasoning", "coding", "fast_scout", "orchestrate", "tools"],
        "role_weight": 1.0,
    },
    "flash-next": {
        "max_slots": 8,
        "capabilities": ["reasoning", "coding", "vision", "long_ctx", "orchestrate", "tools"],
        "role_weight": 1.0,
    },
    "lfm3": {
        "max_slots": 16,
        "capabilities": ["fast_scout", "routine"],
        "role_weight": 0.65,
    },
    "lfm3-vl": {
        "max_slots": 4,
        "capabilities": ["vision"],
        "role_weight": 0.7,
    },
    "cascade": {
        "max_slots": 32,
        "capabilities": ["proxy"],
        "role_weight": 0.2,
    },
}

_VISION_FILE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".pdf"})
_EXPLICIT_VISION_RE = re.compile(
    r"(?:\bsee-image\b|\bmultimodal\b|\bvisual\s+(?:audit|inspect|check|review|qa)\b|"
    r"\b(?:inspect|read|describe|view|analyze|audit)\s+(?:the\s+)?(?:screenshot|image|chart|figure|plot|diagram|photo|pdf)\b|"
    r"(?:/[\w./-]+\.(?:png|jpe?g|webp|gif|pdf)\b))",
    re.I,
)
_EXPLICIT_LONG_CTX_RE = re.compile(
    r"(?:\b(?:>\s*512k|1\.?5m\s+tokens?|2m\s+(?:context|tokens?|yarn)|full\s+2m|ultra[- ]long\s+context)\b)",
    re.I,
)

ORCHESTRATOR_ROLES = frozenset({"orchestrator", "coordinator"})
FAST_SCOUT_ROLES = frozenset({"explorer", "researcher"})
VERIFIER_ROLES = frozenset({"verifier", "auditor", "reviewer"})


def enrich_card_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Attach canonical multi-card scheduler metadata (`max_slots`, `capabilities`, `card_id`)."""
    out = dict(spec)
    alias = str(out.get("alias") or out.get("id") or "card").strip().lower()
    defaults = DEFAULT_CARD_DEFAULTS.get(alias, {})

    out["card_id"] = str(out.get("card_id") or out.get("id") or alias)
    out["max_slots"] = max(1, int(out.get("max_slots") or defaults.get("max_slots") or 8))

    caps_raw = out.get("capabilities")
    if isinstance(caps_raw, (list, tuple, set)) and caps_raw:
        caps = [str(c).strip().lower() for c in caps_raw if str(c).strip()]
    else:
        caps = list(defaults.get("capabilities") or ["reasoning", "coding", "tools"])
        if int(out.get("default_ctx") or 0) >= 1_500_000 and "long_ctx" not in caps:
            caps.append("long_ctx")
    out["capabilities"] = sorted(set(caps))
    out["role_weight"] = float(out.get("role_weight") or defaults.get("role_weight") or 1.0)
    return out


def _normalize_user_card(raw: Dict[str, Any], idx: int) -> Optional[Dict[str, Any]]:
    """Validate and normalize one user-defined card from `fleet.json` or `SWARM_EXTRA_CARDS`."""
    if not isinstance(raw, dict):
        return None
    base_url = str(raw.get("base_url") or "").strip()
    if not base_url:
        return None
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None

    alias = str(raw.get("alias") or raw.get("id") or f"card-{idx}").strip().lower()
    cid = str(raw.get("id") or f"custom-{alias}-{idx}").strip()
    port = int(raw.get("port") or parsed.port or (443 if parsed.scheme == "https" else 80))
    metrics_url = raw.get("metrics_url")
    if metrics_url is None:
        metrics_url = base_url.rstrip("/").removesuffix("/v1") + "/metrics"
    model = str(raw.get("default_model") or raw.get("model") or alias).strip()
    ctx = int(raw.get("default_ctx") or raw.get("ctx_tokens") or 262144)

    card: Dict[str, Any] = {
        "id": cid,
        "card_id": cid,
        "alias": alias,
        "pi_provider": str(raw.get("pi_provider") or alias),
        "tier": str(raw.get("tier") or "tier2"),
        "role": str(raw.get("role") or f"Custom GPU Card ({alias})"),
        "host": parsed.hostname,
        "port": port,
        "display_endpoint": str(raw.get("display_endpoint") or f"{parsed.hostname}:{port}"),
        "base_url": base_url,
        "metrics_url": str(metrics_url) if metrics_url else None,
        "default_model": model,
        "default_ctx": ctx,
        "max_slots": max(1, int(raw.get("max_slots") or raw.get("slots") or 16)),
        "capabilities": raw.get("capabilities") or ["reasoning", "coding", "fast_scout", "orchestrate", "tools"],
        "valid_efforts": tuple(raw.get("valid_efforts") or ("off", "low", "high", "xhigh")),
        "node": str(raw.get("node") or parsed.hostname),
        "gpu": str(raw.get("gpu") or f"Card {idx}"),
        "engine_hint": str(raw.get("engine_hint") or "openai-compatible"),
        "optional": bool(raw.get("optional", True)),
        "role_weight": float(raw.get("role_weight") or 1.0),
    }
    return enrich_card_spec(card)


def load_extra_card_specs(
    config_path: Optional[Path] = None,
    extra_cards_json: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Load optional user-configured N-card endpoints from JSON config and/or env."""
    cards: List[Dict[str, Any]] = []
    cfg_p = config_path
    if cfg_p is None:
        env_p = os.environ.get("SWARM_FLEET_CONFIG", "").strip()
        cfg_p = Path(env_p).expanduser() if env_p else DEFAULT_FLEET_CONFIG_PATH

    raw_items: List[Any] = []
    if cfg_p and cfg_p.is_file():
        try:
            loaded = json.loads(cfg_p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("cards"), list):
                raw_items.extend(loaded["cards"])
            elif isinstance(loaded, list):
                raw_items.extend(loaded)
        except (OSError, json.JSONDecodeError) as exc:
            sys.stderr.write(f"[fleet_scheduler] warning: ignoring malformed fleet config {cfg_p}: {exc}\n")

    raw_env = extra_cards_json if extra_cards_json is not None else os.environ.get("SWARM_EXTRA_CARDS", "").strip()
    if raw_env:
        try:
            parsed = json.loads(raw_env)
            if isinstance(parsed, list):
                raw_items.extend(parsed)
            elif isinstance(parsed, dict) and isinstance(parsed.get("cards"), list):
                raw_items.extend(parsed["cards"])
        except json.JSONDecodeError as exc:
            sys.stderr.write(f"[fleet_scheduler] warning: ignoring malformed SWARM_EXTRA_CARDS JSON: {exc}\n")

    seen_ids: Set[str] = set()
    for idx, item in enumerate(raw_items, start=1):
        norm = _normalize_user_card(item, idx)
        if norm and norm["id"] not in seen_ids:
            seen_ids.add(norm["id"])
            cards.append(norm)
    return cards


def detect_task_requirements(
    task: str,
    *,
    files: Optional[Sequence[str]] = None,
    role: str = "implementer",
    mode: str = "single",
) -> Dict[str, Any]:
    """Classify true vision / long-context / orchestration requirements without false positives."""
    task_s = task or ""
    file_list = [str(f).strip() for f in (files or []) if str(f).strip()]
    has_vision_file = any(Path(f).suffix.lower() in _VISION_FILE_EXTS for f in file_list)
    role_l = (role or "implementer").strip().lower()
    mode_l = (mode or "single").strip().lower()
    is_orchestrator = (mode_l == "orchestrate") or (role_l in ORCHESTRATOR_ROLES)
    is_fast_scout = (role_l in FAST_SCOUT_ROLES) and not is_orchestrator
    is_verifier = role_l in VERIFIER_ROLES

    # For text-based verifiers/auditors, worker answers often mention `.png`/`.pdf` filenames in prose.
    # Require explicit image file attachments (`files=[...]`) before forcing vision-card affinity,
    # otherwise cross-card `exclude_card_ids` gets silently overridden back onto the same card!
    needs_vision = has_vision_file or (not is_verifier and bool(_EXPLICIT_VISION_RE.search(task_s)))
    needs_long_ctx = (len(task_s) >= 180_000) or bool(_EXPLICIT_LONG_CTX_RE.search(task_s))

    return {
        "needs_vision": needs_vision,
        "needs_long_ctx": needs_long_ctx,
        "is_orchestrator": is_orchestrator,
        "is_fast_scout": is_fast_scout,
        "is_verifier": is_verifier,
        "role": role_l,
        "mode": mode_l,
    }


def compute_card_load_stats(
    engine: Dict[str, Any],
    reserved_by_card: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Compute real effective load across Prometheus live telemetry + in-flight reservations."""
    e = enrich_card_spec(engine)
    m = e.get("metrics") or {}
    cid = str(e["card_id"])
    alias = str(e.get("alias") or cid)
    max_slots = max(1, int(e["max_slots"]))
    running = int(m.get("running_reqs") or 0)
    queued = int(m.get("queued_reqs") or 0)
    kv_pct = float(m.get("kv_usage_pct") or 0.0)
    tok_s = float(m.get("gen_throughput_tok_s") or 0.0)

    res_map = reserved_by_card or {}
    reserved = int(res_map.get(cid, 0))
    if alias != cid:
        reserved = max(reserved, int(res_map.get(alias, 0)))

    # Avoid double-counting: live running_reqs may already reflect part of reserved
    effective_active = max(running + queued, reserved) + min(queued, reserved)
    free_slots = max(0, max_slots - effective_active)
    load_ratio = (effective_active / float(max_slots)) + 0.45 * (kv_pct / 100.0)
    return {
        "card_id": cid,
        "alias": alias,
        "up": bool(e.get("up")),
        "max_slots": max_slots,
        "running_reqs": running,
        "queued_reqs": queued,
        "reserved": reserved,
        "effective_active": effective_active,
        "free_slots": free_slots,
        "kv_usage_pct": round(kv_pct, 2),
        "gen_throughput_tok_s": round(tok_s, 1),
        "load_ratio": round(load_ratio, 4),
        "capabilities": list(e["capabilities"]),
    }


def compute_fleet_concurrency_budget(
    engines: Sequence[Dict[str, Any]],
    reserved_by_card: Optional[Dict[str, int]] = None,
    *,
    hard_cap: int = 48,
) -> Dict[str, Any]:
    """Compute aggregate multi-card slot budget & recommended wave concurrency."""
    card_stats: List[Dict[str, Any]] = []
    total_slots = 0
    total_free = 0
    healthy_worker_cards = 0

    for raw in engines:
        e = enrich_card_spec(raw)
        if "proxy" in e["capabilities"]:
            continue
        if not e.get("up"):
            continue
        st = compute_card_load_stats(e, reserved_by_card)
        # Exclude vision-only small cards from general text concurrency sum
        if set(st["capabilities"]) == {"vision"}:
            continue
        card_stats.append(st)
        total_slots += st["max_slots"]
        total_free += st["free_slots"]
        healthy_worker_cards += 1

    recommended = max(1, min(total_free if total_free > 0 else total_slots, int(hard_cap)))
    return {
        "healthy_cards": healthy_worker_cards,
        "total_slots": total_slots,
        "total_free_slots": total_free,
        "recommended_concurrency": recommended,
        "cards": card_stats,
    }


def select_fleet_card(
    engines: Sequence[Dict[str, Any]],
    *,
    role: str = "implementer",
    mode: str = "single",
    topology: str = "qwen4_primary",
    task: str = "",
    files: Optional[Sequence[str]] = None,
    requested_model: str = "auto",
    reserved_by_card: Optional[Dict[str, int]] = None,
    exclude_card_ids: Optional[Iterable[str]] = None,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Select the best live GPU card using weighted least-loaded multi-card scoring.

    Returns `(chosen_engine_dict, decision_trace)` with full transparent score breakdown.
    """
    reqs = detect_task_requirements(task, files=files, role=role, mode=mode)
    topo = (topology or "qwen4_primary").strip().lower()
    excl = {str(x).strip().lower() for x in (exclude_card_ids or []) if str(x).strip()}
    req_low = (requested_model or "auto").strip().lower()

    enriched = [enrich_card_spec(e) for e in engines]
    live_cards = [
        e for e in enriched
        if e.get("up") and "proxy" not in e["capabilities"]
    ]
    if not live_cards:
        return None, {"reason": "no_healthy_cards", "topology": topo, "requirements": reqs, "candidates": []}

    # Explicit model/alias/card_id request overrides auto scoring if healthy
    if req_low not in ("", "auto", "cascade"):
        for e in live_cards:
            keys = {
                str(e["card_id"]).lower(),
                str(e.get("alias") or "").lower(),
                str(e.get("primary_model") or "").lower(),
                *(str(m).lower() for m in (e.get("models") or [])),
            }
            if req_low in keys:
                st = compute_card_load_stats(e, reserved_by_card)
                return e, {
                    "reason": f"explicit_target:{requested_model}",
                    "topology": topo,
                    "requirements": reqs,
                    "chosen_card": st,
                    "candidates": [st],
                }

    # Filter out vision-only cards for non-vision tasks
    capable = [
        e for e in live_cards
        if reqs["needs_vision"] or set(e["capabilities"]) != {"vision"}
    ]
    if not capable:
        capable = list(live_cards)

    # Filter to vision-capable cards if vision is required
    if reqs["needs_vision"]:
        vis = [e for e in capable if "vision" in e["capabilities"]]
        if vis:
            capable = vis

    # Filter out routine-only small models (e.g. LFM3-1.7B) for heavy coding/orchestration/verification
    # when stronger reasoning cards are healthy
    if not reqs["is_fast_scout"] and not reqs["needs_vision"]:
        strong = [e for e in capable if "reasoning" in e["capabilities"] or "coding" in e["capabilities"]]
        if strong:
            capable = strong

    # Cross-card independence: exclude worker's card for independent verification / failover if an alt exists
    preferred_pool = [
        e for e in capable
        if str(e["card_id"]).lower() not in excl and str(e.get("alias") or "").lower() not in excl
    ]
    used_exclusion = bool(preferred_pool and excl)
    pool = preferred_pool if preferred_pool else capable

    scored: List[Tuple[float, Dict[str, Any], Dict[str, Any]]] = []
    for e in pool:
        st = compute_card_load_stats(e, reserved_by_card)
        caps = set(e["capabilities"])
        alias = str(e.get("alias") or "").lower()
        tier = str(e.get("tier") or "").lower()

        # Lower score = better placement!
        # Base cost: effective utilization across slots + KV pressure
        score = st["load_ratio"]

        # Slight reward for higher slot capacity (breaks ties toward 32-slot cards over 8-slot cards)
        score -= min(0.12, st["max_slots"] / 256.0)

        # Capability bonuses
        if reqs["needs_long_ctx"] and ("long_ctx" in caps or int(e.get("default_ctx") or 0) >= 1_500_000):
            score -= 0.45
        if reqs["needs_vision"] and "vision" in caps:
            # Prefer full multimodal reasoning (flash-next) over OCR-only vision if orchestrating/coding
            if "reasoning" in caps:
                score -= 0.35
            else:
                score -= 0.15

        # Topology & role affinity
        if topo == "multi_card_spread":
            # Pure proportional multi-card spreading:
            # Score by CURRENT utilization (`effective_active / max_slots`) so ANY idle
            # healthy card (`0.0`) is utilized immediately before doubling up on a busy card,
            # while steady-state load still balances strictly in proportion to `max_slots`!
            cur_slot_load = (st["effective_active"] / float(st["max_slots"])) + 0.45 * (st["kv_usage_pct"] / 100.0)
            score = cur_slot_load - min(0.01, st["max_slots"] / 4096.0)
            if reqs["needs_long_ctx"] and "long_ctx" in caps:
                score -= 0.35
            if reqs["needs_vision"] and "vision" in caps:
                score -= 0.35
            if reqs["is_orchestrator"] and "orchestrate" in caps:
                score -= 0.005
        elif topo == "cooperative_dual":
            if reqs["is_orchestrator"]:
                # Non-blocking orchestrator prefers 2M+vision card (flash-next / tier3) when not saturated
                if ("long_ctx" in caps or tier == "tier3" or alias == "flash-next") and st["load_ratio"] < 0.75:
                    score -= 0.35
            else:
                # Empirically proven F3 benchmark routing: d=1/d=2 execution & verification workers strongly
                # prefer high-slot fast execution cards (qwen4 / tier2: 32 slots, 0% XML leaks, 10.9x fewer TOs)
                if (alias == "qwen4" or tier == "tier2" or st["max_slots"] >= 16) and st["load_ratio"] < 0.78:
                    score -= 0.38
        elif topo == "qwen4_primary":
            # Balanced Qwen4-first: use Qwen4 when light, then spill fast scouts/overflow cleanly onto Flash-Next (:8012)
            # instead of starving GPU2 until Qwen4 hits 78% (25 slots)!
            if not reqs["needs_vision"] and not reqs["needs_long_ctx"]:
                spill_threshold = 0.14 if (reqs["is_fast_scout"] or reqs["is_verifier"]) else 0.35
                if (alias == "qwen4" or st["max_slots"] >= 16) and st["load_ratio"] < spill_threshold:
                    score -= 0.36
        else:
            # hybrid_external or unknown: balanced Qwen4-first with smooth multi-card spillover
            if (alias == "qwen4" or st["max_slots"] >= 16) and st["load_ratio"] < 0.35:
                score -= 0.22

        # Fast-scout bonus for high-slot fast engines
        if reqs["is_fast_scout"] and "fast_scout" in caps:
            score -= 0.10

        # Penalize saturated cards steeply so work ALWAYS spills to healthy idle cards
        if st["free_slots"] <= 0:
            score += 1.50

        st_with_score = dict(st)
        st_with_score["placement_score"] = round(score, 4)
        scored.append((score, e, st_with_score))

    scored.sort(key=lambda t: (t[0], -t[2]["free_slots"], -t[2]["max_slots"], t[2]["card_id"]))
    best_score, chosen, best_st = scored[0]
    reason_parts = [f"topology={topo}", f"role={reqs['role']}", f"mode={reqs['mode']}", f"score={best_score:.3f}"]
    if used_exclusion:
        reason_parts.append(f"cross_card_excl={sorted(excl)}")
    if reqs["needs_vision"]:
        reason_parts.append("vision")
    if reqs["needs_long_ctx"]:
        reason_parts.append("long_ctx")

    return chosen, {
        "reason": " | ".join(reason_parts),
        "topology": topo,
        "requirements": reqs,
        "cross_card_independent": used_exclusion,
        "chosen_card": best_st,
        "candidates": [t[2] for t in scored],
    }
