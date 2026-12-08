#!/usr/bin/env python3
"""Comprehensive tests for N-Card Fleet Scheduling & Recursive Multi-Turn Orchestration."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

LIB_DIR = Path(__file__).resolve().parent.parent
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import engines  # noqa: E402
import fleet_scheduler as fs  # noqa: E402
import orchestrator_engine as oe  # noqa: E402
import server as srv  # noqa: E402


def _mock_4card_engines() -> List[Dict[str, Any]]:
    return [
        {
            "id": "gpu1-qwen4",
            "card_id": "gpu1-qwen4",
            "alias": "qwen4",
            "pi_provider": "gpu1",
            "tier": "tier2",
            "base_url": "http://127.0.0.1:8014/v1",
            "primary_model": "qwen4-35b-a3b",
            "models": ["qwen4-35b-a3b"],
            "default_ctx": 1048576,
            "max_slots": 32,
            "capabilities": ["reasoning", "coding", "fast_scout", "orchestrate", "tools"],
            "up": True,
            "optional": False,
            "metrics": {"running_reqs": 0, "queued_reqs": 0, "kv_usage_pct": 5.0, "gen_throughput_tok_s": 900.0},
        },
        {
            "id": "gpu2-flash",
            "card_id": "gpu2-flash",
            "alias": "flash-next",
            "pi_provider": "gpu2",
            "tier": "tier3",
            "base_url": "http://127.0.0.1:8012/v1",
            "primary_model": "qwen38-flash-next",
            "models": ["qwen38-flash-next"],
            "default_ctx": 2097152,
            "max_slots": 8,
            "capabilities": ["reasoning", "coding", "vision", "long_ctx", "orchestrate", "tools"],
            "up": True,
            "optional": False,
            "metrics": {"running_reqs": 0, "queued_reqs": 0, "kv_usage_pct": 5.0, "gen_throughput_tok_s": 300.0},
        },
        {
            "id": "gpu3-worker",
            "card_id": "gpu3-worker",
            "alias": "gpu3-qwen4",
            "pi_provider": "gpu3-qwen4",
            "tier": "tier2",
            "base_url": "http://127.0.0.1:8016/v1",
            "primary_model": "qwen4-35b-a3b",
            "models": ["qwen4-35b-a3b"],
            "default_ctx": 1048576,
            "max_slots": 16,
            "capabilities": ["reasoning", "coding", "fast_scout", "orchestrate", "tools"],
            "up": True,
            "optional": True,
            "metrics": {"running_reqs": 0, "queued_reqs": 0, "kv_usage_pct": 2.0, "gen_throughput_tok_s": 700.0},
        },
        {
            "id": "gpu4-worker",
            "card_id": "gpu4-worker",
            "alias": "gpu4-coder",
            "pi_provider": "gpu4-coder",
            "tier": "tier2",
            "base_url": "http://127.0.0.1:8018/v1",
            "primary_model": "qwen4-35b-a3b",
            "models": ["qwen4-35b-a3b"],
            "default_ctx": 1048576,
            "max_slots": 16,
            "capabilities": ["reasoning", "coding", "fast_scout", "tools"],
            "up": True,
            "optional": True,
            "metrics": {"running_reqs": 0, "queued_reqs": 0, "kv_usage_pct": 2.0, "gen_throughput_tok_s": 700.0},
        },
    ]


def test_dynamic_fleet_json_and_env_card_loading(tmp_path: Path) -> None:
    cfg_file = tmp_path / "fleet.json"
    cfg_file.write_text(
        json.dumps(
            {
                "cards": [
                    {
                        "id": "node2-gpu0",
                        "alias": "node2-qwen4",
                        "base_url": "http://127.0.0.1:8024/v1",
                        "default_model": "qwen4-35b-a3b",
                        "max_slots": 24,
                        "capabilities": ["reasoning", "coding", "tools"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    extra_env = json.dumps(
        [
            {
                "id": "node2-gpu1",
                "alias": "node2-vision",
                "base_url": "http://127.0.0.1:8026/v1",
                "default_model": "qwen38-flash-next",
                "max_slots": 8,
                "capabilities": ["reasoning", "vision", "long_ctx", "tools"],
            },
            # Invalid scheme must be rejected safely
            {"id": "bad", "base_url": "file:///etc/passwd"},
        ]
    )
    cards = fs.load_extra_card_specs(config_path=cfg_file, extra_cards_json=extra_env)
    assert len(cards) == 2
    assert {c["id"] for c in cards} == {"node2-gpu0", "node2-gpu1"}
    assert cards[0]["max_slots"] == 24
    assert "vision" in cards[1]["capabilities"]


def test_no_false_positive_vision_on_1m_2m_prose() -> None:
    # Regression test for sub-a1692af70f: mentioning "1m" or "2m" or "phase2.5" must NOT force flash-next!
    reqs = fs.detect_task_requirements(
        "Implement phase25_hrm_midtrunk_adapter.py for Qwen4 1m ctx model and run pytest",
        role="implementer",
        mode="single",
    )
    assert reqs["needs_vision"] is False
    assert reqs["needs_long_ctx"] is False

    # Actual image file or explicit visual inspect MUST route to vision card
    reqs_img = fs.detect_task_requirements(
        "Inspect the chart for overlapping labels",
        files=["/tmp/fig.png"],
        role="reviewer",
    )
    assert reqs_img["needs_vision"] is True

    reqs_long = fs.detect_task_requirements(
        "Audit full 2m context transcript",
        role="researcher",
    )
    assert reqs_long["needs_long_ctx"] is True


def test_multicard_spread_anti_stampede_across_4_gpus() -> None:
    cards = _mock_4card_engines()
    budget = fs.compute_fleet_concurrency_budget(cards)
    assert budget["healthy_cards"] == 4
    assert budget["total_slots"] == 72  # 32 + 8 + 16 + 16
    assert budget["recommended_concurrency"] == 48  # hard cap

    reserved: Dict[str, int] = {}
    placed_counts: Dict[str, int] = {}
    for i in range(16):
        chosen, _ = fs.select_fleet_card(
            cards,
            role="implementer",
            mode="single",
            topology="multi_card_spread",
            task=f"Implement module slice {i}",
            reserved_by_card=reserved,
        )
        assert chosen is not None
        cid = chosen["card_id"]
        placed_counts[cid] = placed_counts.get(cid, 0) + 1
        reserved[cid] = reserved.get(cid, 0) + 1

    # Every single one of the 4 healthy GPU cards MUST receive proportional work!
    assert len(placed_counts) == 4, f"Expected all 4 cards used, got {placed_counts}"
    # 32-slot gpu1 should get more than 8-slot gpu2
    assert placed_counts["gpu1-qwen4"] > placed_counts["gpu2-flash"]


def test_cooperative_dual_and_cross_card_independent_verifier() -> None:
    cards = _mock_4card_engines()[:2]  # GPU1 qwen4 + GPU2 flash-next

    # Under cooperative_dual: orchestrator -> flash-next (2M+vision), implementer -> qwen4 (32 slots)
    orch_card, _ = fs.select_fleet_card(
        cards,
        role="orchestrator",
        mode="orchestrate",
        topology="cooperative_dual",
        task="Coordinate 6 parallel feature modules",
    )
    worker_card, _ = fs.select_fleet_card(
        cards,
        role="implementer",
        mode="single",
        topology="cooperative_dual",
        task="Implement module A and run pytest",
    )
    assert orch_card["alias"] == "flash-next"
    assert worker_card["alias"] == "qwen4"

    # Cross-card independent verifier: worker ran on qwen4 -> verifier automatically routed to flash-next!
    verifier_card, trace = fs.select_fleet_card(
        cards,
        role="verifier",
        mode="single",
        topology="qwen4_primary",
        task="Verify module A changes",
        exclude_card_ids=[worker_card["card_id"], worker_card["alias"]],
    )
    assert verifier_card["alias"] == "flash-next"
    assert trace["cross_card_independent"] is True


def test_execution_mode_and_recursion_depth_bounds() -> None:
    # Auto mode: orchestrator -> orchestrate, implementer -> single
    assert oe.resolve_execution_mode("orchestrator", "auto", depth=0, max_depth=2) == ("orchestrate", 0, 2)
    assert oe.resolve_execution_mode("coordinator", "auto", depth=1, max_depth=2) == ("orchestrate", 1, 2)
    assert oe.resolve_execution_mode("implementer", "auto", depth=0, max_depth=2) == ("single", 0, 2)
    # Explicit orchestrate allowed below max_depth, forced to single at depth == max_depth
    assert oe.resolve_execution_mode("implementer", "orchestrate", depth=0, max_depth=2) == ("orchestrate", 0, 2)
    assert oe.resolve_execution_mode("orchestrator", "orchestrate", depth=2, max_depth=2) == ("single", 2, 2)
    # Explicit single always forces single
    assert oe.resolve_execution_mode("orchestrator", "single", depth=0, max_depth=2) == ("single", 0, 2)


def test_child_budget_and_subtree_cancel_and_tree_view() -> None:
    jobs = {
        "sub-root": {
            "job_id": "sub-root",
            "role": "orchestrator",
            "mode": "orchestrate",
            "depth": 0,
            "max_depth": 2,
            "max_children": 2,
            "card_id": "gpu2-flash",
            "model": "flash-next",
            "effort": "medium",
            "status": "running",
            "started_epoch": 100.0,
        },
        "sub-c1": {
            "job_id": "sub-c1",
            "parent_job_id": "sub-root",
            "role": "implementer",
            "mode": "single",
            "depth": 1,
            "card_id": "gpu1-qwen4",
            "model": "qwen4",
            "effort": "high",
            "status": "done",
            "done_check_passed": True,
            "started_epoch": 101.0,
        },
        "sub-c2": {
            "job_id": "sub-c2",
            "parent_job_id": "sub-root",
            "role": "verifier",
            "mode": "single",
            "depth": 1,
            "card_id": "gpu3-worker",
            "model": "gpu3-qwen4",
            "effort": "high",
            "status": "running",
            "started_epoch": 102.0,
        },
    }
    # Child budget of 2 is now exhausted -> 3rd child rejected cleanly!
    ok, reason = oe.check_child_budget(jobs, "sub-root")
    assert ok is False
    assert "Child budget exhausted" in reason

    # Subtree BFS returns root + all children
    sub_ids = oe.collect_subtree_job_ids(jobs, "sub-root")
    assert sub_ids == ["sub-root", "sub-c1", "sub-c2"]

    # Tree view reports 3 jobs across 3 cards
    tree = oe.build_job_tree(jobs, root_job_id="sub-root")
    assert tree["total_nodes"] == 3
    assert len(tree["cards_used"]) == 3
    md = oe.format_job_tree_markdown(tree)
    assert "sub-root" in md and "sub-c1" in md and "gpu3-worker" in md


def test_raw_tool_call_leak_detection_and_cross_card_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert oe.detect_raw_tool_call_leak("<tool_call><function=bash>ls</function></tool_call>", []) is True
    assert oe.detect_raw_tool_call_leak("<tool_call><function=bash>ls</function></tool_call>", ["bash"]) is False
    assert oe.detect_raw_tool_call_leak("Normal verified markdown answer.", []) is False

    # Isolate state dirs in tmp_path
    monkeypatch.setattr(srv, "STATE_DIR", tmp_path)
    monkeypatch.setattr(srv, "JOBS_PATH", tmp_path / "jobs.json")
    monkeypatch.setattr(srv, "JOBS_LOCK_PATH", tmp_path / ".jobs.lock")
    monkeypatch.setattr(srv, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(srv, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(srv, "SPECS_DIR", tmp_path / "specs")
    monkeypatch.setattr(srv, "COMPLETIONS_LOG_PATH", tmp_path / "completions.jsonl")
    monkeypatch.setattr(srv, "COMPLETIONS_LOCK_PATH", tmp_path / ".completions.lock")
    monkeypatch.setattr(srv, "AGY_INBOX_PATH", tmp_path / "INBOX.md")
    srv._ensure_state_dirs()

    mock_snap = {"engines": _mock_4card_engines()[:2]}
    monkeypatch.setattr(srv, "probe_all_engines", lambda timeout=1.0, include_workers=False: mock_snap)

    seen_aliases: List[str] = []

    def fake_single_turn(**kwargs: Any) -> Dict[str, Any]:
        spec = kwargs["spec"]
        alias = spec["routing"]["resolved_alias"]
        seen_aliases.append(alias)
        if len(seen_aliases) == 1:
            return {
                "status": "done",
                "exit_code": 0,
                "answer": "<tool_call><function=bash>pytest</function></tool_call>",
                "turns": 1,
                "tool_calls": [],
                "usage": {},
                "stop_reason": "stop",
                "error": None,
                "timeout_reason": None,
                "partial_progress": None,
                "turn_capped": False,
                "session_path": kwargs["session_path"],
                "next_omp_resume": None,
            }
        return {
            "status": "done",
            "exit_code": 0,
            "answer": "Verified cleanly.\nSUBAGENT_RECEIPT: status=DONE evidence=ok next=none",
            "turns": 2,
            "tool_calls": ["bash"],
            "usage": {},
            "stop_reason": "stop",
            "error": None,
            "timeout_reason": None,
            "partial_progress": None,
            "turn_capped": False,
            "session_path": kwargs["session_path"],
            "next_omp_resume": None,
        }

    monkeypatch.setattr(srv, "_execute_single_backend_turn", fake_single_turn)

    spec = {
        "job_id": "sub-leaktest",
        "role": "implementer",
        "mode": "single",
        "backend": "pi",
        "read_only": False,
        "cwd": str(tmp_path),
        "log_path": str(tmp_path / "logs" / "sub-leaktest.log"),
        "meta_path": str(tmp_path / "logs" / "sub-leaktest.meta.json"),
        "session_path": str(tmp_path / "sessions" / "sub-leaktest.jsonl"),
        "timeout_s": 120,
        "prompt": "Run tests",
        "raw_task": "Run tests",
        "effort": "medium",
        "topology": "qwen4_primary",
        "max_continuations": 2,
        "routing": {
            "card_id": "gpu2-flash",
            "resolved_alias": "flash-next",
            "pi_provider": "gpu2",
            "pi_model_arg": "flash-next",
            "model_id": "qwen38-flash-next",
            "base_url": "http://127.0.0.1:8012/v1",
            "up": True,
        },
    }
    res = srv._execute_job_spec_sync(spec)
    assert res["status"] == "done"
    assert res["failover_from"] == "flash-next"
    assert seen_aliases == ["flash-next", "qwen4"]
    assert res["effective_model_alias"] == "qwen4"


def test_orchestrate_mode_auto_continues_after_children_finish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(srv, "STATE_DIR", tmp_path)
    monkeypatch.setattr(srv, "JOBS_PATH", tmp_path / "jobs.json")
    monkeypatch.setattr(srv, "JOBS_LOCK_PATH", tmp_path / ".jobs.lock")
    monkeypatch.setattr(srv, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(srv, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(srv, "SPECS_DIR", tmp_path / "specs")
    monkeypatch.setattr(srv, "COMPLETIONS_LOG_PATH", tmp_path / "completions.jsonl")
    monkeypatch.setattr(srv, "COMPLETIONS_LOCK_PATH", tmp_path / ".completions.lock")
    monkeypatch.setattr(srv, "AGY_INBOX_PATH", tmp_path / "INBOX.md")
    srv._ensure_state_dirs()

    prompts_seen: List[str] = []

    def fake_orch_turn(**kwargs: Any) -> Dict[str, Any]:
        prompts_seen.append(kwargs["prompt_text"])
        if len(prompts_seen) == 1:
            # Simulate orchestrator spawning 2 completed child jobs in Wave 1 and pausing
            srv._mutate_jobs(
                lambda d: d["jobs"].update(
                    {
                        "sub-child1": {
                            "job_id": "sub-child1",
                            "parent_job_id": "sub-orch1",
                            "role": "explorer",
                            "card_id": "gpu1-qwen4",
                            "model": "qwen4",
                            "status": "done",
                            "done_check_passed": True,
                            "output_sha16": "aaaa1111bbbb2222",
                            "answer": "Found module A findings.",
                        },
                        "sub-child2": {
                            "job_id": "sub-child2",
                            "parent_job_id": "sub-orch1",
                            "role": "implementer",
                            "card_id": "gpu2-flash",
                            "model": "flash-next",
                            "status": "done",
                            "done_check_passed": True,
                            "output_sha16": "cccc3333dddd4444",
                            "answer": "Implemented module B cleanly.",
                        },
                    }
                )
            )
            return {
                "status": "done",
                "exit_code": 0,
                "answer": "Dispatched Wave 1 children sub-child1 and sub-child2.",
                "turns": 2,
                "tool_calls": ["local_fleet_fanout"],
                "usage": {},
                "stop_reason": "stop",
                "error": None,
                "timeout_reason": None,
                "partial_progress": None,
                "turn_capped": False,
                "session_path": kwargs["session_path"],
                "next_omp_resume": None,
            }
        # Turn 2: orchestrator receives both child receipts and synthesizes!
        return {
            "status": "done",
            "exit_code": 0,
            "answer": "Synthesized sub-child1 + sub-child2 cleanly.\nSUBAGENT_RECEIPT: status=DONE evidence=sub-child1,sub-child2 next=none",
            "turns": 1,
            "tool_calls": [],
            "usage": {},
            "stop_reason": "stop",
            "error": None,
            "timeout_reason": None,
            "partial_progress": None,
            "turn_capped": False,
            "session_path": kwargs["session_path"],
            "next_omp_resume": None,
        }

    monkeypatch.setattr(srv, "_execute_single_backend_turn", fake_orch_turn)

    spec = {
        "job_id": "sub-orch1",
        "role": "orchestrator",
        "mode": "orchestrate",
        "depth": 0,
        "max_depth": 2,
        "max_waves": 4,
        "backend": "pi",
        "read_only": False,
        "cwd": str(tmp_path),
        "log_path": str(tmp_path / "logs" / "sub-orch1.log"),
        "meta_path": str(tmp_path / "logs" / "sub-orch1.meta.json"),
        "session_path": str(tmp_path / "sessions" / "sub-orch1.jsonl"),
        "timeout_s": 180,
        "prompt": "Coordinate A and B",
        "raw_task": "Coordinate A and B",
        "effort": "high",
        "topology": "multi_card_spread",
        "max_continuations": 4,
        "routing": {
            "card_id": "gpu1-qwen4",
            "resolved_alias": "qwen4",
            "pi_provider": "gpu1",
            "pi_model_arg": "qwen4",
            "model_id": "qwen4-35b-a3b",
            "base_url": "http://127.0.0.1:8014/v1",
            "up": True,
        },
    }
    res = srv._execute_job_spec_sync(spec)
    assert res["status"] == "done"
    assert res["continuations"] == 1
    assert len(prompts_seen) == 2
    assert "sub-child1" in prompts_seen[1] and "sub-child2" in prompts_seen[1]
    assert "SUBAGENT_RECEIPT: status=DONE" in res["answer"]


def test_fanout_spreads_across_cards_and_auto_sizes_concurrency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(srv, "STATE_DIR", tmp_path)
    monkeypatch.setattr(srv, "JOBS_PATH", tmp_path / "jobs.json")
    monkeypatch.setattr(srv, "JOBS_LOCK_PATH", tmp_path / ".jobs.lock")
    monkeypatch.setattr(srv, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(srv, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(srv, "SPECS_DIR", tmp_path / "specs")
    srv._ensure_state_dirs()

    mock_cards = _mock_4card_engines()
    mock_snap = {
        "engines": mock_cards,
        "fleet_budget": fs.compute_fleet_concurrency_budget(mock_cards),
    }
    monkeypatch.setattr(srv, "_cached_probe", lambda timeout=0.35: mock_snap)

    # Stub subprocess.Popen so supervisor doesn't actually spawn OS processes during unit test
    class _DummyPopen:
        pid = 999999

    monkeypatch.setattr(srv.subprocess, "Popen", lambda *a, **kw: _DummyPopen())

    tasks = [{"task": f"Slice {i}", "role": "implementer", "cwd": str(tmp_path)} for i in range(12)]
    res = asyncio.run(
        srv.local_subagent_fanout(
            tasks=tasks,
            concurrency=0,  # Auto-size from 4-card fleet budget!
            topology="multi_card_spread",
            wait=False,
        )
    )
    assert not res.is_error
    sc = res.structured_content
    assert sc["concurrency"] == 48  # Auto-sized from 4 cards (72 slots -> capped at 48)
    cards_assigned = {j["card_id"] for j in sc["jobs"]}
    assert len(cards_assigned) == 4, f"Expected all 4 cards assigned in fanout, got {cards_assigned}"


def test_inline_verifier_pid_reconcile_and_canonical_lane8() -> None:
    import os

    # Inline verifier (pid=None) under a live parent PID must NOT be falsely marked error!
    all_jobs = {
        "sub-parent": {"job_id": "sub-parent", "status": "running", "pid": os.getpid()},
        "sub-ver": {
            "job_id": "sub-ver",
            "parent_job_id": "sub-parent",
            "status": "running",
            "pid": None,
            "started_epoch": 1.0,
        },
    }
    rec = srv._reconcile_job_record(all_jobs["sub-ver"], all_jobs=all_jobs)
    assert rec["status"] == "running"
    assert rec["alive"] is True

    # Canonical lane8 collapses 8-char, 12-char, and 36-char UUIDs into ONE lane8 bucket
    l1, full1 = srv._canonicalize_agy_lane("1132201c", "1132201c-7bda-4fed-a2bf-c278e4423045")
    l2, full2 = srv._canonicalize_agy_lane("1132201c-7bda-4fed-a2bf-c278e4423045", None)
    assert l1 == "1132201c" and l2 == "1132201c"
    assert full1 == "1132201c-7bda-4fed-a2bf-c278e4423045"
    assert full2 == "1132201c-7bda-4fed-a2bf-c278e4423045"


def test_mid_session_raw_tool_call_leak_detection() -> None:
    leaked = (
        "The file was never written (turn budget exhausted last round). "
        "I'll write it now.<tool_call> <function=bash>  cat > out.py"
    )
    # Default backwards-compatible mode only triggers on 0 tool calls
    assert oe.detect_raw_tool_call_leak(leaked, ["read", "bash"]) is False
    # Mid-session mode catches late-turn Qwen4 leaks even after earlier tool calls!
    assert oe.detect_raw_tool_call_leak(leaked, ["read", "bash"], allow_mid_session=True) is True
    # Must NOT false-positive on code blocks or finished answers containing SUBAGENT_RECEIPT
    fenced = "Example snippet:\n```xml\n<tool_call><function=bash>ls</function></tool_call>\n```\nDone."
    assert oe.detect_raw_tool_call_leak(fenced, ["read"], allow_mid_session=True) is False
    with_receipt = f"{leaked}\nSUBAGENT_RECEIPT: status=DONE evidence=ok next=none"
    assert oe.detect_raw_tool_call_leak(with_receipt, ["read"], allow_mid_session=True) is False


def test_verifier_bash_enabled_and_theater_guard_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Verifier & auditor presets enable read-only bash without write/edit
    for r in ("verifier", "auditor"):
        p = srv.ROLE_PRESETS[r]
        assert p["read_only"] is True
        assert p["allow_verify_bash"] is True
        assert "bash" in p["pi_tools"] and "edit" not in p["pi_tools"] and "write" not in p["pi_tools"]
        assert "bash" in p["omp_tools"] and "edit" not in p["omp_tools"] and "write" not in p["omp_tools"]

    # Unit check on detect_verifier_theater
    assert oe.detect_verifier_theater("verifier", "All checks look good. VERIFY_PASS", ["read", "grep"]) is True
    assert oe.detect_verifier_theater("verifier", "All checks passed. VERIFY_PASS", ["read", "bash"]) is False
    assert oe.detect_verifier_theater("verifier", "Static inspection only: STATIC_REVIEW_ONLY", ["read"]) is False
    assert oe.detect_verifier_theater("implementer", "VERIFY_PASS", ["read"]) is False

    # End-to-end 1-shot theater guard continuation in _execute_job_spec_sync
    monkeypatch.setattr(srv, "STATE_DIR", tmp_path)
    monkeypatch.setattr(srv, "JOBS_PATH", tmp_path / "jobs.json")
    monkeypatch.setattr(srv, "JOBS_LOCK_PATH", tmp_path / ".jobs.lock")
    monkeypatch.setattr(srv, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(srv, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(srv, "SPECS_DIR", tmp_path / "specs")
    monkeypatch.setattr(srv, "COMPLETIONS_LOG_PATH", tmp_path / "completions.jsonl")
    monkeypatch.setattr(srv, "COMPLETIONS_LOCK_PATH", tmp_path / ".completions.lock")
    monkeypatch.setattr(srv, "AGY_INBOX_PATH", tmp_path / "INBOX.md")
    srv._ensure_state_dirs()

    prompts_seen: List[str] = []

    def fake_verify_turn(**kwargs: Any) -> Dict[str, Any]:
        prompts_seen.append(kwargs["prompt_text"])
        if len(prompts_seen) == 1:
            return {
                "status": "done",
                "exit_code": 0,
                "answer": "Read files. VERIFY_PASS",
                "turns": 1,
                "tool_calls": ["read"],
                "usage": {},
                "stop_reason": "stop",
                "error": None,
                "timeout_reason": None,
                "partial_progress": None,
                "turn_capped": False,
                "session_path": kwargs["session_path"],
                "next_omp_resume": None,
            }
        return {
            "status": "done",
            "exit_code": 0,
            "answer": "Executed pytest --cache-clear -> 10 passed. VERIFY_PASS",
            "turns": 2,
            "tool_calls": ["bash"],
            "usage": {},
            "stop_reason": "stop",
            "error": None,
            "timeout_reason": None,
            "partial_progress": None,
            "turn_capped": False,
            "session_path": kwargs["session_path"],
            "next_omp_resume": None,
        }

    monkeypatch.setattr(srv, "_execute_single_backend_turn", fake_verify_turn)
    spec = {
        "job_id": "sub-verguard",
        "role": "verifier",
        "mode": "single",
        "backend": "pi",
        "read_only": True,
        "cwd": str(tmp_path),
        "log_path": str(tmp_path / "logs" / "sub-verguard.log"),
        "meta_path": str(tmp_path / "logs" / "sub-verguard.meta.json"),
        "session_path": str(tmp_path / "sessions" / "sub-verguard.jsonl"),
        "timeout_s": 120,
        "prompt": "Verify pytest passes",
        "raw_task": "Verify pytest passes",
        "effort": "high",
        "topology": "qwen4_primary",
        "max_continuations": 2,
        "routing": {
            "card_id": "gpu1-qwen4",
            "resolved_alias": "qwen4",
            "pi_provider": "gpu1",
            "pi_model_arg": "qwen4",
            "model_id": "qwen4-35b-a3b",
            "base_url": "http://127.0.0.1:8014/v1",
            "up": True,
        },
    }
    res = srv._execute_job_spec_sync(spec)
    assert res["status"] == "done"
    assert res["continuations"] == 1
    assert len(prompts_seen) == 2
    assert "VERIFIER GUARD" in prompts_seen[1]
    assert res["verifier_unexecuted_pass"] is False


def test_verifier_png_mention_does_not_override_cross_card_exclusion() -> None:
    # Regression test: when an auditor's worker answer mentions `.png` filenames in text,
    # a cross-card verifier excluding `gpu2-flash` must STILL land on `gpu1-qwen4`!
    engines = _mock_4card_engines()[:2]
    chosen, trace = fs.select_fleet_card(
        engines,
        role="verifier",
        mode="single",
        topology="multi_card_spread",
        task="Verify worker answer referencing /tmp/chart_dark.png and metrics.json.",
        files=None,
        exclude_card_ids=["gpu2-flash", "flash-next"],
    )
    assert chosen is not None
    assert trace["requirements"]["needs_vision"] is False
    assert chosen["card_id"] == "gpu1-qwen4"
    assert trace["cross_card_independent"] is True

    # Explicit image attachment in `files=[...]` STILL routes to vision card
    chosen_v, trace_v = fs.select_fleet_card(
        engines,
        role="verifier",
        mode="single",
        topology="multi_card_spread",
        task="Inspect attached plot",
        files=["/tmp/chart_dark.png"],
        exclude_card_ids=["gpu1-qwen4"],
    )
    assert chosen_v is not None
    assert trace_v["requirements"]["needs_vision"] is True
    assert chosen_v["card_id"] == "gpu2-flash"


def test_ephemeral_goal_gestalt_anchor_and_trivial_done_check() -> None:
    assert oe.is_trivial_done_check("") is True
    assert oe.is_trivial_done_check("true") is True
    assert oe.is_trivial_done_check("echo ok; exit 0") is True
    assert oe.is_trivial_done_check("pytest -q tests/") is False

    anchor = oe.build_ephemeral_goal_gestalt_anchor(
        objective="Deliver verified dual-card pipeline",
        done_check="pytest -q tests/",
        role="orchestrator",
        wave_idx=3,
        last_status="2/2 workers passed",
    )
    assert '<live_anchor role="orchestrator" wave="3">' in anchor
    assert "NEVER declare DONE on partial work" in anchor
    assert "pytest -q tests/" in anchor

    followup = oe.build_pending_children_followup_prompt(
        "sub-root",
        [{"job_id": "sub-c1", "role": "implementer", "card_id": "gpu1-qwen4", "status": "done", "done_check_passed": True, "answer": "ok"}],
        objective="Deliver verified dual-card pipeline",
        done_check="pytest -q tests/",
        wave_idx=2,
    )
    assert "<live_anchor" in followup
    assert "Mandatory Done-Check: pytest -q tests/" in followup


def test_interleaved_mode_alias_and_verify_async_flag() -> None:
    assert oe.resolve_execution_mode("implementer", "interleaved") == ("midthink", 0, 2)
    assert oe.resolve_execution_mode("orchestrator", "hyperthink") == ("hyperthink", 0, 2)
