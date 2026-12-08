from __future__ import annotations

import json
import sys

import server


def test_verifier_mutation_exempts_hermes_runtime_logs_only():
    git_before = {"src/app.py": "clean", ".hermes/fleet/state.json": "v1"}
    git_after = {
        "src/app.py": "clean",
        ".hermes/fleet/state.json": "v2",
        ".hermes/cron/last_tick.json": "new",
        "subdir/.hermes/fleet/cache.db": "dirty",
    }
    assert server._find_verifier_mutated_files(git_before, git_after) == []

    git_after_dirty = dict(git_after)
    git_after_dirty["src/app.py"] = "modified"
    git_after_dirty["README.md"] = "untracked"
    mutated = server._find_verifier_mutated_files(git_before, git_after_dirty)
    assert mutated == ["src/app.py", "README.md"]


def test_implementer_zero_edit_claim_transitions_to_done_no_edit():
    st, warn, err = server._check_implementer_zero_edit(
        role="implementer",
        read_only=False,
        status="done",
        git_before={"a.py": "1"},
        file_sha16s={},
        answer="Updated the file and verified everything.",
        is_git_repo=True,
        task="Fix bug in server.py",
    )
    assert st == "done_no_edit"
    assert warn == "implementer_zero_edit_claim"
    assert err and "0 file edits" in err

    # Non-git repo or non-edit task (e.g., running tests) preserves done without warning
    st_nogit, warn_nogit, err_nogit = server._check_implementer_zero_edit(
        role="implementer",
        read_only=False,
        status="done",
        git_before={},
        file_sha16s={},
        answer="Updated.",
        is_git_repo=False,
        task="Fix bug in server.py",
    )
    assert (st_nogit, warn_nogit, err_nogit) == ("done", None, None)

    st_nonedit, warn_nonedit, err_nonedit = server._check_implementer_zero_edit(
        role="implementer",
        read_only=False,
        status="done",
        git_before={},
        file_sha16s={},
        answer="Verified cleanly.",
        is_git_repo=True,
        task="Run tests",
    )
    assert (st_nonedit, warn_nonedit, err_nonedit) == ("done", None, None)

    # Explicit NO_CHANGES_NEEDED passes through as done
    st_ok, warn_ok, err_ok = server._check_implementer_zero_edit(
        role="implementer",
        read_only=False,
        status="done",
        git_before={"a.py": "1"},
        file_sha16s={},
        answer="Verified already fixed. NO_CHANGES_NEEDED.",
    )
    assert (st_ok, warn_ok, err_ok) == ("done", None, None)

    # Non-empty file_sha16s passes through as done
    st_edited, warn_edited, _ = server._check_implementer_zero_edit(
        role="implementer",
        read_only=False,
        status="done",
        git_before={"a.py": "1"},
        file_sha16s={"a.py": "deadbeef12345678"},
        answer="Fixed.",
    )
    assert (st_edited, warn_edited) == ("done", None)


def test_adaptive_routing_status_fail_open_without_and_with_fleet_route(tmp_path, monkeypatch):
    priors = tmp_path / "adaptive_priors.json"
    priors.write_text(
        json.dumps(
            {
                "updated_utc": "2026-12-08T00:00:00Z",
                "total_jobs_scanned": 42,
                "degraded_buckets": [],
                "buckets": {"qwen4": {"pass_rate": 0.9}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENSWARM_PRIORS_PATH", str(priors))

    # Case 1: missing fleet-route binary still returns fail-open status with priors metadata
    monkeypatch.setenv("OPENSWARM_FLEET_ROUTE_BIN", str(tmp_path / "missing-fleet-route"))
    res_absent = server._run_adaptive_routing_action(action="status", lane="87cd0bda")
    assert res_absent["ok"] is True
    assert res_absent["priors_jobs_mined"] == 42
    assert "policy" not in res_absent

    res_decide_absent = server._run_adaptive_routing_action(action="decide", lane="87cd0bda", task="test")
    assert res_decide_absent["ok"] is False

    # Case 2: present executable returns policy alongside priors
    fake_bin = tmp_path / "fake-fleet-route"
    fake_bin.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "print(json.dumps({'preset': 'optimal_adaptive', 'argv': sys.argv[1:]}))\n",
        encoding="utf-8",
    )
    fake_bin.chmod(0o755)
    monkeypatch.setenv("OPENSWARM_FLEET_ROUTE_BIN", str(fake_bin))
    res_present = server._run_adaptive_routing_action(action="status", lane="87cd0bda")
    assert res_present["ok"] is True
    assert res_present["priors_jobs_mined"] == 42
    assert res_present["policy"]["preset"] == "optimal_adaptive"
    assert res_present["policy"]["argv"] == ["policy", "show", "--lane", "87cd0bda"]
