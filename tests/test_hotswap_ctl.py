import importlib.machinery
import importlib.util
from pathlib import Path
import sys

CTL_PATH = Path(__file__).resolve().parent.parent / "mcp-server" / "sglang_hotswap_ctl.py"
LOADER = importlib.machinery.SourceFileLoader("hotswap_ctl_mod", str(CTL_PATH))
SPEC = importlib.util.spec_from_loader("hotswap_ctl_mod", LOADER)
assert SPEC is not None
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["hotswap_ctl_mod"] = MOD
LOADER.exec_module(MOD)


def test_parse_live_metrics_and_pause_mode():
    txt = """
sglang:num_running_reqs{priority=""} 0.0
sglang:num_running_reqs{priority="0"} 0.0
sglang:num_queue_reqs{priority=""} 0.0
sglang:gen_throughput{priority=""} 1984.2
sglang:token_usage{priority=""} 0.31
sglang:spec_accept_length{priority=""} 3.15
"""
    m = MOD.parse_live_metrics(txt)
    assert m["running_reqs"] == 0.0
    assert m["queued_reqs"] == 0.0
    assert m["gen_throughput_tok_s"] == 1984.2
    assert m["spec_accept_length"] == 3.15

    # Verify verified SGLang pause modes only (retract/in_place/abort/none, never invalid 'keep')
    p = MOD.build_parser()
    args = p.parse_args(["drain", "--port", "8014", "--pause-mode", "retract"])
    assert args.pause_mode == "retract"


def test_swap_weights_auto_rollback_on_sanity_fail(monkeypatch):
    calls = []

    def fake_drain(port, **kwargs):
        calls.append(("drain", port, kwargs["pause_mode"]))
        return {"ok": True, "drained": True}

    def fake_http(method, url, payload=None, **kwargs):
        calls.append((method, url.rsplit("/", 1)[-1], payload))
        return 200, {"success": True}

    seq = {"n": 0}

    def fake_sanity(port):
        seq["n"] += 1
        # Fail first attempt, pass rollback attempt
        return {"ok": seq["n"] > 1, "code": 200 if seq["n"] > 1 else 500, "text": "READY" if seq["n"] > 1 else ""}

    monkeypatch.setattr(MOD, "drain_port", fake_drain)
    monkeypatch.setattr(MOD, "_http_req", fake_http)
    monkeypatch.setattr(MOD, "_sanity_generate", fake_sanity)

    res = MOD.swap_weights_disk(8014, "/staged/bad", rollback_path="/staged/good", selector="target")
    assert res["ok"] is False
    assert res["steps"]["rollback"]["ok"] is True
    paths_used = [c[2]["model_path"] for c in calls if c[1] == "update_weights_from_disk"]
    assert paths_used == ["/staged/bad", "/staged/good"]
