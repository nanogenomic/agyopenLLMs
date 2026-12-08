"""Tests for Hyper-Think v2, Mid-Think deterministic oracles, and CLI/MCP wiring."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

import pytest

OSS_ROOT = Path(__file__).resolve().parent.parent
MCP_DIR = OSS_ROOT / "mcp-server"
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

import midthink_engine as mt  # noqa: E402
import orchestrator_engine as oe  # noqa: E402


def test_midthink_fork_parser_all_oracle_types_and_chunk_split():
    parser = mt.MidThinkForkParser(max_forks=12)
    text = (
        'Let us compute <fork type="sympy">print(solve(x**2 - 9, x))</fork>'
        '<fork_bash>git status --short</fork_bash>'
        '<fork_lean4>theorem trivial_true : True := by trivial</fork_lean4>'
        '<fork type="fanout" model="cross">["sub 1", "sub 2"]</fork>'
    )
    # Split across arbitrary odd-byte boundaries
    dirs: List[mt.ForkDirective] = []
    for i in range(0, len(text), 7):
        dirs.extend(parser.feed("thinking", text[i : i + 7]))
    assert [d.fork_type for d in dirs] == ["sympy", "bash", "lean4", "fanout"]
    assert dirs[0].body == "print(solve(x**2 - 9, x))"
    assert dirs[3].model == "cross"


def test_sympy_sandbox_exact_algebra():
    res = mt._execute_sympy_sandbox(
        "x = symbols('x')\nprint(factor(x**4 - 1))\nprint(Rational(1, 3) + Rational(1, 6))",
        timeout_s=12.0,
    )
    if not res["ok"] and "No module named 'sympy'" in res["output"]:
        pytest.skip("sympy unavailable in current python env")
    assert res["ok"] is True, res
    assert "(x - 1)*(x + 1)*(x**2 + 1)" in res["output"]
    assert "1/2" in res["output"]


@pytest.mark.parametrize(
    "cmd,expected_safe",
    [
        ("git status --short", True),
        ("rg -n 'def run_hyperthink' mcp-server/", True),
        ("python3 -c \"print(5 > 2 and 'a -> b')\"", True),
        ("python3 - <<'PY'\nif 10 > 3:\n    print('ok')\nPY", True),
        ("pytest -q --cache-clear tests/", True),
        ("sha256sum README.md", True),
        ("rm -rf /tmp/foo", False),
        ("echo oops > mutated.txt", False),
        ("cat foo >> bar.txt", False),
        ("sed -i 's/a/b/' file.py", False),
        ("git commit -m test", False),
        ("python3 -c \"open('x.txt', 'w').write('bad')\"", False),
        ("cat ~/.secrets/token", False),
    ],
)
def test_readonly_bash_oracle_guard(cmd: str, expected_safe: bool):
    ok, _reason = mt.is_safe_readonly_bash(cmd)
    assert ok is expected_safe, f"cmd={cmd!r} ok={ok}"


def test_lean4_axle_proprietary_guard_blocks_private_strings():
    res = mt._execute_lean4_axle("theorem proprietary_org_secret : True := by trivial")
    assert res["ok"] is False
    assert "proprietary" in res["output"].lower()


def test_midthink_fanout_executes_concurrent_cross_children():
    calls: List[Dict[str, Any]] = []

    def fake_stream(base_url: str, payload: Dict[str, Any], timeout_s: float) -> Iterable[Dict[str, Any]]:
        calls.append({"base_url": base_url, "payload": payload})
        msgs = payload["messages"]
        if len(msgs) == 2 and "Primary solve" in msgs[1]["content"]:
            yield {
                "choices": [
                    {
                        "delta": {
                            "reasoning_content": 'Splitting <fork type="fanout" model="cross">["part A", "part B"]</fork> <join/>'
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 25, "completion_tokens_details": {"reasoning_tokens": 25}},
            }
        elif "MID-THINK FORK RESULTS" in msgs[-1]["content"]:
            yield {
                "choices": [{"delta": {"content": "FINAL ANSWER: 42"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 180, "prompt_tokens_details": {"cached_tokens": 150}, "completion_tokens": 12},
            }
        else:
            yield {
                "choices": [{"delta": {"content": f"done:{msgs[-1]['content']}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 8},
            }

    res = mt.run_midthink_session(
        task="Primary solve",
        primary_base_url="http://127.0.0.1:8012/v1",
        primary_model_id="qwen38-flash-next",
        primary_alias="flash-next",
        cross_base_url="http://127.0.0.1:8014/v1",
        cross_model_id="qwen4-35b-a3b",
        cross_alias="qwen4",
        stream_fn=fake_stream,
    )
    assert res["ok"] is True
    assert "42" in res["answer"]
    assert res["fanout_children_count"] == 2
    assert any(c["base_url"].endswith("8014/v1") for c in calls)


def test_hyperthink_consensus_early_exit_and_critic_escalation():
    # Path A: K=4 branches all verify 98 via Python oracle -> early exit (no critic needed)
    def stream_consensus(base_url: str, payload: Dict[str, Any], timeout_s: float) -> Iterable[Dict[str, Any]]:
        assert "8014" in base_url
        msgs = payload["messages"]
        if len(msgs) == 2:
            yield {
                "choices": [{"delta": {"reasoning_content": '<fork type="python">print(98)</fork>'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 20},
            }
        else:
            yield {
                "choices": [{"delta": {"content": "FINAL ANSWER: 98"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 160, "prompt_tokens_details": {"cached_tokens": 152}, "completion_tokens": 10},
            }

    res_fast = mt.run_hyperthink_session(
        task="Compute exact invariant",
        swarm_base_url="http://127.0.0.1:8014/v1",
        swarm_model_id="qwen4-35b-a3b",
        swarm_alias="qwen4",
        critic_base_url="http://127.0.0.1:8012/v1",
        critic_model_id="qwen38-flash-next",
        critic_alias="flash-next",
        k_branches=4,
        stream_fn=stream_consensus,
    )
    assert res_fast["ok"] is True
    assert res_fast["verified_early_exit"] is True
    assert res_fast["escalated_to_critic"] is False
    assert res_fast["total_oracles_passed"] == 4
    assert "98" in res_fast["answer"]

    # Path B: Branches disagree (different answers, no quorum) -> escalates to Flash-Next critic!
    critic_seen: List[str] = []

    def stream_disagree(base_url: str, payload: Dict[str, Any], timeout_s: float) -> Iterable[Dict[str, Any]]:
        msgs = payload["messages"]
        if "8012" in base_url:
            critic_seen.append(msgs[-1]["content"])
            if len(msgs) == 2:
                yield {
                    "choices": [{"delta": {"reasoning_content": '<fork type="python">print(137)</fork>'}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 240, "completion_tokens": 30},
                }
            else:
                yield {
                    "choices": [{"delta": {"content": "FINAL ANSWER: 137"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 300, "prompt_tokens_details": {"cached_tokens": 280}, "completion_tokens": 15},
                }
            return
        temp = payload.get("temperature", 0.0)
        cand = str(100 + int(round(temp * 100)))
        if len(msgs) == 2:
            yield {
                "choices": [{"delta": {"reasoning_content": f'<fork type="python">print({cand})</fork>'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 20},
            }
        else:
            yield {
                "choices": [{"delta": {"content": f"FINAL ANSWER: {cand}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 160, "prompt_tokens_details": {"cached_tokens": 150}, "completion_tokens": 10},
            }

    res_crit = mt.run_hyperthink_session(
        task="Hard edge-case problem",
        swarm_base_url="http://127.0.0.1:8014/v1",
        swarm_model_id="qwen4-35b-a3b",
        swarm_alias="qwen4",
        critic_base_url="http://127.0.0.1:8012/v1",
        critic_model_id="qwen38-flash-next",
        critic_alias="flash-next",
        k_branches=4,
        stream_fn=stream_disagree,
    )
    assert res_crit["ok"] is True
    assert res_crit["escalated_to_critic"] is True
    assert critic_seen and "PARALLEL LOCAL BRANCH CANDIDATES" in critic_seen[0]
    assert "137" in res_crit["answer"]


def test_orchestrator_mode_and_ctl_hyperthink_cli():
    assert "hyperthink" in oe.VALID_MODES
    assert oe.resolve_execution_mode("orchestrator", "hyperthink") == ("hyperthink", 0, 2)
    ctl = MCP_DIR / "bin" / "local-subagent-ctl"
    for subcmd in ("midthink", "hyperthink", "orchestrate"):
        hp = subprocess.run([sys.executable, str(ctl), subcmd, "--help"], capture_output=True, text=True, check=False)
        assert hp.returncode == 0, hp.stderr
        if subcmd == "orchestrate":
            assert "--no-verify" in hp.stdout
        else:
            assert "--no-bash" in hp.stdout


def test_highest_intelligence_defaults_and_ui_hyperthink_bridge(monkeypatch):
    import importlib.machinery
    import importlib.util
    import inspect
    import types

    sys.path.insert(0, str(MCP_DIR))
    import server as srv

    sig_orch = inspect.signature(srv.local_swarm_orchestrate)
    assert sig_orch.parameters["topology"].default == "cooperative_dual"
    assert sig_orch.parameters["verify"].default is True

    sig_mt = inspect.signature(srv.local_swarm_midthink)
    assert sig_mt.parameters["allow_bash"].default is True

    sig_ht = inspect.signature(srv.local_swarm_hyperthink)
    assert sig_ht.parameters["allow_bash"].default is True

    ui_path = MCP_DIR.parent / "viewer-server" / "local-swarm-ui"
    loader = importlib.machinery.SourceFileLoader("local_swarm_ui_test", str(ui_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    v = importlib.util.module_from_spec(spec)
    loader.exec_module(v)

    ctl = MCP_DIR / "bin" / "local-subagent-ctl"
    captured_cmds = []
    monkeypatch.setattr(v, "_resolve_swarm_ctl_bin", lambda: str(ctl))
    monkeypatch.setattr(
        v.subprocess,
        "run",
        lambda cmd, **kw: captured_cmds.append(cmd) or types.SimpleNamespace(returncode=0, stdout='{"ok": true}', stderr=""),
    )
    res = v._handle_standalone_mcp_tool(
        "local_swarm_hyperthink",
        {
            "task": "Solve hard verification task",
            "k_branches": 6,
            "swarm_model": "qwen4",
            "critic_model": "flash-next",
            "force_critic": True,
            "allow_lean4": True,
        },
        types.SimpleNamespace(get_state=lambda: {"engines": []}),
    )
    assert res["ok"] is True
    assert captured_cmds and "hyperthink" in captured_cmds[0]
    assert "--branches" in captured_cmds[0] and "6" in captured_cmds[0]
    assert "--force-critic" in captured_cmds[0]
    assert "--allow-lean4" in captured_cmds[0]

    captured_cmds.clear()
    res_o = v._handle_standalone_mcp_tool(
        "local_swarm_orchestrate",
        {"objective": "Build & verify", "verify": False},
        types.SimpleNamespace(get_state=lambda: {"engines": []}),
    )
    assert res_o["ok"] is True
    assert "cooperative_dual" in captured_cmds[0]
    assert "--no-verify" in captured_cmds[0]


def test_zeta_8014_lease_acquire_and_release(monkeypatch, tmp_path):
    fake_bin = tmp_path / "fleet-autodrive-fake"
    fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_bin.chmod(0o755)
    monkeypatch.setenv("LOCAL_SWARM_LEASE_8014_BIN", str(fake_bin))

    calls = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(mt.subprocess, "run", fake_run)
    with mt._zeta_8014_lease("87cd0bda", 4, ttl=120, base_url="http://127.0.0.1:8014/v1") as acq:
        assert acq is True
    assert len(calls) == 2
    assert calls[0][:4] == [str(fake_bin), "lease-8014", "--lane", "87cd0bda"]
    assert "--slots" in calls[0] and "4" in calls[0]
    assert "--release" in calls[1]

    # Non-:8014 endpoints skip leasing completely
    calls.clear()
    with mt._zeta_8014_lease("87cd0bda", 4, base_url="http://127.0.0.1:8012/v1") as acq2:
        assert acq2 is False
    assert calls == []
