# Reusable Four-Track Local Swarm Harness (`local-four-track`)

Run a validated, multi-wave **4-track local parallel swarm** across heterogeneous local GPU cards (e.g., **Qwen4-35B-A3B** 32-slot fast worker card + **Qwen3.8-Flash-Next** 2M-context / Mid-Think / cross-card verifier card) at **$0 cloud quota** from any agent harness (**AGY, Pi, Codex, Claude Code, Hermes, or CI**).

![Live Four-Track Local Swarm Benchmark](figures/four_track_live_benchmark_dark.png)

## Why This Harness Exists (7 Failure Modes Eliminated)

| Operational Failure Mode | Built-In Guard in `four_track_harness.py` |
|---|---|
| Bash `--task "..."` backtick & `$VAR` mangling | Manifest JSON (`--spec`), `prompt_file`, or `@path` file prompts — zero shell interpolation |
| Concurrent `implementer` tracks clobbering files | Pre-flight **Disjoint `owned_files` Collision Guard** across concurrent writable tracks |
| Illegal per-model reasoning effort (`HTTP 400`) | Strict effort matrix check (`qwen4`: `off\|low\|high\|xhigh`; `flash-next`: `off\|low\|medium\|xhigh`) |
| Read-only `explorer` blocked on `pytest`/`curl`/`git` | **Capability-Aware Role Routing** auto-upgrades shell-requiring `explorer` → `auditor` (read-only + non-mutating bash) |
| Raw `<tool_call>` XML leaks or verifier theater | Automatic `detect_raw_tool_call_leak` + `detect_verifier_theater` + bounded 1-shot self-healing retry with cross-card failover |
| Same-card confirmation bias in verification | Automatic `exclude_card_ids` cross-card routing (`auto_cross_card` / `cross_card_from`) + `<UPSTREAM_TRACK_RECEIPTS>` handoff |
| Fragmented per-job logs with no rollup | Unified SHA-256-grounded `four_track_receipt.json` + `four_track_summary.md` + optional Gestalt Gate-4 `prove` lock |

## Quickstart Commands (Any Lane)

```bash
# 1. Generate a starter 4-track manifest (presets: default | audit-only | midthink-quad)
local-four-track init-spec --out ./tracks.json --preset audit-only --cwd "$(pwd)"

# 2. Dry-run pre-flight validation (DAG waves, owned_files collisions, efforts, auto-upgrades)
local-four-track validate --spec ./tracks.json

# 3. Execute live multi-wave 4-track DAG + optional Gestalt Gate-4 proof
local-four-track run \
  --spec ./tracks.json \
  --out-dir ./four_track_out \
  --parent-lane "<8hex>" \
  --prove-all

# 4. Also exposed via local-subagent-ctl
local-subagent-ctl four-track validate --spec ./tracks.json

# 5. Zero-ceremony 4-track quick fanout (supports @prompt.txt files)
local-four-track quick \
  --cwd "$(pwd)" \
  --t1 "@prompts/scout.txt" \
  --t2 "@prompts/audit.txt" \
  --t3 "@prompts/edges.txt" \
  --t4 "@prompts/verify.txt" \
  --t4-depends-all \
  --out-dir ./four_track_out
```

## Live Dual-GPU Verification Summary (`2026-12-07`, `$0.00` Cloud Quota)

- **Wave 0 (3 parallel tracks across GPU1 Qwen4 + GPU2 Flash-Next):**
  - `track_1_scout_apis` (`explorer`, `qwen4`, `low`): `4.67s`, `done`, `0` retries
  - `track_2_audit_pytest` (auto-upgraded `explorer -> auditor`, `qwen4`, `high`): `7.74s`, `6/6` pytest PASS, `done`
  - `track_3_midthink_speedup` (`midthink`, `flash-next`, `low` + Python fork): `4.07s`, exact math verified, `done`
  - **Wave-0 Compute Speedup:** **`2.13x`** (`16.48s` sequential work compressed to `7.74s` max track)
- **Wave 1 (Cross-Card Independent Verifier):**
  - `track_4_cross_card_verify` (`verifier`, `flash-next`, `low`, `exclude_card_ids=["gpu-primary-8014"]`): `62.67s` (`-29.2%` faster than `medium` `88.57s`), independently verified `sha256sum`, `git status`, `grep -n` line offsets, live `pytest --cache-clear`, and Python math — **`VERIFY_PASS`**
- **Gate-4 Deterministic Proof:** `3/3` Golden Paths LOCKED (`rc=0`, `3.25s`)
- **Regression Suite:** `26/26` tests passing (`tests/test_four_track_harness.py` + `tests/test_multicard_orchestration.py` + `tests/test_universal_cli_and_rollup.py`)
