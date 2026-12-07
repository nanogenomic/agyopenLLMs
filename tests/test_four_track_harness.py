#!/usr/bin/env python3
"""Unit & integration tests for the reusable Four-Track Local Swarm Harness."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

MCP_DIR = Path(__file__).resolve().parent.parent / "mcp-server"
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

import four_track_harness as fth  # noqa: E402


class FakeSwarmRuntime:
    """Deterministic in-memory runtime mocking local_subagent_spawn/midthink/wait/result."""

    def __init__(self, script: Dict[str, List[Dict[str, Any]]]) -> None:
        self.script = {k: list(v) for k, v in script.items()}
        self.spawn_calls: List[Dict[str, Any]] = []
        self.midthink_calls: List[Dict[str, Any]] = []
        self.wait_calls: List[List[str]] = []
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._seq = 0

    def _next_job(self, kind: str, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        self._seq += 1
        jid = f"fake-{kind}-{self._seq:03d}"
        # Match script entry by model/role or fallback sequential queue
        key = None
        for cand in self.script:
            if cand in str(kwargs.get("task") or "") and self.script[cand]:
                key = cand
                break
        if key is None:
            for cand, q in self.script.items():
                if q:
                    key = cand
                    break
        spec = self.script[key].pop(0) if key else {}
        card_id = spec.get("card_id")
        if not card_id:
            excl = set(kwargs.get("exclude_card_ids") or [])
            if "gpu1-qwen4" in excl:
                card_id = "gpu2-flash"
            elif kwargs.get("model") == "flash-next":
                card_id = "gpu2-flash"
            else:
                card_id = "gpu1-qwen4"
        model = spec.get("model") or ("flash-next" if card_id == "gpu2-flash" else kwargs.get("model") or "qwen4")
        rec = {
            "job_id": jid,
            "role": kwargs.get("role", "researcher"),
            "model": model,
            "model_id": f"{model}-id",
            "card_id": card_id,
            "effort": kwargs.get("effort", "high"),
            "status": spec.get("status", "done"),
            "exit_code": spec.get("exit_code", 0),
            "elapsed_s": spec.get("elapsed_s", 12.5),
            "tool_calls": spec.get("tool_calls", ["read", "bash"]),
            "done_check_passed": spec.get("done_check_passed", True),
            "output_sha16": spec.get("output_sha16", f"sha16_{self._seq:04d}abcdef"),
            "file_sha16s": spec.get("file_sha16s", {}),
            "answer": spec.get("answer", f"SUBAGENT_RECEIPT ok for {jid}"),
            "error": spec.get("error"),
        }
        self._jobs[jid] = rec
        return {
            "job_id": jid,
            "status": "running",
            "model": model,
            "card_id": card_id,
            "effort": rec["effort"],
            "log_path": f"/tmp/{jid}.log",
        }

    async def spawn(self, **kwargs: Any) -> Dict[str, Any]:
        self.spawn_calls.append(dict(kwargs))
        return self._next_job("spawn", kwargs)

    async def midthink(self, **kwargs: Any) -> Dict[str, Any]:
        self.midthink_calls.append(dict(kwargs))
        return self._next_job("midthink", kwargs)

    async def wait(self, job_ids: List[str], timeout_s: int = 300) -> Dict[str, Any]:
        self.wait_calls.append(list(job_ids))
        return {"all_done": True, "results": [self._jobs[j] for j in job_ids]}

    async def result(self, job_id: str, max_chars: int = 24000) -> Dict[str, Any]:
        return dict(self._jobs[job_id])


def test_validate_dag_waves_and_prompt_files(tmp_path: Path) -> None:
    p1 = tmp_path / "p1.txt"
    p1.write_text("Check `backticks` and $DOLLAR_VAR safely without shell mangling.", encoding="utf-8")
    p2 = tmp_path / "p2.txt"
    p2.write_text("Verify module B cleanly.", encoding="utf-8")

    manifest = {
        "name": "test-waves",
        "cwd": str(tmp_path),
        "tracks": [
            {"id": "t1", "role": "explorer", "model": "qwen4", "effort": "low", "prompt_file": "p1.txt"},
            {"id": "t2", "role": "implementer", "model": "qwen4", "effort": "high", "owned_files": ["a.py"], "task": "@p2.txt"},
            {"id": "t3", "role": "implementer", "model": "qwen4", "effort": "high", "owned_files": ["b.py"], "task": "Edit b.py"},
            {"id": "t4", "role": "verifier", "model": "flash-next", "effort": "medium", "depends_on": ["t1", "t2", "t3"], "task": "Verify all"},
        ],
    }
    plan = fth.validate_manifest(manifest, base_dir=tmp_path)
    assert plan["waves"] == [["t1", "t2", "t3"], ["t4"]]
    t1 = next(t for t in plan["tracks"] if t["id"] == "t1")
    assert "`backticks`" in t1["task"] and "$DOLLAR_VAR" in t1["task"]
    t2 = next(t for t in plan["tracks"] if t["id"] == "t2")
    assert t2["task"] == "Verify module B cleanly."


def test_reject_overlapping_owned_files_on_concurrent_writers(tmp_path: Path) -> None:
    manifest = {
        "cwd": str(tmp_path),
        "tracks": [
            {"id": "w1", "role": "implementer", "owned_files": ["src/core.py"], "task": "Edit core"},
            {"id": "w2", "role": "implementer", "owned_files": ["src"], "task": "Edit src dir"},
        ],
    }
    with pytest.raises(ValueError, match="Disjoint owned_files collision"):
        fth.validate_manifest(manifest, base_dir=tmp_path)

    # Adding an explicit depends_on edge serializes them and makes overlap legal
    manifest["tracks"][1]["depends_on"] = ["w1"]
    plan = fth.validate_manifest(manifest, base_dir=tmp_path)
    assert plan["waves"] == [["w1"], ["w2"]]


def test_reject_illegal_effort_and_dependency_cycles(tmp_path: Path) -> None:
    bad_qwen4 = {
        "cwd": str(tmp_path),
        "tracks": [{"id": "t1", "model": "qwen4", "effort": "medium", "task": "Inspect"}],
    }
    with pytest.raises(ValueError, match="illegal effort 'medium' for model 'qwen4'"):
        fth.validate_manifest(bad_qwen4, base_dir=tmp_path)

    bad_fn = {
        "cwd": str(tmp_path),
        "tracks": [{"id": "t1", "model": "flash-next", "effort": "high", "task": "Inspect"}],
    }
    with pytest.raises(ValueError, match="illegal effort 'high' for model 'flash-next'"):
        fth.validate_manifest(bad_fn, base_dir=tmp_path)

    cyclic = {
        "cwd": str(tmp_path),
        "tracks": [
            {"id": "a", "depends_on": ["b"], "task": "A"},
            {"id": "b", "depends_on": ["a"], "task": "B"},
        ],
    }
    with pytest.raises(ValueError, match="Dependency cycle"):
        fth.validate_manifest(cyclic, base_dir=tmp_path)


def test_capability_aware_explorer_upgrade_to_auditor(tmp_path: Path) -> None:
    manifest = {
        "cwd": str(tmp_path),
        "tracks": [
            {
                "id": "web_scout",
                "role": "explorer",
                "model": "qwen4",
                "effort": "low",
                "task": "Run curl https://example.com and pytest -q to inspect status",
            },
            {
                "id": "pure_read",
                "role": "explorer",
                "model": "qwen4",
                "effort": "low",
                "task": "Read README.md and summarize the headings.",
            },
        ],
    }
    plan = fth.validate_manifest(manifest, base_dir=tmp_path)
    by_id = {t["id"]: t for t in plan["tracks"]}
    assert by_id["web_scout"]["role"] == "auditor"
    assert by_id["web_scout"]["role_upgraded_from"] == "explorer"
    assert by_id["web_scout"]["read_only"] is True
    assert by_id["pure_read"]["role"] == "explorer"
    assert by_id["pure_read"]["role_upgraded_from"] is None


def test_self_heal_retry_on_raw_tool_call_leak_and_cross_card_verifier(tmp_path: Path) -> None:
    manifest = {
        "name": "self-heal-cross-card",
        "cwd": str(tmp_path),
        "max_retries": 1,
        "failover_card_on_retry": True,
        "tracks": [
            {"id": "t1_scout", "role": "explorer", "model": "qwen4", "effort": "low", "task": "TAG_T1 read repo"},
            {"id": "t2_impl", "role": "implementer", "model": "qwen4", "effort": "high", "owned_files": ["x.py"], "task": "TAG_T2 patch x.py"},
            {
                "id": "t3_midthink",
                "role": "researcher",
                "mode": "midthink",
                "model": "flash-next",
                "effort": "low",
                "task": "TAG_T3 prove invariant",
            },
            {
                "id": "t4_verify",
                "role": "verifier",
                "model": "qwen4",
                "effort": "high",
                "depends_on": ["t1_scout", "t2_impl", "t3_midthink"],
                "cross_card_from": ["t2_impl"],
                "task": "TAG_T4 verify everything",
            },
        ],
    }

    rt = FakeSwarmRuntime(
        {
            "TAG_T1": [{"card_id": "gpu1-qwen4", "elapsed_s": 8.0, "answer": "Found x.py:10"}],
            "TAG_T2": [
                # First attempt leaks raw <tool_call> XML with zero native tool calls!
                {
                    "card_id": "gpu1-qwen4",
                    "elapsed_s": 14.0,
                    "tool_calls": [],
                    "answer": "<tool_call><function=bash><parameter=cmd>pytest</parameter></function></tool_call>",
                },
                # Retry succeeds cleanly on failover card!
                {
                    "card_id": "gpu2-flash",
                    "elapsed_s": 11.0,
                    "tool_calls": ["edit", "bash"],
                    "file_sha16s": {"x.py": "deadbeef12345678"},
                    "answer": "SUBAGENT_RECEIPT patched x.py and pytest passed",
                },
            ],
            "TAG_T3": [{"card_id": "gpu2-flash", "elapsed_s": 9.5, "answer": "Invariant proved: 44368"}],
            "TAG_T4": [
                # First attempt commits verifier theater (claims VERIFY_PASS with zero bash tool calls!)
                {
                    "card_id": "gpu1-qwen4",
                    "elapsed_s": 6.0,
                    "tool_calls": ["read"],
                    "done_check_passed": None,
                    "answer": "VERIFY_PASS all tests passed!",
                },
                # Retry runs real bash and passes!
                {
                    "card_id": "gpu1-qwen4",
                    "elapsed_s": 7.5,
                    "tool_calls": ["read", "bash"],
                    "done_check_passed": True,
                    "answer": "VERIFY_PASS pytest --cache-clear rc=0",
                },
            ],
        }
    )

    out_dir = tmp_path / "out"
    receipt = asyncio.run(
        fth.run_four_track_manifest(
            manifest,
            base_dir=tmp_path,
            out_dir=out_dir,
            parent_lane="87cd0bda",
            runtime=rt,
        )
    )

    assert receipt["all_passed"] is True
    assert receipt["tracks_passed"] == 4
    assert receipt["total_retries"] == 2
    assert len(rt.midthink_calls) == 1
    assert len(receipt["wave_metrics"]) == 2
    assert receipt["wave_metrics"][0]["track_count"] == 3
    assert receipt["wave_metrics"][0]["wave_compute_speedup"] > 2.0
    assert receipt["max_wave_compute_speedup"] == receipt["wave_metrics"][0]["wave_compute_speedup"]

    by_id = {t["id"]: t for t in receipt["tracks"]}
    assert by_id["t2_impl"]["retries"] == 1
    assert by_id["t2_impl"]["attempt_history"][0]["leak_detected"] is True
    assert by_id["t2_impl"]["attempt_history"][0]["issue"] == "raw_tool_call_leak"
    assert "gpu1-qwen4" in by_id["t2_impl"]["exclude_card_ids_used"]

    # t4_verify should have received upstream receipts AND excluded t2_impl's final card (`gpu2-flash`)
    t4_spawn = [c for c in rt.spawn_calls if "TAG_T4" in c["task"]][0]
    assert "<UPSTREAM_TRACK_RECEIPTS>" in t4_spawn["task"]
    assert "deadbeef12345678" in t4_spawn["task"]
    assert "gpu2-flash" in (t4_spawn["exclude_card_ids"] or [])
    assert by_id["t4_verify"]["attempt_history"][0]["theater_detected"] is True

    # Receipt and Markdown files must exist on disk with valid SHA-16s
    r_path = Path(receipt["receipt_path"])
    m_path = Path(receipt["summary_path"])
    assert r_path.is_file() and m_path.is_file()
    assert fth.sha16_file(r_path) == receipt["receipt_sha16"]
    assert "Four-Track Local Swarm Receipt" in m_path.read_text(encoding="utf-8")


def test_cli_init_spec_and_validate_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec_path = tmp_path / "audit.json"
    assert fth.main(["init-spec", "--out", str(spec_path), "--preset", "audit-only", "--cwd", str(tmp_path)]) == 0
    assert spec_path.is_file()
    assert fth.main(["validate", "--spec", str(spec_path), "--json"]) == 0
    out = capsys.readouterr().out
    # Second line block is JSON from validate
    idx = out.index("{")
    parsed = json.loads(out[idx:])
    assert parsed["ok"] is True
    assert len(parsed["plan"]["tracks"]) == 4
    assert len(parsed["plan"]["waves"]) == 2
