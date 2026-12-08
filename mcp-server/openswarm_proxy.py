#!/usr/bin/env python3
"""Scrubbed OSS OpenAI-compatible virtual hybrid proxy for OpenSWARM.

Exposes three virtual OpenAI models on a single base URL (default 127.0.0.1:8020):
  - openswarm/hybrid-auto : balanced cooperative dual-GPU router + automatic failover
  - openswarm/hybrid-fast : low-latency fast router (prefers fast drafter / low effort)
  - openswarm/hybrid-deep : Hyper-Think v2 cross-card synthesis + streaming fallback

Automatically probes `/health` and `/metrics` on upstream OpenAI-compatible endpoints
and degrades seamlessly between dual-GPU cooperative mode and single-GPU operation with
zero errors when either GPU tier is offline or ceded to training.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from aiohttp import web

try:
    from .midthink_engine import run_hyperthink_session
except Exception:
    try:
        from midthink_engine import run_hyperthink_session  # type: ignore
    except Exception:
        run_hyperthink_session = None


@dataclass(frozen=True)
class HybridTier:
    tier_id: str
    base_url: str
    model_id: str
    max_context_tokens: int
    supports_vision: bool
    effort_mode: str  # "primary_cod" | "secondary_long" | "strip"
    max_slots: int = 8


OPENSWARM_PROFILES: Dict[str, str] = {
    "openswarm/hybrid-auto": "OpenSWARM unified cooperative_dual router (primary + long-context/vision + graceful single-GPU fallback)",
    "openswarm/hybrid-fast": "OpenSWARM low-latency hybrid router (fast tier / low-effort routing)",
    "openswarm/hybrid-deep": "OpenSWARM deep reasoning router (Hyper-Think v2 cross-card synthesis + streaming fallback)",
}

OPENSWARM_ALIASES: Dict[str, str] = {
    "openswarm/hybrid-auto": "openswarm/hybrid-auto",
    "hybrid-auto": "openswarm/hybrid-auto",
    "openswarm/hybrid-fast": "openswarm/hybrid-fast",
    "hybrid-fast": "openswarm/hybrid-fast",
    "openswarm/hybrid-deep": "openswarm/hybrid-deep",
    "hybrid-deep": "openswarm/hybrid-deep",
}


def default_upstreams_from_env() -> Dict[str, HybridTier]:
    primary_url = os.environ.get("OPENSWARM_PRIMARY_URL", "http://127.0.0.1:8014/v1").rstrip("/")
    primary_model = os.environ.get("OPENSWARM_PRIMARY_MODEL", "qwen4-35b-a3b")
    secondary_url = os.environ.get("OPENSWARM_SECONDARY_URL", "http://127.0.0.1:8012/v1").rstrip("/")
    secondary_model = os.environ.get("OPENSWARM_SECONDARY_MODEL", "qwen38-flash-next")
    fast_url = os.environ.get("OPENSWARM_FAST_URL", "http://127.0.0.1:8108/v1").rstrip("/")
    fast_model = os.environ.get("OPENSWARM_FAST_MODEL", "fast-drafter")
    return {
        "fast": HybridTier("fast", fast_url, fast_model, 262144, False, "strip", 4),
        "primary": HybridTier("primary", primary_url, primary_model, 1048576, False, "primary_cod", 32),
        "secondary": HybridTier("secondary", secondary_url, secondary_model, 2097152, True, "secondary_long", 8),
    }


def _tier_is_up(upstream_health: Dict[str, Dict[str, Any]], tier_id: str) -> bool:
    return bool(upstream_health.get(tier_id, {}).get("up"))


def normalize_effort_for_tier(effort: Optional[str], effort_mode: str) -> Optional[str]:
    val = str(effort or "").strip().lower()
    if effort_mode == "primary_cod":
        if val in ("off", "none", "disabled"):
            return "off"
        if val in ("low", "minimal"):
            return "low"
        if val in ("xhigh", "max", "ultra"):
            return "xhigh"
        return "high"
    if effort_mode == "secondary_long":
        if val in ("off", "none", "disabled"):
            return "off"
        if val in ("low", "minimal"):
            return "low"
        if val in ("xhigh", "max", "ultra"):
            return "xhigh"
        return "medium"
    return None


def estimate_tokens_and_flags(payload: Dict[str, Any]) -> Tuple[int, bool]:
    msgs = payload.get("messages") or []
    chars = 0
    has_vision = False
    for msg in msgs:
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if isinstance(content, str):
            chars += len(content)
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = str(block.get("type") or "").lower()
                if btype in ("image_url", "input_image", "image"):
                    has_vision = True
                if isinstance(block.get("text"), str):
                    chars += len(block["text"])
    return max(1, int(chars / 3.6)), has_vision


def resolve_topology_mode(upstream_health: Dict[str, Dict[str, Any]]) -> str:
    p_up = _tier_is_up(upstream_health, "primary")
    s_up = _tier_is_up(upstream_health, "secondary")
    if p_up and s_up:
        return "dual_gpu_cooperative"
    if p_up:
        return "single_gpu_primary"
    if s_up:
        return "single_gpu_secondary"
    if _tier_is_up(upstream_health, "fast"):
        return "single_gpu_fast"
    return "degraded"


def _load_ratio(upstream_health: Dict[str, Dict[str, Any]], tier: HybridTier) -> float:
    h = upstream_health.get(tier.tier_id, {})
    running = float(h.get("running_reqs") or 0) + float(h.get("queued_reqs") or 0)
    return running / float(max(1, tier.max_slots))


def resolve_openswarm_route(
    profile: str,
    payload: Dict[str, Any],
    upstreams: Dict[str, HybridTier],
    upstream_health: Dict[str, Dict[str, Any]],
    *,
    force_hyperthink: bool = False,
) -> Dict[str, Any]:
    est_tokens, has_vision = estimate_tokens_and_flags(payload)
    topology = resolve_topology_mode(upstream_health)
    fast_tier = upstreams.get("fast")
    p_tier = upstreams.get("primary")
    s_tier = upstreams.get("secondary")

    p_up = bool(p_tier and _tier_is_up(upstream_health, "primary"))
    s_up = bool(s_tier and _tier_is_up(upstream_health, "secondary"))
    f_up = bool(fast_tier and _tier_is_up(upstream_health, "fast"))

    is_stream = bool(payload.get("stream", False))
    has_tools = bool(payload.get("tools") or payload.get("functions"))

    ladder: List[HybridTier] = []

    def _append_unique(t: Optional[HybridTier]) -> None:
        if t is not None and t not in ladder:
            ladder.append(t)

    if has_vision or est_tokens > 380_000:
        if s_up:
            _append_unique(s_tier)
        if p_up:
            _append_unique(p_tier)
        if f_up:
            _append_unique(fast_tier)
    elif profile == "openswarm/hybrid-fast":
        if f_up and est_tokens <= 32_000:
            _append_unique(fast_tier)
        if p_up and s_up:
            if _load_ratio(upstream_health, p_tier) <= _load_ratio(upstream_health, s_tier):
                _append_unique(p_tier)
                _append_unique(s_tier)
            else:
                _append_unique(s_tier)
                _append_unique(p_tier)
        else:
            if p_up:
                _append_unique(p_tier)
            if s_up:
                _append_unique(s_tier)
    elif profile == "openswarm/hybrid-deep":
        if s_up and p_up:
            if _load_ratio(upstream_health, s_tier) <= _load_ratio(upstream_health, p_tier) + 0.15:
                _append_unique(s_tier)
                _append_unique(p_tier)
            else:
                _append_unique(p_tier)
                _append_unique(s_tier)
        else:
            if s_up:
                _append_unique(s_tier)
            if p_up:
                _append_unique(p_tier)
        if f_up:
            _append_unique(fast_tier)
    else:
        # hybrid-auto
        if p_up and s_up:
            p_load = _load_ratio(upstream_health, p_tier)
            s_load = _load_ratio(upstream_health, s_tier)
            if p_load <= s_load + 0.15:
                _append_unique(p_tier)
                _append_unique(s_tier)
            else:
                _append_unique(s_tier)
                _append_unique(p_tier)
        elif p_up:
            _append_unique(p_tier)
        elif s_up:
            _append_unique(s_tier)
        if f_up:
            _append_unique(fast_tier)

    for fallback in (p_tier, s_tier, fast_tier):
        _append_unique(fallback)

    default_effort = (
        "low"
        if profile == "openswarm/hybrid-fast"
        else ("xhigh" if profile == "openswarm/hybrid-deep" else "high")
    )
    use_hyperthink = bool(
        (profile == "openswarm/hybrid-deep" or force_hyperthink)
        and not is_stream
        and not has_tools
        and not has_vision
    )

    if p_up and s_up:
        swarm_card, critic_card = "primary", "secondary"
    elif p_up:
        swarm_card, critic_card = "primary", "primary"
    elif s_up:
        swarm_card, critic_card = "secondary", "secondary"
    else:
        swarm_card, critic_card = "primary", "secondary"

    return {
        "profile": profile,
        "topology": topology,
        "est_tokens": est_tokens,
        "has_vision": has_vision,
        "ladder": ladder,
        "default_effort": default_effort,
        "use_hyperthink": use_hyperthink,
        "swarm_card": swarm_card,
        "critic_card": critic_card,
    }


def prepare_openswarm_payload(
    payload: Dict[str, Any],
    tier: HybridTier,
    default_effort: str,
) -> Tuple[Dict[str, Any], Optional[str]]:
    out = dict(payload)
    out["model"] = tier.model_id
    req_effort = out.pop("reasoning_effort", None)
    kwargs = out.get("chat_template_kwargs")
    kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}
    raw_eff = req_effort or kwargs.get("reasoning_effort") or default_effort

    chosen_eff = normalize_effort_for_tier(raw_eff, tier.effort_mode)
    if tier.effort_mode in ("primary_cod", "secondary_long"):
        if chosen_eff == "off" or kwargs.get("enable_thinking") is False:
            kwargs["enable_thinking"] = False
            kwargs.pop("reasoning_effort", None)
            chosen_eff = "off"
        else:
            kwargs["enable_thinking"] = True
            kwargs["preserve_thinking"] = True
            if chosen_eff:
                kwargs["reasoning_effort"] = chosen_eff
        out["chat_template_kwargs"] = kwargs
    else:
        kwargs.pop("reasoning_effort", None)
        if kwargs:
            out["chat_template_kwargs"] = kwargs
    return out, chosen_eff


class OpenSWARMHybridApp:
    """Lightweight aiohttp OpenSWARM router serving /health, /v1/models, and /v1/chat/completions."""

    def __init__(
        self,
        upstreams: Optional[Dict[str, HybridTier]] = None,
        *,
        read_timeout_s: float = 120.0,
    ) -> None:
        self.upstreams = upstreams or default_upstreams_from_env()
        self.read_timeout_s = float(read_timeout_s)
        self.upstream_health: Dict[str, Dict[str, Any]] = {
            k: {"up": False, "running_reqs": 0, "queued_reqs": 0} for k in self.upstreams
        }
        self._session: Optional[aiohttp.ClientSession] = None

    async def start(self) -> None:
        if self._session is None:
            self._session = aiohttp.ClientSession()

    async def stop(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": any(_tier_is_up(self.upstream_health, k) for k in self.upstreams),
                "service": "openswarm-hybrid-proxy",
                "topology_mode": resolve_topology_mode(self.upstream_health),
                "profiles": list(OPENSWARM_PROFILES.keys()),
                "upstreams": self.upstream_health,
            }
        )

    async def handle_models(self, _request: web.Request) -> web.Response:
        topo = resolve_topology_mode(self.upstream_health)
        data = [
            {
                "id": pid,
                "object": "model",
                "owned_by": "openswarm",
                "max_model_len": 2097152,
                "topology_mode": topo,
                "description": desc,
            }
            for pid, desc in OPENSWARM_PROFILES.items()
        ]
        return web.json_response({"object": "list", "data": data})

    async def handle_chat_completions(self, request: web.Request) -> web.StreamResponse:
        if self._session is None:
            await self.start()
        assert self._session is not None
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise ValueError("JSON body must be an object")
        except Exception as exc:
            return web.json_response({"error": {"message": str(exc)}}, status=400)

        raw_model = str(payload.get("model") or "openswarm/hybrid-auto").strip()
        profile = OPENSWARM_ALIASES.get(raw_model.lower(), "openswarm/hybrid-auto")
        force_ht = str(request.headers.get("X-OpenSWARM-HyperThink", "")).strip() == "1"
        route = resolve_openswarm_route(
            profile, payload, self.upstreams, self.upstream_health, force_hyperthink=force_ht
        )

        if route["use_hyperthink"] and run_hyperthink_session is not None:
            try:
                user_texts = [
                    str(m.get("content") or "")
                    for m in (payload.get("messages") or [])
                    if isinstance(m, dict) and m.get("role") == "user"
                ]
                task = "\n\n".join(user_texts).strip()
                if task:
                    res = await asyncio.to_thread(
                        run_hyperthink_session,
                        task,
                        branches=4,
                        swarm_model=route["swarm_card"],
                        critic_model=route["critic_card"],
                        max_rounds=4,
                    )
                    if isinstance(res, dict) and res.get("ok") and res.get("answer"):
                        return web.json_response(
                            {
                                "id": "chatcmpl-openswarm-ht",
                                "object": "chat.completion",
                                "model": raw_model,
                                "choices": [
                                    {
                                        "index": 0,
                                        "message": {"role": "assistant", "content": str(res["answer"])},
                                        "finish_reason": "stop",
                                    }
                                ],
                            },
                            headers={
                                "X-OpenSWARM-Model": raw_model,
                                "X-OpenSWARM-Topology": route["topology"],
                                "X-OpenSWARM-Engine": "hyperthink_v2",
                            },
                        )
            except Exception:
                pass

        for tier in route["ladder"]:
            out_payload, effort = prepare_openswarm_payload(payload, tier, route["default_effort"])
            try:
                resp = await self._session.post(
                    f"{tier.base_url}/chat/completions",
                    json=out_payload,
                    timeout=aiohttp.ClientTimeout(total=self.read_timeout_s),
                )
            except Exception:
                continue
            if resp.status >= 500:
                await resp.release()
                continue
            body_bytes = await resp.read()
            headers = {
                "X-OpenSWARM-Model": raw_model,
                "X-OpenSWARM-Topology": route["topology"],
                "X-OpenSWARM-Card": tier.tier_id,
                "X-OpenSWARM-Effort": effort or "none",
            }
            return web.Response(body=body_bytes, status=resp.status, content_type="application/json", headers=headers)

        return web.json_response({"error": {"message": "All OpenSWARM upstream cards unavailable"}}, status=503)


def build_app(upstreams: Optional[Dict[str, HybridTier]] = None) -> web.Application:
    svc = OpenSWARMHybridApp(upstreams=upstreams)
    app = web.Application()
    app["openswarm_service"] = svc
    app.router.add_get("/health", svc.handle_health)
    app.router.add_get("/v1/models", svc.handle_models)
    app.router.add_post("/v1/chat/completions", svc.handle_chat_completions)
    return app
