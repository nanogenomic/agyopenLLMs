# agyopenLLMs — Multi-Card Cooperative Local LLM Swarm Suite

A self-contained, zero-cloud-quota orchestration suite for running **recursive multi-turn, multi-GPU local LLM subagent swarms** (`mode="single"` leaf execution vs. `mode="orchestrate"` multi-wave autonomous orchestration), interactive MCP/Electron/SSH command decks, and on-demand external handoffs (`codex`, `grok`, `claude`, and OpenAI/Anthropic SSE endpoints).

## What's New in v2 (Multi-Card Scaling & Recursive Orchestration)

1. **Dynamic N-Card Fleet Registry & Anti-Stampede Load Balancer (`mcp-server/fleet_scheduler.py`):**
   - Scales cleanly from **1 GPU to 16+ GPU cards** via `SWARM_FLEET_CONFIG` / `~/.config/local-llm-swarm/fleet.json` (see [`fleet.example.json`](fleet.example.json)) or `SWARM_EXTRA_CARDS` JSON env var, on top of configurable env defaults.
   - Merges live Prometheus telemetry (`running_reqs`, `queued_reqs`, `kv_usage_pct`, `gen_throughput_tok_s`) with flock-tracked in-flight reservations (`reserved_by_card`) so parallel fan-outs **never stampede a single GPU card**.
   - Four topologies: `multi_card_spread` (proportional N-card slot & KV spreading), `cooperative_dual` (long-context/vision orchestrator + high-slot execution cards), `qwen4_primary` (high-slot primary + smooth spillover), and `hybrid_external`.
   - **Automatic Cross-Card Independent Verification:** When `verify=True` or an orchestrator spawns a `verifier`/`auditor`/`reviewer`, the scheduler automatically prefers a **different healthy GPU card/model** than the worker being verified.
   - **Capability-Accurate Routing:** Vision/long-context routing triggers on actual image/PDF files, explicit visual tasks, or >180K-char prompts — eliminating false positives on prose mentioning `"1m"` / `"2m"`.

2. **First-Class Execution Modes: `mode="single"` vs. `mode="orchestrate"` (`mcp-server/orchestrator_engine.py`):**
   - **`mode="single"` (Leaf Worker):** Lean, focused execution with minimal tool prefix bloat, scoped `--file` ownership, concrete `--done-check` auto-repair, and **raw `<tool_call>` leak detection with automatic cross-card failover**.
   - **`mode="orchestrate"` (Recursive Multi-Wave Agent):** One agent decomposes a complex objective, spawns waves of focused `mode="single"` workers across all healthy GPU cards via native `local_fleet_*` tools or `local-subagent-ctl`, waits and inspects child receipts, sends KV-cached follow-ups (`send`), spawns repair/verification waves, and **keeps going across turns** until every task passes verification.
   - **Hard Safety Guardrails:** `depth <= max_depth` (default `2`, ceiling `3`), `max_children` per orchestrator (default `16`), `max_waves`, and **cascading subtree cancellation** (`local_subagent_cancel(..., cascade=True)`).

3. **Native MCP Tools (`19` total) + Portable CLI (`mcp-server/bin/local-subagent-ctl`) + `pi` Bridge (`pi-extension/local-fleet-bridge.ts`):**
   - Core & telemetry: `local_models`, `local_cascade_route`, `local_agent_run`, `local_agent_fanout`
   - Multi-card async orchestration: **`local_swarm_orchestrate`**, **`local_subagent_tree`**, `local_subagent_spawn`, `local_subagent_fanout` (`concurrency=0` auto-scales to total healthy card headroom, up to 64 tasks / 48 concurrent), `local_subagent_status`, `local_subagent_wait`, `local_subagent_result`, `local_subagent_send`, `local_subagent_cancel` (`cascade=True`)
   - App workspace tools: `local_swarm_threads`, `local_swarm_thread_detail`, `local_swarm_outputs`, `local_swarm_stream_to_agy`, `local_swarm_gestalt`, `local_swarm_gestalt_update`

## Quick Start

### 1. Configure Multi-Card Fleet (`fleet.json` or Env Vars)
Copy [`fleet.example.json`](fleet.example.json) to `~/.config/local-llm-swarm/fleet.json` (or point `SWARM_FLEET_CONFIG` to it) to register any number of OpenAI-compatible SGLang / vLLM / llama.cpp GPU cards:

```bash
mkdir -p ~/.config/local-llm-swarm
cp fleet.example.json ~/.config/local-llm-swarm/fleet.json
```

Built-in loopback defaults are also configurable via env vars (`SWARM_PRIMARY_URL`, `SWARM_SECONDARY_URL`, `SWARM_TIER1_URL`, `SWARM_ROUTER_URL`, `SWARM_CASCADE_URL`, `SWARM_EXTRA_CARDS`, `SWARM_ALLOWED_HOSTS`, `SWARM_UI_URL`).

### 2. Run MCP Server or CLI
```bash
python3 -m venv mcp-server/.venv
mcp-server/.venv/bin/pip install -r mcp-server/requirements.txt
./mcp-server/bin/local-llm-swarm-mcp
```

### 3. Launch a Multi-Card Recursive Orchestrator (CLI)
```bash
# Inspect all healthy GPU cards & aggregate slot headroom
./mcp-server/bin/local-subagent-ctl models

# Launch a persistent multi-wave orchestrator spreading focused workers across ALL healthy cards
./mcp-server/bin/local-subagent-ctl orchestrate \
  --topology multi_card_spread \
  --max-depth 2 --max-children 16 --max-waves 6 \
  --cwd /path/to/repo --wait \
  --objective "Audit modules A, B, C in parallel, fix failing tests, verify cross-card, and synthesize."

# Inspect the live parent -> child -> grandchild multi-card execution tree
./mcp-server/bin/local-subagent-ctl tree --job-id <orchestrator_job_id>

# Or spawn a single focused leaf worker with done_check + independent cross-card verification
./mcp-server/bin/local-subagent-ctl spawn \
  --mode single --role implementer --topology multi_card_spread \
  --verify --done-check "pytest -q" --task "Fix edge case in parser.py"
```

### 4. Attach Native `pi` Multi-Card Orchestration Extension
Load `pi-extension/local-fleet-bridge.ts` in `pi` (`-e ./pi-extension/local-fleet-bridge.ts`) so main sessions and `PI_SWARM_MODE=orchestrate` subagents automatically gain `local_fleet_spawn`, `local_fleet_fanout`, `local_fleet_wait`, `local_fleet_result`, `local_fleet_send`, `local_fleet_tree`, and `local_fleet_cancel`, while leaf workers (`mode="single"`) keep a zero-bloat frozen tool prefix.

### 5. Run Verification Tests
```bash
pytest -q tests/test_multicard_orchestration.py
```

### 6. Build MCP App UI & Electron Command Deck
```bash
cd mcp-app-ui && npm install && node build.mjs
cd ../electron-app && npm install && node build.mjs
```

## License
Apache-2.0 (`LICENSE`).
