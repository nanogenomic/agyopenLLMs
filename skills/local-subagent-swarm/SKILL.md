---
name: local-subagent-swarm
description: Orchestrate Oh-My-Pi-style async local subagent swarms on GPU Host/Router ($0 cloud subagent quota) via the local-llm-swarm MCP server (`local_subagent_spawn`, `local_subagent_fanout`, `local_subagent_status`, `local_subagent_wait`, `local_subagent_result`, `local_subagent_send`, `local_subagent_cancel`) and the Hydrogen Handoff-Daemon pattern (`gemini-4-hydrogen-low` / `medium`). Use instead of burning Neon/Claude swarm quota for parallel exploration, implementation, auditing, and verification.
---

# Local Subagent Swarm (`/local-subagent-swarm`)

Run bounded parallel subagents on local GPU Host/Router GPUs at **$0 cloud subagent quota** using the `local-llm-swarm` MCP server (`11` tools total: `4` legacy + `7` async Oh-My-Pi-style subagent tools).

> **Important — AGY App MCP Reload:** If an already-open AGY App conversation only lists the original 4 tools (`local_models`, `local_cascade_route`, `local_agent_run`, `local_agent_fanout`), reconnect/reload `local-llm-swarm` in MCP settings or start a fresh conversation. `local-llm-swarm-mcp` loads all 11 tools on its next stdio spawn.

---

## Workflow A — Direct MCP / Antigravity SDK Swarm (0% Cloud Subagent Quota)

Use this directly from any AGY App or CLI session via the `local-llm-swarm` MCP tools:

### 1. Exact Tool Sequence
1. **Dispatch non-blockingly** (returns in `<200ms` with `job_id` / `batch_id` — NEVER block the main thread waiting while independent work remains!):
   - **MCP Tools (`local-llm-swarm`):**
     - Single worker: `local_subagent_spawn(task, role="implementer", model="auto", effort="auto", backend="pi", cwd=..., files=[...], verify=True, done_check="<cmd>", max_continuations=2, parent_lane="<8hex>")`
     - Parallel wave (up to 8 tasks, bounded `concurrency <= 6`): `local_subagent_fanout(tasks=[...], concurrency=4, default_model="auto", default_effort="auto", default_backend="pi", verify=True, wait=False, parent_lane="<8hex>")`
   - **CLI Mirror (for already-open AGY App tabs or shells):** `local-subagent-ctl spawn --role implementer --parent-lane <8hex> --done-check "<cmd>" --verify --task "..."` (same flock-atomic job store + `http://127.0.0.1:8791` + `agents` TUI!).
   - **Qwen4-First Load Balancing (`model="auto"`):** Routes `<=256K` non-vision tasks onto **Primary GPU1 `:8014` (`qwen4-35b-a3b`, DFlash2 B=8, `32` slots)** (`high` judge / `low` worker effort) while `running < 16`, overflowing vision (`>=512K–2M`, screenshots/images/PDFs) or saturation onto **Secondary GPU2 `:8012` (`qwen38-flash-next`, `medium`)**.
   - **Hermes-Grade Autonomous Continuation:** `done_check` + `max_continuations=2` auto-verifies exit checks and auto-resumes the same KV-cached session if the worker stops early or asks for input, then writes terminal receipts to `~/.local/state/local-llm-swarm/completions.jsonl` and `~/.local/state/agy-app-handoff/INBOX.md`.
2. **Monitor, Collect & Inspect:**
   - Non-blocking check: `local_subagent_status(batch_id=...)` or `local-subagent-ctl completions --tail 10`
   - Explicit wait (only after main-thread work is done): `local_subagent_wait(batch_id=..., timeout_s=180)`
   - Full answer, log tail, `session_path`, `output_sha16`, `file_sha16s`: `local_subagent_result(job_id=...)`
   - KV-cache-preserving follow-up: `local_subagent_send(job_id=..., message=...)` | Cancel: `local_subagent_cancel(job_id=...)`

### 2. Choosing `backend`
| Backend | Engine / CLI | When to Use | Session Reuse (`local_subagent_send`) |
| :--- | :--- | :--- | :--- |
| **`"pi"`** *(default)* | `pi-local --worker --session <path>` | Default coding, exploration, auditing, fanouts; lowest Turn-1 overhead (`<6K`) + `PI_SWARM_READONLY=1` guard | Native `--session <jsonl>` -> GPU Host 6.4M KV prefix hit |
| **`"omp"`** | `omp -p --mode json` (`--no-extensions --no-skills --no-lsp`) | Oh-My-Pi headless tool runner (`read,grep,glob` for read-only; `read,edit,write,bash,grep,glob` for implementer) | Native `-r <session.jsonl>` -> GPU Host KV prefix hit |
| **`"agy-sdk"`** | Official `google-antigravity` `Agent(LocalOpenAIAgentConfig)` | Direct Antigravity SDK tool semantics (`BuiltinTools` disabled on read-only) against `:8012`/`:8014`/`:8020` | Transcript JSONL context replay -> GPU Host KV prefix hit |

### 3. Role Presets (`role=...`)
- **Read-only (`read_only=True` default):**
  - `explorer`: fast repo/log reconnaissance (`flash-next`, `medium`)
  - `researcher`: multi-file synthesis & citations (`flash-next`, `medium`)
  - `verifier`: adversarial PASS/FAIL check (`qwen4 :8014` if `/health==200`, fallback `:8012`, `low`)
  - `auditor`: deep static/invariant audit (`qwen4 :8014` if `/health==200`, fallback `:8012`, `low`)
  - `coordinator`: planning/synthesis (`qwen4 :8014` if `/health==200`, fallback `:8012`, `low`)
- **Scoped write (`read_only=False` default):**
  - `implementer`: scoped edits in `cwd` / `files` + verification (`flash-next`, `medium`). Pass `verify=True` to trigger an automatic second-stage read-only `verifier` pass!

---

## Workflow B — Hydrogen Handoff-Daemon Pattern (`gemini-4-hydrogen-low` / `medium`)

When a **Neon XHigh** main coordinator needs multi-step local execution without burning cloud swarm quota on 4–8 cloud workers:

1. Main Neon coordinator spawns **ONE** cheap Hydrogen handoff daemon (`swarm{action:"add", model:"gemini-4-hydrogen-low", ...}` or `invoke_subagent`).
2. The Hydrogen daemon dispatches `N` parallel GPU Host workers via `local_subagent_fanout`, polls/waits via `local_subagent_status` / `local_subagent_wait`, verifies with a read-only `verifier` pass (`verify=True` or `role="verifier"`), inspects failures with `local_subagent_result`, optionally retries via `local_subagent_send`, and returns **ONE compact SHA-16-verified receipt** to the main coordinator.

### When to Choose Hydrogen Tier
- **`gemini-4-hydrogen-low`** *(handoff daemon default)*: near-zero cloud quota; ideal for supervising `local_subagent_fanout` -> `local_subagent_wait` -> `local_subagent_result` and summarizing verified SHA-16 receipts.
- **`gemini-4-hydrogen-medium`**: use when the daemon must synthesize large diffs or triage multi-file verifier conflicts before reporting back.
- **`gemini-4-hydrogen-high`**: use directly for hard cloud-grade reasoning subagent tasks when local GPU Host models aren't sufficient (**92% subagent score** in Andre's 300-reply self-audit).

### Ready-to-Paste Hydrogen Daemon Brief Template
```text
You are the Hydrogen Handoff Daemon supervising local GPU Host subagents ($0 cloud subagent quota).
Do NOT spawn additional cloud workers. Use ONLY `local-llm-swarm` MCP tools:
1. Dispatch parallel local tasks via `local_subagent_fanout(tasks=[...], concurrency=4, default_backend="pi", verify=True, wait=False)` (keep implementer tasks scoped with explicit `files` and `cwd`).
2. Monitor with `local_subagent_status(batch_id=...)` and await completion with `local_subagent_wait(batch_id=..., timeout_s=300)`.
3. Inspect each job via `local_subagent_result(job_id=...)`; if any task fails or misses a check, send a targeted follow-up via `local_subagent_send(job_id=..., message=...)` or re-run once.
4. Ensure a read-only `verifier` pass (`role="verifier"`, `read_only=True`) confirms every edited file and test output.
5. Post ONE compact final receipt to @coordinator `[done]` with: batch_id, job_ids, status/exit_codes, verified disk `output_sha16` / `file_sha16s`, and concise findings.
```

---

## Model & Effort Matrix Defaults (Verified via `ORCH_EFFORT_REPORT.md`)

| Model Alias | Endpoint & Model ID | Context & KV | Supported Efforts | Verified Pareto Role Assignment |
| :--- | :--- | ---: | :--- | :--- |
| **`qwen4`** | Primary GPU1 `:8014` (`qwen4-35b-a3b` SGLang `DFlash2 B=8`, `32` slots) | **1M** (`2.31M` GPU + `6.93M` host = `9.23M` KV) | `off`, `low`, `high`, `xhigh` *(rejects `medium`)* | **#1 Orchestrator & Verifier:** `high` scored **`12.00/12`** (`325 tok/s`, `471` peak); `low` scored `ORCH 6/6` in `11.6s` (`311 tok/s`, **`992.8 tok/s` `P=4`**). Ideal for `coordinator`, `auditor`, `verifier`, and `<=256K` parallel workers while `:8014 running < 16`. |
| **`flash-next`** | Secondary GPU2 `:8012` (`qwen38-flash-next`, `8` slots, native vision) | **2M** (`2.62M` GPU + `6.4M+` host KV) | `off`, `low`, `medium`, `xhigh` *(rejects `high`)* | **Long-Context, Vision & Overflow Subagents:** `medium` scored `SUB 6/6` (`11/12`, set `max_tokens >= 4096`). Best for `512K–2M` ctx, images/figures, and overflow `P > 6` parallel workers. |
| **`cascade`** | Local `:8020` (`local-cascade`) | **2M** | `off`, `low`, `medium`, `high` | ~150 us heuristic 3-tier proxy (`lfm3 :8108` -> `qwen4 :8014` -> `flash-next :8012`) |
| **`lfm3`** | Alpha `:8108` -> Router `:8113` (`LFM3-1.7B`) | **256K** | `off` | Ultra-fast Tier-1 routine tasks / shell checks |

> **Anti-pattern (proven across all engines):** Never default to `xhigh` — it scored strictly worse (`9–10/12`), caused 2–3× more truncations, and ran `1.5×–2.0×` slower.

---

## Persistent State & Provenance
- Job store (`flock`-atomic): `~/.local/state/local-llm-swarm-mcp/jobs.json`
- Per-job logs: `~/.local/state/local-llm-swarm-mcp/logs/<job_id>.log`
- Persisted sessions: `~/.local/state/local-llm-swarm-mcp/sessions/`
- Dashboard UI (`ui://local-swarm/dashboard.html`): call `local_models` or `local_subagent_status` to open the live SEP-1865 MCP App showing active/completed async jobs, role/model/effort/backend badges, elapsed timers, output previews, and inline Inspect / Cancel controls.


---

## Multi-Card Scaling & Recursive Orchestration Mode (v2)

- **Execution Modes (`--mode single | orchestrate | auto`):**
  - `mode="single"` (default for leaf roles `explorer`, `researcher`, `implementer`, `verifier`, `auditor`, `reviewer`): lean zero-bloat single-agent execution with automatic raw `<tool_call>` leak recovery + cross-card failover and `done_check` repair turns.
  - `mode="orchestrate"` (default for `orchestrator`/`coordinator`, or via `local_swarm_orchestrate` / `local-subagent-ctl orchestrate`): launches a persistent multi-wave orchestrator (`depth < max_depth`, default `max_depth=2`, `max_children=16`, `max_waves=6`) with native `local_fleet_spawn`, `local_fleet_fanout`, `local_fleet_wait`, `local_fleet_result`, `local_fleet_send`, `local_fleet_tree`, and `local_fleet_cancel` tools so one agent spawns waves of focused subagents across **all healthy GPU cards**, reacts to child receipts, runs cross-card independent verification, and keeps going until verified completion.
- **N-Card Fleet Scaling (`fleet_scheduler.py` + `multi_card_spread`):**
  - Add any number of OpenAI-compatible GPU endpoints in `~/.config/local-llm-swarm/fleet.json` (`SWARM_FLEET_CONFIG` or `SWARM_EXTRA_CARDS`).
  - Pass `--topology multi_card_spread --concurrency 0` to proportionally spread waves across all healthy cards using live Prometheus load + anti-stampede in-flight reservations (`reserved_by_card`).
  - `verify=True` and `verifier`/`auditor`/`reviewer` child spawns automatically exclude the worker's card (`exclude_card_ids`) to run independent cross-card verification whenever >1 healthy card is online.
  - Inspect live trees via `local_subagent_tree` / `local-subagent-ctl tree --job-id <root_id>`; `local_subagent_cancel` cascades to all descendants by default (`--no-cascade` to cancel only the target).
