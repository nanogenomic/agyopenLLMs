# agyopenLLMs — Multi-Card Cooperative Local LLM Swarm Suite

A self-contained, zero-cloud-quota orchestration suite for running **recursive multi-turn, multi-GPU local LLM subagent swarms** (`mode="single"` leaf execution vs. `mode="orchestrate"` multi-wave autonomous orchestration), interactive MCP/Electron/SSH command decks, and on-demand external handoffs (`codex`, `grok`, `claude`, and OpenAI/Anthropic SSE endpoints).

![Hybrid Cloud + Local LLM Swarm Hero](assets/hybrid_llm_swarm_hero.png)

---

## Benchmarks & Actual Multi-GPU Swarm Behavior

Evaluated on a dual RTX PRO 6000 Blackwell setup (**GPU1 `:8014`** `Qwen4-35B-A3B` SGLang `DFlash2 B=8`, 32 slots, 1M ctx + **GPU2 `:8012`** `Qwen3.8-Flash-Next`, 8 slots, 2M ctx + native vision) across:
- **`18` matched cloud/hybrid/local swarm arms** (`108` live repo runs across 6 tasks, **`N = 499` blinded 3-judge out-of-family episodes**, `0` blinding leaks, `Q4↔FN r = 0.8752`, strictly out-of-family `GPT-6.2-Astra` anchor),
- **`14` combinatorial model × effort cells × 20 closed-book hard reasoning problems** (`280` `0-bash` exact-oracle runs measuring accuracy vs. output tokens), and
- **`996` live multi-GPU swarm jobs (`565` real production runs)** captured in production telemetry.

### 1. Actual Swarm Execution Traces & Live Production Telemetry

Real UTC-timestamped Gantt execution trees on Task T5 (Multi-File Forensic Triage) alongside `565` real production local-swarm delegations:

![Actual Multi-GPU Swarm Execution Traces and Production Telemetry](assets/actual_swarm_behavior.png)

**What the live execution traces prove:**
- **Static vs. Live-Bash Verifiers (`N4` → `N4v`, commit `f6d5cbe`):** Blocking `bash` on read-only `d=2` verifiers forced them to spin statically for **`133–181s`** each (`2.0–5.0/8` Astra) and spawn duplicate retries (`302s` local span, `86.4k` local tokens). Giving `role="verifier"` non-mutating live `bash` (`pytest --cache-clear`, `python3`, `sha256sum`) + a workspace-mutation guard cut T5 local span **`3.0×` (`302s → 101s`)**, cut local tokens **`3.5×` (`86.4k → 24.8k`)**, and lifted `d=2` verifiers to **`8.0/8` Astra in `13–31s`**.
- **Production Recapitulation (`n = 565` real jobs):** In live v2 usage (`n = 105`), **`84.8%`** of delegations are flat 2-tier single leaves (`d=0 → d=1`) and **`15.2%`** are recursive 3-tier `orchestrate` trees. Of `Qwen4-35B` production errors, **`71%` (`25/35`)** were `--done-check` deterministically catching failing tests/checks — only **`2.2%`** of runs hit an engine/process crash.

### 2. 18-Arm Cloud-Main, Hybrid & Pure-Local Swarm Matrix (`N = 499` Blinded Episodes)

![18-Arm Flow Quality and Output-Token Benchmark](assets/flow_benchmark_18arm.png)

| Arm / Topology | Tier | OOF-Cal (`0–8`) | Pure OOF Astra (`0–8`) | OOF Pass % | Mean Wall | Mean Out Tok / Task | XML Leaks | Key Takeaway |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **`C1: Hydrogen (High) Solo`** | `1` (Cloud) | **6.90** | **8.00** | 100.0% | **34.7s** | **7.9k** | 0 | Fastest single-file baseline |
| **`C0: Neon (XHigh) Solo`** | `1` (Cloud) | **6.90** | 7.83 | 100.0% | 86.6s | 10.5k | 0 | Top single-agent cloud anchor |
| **`A1: Qwen4-35B Solo`** | `1` (`$0` Local) | 6.70 | 7.17 | 83.3% | 62.7s | 13.2k | **0** | `2.4×` faster than Flash-Next solo (`5/6` det) |
| **`A0: Flash-Next Solo`** | `1` (`$0` Local) | 6.66 | 6.83 | 100.0% | 151.6s | 16.4k | 5 | `6/6` det pass solo at `$0` |
| **`C3h: Neon → Hydrogen (High)`** | `2` (Cloud) | **6.72** | **7.28** | 83.3% | 148.4s | 32.1k | 0 | `#1` multi-tier cloud quality |
| **`C3m: Neon → Hydrogen (Med)`** | `2` (Cloud) | 6.63 | 7.11 | 83.3% | **112.4s** | 23.2k | 0 | Fastest cloud-on-cloud subagent |
| **`C3x: Neon → Hydrogen (XHigh)`** | `2` (Cloud) | 6.55 | 6.78 | 72.2% | 230.6s | 66.1k | 0 | Overthinking leaf hurts quality (`2×` tokens) |
| **`C2: Neon → Neon (XHigh)`** | `2` (Cloud) | 6.44 | 6.78 | 83.3% | 296.6s | 54.3k | 0 | Slowest & most expensive 2-tier cloud arm |
| **`N2: Neon → Qwen4 (High)`** | `2` (Hybrid) | **6.58** | **7.22** | **94.4%** | **132.9s** | **22.8k** (`7.6k` cloud) | **0** | **#1 Cloud-Quota ROI: beats `C2` at `7.2×` fewer cloud tokens!** |
| **`N1: Neon → Flash-Next (Med)`** | `2` (Hybrid) | 6.29 | 6.70 | 77.8% | 221.4s | 28.5k | 1 | Use strictly for vision / `>256K` ctx |
| **`N4v: Neon → Q4 → Q4* (Live Bash Ver)`** | `3` (Hybrid) | **6.20** | **6.36** | 76.2% | **251.8s** | **48.9k** | **0** | **#1 3-tier flow: `+3.24` Astra verifier lift, zero depth decay (`Δ=+0.10`)** |
| **`N5: Neon → FN → Q4* (Coop+Bash Ver)`** | `3` (Hybrid) | 6.11 | 6.12 | **81.4%** | 410.6s | 60.4k | 31 | Middle FN adds `+159s` & `31` leaks under cloud root |
| `N4: Neon → Q4 → Q4 (Static Ver)` | `3` (Hybrid) | 5.54 | 5.36 | 68.2% | 313.6s | 70.4k | 0 | Pre-fix baseline (`d=2` ver `2.43/8` Astra) |
| `N3: Neon → FN → FN (Static Ver)` | `3` (Hybrid) | 5.38 | 5.38 | 56.5% | 321.6s | 61.0k | 27 | Pre-fix Flash-Next 3-tier baseline |
| **`F3: FN → Q4 → Q4 (Coop Dual)`** | `3` (`$0` Local) | **5.89** | **5.91** | 68.2% | 258.1s | 50.0k (`$0`) | 35 | **#1 Pure `$0` Local 3-tier (`6/6` det, `0/44` timeouts)** |
| `F2: Q4 → Q4 → Q4` | `3` (`$0` Local) | 5.79 | 5.81 | 72.9% | **210.0s** | 70.1k (`$0`) | **0** | Fastest pure-local (`5/6` det, `0` leaks) |
| `F1: FN → FN → FN` | `3` (`$0` Local) | 5.29 | 5.34 | 62.7% | 416.9s | 66.6k (`$0`) | 25 | Slow recursive FN tool loops |
| `F4: Q4 → FN → FN` | `3` (`$0` Local) | 5.06 | 4.93 | 46.9% | 353.9s | 62.7k (`$0`) | 14 | Inverted hierarchy (worst arm) |

### 3. Combinatorial Intelligence × Thinking Effort × Output-Token Scaling (`14` Cells × `20` Problems)

![Combinatorial Intelligence, Effort, and Output-Token Benchmark](assets/intel_effort_benchmark.png)

- **Uncapped Thinking (`65K–131K` + `chat_template_kwargs`) Unlocks `20/20 (100%)` on BOTH Local Models:**
  - Initially capping local tests at `16k–32k` tokens (and sending `reasoning_effort` top-level instead of inside `chat_template_kwargs`) caused `13/14` local misses to hit `finish_reason="length"` truncations (`Qwen4-35B` appeared capped at `17/20`).
  - Re-running with true model output ceilings (**`131,072`** on `Qwen4-35B`, **`65,536`** on `Flash-Next`) and proper `chat_template_kwargs.reasoning_effort` rescued `7` truncated runs — including **`Qwen4-35B XHigh` solving `I01` cleanly at `95,313` coherent thinking tokens** and **`Qwen4-35B Low` solving `H03` at `40,132` tokens**!
  - **Uncapped Local Scores:** **Flash-Next (`:8012`)**: `18/20` (`low`), `19/20` (`med`), **`20/20` (`xhigh`)** · **Qwen4-35B (`:8014`)**: **`19/20` (`low`, `8/8` T2 Frontier!)**, `17/20` (`high`), **`20/20` (`xhigh`)** — matching Cloud Neon & Hydrogen (`20/20`) while paying a **`3–6×` thinking-token verbosity tax** (`7.8k–12.7k` vs. `2.0k–2.4k` tok/problem).
  - Because genuine deep reasoning can legitimately exceed `32k` tokens, `agyopenLLMs` keeps output ceilings uncapped (**`262,144` / 256K output, up to 128K thinking** on `Qwen4-35B` and **`131,072` / 128K output** on `Flash-Next` in `pi` — both verified up to `262,144` on SGLang; **`131,072`** default in `handoff_backends.py`) and enforces `chat_template_kwargs.reasoning_effort` across SGLang endpoints while defaulting fast tool-loop workers to `low`/`high` instead of `xhigh`.

### 4. Interleaved Mid-Thinking Async Subagent Spawning (`preserve_thinking=true` + `wait=False`)

![Interleaved Mid-Thinking Async Subagent Spawning](assets/midthink_interleaved_bench.png)

Instead of burning `40k–95k` thinking tokens solo or blocking synchronously on `--wait`, `orchestrator_engine.py` uses **native interleaved thinking + non-blocking async dispatch** (`local_fleet_spawn` / `local_fleet_fanout(wait=false)` → keep reasoning in the next `<think>` turn while workers execute across GPUs → join via `local_fleet_wait`), preserving **`86–99.5%` SGLang radix KV cache hits** across turns:
- **Pure-LLM Cross-Card Interleaved (`M2: Flash-Next Med → async Qwen4 subs`, zero Python):** **`4/4 (100%)`** on the 4 hardest problems (`I01`, `I12`, `H01`, `H03`), rescuing `I01` (`97.8%` KV hit) nearly **`2×` faster** than `Qwen4 XHigh` solo (`303s` vs `580s`, `48.7k` vs `95.3k` tok).
- **Mid-Thinking + Async Sandboxed Python Verifier (`M4: Flash-Next Low + async Python`):** **`4/4 (100%)`** across all 4 hardest problems in **`132.7s` total** and just **`11,225` total tokens** (`2.8k` tok/problem, **`94.2%` mean KV hit**) — **`21.7×` faster (`580s → 26.8s`) and `44.5×` fewer tokens (`95.3k → 2.1k`) on `I01`**!

### 5. Per-Agent Capability Matrix & Optimal Combinatorial Workflows

| Model / Engine | Native Superpower | Empirically Verified Best Role | Avoid / Watch Out |
|---|---|---|---|
| **Gemini 4 Neon (`XHigh`)** | Frontier architecture, deep multi-repo planning (`20/20`, `2.4k–7.9k` tok/q) | **`d=0` Root Coordinator** supervising `Qwen4` (`N2`/`N4v`) or `Hydrogen` (`C3h`) subagents | Spawning `Neon → Neon XHigh` (`297s`, `7.2×` higher cloud spend than `N2`) |
| **Gemini 4 Hydrogen (`Low`/`Med`/`High`)** | Highest cloud speed/token efficiency (`20/20` at `2.0k` tok/q; `35s` solo, `8.0/8` Astra) | **Solo fast cloud tasks**, **`d=1` cloud subagents (`C3h`/`C3m`)**, or cheap **`Low` Handoff-Daemon** supervising local swarms | `Hydrogen XHigh` as a subagent (`66.1k` tok, worse quality `6.55` than `High` `6.72`) |
| **`Qwen4-35B-A3B` (GPU1 `:8014`, 32 slots, 1M ctx, 256K out / 128K think)** | `207–318 tok/s` (`DFlash2 B=8`), **`0` XML tool leaks**, `2.2%` crash rate, `20/20` uncapped at `XHigh` | **Default `$0` `d=1`/`d=2` implementer, live-bash verifier, explorer (`low`), and parallel fanout workhorse (`N2`, `N4v`, `F3`)** | Artificial `16k–32k` caps or top-level `reasoning_effort` (must use `chat_template_kwargs`) |
| **`Qwen3.8-Flash-Next` (GPU2 `:8012`, 8 slots, 2M ctx + Vision)** | Native vision, `2M` ctx, **`4/4` (`100%`) interleaved tool-planning discipline** (`94.2%` KV hit, `11.2k` tok on `M4`), `20/20` at `XHigh` | **Pure-local `$0` `d=0` Root Orchestrator (`F3`, `M2`)**, **Mid-Think + Python Verifier Solver (`M4`)**, **Vision/PDFs**, **`>256K` long-context** | Middle `d=1` router under a Cloud root (`N5`) or deep recursive tool leaves (`F1`/`F4`: `25–35` XML leaks, slower) |
| **Sandboxed Python / Live-Bash Verifier Subagent (`$0` CPU)** | Deterministic exact arithmetic, symbolic/combinatorial checks, real `pytest --cache-clear` + mutation guard | **Async mid-thinking verification (`M4`: `21–44×` speedup/token drop)** & **`role="verifier"` (`+3.24` Astra lift, `-31%` tok)** | Static read-only verification without `bash` (causes `2.43/8` verifier theater) |

| Use Case | Recommended Stack & Effort | Why |
|---|---|---|
| **Cloud Coordinator → Parallel Local Subagents (Default, ~85–90% of work)** | **`Cloud Main → Qwen4-35B (High)` (`N2`)** | `7.22/8` Astra, `94.4%` pass, `133s`, `0` XML leaks — beats `Cloud→Cloud XHigh` at **`7.2×` fewer cloud tokens** |
| **Cloud Coordinator → 3-Tier Deep Local Tree** | **`Cloud Main → Qwen4 (High) → Qwen4 (High)` w/ Live Bash Verifier (`N4v`)** | `6.36/8` Astra, `252s`, `0` leaks, zero `d=1→d=2` decay (`+3.24` verifier lift). Skip middle Flash-Next under a cloud root. |
| **Pure `$0` Local 3-Tier Swarm (No Cloud Brain)** | **`cooperative_dual`: `Flash-Next (Med, d=0)` → `Qwen4 (High, d=1/d=2)` (`F3` / `M2`)** | Flash-Next supplies `20/20` interleaved planning (`4/4` on `M2`) while Qwen4 executes fast with `0` leaks & `0%` timeouts |
| **Hard Quantitative / Algorithmic / Exact-Math Problem (`$0` Local)** | **`Flash-Next (Low)` + Async Sandboxed Python Verifier (`M4`)** *(or `Qwen4 XHigh` 256K/128K if pure closed-book)* | `M4` solves `4/4` hardest problems in `133s` / `11.2k` tok (`94.2%` KV hit) — `21.7×` faster & `44.5×` leaner than closed-book thinking |
| **Vision, PDFs, or `>256K` Context** | **`Flash-Next (Med/XHigh, 65K cap)`** | Native vision tower + `2M` context window |
| **Automated Verification (`d=1`/`d=2`)** | **`role="verifier"` (`allow_verify_bash=True`) + `--done-check`** | Read-only live `bash` + workspace-mutation guard eliminates static verifier theater (`0` workspace mutations) |

Full methodology, per-task deterministic oracle tables, and statistical CIs: **[`BENCHMARKS.md`](BENCHMARKS.md)**.

---

## What's New in v2 (Multi-Card Scaling, Live-Bash Verifiers & Recursive Orchestration)

1. **Dynamic N-Card Fleet Registry & Anti-Stampede Load Balancer (`mcp-server/fleet_scheduler.py`):**
   - Scales cleanly from **1 GPU to 16+ GPU cards** via `SWARM_FLEET_CONFIG` / `~/.config/local-llm-swarm/fleet.json` (see [`fleet.example.json`](fleet.example.json)) or `SWARM_EXTRA_CARDS` JSON env var, on top of configurable env defaults.
   - Merges live Prometheus telemetry (`running_reqs`, `queued_reqs`, `kv_usage_pct`, `gen_throughput_tok_s`) with flock-tracked in-flight reservations (`reserved_by_card`) so parallel fan-outs **never stampede a single GPU card**.
   - Four topologies: `multi_card_spread` (proportional N-card slot & KV spreading), `cooperative_dual` (long-context/vision orchestrator + high-slot execution cards), `qwen4_primary` (high-slot primary + smooth spillover), and `hybrid_external`.
   - **Automatic Cross-Card Independent Verification & Live-Bash Verifier Guard (`f6d5cbe`):** `role="verifier"` and `role="auditor"` run read-only non-mutating `bash` (`pytest --cache-clear`, `python3`, `sha256sum`) with automatic workspace-mutation detection and cross-card GPU placement.
   - **Engine-Valid Thinking Effort Normalization (`mcp-server/engines.py`):** Enforces per-engine effort contracts (`qwen4`: `off|low|high|xhigh`, never `medium`; `flash-next`: `off|low|medium|xhigh`, never `high`) with role-aware defaults (`explorer`/`researcher` → `low`; `implementer`/`verifier`/`orchestrator` → `high`/`medium`).

2. **First-Class Execution Modes: `mode="single"` vs. `mode="orchestrate"` (`mcp-server/orchestrator_engine.py`):**
   - **`mode="single"` (Leaf Worker):** Lean, focused execution with minimal tool prefix bloat, scoped `--file` ownership, concrete `--done-check` auto-repair, and **raw `<tool_call>` leak detection with automatic cross-card failover**.
   - **`mode="orchestrate"` (Recursive Multi-Wave Agent):** One agent decomposes a complex objective, spawns waves of focused `mode="single"` workers across all healthy GPU cards via native `local_fleet_*` tools or `local-subagent-ctl`, waits and inspects child receipts, sends KV-cached follow-ups (`send`), spawns repair/verification waves, and **keeps going across turns** until every task passes verification.
   - **Hard Safety Guardrails:** `depth <= max_depth` (default `2`, ceiling `3`), `max_children` per orchestrator (default `16`), `max_waves`, and **cascading subtree cancellation** (`local_subagent_cancel(..., cascade=True)`).

3. **Universal Any-CLI Support, Live Roll-Up & Standalone Browser/Electron Deck (`viewer-server/`, `mcp-app-ui/`, `electron-app/`, `mcp-server/bin/local-subagent-ctl`):**
   - **MCP Tools (`20` total):** Includes `local_swarm_lanes_rollup` (`source="all|agy|claude|codex|gemini|mcp|pi"`), `local_swarm_threads`, and `local_swarm_thread_detail` (with unified `lane_rollup`) callable from **any** MCP-compatible CLI (Claude Code, Codex CLI, Gemini CLI, OpenCode, Cursor, AGY App).
   - **All-Lanes Executive Roll-Up & Unified Per-Lane Stream (`🌐 All Lanes Roll-Up` / `⚡ Lane Stream`):** Aggregates Coordinator + all Subagents (`d=1`/`d=2`) + local workers + Swarm Board posts into one filterable chronological/newest-first stream — in **AGY App**, **any Web Browser (`http://127.0.0.1:8791/app`)**, **Electron Desktop (`electron-app/`)**, or **any terminal (`local-subagent-ctl lanes` / `stream --follow`)**.
   - **1-Line Multi-CLI Setup (`local-subagent-ctl setup-cli`):** Prints or safely configures (with `.bak` backups on `--apply`) Claude Code, Codex CLI, Gemini CLI, AGY App, Cursor, OpenCode, and Pi.

4. **Reusable Four-Track Parallel Swarm Harness (`mcp-server/four_track_harness.py`, `local-four-track`):**
   - One-command multi-wave DAG harness (`local-four-track init-spec|validate|run|quick` or `local-subagent-ctl four-track ...`) with file-safe prompts, pre-flight Kahn DAG + disjoint `owned_files` collision guard, strict per-model effort validation, automatic `explorer -> auditor` capability routing, cross-card verifier handoff, bounded 1-shot self-healing retry on raw `<tool_call>` leaks / verifier theater, and unified SHA-256 receipts. See **[`docs/FOUR_TRACK_RECIPE.md`](docs/FOUR_TRACK_RECIPE.md)**.

5. **Hyper-Think v2 & Programmatic Mid-Think Oracles (`mcp-server/midthink_engine.py`, `local_swarm_hyperthink`):**
   - **7 Mid-`<think>` Fork Types:** `<fork type="python">` (isolated sandbox), `<fork type="sympy">` (preloaded exact rational/SymPy algebra), `<fork type="bash">` (guarded strictly read-only `pytest`/`rg`/`git` inspection), `<fork type="lean4">` (AXLE formal Lean 4 check with proprietary-string guard), `<fork type="verify">` (cross-card verifier), `<fork type="subagent">`, and `<fork type="fanout">` (up to 8 parallel cross-card subagents).
   - **3-Tier Hyper-Think Loop (`mode="hyperthink"`):** Launches `K=2..16` prefix-shared `qwen4` (`:8014`) branches armed with deterministic mid-`<think>` oracles, checks canonical oracle-weighted consensus for fast early exit, and escalates disagreements to a cross-card `flash-next` (`:8012`) adversarial critic + synthesizer (`8/8` `100.0%` on `FN-Ops+Q4 MidThink v2` across the 8 hardest frontier problems, `49.3×` faster on `I01`; **`27,484 tok/s`** FP8 / **`28,137 tok/s`** Qwen-vocab 1.8B parallel block decode directly measured on 1× RTX PRO 6000).

6. **Immutable-Top / Ephemeral-Bottom Sandwich, Startup Goal Bootstrap & Non-Partial Done-Check Enforcement (`pi-extension/goal-gestalt-sandwich.ts`, `orchestrator_engine.py`, `server.py`):**
   - **Zero Prefix-Cache Busting Sandwich:** Emits the static epoch goal charter once per epoch (`before_agent_start`) while injecting a compact `<live_anchor>` (North-Star objective, recent milestones, mandatory done-check, anti-partial-completion invariant) at the very bottom via `pi.on("context")` / continuation turns without persisting or mutating `messages[0]`.
   - **One-Shot Startup Goal Bootstrap (`PI_BOOTSTRAP_GOAL_FILE`) + Strict Done-Check Rejection:** Consumes and unlinks startup goal specs on `session_start`, rejects placeholder checks (`true`, `echo ok`, `exit 0`) via `is_trivial_done_check`, supports `mode="interleaved"` (aliased to `midthink`) and non-blocking `verify_async=True` cross-card verification.

7. **Verified Auto-Continue Drive Mode + Standing Goals & Mode UX (`pi-extension/drive-engine.mjs`, `omp-extension/goal-drive.ts`):**
   - **Pre-Settle Verification Gate (`agent_before_settle` in `pi`, `session_stop` in `omp`):** Blocks premature stops on unverified edits, raw `<tool_call>` leaks, partial-completion handoffs, or failing `done_check` commands, forcing continuation until end-to-end verification exits `0`.
   - **Standing Goals HUD & Mode Controls (`/drive`, `/continue`, `/mode`, `/goals`):** Persistent status badge (`🎯 DRIVE:strict+ · 🔀 coop-dual · ✓ check`) + above-editor standing-goal & verification widget, plus crash-safe local auto-resume via PID-checked Drive Leases (`~/.local/state/agent-drive/leases.json`).
   - **Zero-Friction Interleaved Handoff Defaults:** Launchers export `PI_SWARM_TOPOLOGY=cooperative_dual`, `PI_SWARM_DEFAULT_MODE=interleaved`, `PI_SWARM_VERIFY_ASYNC=1`, and `PI_DRIVE_MODE=strict` automatically so handoffs run multi-card interleaved execution and async cross-card verification out of the box.

## Universal Any-CLI Workflow (Claude Code, Codex, Gemini CLI, Pi, OpenCode, Cursor, Terminal & Browser)

### Setup Any CLI (`--apply` to write with `.bak` backups; omit for dry-run)
```bash
# Preview configs for all supported CLIs
./mcp-server/bin/local-subagent-ctl setup-cli all

# Or apply cleanly for a specific CLI (Claude Code / Codex CLI / Gemini CLI / Cursor / OpenCode / AGY)
./mcp-server/bin/local-subagent-ctl setup-cli claude --apply
./mcp-server/bin/local-subagent-ctl setup-cli codex --apply
```

| Surface / CLI | Connect MCP / Extension | Executive Roll-Up & Unified Stream |
|---|---|---|
| **Any Web Browser** | Start `./viewer-server/local-swarm-ui serve --port 8791` | Open **`http://127.0.0.1:8791/app`** (full interactive Command Deck, no AGY App required) |
| **Any Terminal / SSH** | `local-subagent-ctl` on `PATH` | `local-subagent-ctl lanes` · `local-subagent-ctl stream <lane_id> --follow` |
| **Claude Code** | `local-subagent-ctl setup-cli claude --apply` | Auto-discovers `~/.claude/projects/*.jsonl` + MCP `local_swarm_lanes_rollup` |
| **Codex CLI** | `local-subagent-ctl setup-cli codex --apply` | Auto-discovers `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` + MCP `local_swarm_lanes_rollup` |
| **Gemini CLI / OpenCode / Cursor** | `setup-cli gemini\|opencode\|cursor --apply` | Full MCP toolset (`local_swarm_orchestrate`, `local_subagent_spawn`, `local_swarm_lanes_rollup`) |
| **Pi Agent (`pi`)** | `pi -e ./pi-extension/local-fleet-bridge.ts` | Native `local_fleet_*` tools + auto-parent detection via `PI_SWARM_PARENT_LANE` |
| **Electron Desktop** | `cd electron-app && npm install && npm start` | Multi-pane Split-2 / Deck-4 + All-Lanes Roll-Up + External Handoffs |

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
mcp-server/.venv/pip install -r mcp-server/requirements.txt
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
pytest -q tests/
```

### 6. Build MCP App UI & Electron Command Deck
```bash
cd mcp-app-ui && npm install && node build.mjs
cd ../electron-app && npm install && node build.mjs
```

### 7. Unified Hybrid Virtual Models (`openswarm/hybrid-*`) & Inline Mid-`<think>` Forks
- **`mcp-server/openswarm_proxy.py`**: exposes `openswarm/hybrid-auto`, `openswarm/hybrid-fast`, and `openswarm/hybrid-deep` on one OpenAI-compatible `:8020` endpoint for `pi`, `omp`, `codex`, `opencode`, and any OpenAI SDK client. Probes upstream `/health` + `/metrics`, routes cooperatively across primary/secondary GPUs (including `Hyper-Think v2` on `hybrid-deep`), normalizes per-card reasoning effort safely (`high` vs `medium`), and falls back seamlessly with zero errors when either GPU tier is offline.
- **`pi-extension/sglang-midthink-forks.mjs`**: streaming parser (`MidThinkForkParser`) and bounded executor (`executeInlineFork`) that intercepts `<fork type="python|sympy|bash|lean4|verify|subagent|fanout">...</fork>` tags emitted mid-`<think>`, runs read-only checks or compute concurrently while thinking completes, and injects `<fork_results>` cleanly at `turn_end`.

## License
Apache-2.0 (`LICENSE`).
