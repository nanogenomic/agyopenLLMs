# AGY Local LLMs (`local-swarm-app`)

Standalone Cross-Platform Electron Desktop Command Deck for **Local LLM Swarm** (`pi`, `omp`, `agy-sdk`), **AGY Conversations & Swarm Boards**, and **On-Demand External Agent Handoffs** (`codex` CLI, `grok` CLI, and `custom-api` endpoints).

## Architecture

- **Main Process (`main.js`)**:
  - **Dual Transport Mode** (switchable live in `⚙ Connection` modal or via `--remote <url>`):
    1. **Local MCP Stdio Mode (Default on remote GPU host)**: spawns `~/.local/bin/local-llm-swarm-mcp` over JSON-RPC stdio (auto-restarts on crash, clean teardown on quit) so all 15 MCP tools work natively.
    2. **Remote HTTP / SSH-Tunnel Mode**: connects to `http://127.0.0.1:8791/api/*` (`local-swarm-ui`) for read-only + live polling from macOS/Linux desktops.
  - **Real-Time 100ms Token Streaming**: watches `~/.local/state/local-llm-swarm-mcp/logs/<job_id>.log` and `~/.local/state/local-swarm-electron/logs/<job_id>.log` via `fs.watch` + incremental byte reader, pushing `stream-delta` IPC events (`thinking`, `text`, `active_tool`, `live_tok_s`) to the renderer.
  - **Native OS Notifications**: notifies when local workers or external handoffs finish (`done`/`error`/`timeout`/`cancelled`).
  - **On-Demand External Handoffs**: launches `codex exec --json`, `grok -p ... --output-format stream-json`, or streaming `custom-api` calls (accepts env var / `SWARM_SECRET_CMD` names only, never raw API keys) plus optional interactive `tmux` sessions.
  - **Security**: `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, strict CSP with zero remote CDNs, and automatic secret redaction.

## Launching on Linux (remote GPU host / Local Desktop)

```bash
# Default: Local MCP Stdio mode
local-swarm-app

# Or connect to a remote/tunneled local-swarm-ui instance
local-swarm-app --remote http://127.0.0.1:8791

# Headless Xvfb check
xvfb-run -a local-swarm-app --no-sandbox --disable-gpu
```

## Launching on macOS in Parallel to AGY App

1. Open an SSH tunnel to remote GPU host forwarding `local-swarm-ui` (`:8791`):
   ```bash
   ssh -N -L 8791:127.0.0.1:8791 <gpu-host>
   ```
2. Copy or sync `./electron-app` to your Mac (without `node_modules`), install Electron/esbuild, build, and launch in Remote HTTP mode:
   ```bash
   cd local-swarm-electron
   npm install
   node build.mjs
   npm start -- --remote http://127.0.0.1:8791
   ```

## Keyboard Shortcuts

- `Ctrl+K` / `Cmd+K`: Open Command Palette (fuzzy-jump to AGY lanes, Swarm Boards, workers, Split/Deck layouts, or Codex/Grok/API handoffs)
- `/`: Focus sidebar search filter
- `Enter` / `Shift+Enter`: Send prompt / newline in composer
- `Esc`: Close modals / Command Palette

## Build & Verification

```bash
cd ./electron-app
node build.mjs
node scripts/verify_app.mjs
```
