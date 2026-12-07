"""Tests for universal multi-CLI collectors, All-Lanes Roll-Up, /app deck, and setup-cli."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_viewer_module():
    path = REPO_ROOT / "viewer-server" / "local-swarm-ui"
    loader = importlib.machinery.SourceFileLoader("local_swarm_ui_mod", str(path))
    spec = importlib.util.spec_from_loader("local_swarm_ui_mod", loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["local_swarm_ui_mod"] = mod
    loader.exec_module(mod)
    return mod


def test_claude_and_codex_collectors_and_parsers(tmp_path: Path, monkeypatch):
    v = _load_viewer_module()

    # 1. Synthetic Claude Code session JSONL
    claude_dir = tmp_path / "claude_projects" / "-tmp-demo-proj"
    claude_dir.mkdir(parents=True)
    c_file = claude_dir / "11111111-2222-3333-4444-555555555555.jsonl"
    c_rows = [
        {
            "type": "user",
            "sessionId": "11111111-2222-3333-4444-555555555555",
            "cwd": "/tmp/demo-proj",
            "timestamp": "2026-12-07T07:00:00Z",
            "message": {"role": "user", "content": "Inspect tokenizer Edge Case #42 and fix tests."},
        },
        {
            "type": "assistant",
            "sessionId": "11111111-2222-3333-4444-555555555555",
            "cwd": "/tmp/demo-proj",
            "timestamp": "2026-12-07T07:01:00Z",
            "message": {
                "model": "claude-opus-4-6",
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "Checking boundary conditions."},
                    {"type": "text", "text": "Fixed edge case in tokenizer.py and verified 12/12 pytest passing.\nBearer secret_tok_should_be_redacted"},
                ],
            },
        },
    ]
    c_file.write_text("\n".join(json.dumps(r) for r in c_rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(v, "CLAUDE_PROJECTS_DIR", tmp_path / "claude_projects")

    c_threads = v._collect_claude_threads(limit=10)
    assert len(c_threads) == 1
    assert c_threads[0]["source"] == "claude"
    assert c_threads[0]["model"] == "claude-opus-4-6"
    assert "Inspect tokenizer Edge Case #42" in c_threads[0]["title"]
    assert "secret_tok_should_be_redacted" not in c_threads[0]["latest_output"]

    c_meta, c_msgs = v._parse_claude_jsonl(c_file, max_messages=50)
    assert c_meta["session_id"] == "11111111-2222-3333-4444-555555555555"
    assert len(c_msgs) == 2
    assert c_msgs[1]["role"] == "assistant"
    assert "secret_tok_should_be_redacted" not in c_msgs[1]["text"]

    # 2. Synthetic Codex CLI session JSONL under YYYY/MM/DD/rollout-*.jsonl
    codex_day = tmp_path / "codex_sessions" / "2026" / "12" / "07"
    codex_day.mkdir(parents=True)
    x_file = codex_day / "rollout-2026-12-07T07-05-00-aaaa-bbbb.jsonl"
    x_rows = [
        {"type": "session_meta", "timestamp": "2026-12-07T07:05:00Z", "payload": {"id": "codex-thread-99", "cwd": "/tmp/demo-codex"}},
        {"type": "turn_context", "timestamp": "2026-12-07T07:05:01Z", "payload": {"cwd": "/tmp/demo-codex", "model": "gpt-5.2-codex"}},
        {"type": "response_item", "timestamp": "2026-12-07T07:05:02Z", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Audit async queue locking in scheduler.py"}]}},
        {"type": "response_item", "timestamp": "2026-12-07T07:05:10Z", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Verified fcntl lock coverage and added regression test."}]}},
    ]
    x_file.write_text("\n".join(json.dumps(r) for r in x_rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(v, "CODEX_SESSIONS_DIR", tmp_path / "codex_sessions")

    x_threads = v._collect_codex_threads(limit=10)
    assert len(x_threads) == 1
    assert x_threads[0]["source"] == "codex"
    assert x_threads[0]["id"] == "codex-thread-99"
    assert x_threads[0]["model"] == "gpt-5.2-codex"
    x_meta, x_msgs = v._parse_codex_jsonl(x_file, max_messages=50)
    assert len(x_msgs) == 2
    assert x_msgs[1]["model"] == "gpt-5.2-codex"


def test_multicli_all_lanes_rollup_and_standalone_app(tmp_path: Path, monkeypatch):
    v = _load_viewer_module()
    v._THREADS_LIST_CACHE.clear()
    v._ALL_LANES_ROLLUP_CACHE.clear()

    # Empty real AGY/Claude/Codex/Gemini dirs except synthetic MCP orchestrator root + child
    monkeypatch.setattr(v, "CLAUDE_PROJECTS_DIR", tmp_path / "no_claude")
    monkeypatch.setattr(v, "CODEX_SESSIONS_DIR", tmp_path / "no_codex")
    monkeypatch.setattr(v, "GEMINI_CLI_TMP_DIR", tmp_path / "no_gem")
    monkeypatch.setattr(v, "AGY_BRAIN_DIR", tmp_path / "no_agy")
    monkeypatch.setattr(v, "_load_agy_summaries", lambda: ({}, {}))
    monkeypatch.setattr(v, "_read_handoffs", lambda: [])
    monkeypatch.setattr(v, "_read_local_tmux_sessions", lambda capture_lines=0: [])
    monkeypatch.setattr(v, "PI_SESSIONS_DIR", tmp_path / "no_pi")
    monkeypatch.setattr(v, "OMP_SESSIONS_DIR", tmp_path / "no_omp")

    # Add synthetic Claude session linked with an MCP child worker
    cdir = tmp_path / "no_claude" / "proj"
    cdir.mkdir(parents=True)
    cf = cdir / "cl-parent-0001.jsonl"
    cf.write_text(
        "\n".join([
            json.dumps({"type": "user", "sessionId": "cl-parent-0001", "cwd": "/tmp/p", "message": {"role": "user", "content": "Refactor multi-card router module and split request queue helpers cleanly."}}),
            json.dumps({"type": "assistant", "sessionId": "cl-parent-0001", "cwd": "/tmp/p", "message": {"model": "claude-sonnet-4", "role": "assistant", "content": [{"type": "text", "text": "Spawning parallel local worker subagent on GPU1 to implement and verify router helper changes across test suite."}]}}),
        ])
        + "\n",
        encoding="utf-8",
    )

    jobs_doc = [
        {
            "job_id": "sub-root-orch",
            "mode": "orchestrate",
            "role": "orchestrator",
            "backend": "pi",
            "model": "qwen4",
            "status": "done",
            "started_at": "2026-12-07T07:00:00Z",
            "finished_at": "2026-12-07T07:01:00Z",
            "task_preview": "Standalone MCP orchestrator root",
            "answer": "All waves finished clean.",
        },
        {
            "job_id": "sub-child-01",
            "parent_job_id": "sub-root-orch",
            "role": "verifier",
            "backend": "pi",
            "model": "qwen4",
            "status": "done",
            "started_at": "2026-12-07T07:00:10Z",
            "finished_at": "2026-12-07T07:00:50Z",
            "task_preview": "Run pytest",
            "answer": "13/13 passed",
        },
        {
            "job_id": "sub-claude-child",
            "parent_conv_id": "cl-parent-0001",
            "role": "implementer",
            "backend": "pi",
            "model": "qwen4",
            "status": "done",
            "started_at": "2026-12-07T07:02:00Z",
            "finished_at": "2026-12-07T07:02:20Z",
            "task_preview": "Implement router helper",
            "answer": "Done.",
        },
    ]
    monkeypatch.setattr(v, "_load_mcp_jobs_merged", lambda: jobs_doc)

    rollup = v.collect_all_lanes_rollup(limit=20, source="all")
    assert rollup["ok"] is True
    by_id = {ln["lane_id"]: ln for ln in rollup["lanes"]}
    assert "cl-parent-0001" in by_id
    assert by_id["cl-parent-0001"]["cli_badge"] == "Claude Code"
    assert by_id["cl-parent-0001"]["counts"]["local_workers"] == 1
    assert "sub-root-orch" in by_id
    assert by_id["sub-root-orch"]["cli_badge"] == "MCP Swarm"
    assert by_id["sub-root-orch"]["counts"]["local_workers"] == 1

    # Source filter check
    cl_only = v.collect_all_lanes_rollup(limit=20, source="claude")
    assert len(cl_only["lanes"]) == 1
    assert cl_only["lanes"][0]["source"] == "claude"

    # Thread detail lane_rollup check for both claude & mcp
    code, c_det = v.collect_thread_detail("claude", "cl-parent-0001", max_messages=50)
    assert code == 200 and c_det["ok"] is True
    assert c_det["lane_rollup"]["total_agents"] == 2

    # Standalone browser bridge dispatch check
    assert 'src="/dashboard.html"' in v.STANDALONE_APP_SHELL_HTML
    assert "/api/mcp-tool" in v.STANDALONE_APP_SHELL_HTML
    eng_mock = types.SimpleNamespace(get_state=lambda: {"engines": [{"id": "gpu1-qwen4", "endpoint": "http://127.0.0.1:8014", "up": True, "decode_tokps": 240.0, "running_reqs": 2, "context_len": 1048576, "kv_gpu_tokens": 1000000, "kv_used_tokens": 100000}]})
    m_res = v._handle_standalone_mcp_tool("local_models", {}, eng_mock)
    assert m_res["ok"] is True
    assert m_res["engines"][0]["alias"] == "qwen4"
    assert m_res["engines"][0]["metrics"]["gen_throughput_tok_s"] == 240.0


def test_local_subagent_ctl_setup_cli_dry_run():
    ctl = REPO_ROOT / "mcp-server" / "bin" / "local-subagent-ctl"
    proc = subprocess.run([sys.executable, str(ctl), "--json", "setup-cli", "all"], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    doc = json.loads(proc.stdout)
    assert doc["ok"] is True
    assert doc["dry_run"] is True
    targets = {c["target"]: c for c in doc["configs"]}
    assert set(targets.keys()) == {"claude", "codex", "gemini", "agy", "cursor", "opencode", "pi"}
    assert all(not c["applied"] for c in doc["configs"])
    assert "local-llm-swarm" in json.dumps(targets["claude"]["json_patch"])
    assert "[mcp_servers.local-llm-swarm]" in targets["codex"]["toml_block"]


def test_mcp_server_valid_sources_timeouts_and_mtime_reload(tmp_path: Path, monkeypatch):
    import os
    import inspect
    import server as srv

    assert {"mcp", "omp", "pi", "tmux", "agy", "claude", "codex", "gemini"}.issubset(
        srv._VALID_THREAD_SOURCES
    )

    # Verify HTTP client timeouts are >= 10s so busy collectors don't falsely fall back
    for fn in (srv._fetch_threads_sync, srv._fetch_thread_detail_sync, srv._fetch_outputs_sync):
        src_txt = inspect.getsource(fn)
        assert "timeout=2.5" not in src_txt and "timeout=3.0" not in src_txt
        assert ("timeout=10.0" in src_txt) or ("timeout=12.0" in src_txt)

    # Verify _load_local_swarm_ui_mod resolves fallback + reloads when file mtime advances
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(srv, "_LOCAL_SWARM_UI_MOD", None)
    monkeypatch.setattr(srv, "_LOCAL_SWARM_UI_MOD_MTIME", 0.0)

    mod1 = srv._load_local_swarm_ui_mod()
    assert mod1 is not None
    assert hasattr(mod1, "collect_thread_detail")

    # Point HOME~/.local/bin/local-swarm-ui to a tiny module and bump mtime
    bin_dir = tmp_path / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    fake_ui = bin_dir / "local-swarm-ui"
    fake_ui.write_text("MARKER_VERSION = 1\n", encoding="utf-8")
    os.utime(fake_ui, (1700000000, 1700000000))
    mod_a = srv._load_local_swarm_ui_mod()
    assert mod_a.MARKER_VERSION == 1

    # Same mtime -> cached object
    assert srv._load_local_swarm_ui_mod() is mod_a

    # Newer mtime -> auto-reloaded object
    fake_ui.write_text("MARKER_VERSION = 2\n", encoding="utf-8")
    os.utime(fake_ui, (1700000010, 1700000010))
    mod_b = srv._load_local_swarm_ui_mod()
    assert mod_b is not mod_a
    assert mod_b.MARKER_VERSION == 2


def test_orchestrator_subagent_defaults_inheritance_and_cli_flags(tmp_path: Path, monkeypatch):
    import server as srv
    import orchestrator_engine as oe

    # Isolate state dirs to tmp_path so no live jobs.json is touched
    monkeypatch.setattr(srv, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(srv, "LOGS_DIR", tmp_path / "state" / "logs")
    monkeypatch.setattr(srv, "SPECS_DIR", tmp_path / "state" / "specs")
    monkeypatch.setattr(srv, "SESSIONS_DIR", tmp_path / "state" / "sessions")
    monkeypatch.setattr(srv, "JOBS_PATH", tmp_path / "state" / "jobs.json")
    monkeypatch.setattr(srv, "JOBS_LOCK_PATH", tmp_path / "state" / "jobs.lock")
    monkeypatch.setattr(srv, "COMPLETIONS_LOG_PATH", tmp_path / "state" / "completions.jsonl")
    monkeypatch.setattr(srv, "COMPLETIONS_LOCK_PATH", tmp_path / "state" / ".completions.lock")
    monkeypatch.setattr(srv, "AGY_INBOX_PATH", tmp_path / "state" / "INBOX.md")

    fake_snap = {
        "engines": [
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
                "id": "gpu2-flash-next",
                "card_id": "gpu2-flash-next",
                "alias": "flash-next",
                "pi_provider": "gpu2",
                "tier": "tier3",
                "base_url": "http://127.0.0.1:8012/v1",
                "primary_model": "qwen38-flash-next",
                "models": ["qwen38-flash-next"],
                "default_ctx": 2097152,
                "max_slots": 8,
                "capabilities": ["reasoning", "long_ctx", "vision", "orchestrate", "tools"],
                "up": True,
                "optional": False,
                "metrics": {"running_reqs": 0, "queued_reqs": 0, "kv_usage_pct": 5.0, "gen_throughput_tok_s": 400.0},
            },
        ],
        "fleet_budget": {"cards": [], "recommended_concurrency": 8},
    }

    # 1. Spawn orchestrator (qwen4 / high) configured with subagent defaults (flash-next / medium / omp)
    orch = srv._spawn_job_record_and_spec(
        task="Coordinate multi-file audit",
        role="orchestrator",
        model="qwen4",
        effort="high",
        backend="pi",
        cwd=str(tmp_path),
        files=None,
        read_only=None,
        verify=False,
        session_id=None,
        timeout_s=600,
        launch_detached=False,
        probe_snapshot=fake_snap,
        topology="qwen4-orch-fn-subs",
        include_gestalt=False,
        mode="orchestrate",
        subagent_model="flash-next",
        subagent_effort="medium",
        subagent_backend="omp",
    )
    ojob = orch["job"]
    assert ojob["subagent_model"] == "flash-next"
    assert ojob["subagent_effort"] == "medium"
    assert ojob["subagent_backend"] == "omp"
    assert "Configured child subagent defaults: model=`flash-next`, effort=`medium`, backend=`omp`" in orch["spec"]["prompt"]

    # 2. Spawn child with model="auto", effort="auto", backend="auto" -> inherits flash-next / medium / omp
    child_inherit = srv._spawn_job_record_and_spec(
        task="Inspect log directory",
        role="explorer",
        model="auto",
        effort="auto",
        backend="auto",
        cwd=str(tmp_path),
        files=None,
        read_only=None,
        verify=False,
        session_id=None,
        timeout_s=300,
        parent_job_id=ojob["job_id"],
        launch_detached=False,
        probe_snapshot=fake_snap,
        topology="multi_card_spread",
        include_gestalt=False,
    )
    assert child_inherit["job"]["model"] == "flash-next"
    assert child_inherit["job"]["effort"] == "medium"
    assert child_inherit["job"]["backend"] == "omp"

    # 3. Explicit child override stays respected
    child_override = srv._spawn_job_record_and_spec(
        task="Patch Python file",
        role="implementer",
        model="qwen4",
        effort="high",
        backend="pi",
        cwd=str(tmp_path),
        files=None,
        read_only=None,
        verify=False,
        session_id=None,
        timeout_s=300,
        parent_job_id=ojob["job_id"],
        launch_detached=False,
        probe_snapshot=fake_snap,
        topology="multi_card_spread",
        include_gestalt=False,
    )
    assert child_override["job"]["model"] == "qwen4"
    assert child_override["job"]["effort"] == "high"
    assert child_override["job"]["backend"] == "pi"

    # 4. Verify CLI --subagent-* flags and standalone bridge forwarding
    ctl = REPO_ROOT / "mcp-server" / "bin" / "local-subagent-ctl"
    for subcmd in ("orchestrate", "spawn"):
        hp = subprocess.run([sys.executable, str(ctl), subcmd, "--help"], capture_output=True, text=True, check=False)
        assert hp.returncode == 0
        assert "--subagent-model" in hp.stdout
        assert "--subagent-effort" in hp.stdout
        assert "--subagent-backend" in hp.stdout

    v = _load_viewer_module()
    captured_cmds = []
    monkeypatch.setattr(v, "_resolve_swarm_ctl_bin", lambda: str(ctl))
    monkeypatch.setattr(
        v.subprocess,
        "run",
        lambda cmd, **kw: captured_cmds.append(cmd) or types.SimpleNamespace(returncode=0, stdout='{"ok": true, "job_id": "sub-test"}', stderr=""),
    )
    v._handle_standalone_mcp_tool(
        "local_swarm_orchestrate",
        {
            "objective": "Test goal",
            "topology": "multi_card_spread",
            "model": "qwen4",
            "effort": "high",
            "backend": "pi",
            "subagent_model": "flash-next",
            "subagent_effort": "medium",
            "subagent_backend": "omp",
            "max_children": 12,
            "max_waves": 4,
        },
        types.SimpleNamespace(get_state=lambda: {"engines": []}),
    )
    assert captured_cmds and "--subagent-model" in captured_cmds[0]
    assert "flash-next" in captured_cmds[0] and "omp" in captured_cmds[0]

    # Verify protocol block helper directly when all auto -> omits redundant policy line
    blk = oe.build_orchestrator_protocol_block(
        job_id="sub-123", parent_lane="lane-1", depth=0, max_depth=2, max_children=8, max_waves=4, topology="multi_card_spread"
    )
    assert "Configured child subagent defaults" not in blk


def test_live_stream_large_tail_message_end_and_terminal_status_fallback(tmp_path: Path, monkeypatch):
    v = _load_viewer_module()

    # 1. Log with a 350 KB trailing agent_end line after message_end -> must still recover text/thinking (>256KB window)
    log_p = tmp_path / "large.log"
    msg_end_ev = {
        "type": "message_end",
        "message": {
            "role": "assistant",
            "stopReason": "stop",
            "content": [
                {"type": "thinking", "thinking": "Checked shard 5 invariants carefully."},
                {"type": "text", "text": "Shard 5 completed with zero errors."},
            ],
            "usage": {"output": 120, "reasoning": 80},
        },
    }
    huge_agent_end = {"type": "agent_end", "messages": [{"role": "user", "content": "X" * 350000}]}
    log_p.write_text(json.dumps(msg_end_ev) + "\n" + json.dumps(huge_agent_end) + "\n", encoding="utf-8")

    ls_done = v._parse_live_stream_log(log_p, is_running=False)
    assert "Shard 5 completed" in ls_done["text"]
    assert "Checked shard 5" in ls_done["thinking"]
    assert ls_done["is_streaming"] is False

    ls_run = v._parse_live_stream_log(log_p, is_running=True)
    assert ls_run["is_streaming"] is True

    # 2. collect_thread_detail("mcp", ...) injects visible answer & terminal TIMEOUT/CANCELLED status even when session.jsonl has tool/thinking msgs
    state_dir = tmp_path / "mcp_state"
    logs_dir = state_dir / "logs"
    specs_dir = state_dir / "specs"
    sess_dir = state_dir / "sessions"
    for d in (logs_dir, specs_dir, sess_dir):
        d.mkdir(parents=True)

    sp_t = sess_dir / "sub-timeout1.jsonl"
    sp_t.write_text(
        json.dumps({"type": "session", "id": "s1", "cwd": str(tmp_path), "timestamp": "2026-12-07T08:00:00Z"}) + "\n"
        + json.dumps({"type": "message", "timestamp": "2026-12-07T08:00:01Z", "message": {"role": "user", "content": "Run deep audit."}}) + "\n"
        + json.dumps({"type": "message", "timestamp": "2026-12-07T08:00:02Z", "message": {"role": "assistant", "content": [{"type": "toolCall", "id": "t1", "name": "bash", "arguments": {"command": "ls"}}]}}) + "\n",
        encoding="utf-8",
    )
    lp_t = logs_dir / "sub-timeout1.log"
    lp_t.write_text(json.dumps({"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "delta": "Still scanning 983k clips..."}}) + "\n", encoding="utf-8")

    sp_ans = sess_dir / "sub-ansback.jsonl"
    sp_ans.write_text(sp_t.read_text(encoding="utf-8"), encoding="utf-8")

    jobs_doc = {
        "jobs": {
            "sub-timeout1": {
                "job_id": "sub-timeout1",
                "status": "timeout",
                "role": "implementer",
                "backend": "pi",
                "model": "qwen4",
                "cwd": str(tmp_path),
                "session_path": str(sp_t),
                "log_path": str(lp_t),
                "started_at": "2026-12-07T08:00:00Z",
                "finished_at": "2026-12-07T08:05:00Z",
                "elapsed_s": 300.0,
                "turns": 4,
                "error": "in_flight_generation: exceeded timeout_s=300",
                "answer": "",
            },
            "sub-ansback": {
                "job_id": "sub-ansback",
                "status": "done",
                "role": "implementer",
                "backend": "pi",
                "model": "qwen4",
                "cwd": str(tmp_path),
                "session_path": str(sp_ans),
                "log_path": str(lp_t),
                "started_at": "2026-12-07T08:00:00Z",
                "finished_at": "2026-12-07T08:01:00Z",
                "elapsed_s": 60.0,
                "turns": 2,
                "answer": "Recovered answer from job record.",
            },
        }
    }
    monkeypatch.setattr(v, "MCP_STATE_DIR", state_dir)
    monkeypatch.setattr(v, "MCP_SPECS_DIR", specs_dir)
    monkeypatch.setattr(v, "_load_mcp_jobs_merged", lambda: list(jobs_doc["jobs"].values()))
    monkeypatch.setattr(v, "_load_agy_summaries", lambda: ({}, {}))
    monkeypatch.setattr(v, "_read_handoffs", lambda: [])
    monkeypatch.setattr(v, "_read_local_tmux_sessions", lambda capture_lines=0: [])

    code1, det1 = v.collect_thread_detail("mcp", "sub-timeout1", max_messages=80)
    assert code1 == 200 and det1["ok"] is True
    err_msgs = [m for m in det1["messages"] if m.get("role") == "system" and m.get("is_error")]
    assert len(err_msgs) == 1
    assert "Worker TIMEOUT" in err_msgs[0]["title"]
    assert "Still scanning 983k clips" in err_msgs[0]["text"]

    code2, det2 = v.collect_thread_detail("mcp", "sub-ansback", max_messages=80)
    assert code2 == 200 and det2["ok"] is True
    vis_asst = [m for m in det2["messages"] if m.get("role") == "assistant" and not m.get("tool_calls")]
    assert len(vis_asst) == 1 and "Recovered answer from job record." in vis_asst[0]["text"]

    dash = (REPO_ROOT / "mcp-app-ui" / "dist" / "dashboard.html").read_text(encoding="utf-8")
    assert "Gestalt Context" in dash and "steps-preview" in dash


def test_midthink_parser_session_kvbridge_and_role_badges(tmp_path: Path):
    import engines
    import kvbridge
    import midthink_engine as mt
    import orchestrator_engine as oe

    # 1. Orchestrator mode includes midthink & optional Delta helpers marked optional=True
    assert "midthink" in oe.VALID_MODES
    assert oe.resolve_execution_mode("orchestrator", "midthink") == ("midthink", 0, 2)
    eng_list = getattr(engines, "ENGINE_SPECS", None) or getattr(engines, "ENGINES", None) or getattr(engines, "BUILTIN_ENGINES", None) or []
    eng_by_alias = {e["alias"]: e for e in eng_list}
    assert eng_by_alias["lfm3"]["optional"] is True
    assert eng_by_alias["lfm3-vl"]["optional"] is True

    # 2. Chunk-boundary-safe MidThinkForkParser
    parser = mt.MidThinkForkParser()
    stream = 'Thinking... <fork type="python">print(6*7)</fork> and <fork_verify>check 42</fork_verify> <join/>'
    found = []
    for i in range(0, len(stream), 3):
        found.extend(parser.feed("thinking", stream[i : i + 3]))
    assert len(found) == 2
    assert found[0].fork_type == "python" and "6*7" in found[0].body
    assert found[1].fork_type == "verify" and "check 42" in found[1].body

    # 3. Mocked multi-round run_midthink_session with real Python sandbox + mocked cross-card verifier
    call_idx = {"n": 0}

    def fake_stream(base_url, payload, timeout_s):
        if "independent cross-card verifier" in (payload["messages"][0]["content"]):
            yield {"choices": [{"delta": {"content": "VERIFY_PASS: 42 is exact."}}], "usage": {"prompt_tokens": 20, "completion_tokens": 8}}
            return
        call_idx["n"] += 1
        if call_idx["n"] == 1:
            txt = 'Let me run <fork type="python">print(6*7)</fork> and <fork type="verify">is 6*7==42?</fork> while planning <join/>'
            for k in range(0, len(txt), 11):
                yield {"choices": [{"delta": {"reasoning_content": txt[k : k + 11]}}]}
            yield {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 200, "completion_tokens": 35}}
        else:
            yield {"choices": [{"delta": {"content": "Final verified answer: 42."}}]}
            yield {
                "choices": [{"delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 280, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": 270}},
            }

    res = mt.run_midthink_session(
        task="Compute 6*7",
        primary_base_url="http://127.0.0.1:8012/v1",
        primary_model_id="qwen38-flash-next",
        primary_alias="flash-next",
        effort="low",
        cross_base_url="http://127.0.0.1:8014/v1",
        cross_model_id="qwen4-35b-a3b",
        cross_alias="qwen4",
        log_path=tmp_path / "mt.log",
        stream_fn=fake_stream,
    )
    assert res["ok"] is True
    assert res["rounds"] == 2
    assert res["forks_launched"] == 2
    assert "42" in res["answer"]
    assert res["continuation_kv_cache_hit_pct"] > 90.0

    # 4. KVBridge SharedPrefixHasher + LocalNVMeTier + Loopback 40G Server/Client
    hasher = kvbridge.SharedPrefixHasher(page_size=64)
    toks = list(range(10, 10 + 192))
    keys = hasher.block_keys(toks)
    assert len(keys) == 3 and keys == hasher.block_keys(toks)

    srv_dir = tmp_path / "kvb_srv"
    loc_dir = tmp_path / "kvb_loc"
    srv = kvbridge.KVBridge40GServer("127.0.0.1", 0, srv_dir, workers=1)
    # Test LocalNVMeTier + StripedKVTierStore directly on local tier
    st = kvbridge.StripedKVTierStore(local_tier=kvbridge.LocalNVMeTier(loc_dir), max_workers=4)
    blobs = [b"A" * 1024, b"B" * 1024, b"C" * 1024]
    assert all(st.batch_set_v1(keys, blobs))
    assert all(st.batch_exists(keys))
    got = st.batch_get_v1(keys, cold=True)
    assert got == blobs
    assert all(st.batch_delete(keys))
    st.close()

    # 5. CLI midthink --help + Role badges in built dashboard.html
    ctl = REPO_ROOT / "mcp-server" / "bin" / "local-subagent-ctl"
    hp = subprocess.run([sys.executable, str(ctl), "midthink", "--help"], capture_output=True, text=True, check=False)
    assert hp.returncode == 0 and "--cross-model" in hp.stdout

    dash = (REPO_ROOT / "mcp-app-ui" / "dist" / "dashboard.html").read_text(encoding="utf-8")
    assert "2M FLAGSHIP" in dash and "32-SLOT WORKHORSE" in dash and "FAST-1.7B" in dash
    assert "Mid-Think Fork" in dash and "TIER 1" not in dash

