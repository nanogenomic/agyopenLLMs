# agylocalLLMs — Cooperative Local LLM Swarm Suite

A self-contained, zero-cloud-quota orchestration suite for running cooperative multi-GPU local LLM subagent swarms, interactive UIs, SSH terminal command decks, and on-demand external agent handoffs (`codex`, `grok`, `claude`, and OpenAI/Anthropic SSE endpoints).

## Architecture

1. **`mcp-server/`** — Stdio MCP server + SEP-1865 MCP App (`17` tools):
   - `local_models`, `local_cascade_route`, `local_agent_run`, `local_agent_fanout`
   - `local_subagent_{spawn,fanout,status,wait,result,send,cancel}` across `pi`, `omp`, `agy-sdk`, `codex`, `grok`, `claude`, and `custom-api`
   - App-only tools: `local_swarm_threads`, `local_swarm_thread_detail`, `local_swarm_outputs`, `local_swarm_stream_to_agy`, `local_swarm_gestalt`, `local_swarm_gestalt_update`
   - **`gestalt.py`**: Persistent `cluster_gestalt.md` & `lane_<id8>.md` rolling memory + active `SKILL.md` discovery + cooperative dual-model topologies (`cooperative_dual`, `qwen4_primary`, `hybrid_external`) without mutating `messages[0]` (preserving radix KV prefix cache sharing)
   - **`handoff_backends.py`**: Streaming runners (`codex`, `grok`, `claude`, `custom-api` SSE with fail-closed env/secret-command auth — never raw keys), live stream log parser (`parse_live_stream_log`), and per-lane `tok/s` calculator (`compute_thread_tok_s`)
2. **`mcp-app-ui/`** — Zero-CDN TypeScript/esbuild SEP-1865 MCP App (`Unified Chat` | `Consolidated` | `Swarm Board` | `Full Trace`, collapsible Working Steps, `Thinking` toggle, live `tok/s`, and `Gestalt` inspector).
3. **`electron-app/`** — Standalone cross-platform Electron Command Deck (`Single`, `Split 2`, `Deck 4` 2×2 grid, `Fleet & Gestalt`) supporting both local MCP stdio mode and remote `--remote http://127.0.0.1:8791` HTTP mode.
4. **`viewer-server/`** — Lightweight HTTP server (`local-swarm-ui`, default `:8791`) exposing unified thread trees, Swarm Boards, Consolidated Outputs, live stream parsing, and per-lane `tok/s`.
5. **`ssh-tui/`** — Pure raw-terminal ANSI/mouse SSH TUI (`agents`) with `<2%` idle CPU.
6. **`skills/local-subagent-swarm/`** — Antigravity skill guide for cooperative local swarms.

## Quick Start

### Endpoint Configuration (Env Vars)
All endpoints default to loopback (`127.0.0.1`) and are configurable via environment variables:
- `SWARM_PRIMARY_URL` (default `http://127.0.0.1:8014/v1`)
- `SWARM_SECONDARY_URL` (default `http://127.0.0.1:8012/v1`)
- `SWARM_TIER1_URL` (default `http://127.0.0.1:8108/v1`)
- `SWARM_ROUTER_URL` (default `http://127.0.0.1:8000/v1`)
- `SWARM_CASCADE_URL` (default `http://127.0.0.1:8020/v1`)
- `SWARM_UI_URL` (default `http://127.0.0.1:8791`)

### Run MCP Server
```bash
python3 -m venv mcp-server/.venv
mcp-server/.venv/bin/pip install -r mcp-server/requirements.txt
./mcp-server/bin/local-llm-swarm-mcp
```

### Build MCP App UI & Electron App
```bash
cd mcp-app-ui && npm install && node build.mjs
cd ../electron-app && npm install && node build.mjs
```

## License
Apache-2.0 (`LICENSE`).
