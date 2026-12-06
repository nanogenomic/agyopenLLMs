#!/usr/bin/env python3
# Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
"""Zero-backbone heuristic 3-tier prompt complexity pre-router (<150 us, pure Python)."""
from __future__ import annotations

import os
import re
import time
from typing import Any, Dict

DEFAULT_T1_CUT = float(os.environ.get("SWARM_CASCADE_T1_CUT", "0.22"))
DEFAULT_T2_CUT = float(os.environ.get("SWARM_CASCADE_T2_CUT", "0.42"))
CTX_TIER2_MIN_TOKENS = 64_000
CTX_TIER3_MIN_TOKENS = 192_000

TIER_SPECS: Dict[int, Dict[str, str]] = {
    1: {
        "tier": "tier1",
        "alias": "lfm3",
        "model_id": os.environ.get("SWARM_TIER1_MODEL", "LFM3-1.7B"),
        "provider": "tier1",
        "endpoint": os.environ.get("SWARM_TIER1_URL", "http://127.0.0.1:8108/v1"),
        "label": "Tier-1 Fast Routine (:8108)",
    },
    2: {
        "tier": "tier2",
        "alias": "qwen4",
        "model_id": os.environ.get("SWARM_PRIMARY_MODEL", "qwen4-35b-a3b"),
        "provider": "gpu1",
        "endpoint": os.environ.get("SWARM_PRIMARY_URL", "http://127.0.0.1:8014/v1"),
        "label": "Tier-2 Primary MoE (:8014)",
    },
    3: {
        "tier": "tier3",
        "alias": "flash-next",
        "model_id": os.environ.get("SWARM_SECONDARY_MODEL", "qwen38-flash-next"),
        "provider": "gpu2",
        "endpoint": os.environ.get("SWARM_SECONDARY_URL", "http://127.0.0.1:8012/v1"),
        "label": "Tier-3 Heavy / 2M + Vision (:8012)",
    },
}

_COMPLEX_RE = re.compile(
    r"\b(?:refactor|architect|prove|theorem|benchmark|audit|security|kernel|cuda|triton|"
    r"concurrency|deadlock|race|optimize|migration|multi-file|root cause|diagnose|debug)\b",
    re.I,
)
_HEAVY_RE = re.compile(
    r"\b(?:2m|1m|512k|yarn|vision|screenshot|image|multimodal|whole repo|entire codebase)\b|"
    r"\.(?:png|jpe?g|webp|gif|pdf)\b",
    re.I,
)


class HeuristicCascadeRouter:
    """Fast zero-dependency lexical + context-length pre-router across 3 local tiers."""

    def __init__(self, t1_cut: float = DEFAULT_T1_CUT, t2_cut: float = DEFAULT_T2_CUT) -> None:
        self.t1_cut = t1_cut
        self.t2_cut = t2_cut

    def route(self, prompt: str) -> Dict[str, Any]:
        t0 = time.perf_counter()
        text = (prompt or "").strip()
        est_tokens = max(1, int(len(text) / 3.5))
        code_fences = text.count("```")
        complex_hits = len(_COMPLEX_RE.findall(text))
        heavy_hits = len(_HEAVY_RE.findall(text))
        sym_count = sum(1 for ch in text if ch in "{}[]();:=<>+-*/|&")
        sym_rate = sym_count / max(1, len(text))

        score = min(
            0.99,
            round(
                0.08
                + min(0.30, len(text) / 12000.0)
                + min(0.25, complex_hits * 0.09)
                + min(0.25, heavy_hits * 0.18)
                + min(0.15, code_fences * 0.05)
                + min(0.15, sym_rate * 1.2),
                6,
            ),
        )

        if est_tokens >= CTX_TIER3_MIN_TOKENS or heavy_hits > 0:
            tier_num = 3
            reason = f"Long-context/multimodal trigger (est_tokens={est_tokens}, heavy_hits={heavy_hits})"
        elif est_tokens >= CTX_TIER2_MIN_TOKENS or score >= self.t2_cut:
            tier_num = 2 if est_tokens < CTX_TIER3_MIN_TOKENS and score < 0.72 else 3
            reason = f"Complex/multi-step score={score:.3f} (complex_hits={complex_hits})"
        elif score >= self.t1_cut:
            tier_num = 2
            reason = f"Mid-tier complexity score={score:.3f} >= {self.t1_cut:.2f}"
        else:
            tier_num = 1
            reason = f"Fast routine tier score={score:.3f} < {self.t1_cut:.2f}"

        spec = TIER_SPECS[tier_num]
        route_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)
        return {
            "tier": spec["tier"],
            "tier_num": tier_num,
            "score": score,
            "route_us": route_us,
            "recommended_model": spec["alias"],
            "recommended_model_id": spec["model_id"],
            "recommended_provider": spec["provider"],
            "recommended_endpoint": spec["endpoint"],
            "tier_label": spec["label"],
            "reason": reason,
            "thresholds": {"t1_cut": self.t1_cut, "t2_cut": self.t2_cut},
            "est_input_tokens": est_tokens,
            "router_name": "heuristic_3tier_cascade",
        }


_ROUTER_SINGLETON: HeuristicCascadeRouter | None = None


def get_router() -> HeuristicCascadeRouter:
    global _ROUTER_SINGLETON
    if _ROUTER_SINGLETON is None:
        _ROUTER_SINGLETON = HeuristicCascadeRouter()
    return _ROUTER_SINGLETON


def route_prompt(prompt: str) -> Dict[str, Any]:
    return get_router().route(prompt)
