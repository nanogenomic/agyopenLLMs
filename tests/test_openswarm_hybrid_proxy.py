import asyncio
import json
from aiohttp.test_utils import make_mocked_request

import openswarm_proxy as OSP


def _upstreams():
    return {
        "fast": OSP.HybridTier("fast", "http://127.0.0.1:8108/v1", "fast-drafter", 262144, False, "strip", 4),
        "primary": OSP.HybridTier("primary", "http://127.0.0.1:8014/v1", "qwen4-35b-a3b", 1048576, False, "primary_cod", 32),
        "secondary": OSP.HybridTier("secondary", "http://127.0.0.1:8012/v1", "qwen38-flash-next", 2097152, True, "secondary_long", 8),
    }


def _health(f=False, p=True, s=True, rp=0, rs=0):
    return {
        "fast": {"up": f, "running_reqs": 0, "queued_reqs": 0},
        "primary": {"up": p, "running_reqs": rp, "queued_reqs": 0},
        "secondary": {"up": s, "running_reqs": rs, "queued_reqs": 0},
    }


def test_models_and_health_endpoints():
    svc = OSP.OpenSWARMHybridApp(upstreams=_upstreams())
    svc.upstream_health.update(_health(f=False, p=True, s=True))
    m_resp = asyncio.run(svc.handle_models(make_mocked_request("GET", "/v1/models")))
    h_resp = asyncio.run(svc.handle_health(make_mocked_request("GET", "/health")))
    models = json.loads(m_resp.body.decode("utf-8"))
    health = json.loads(h_resp.body.decode("utf-8"))
    ids = [m["id"] for m in models["data"]]
    assert ids == ["openswarm/hybrid-auto", "openswarm/hybrid-fast", "openswarm/hybrid-deep"]
    assert health["ok"] is True
    assert health["topology_mode"] == "dual_gpu_cooperative"


def test_dual_gpu_load_balance_and_strict_effort_normalization():
    ups = _upstreams()
    uh = _health(f=False, p=True, s=True, rp=0, rs=0)
    r_auto = OSP.resolve_openswarm_route("openswarm/hybrid-auto", {"messages": [{"role": "user", "content": "hi"}]}, ups, uh)
    assert r_auto["topology"] == "dual_gpu_cooperative"
    assert r_auto["ladder"][0].tier_id == "primary"
    p_payload, p_eff = OSP.prepare_openswarm_payload({"model": "openswarm/hybrid-auto", "reasoning_effort": "medium"}, r_auto["ladder"][0], r_auto["default_effort"])
    assert "reasoning_effort" not in p_payload
    assert p_payload["chat_template_kwargs"]["reasoning_effort"] == "high"
    assert p_payload["chat_template_kwargs"]["preserve_thinking"] is True
    assert p_eff == "high"

    # High load on primary balances onto secondary and maps high->medium
    uh_busy = _health(f=False, p=True, s=True, rp=18, rs=0)
    r_bal = OSP.resolve_openswarm_route("openswarm/hybrid-auto", {"messages": [{"role": "user", "content": "reason"}]}, ups, uh_busy)
    assert r_bal["ladder"][0].tier_id == "secondary"
    s_payload, s_eff = OSP.prepare_openswarm_payload({"model": "openswarm/hybrid-auto", "reasoning_effort": "high"}, r_bal["ladder"][0], r_bal["default_effort"])
    assert s_payload["chat_template_kwargs"]["reasoning_effort"] == "medium"
    assert s_eff == "medium"


def test_single_gpu_fallback_and_vision_routing():
    ups = _upstreams()
    r_sec_only = OSP.resolve_openswarm_route("openswarm/hybrid-auto", {"messages": [{"role": "user", "content": "hi"}]}, ups, _health(f=False, p=False, s=True))
    assert r_sec_only["topology"] == "single_gpu_secondary"
    assert [t.tier_id for t in r_sec_only["ladder"]][:1] == ["secondary"]

    r_pri_only = OSP.resolve_openswarm_route("openswarm/hybrid-auto", {"messages": [{"role": "user", "content": "hi"}]}, ups, _health(f=False, p=True, s=False))
    assert r_pri_only["topology"] == "single_gpu_primary"
    assert [t.tier_id for t in r_pri_only["ladder"]][:1] == ["primary"]

    r_vis = OSP.resolve_openswarm_route(
        "openswarm/hybrid-auto",
        {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,xx"}}]}]},
        ups,
        _health(f=True, p=True, s=True),
    )
    assert r_vis["ladder"][0].tier_id == "secondary"
