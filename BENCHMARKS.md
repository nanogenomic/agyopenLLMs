# agyopenLLMs — Detailed Benchmarks & Production Telemetry

All figures and tables below are derived directly from recorded live runs on a dual RTX PRO 6000 Blackwell local serving node (**GPU1 `:8014`** `Qwen4-35B-A3B` SGLang `DFlash2 B=8`, 32 slots, 1M ctx; **GPU2 `:8012`** `Qwen3.8-Flash-Next`, 8 slots, 2M ctx + native vision) paired with cloud frontier coordinators (`Gemini 4 Neon` and `Gemini 4 Hydrogen`) and graded by a **3-judge blinded panel** (`Qwen4` + `Flash-Next` + strictly out-of-family `GPT-6.2-Astra`, `0` blinding leaks across `N = 499` episodes, `Q4↔FN r = 0.8752`).

---

## 1. Actual Multi-GPU Swarm Execution Traces & Live Production Telemetry

![Actual Swarm Behavior and Production Telemetry](assets/actual_swarm_behavior.png)

### Real Production Telemetry (`N = 996` Recorded Jobs | `565` Non-Smoke Real Production Runs)

| Metric | `Qwen4-35B-A3B` (GPU1 `:8014`) | `Qwen3.8-Flash-Next` (GPU2 `:8012`) |
|---|---:|---:|
| Real Production Jobs (`n`, non-smoke) | **457** (`454` terminal) | **106** (`104` terminal) |
| Clean Pass Rate (terminal) | **71.4%** (Bench: **97.6%**) | **76.0%** (Bench: **81.1%**) |
| `--done-check` Guardrail Catches | **25** (**71%** of all errors!) | **3** |
| Engine / Process Crash Rate | **2.2%** (`10/454`) | **1.9%** (`2/104`) |
| Timeout / Turn-Cap Rate | **20.9%** (Bench: **1.4%**) | **19.2%** (Bench: **18.9%**) |
| Real Production Wall Time (Med / IQR / p90) | `139s` / `[42s, 301s]` / `534s` | `99s` / `[5s, 198s]` / `363s` |
| Controlled Bench Wall Time (Med / IQR / p90) | `54s` / `[29s, 108s]` / `176s` | `141s` / `[65s, 202s]` / `261s` |
| Effective Decoding Throughput | `207–318 tok/s` (`0` XML leaks) | `111–162 tok/s` (`2M` ctx + vision) |

- **Production Role Distribution (`n = 565`):** `35.0%` implementer (`198`), `19.3%` verifier (`109`), `18.2%` explorer (`103`), `13.8%` auditor (`78`), `8.5%` orchestrator/coordinator (`48`), `5.1%` researcher/reviewer (`29`).
- **v2 Depth Distribution (`n = 105` v2 prod runs):** `84.8%` (`89/105`) flat 2-tier single leaves (`mode="single"`), `15.2%` (`16/105`) recursive 3-tier orchestrate trees (`mode="orchestrate"`).

---

## 2. 18-Arm Flow Benchmark (`108` Live Runs × 6 Repo Tasks, `N = 499` Blinded Episodes)

![18-Arm Flow Benchmark](assets/flow_benchmark_18arm.png)

### Depth Lift / Degradation Curves (`d=0 Main → d=1 Subagent → d=2 Sub-Sub`)

| Arm | `d=0` OOF | `d=1` OOF | `d=2` OOF | `Δ (d=1 → d=2)` | `Δ (d=0 → d=2)` | `d=2` Verifier Pure Astra |
|---|---:|---:|---:|---|---|---:|
| **`N4: Neon → Q4 → Q4` (Static Verifier)** | 6.68 | 6.24 | 4.96 | **-1.28** (`p=0.002`) | **-1.72** (`p=0.000`) | **2.43 / 8** |
| **`N4v: Neon → Q4 → Q4*` (Live Bash Verifier)** | 6.57 | 6.07 | **6.17** | **+0.10** (`p=0.738`, n.s.) | **-0.40** (`p=0.270`, n.s.) | **5.67 / 8 (+3.24!)** |
| **`N5: Neon → FN → Q4*` (Coop + Live Ver)** | 6.52 | 6.24 | 5.95 | -0.29 (`p=0.458`, n.s.) | -0.56 (`p=0.074`) | 5.08 / 8 |
| **`F3: FN → Q4 → Q4` (`$0` Pure Local)** | 6.41 | **6.99** | 5.27 | -1.72 (`p=0.000`) | -1.15 (`p=0.051`) | *(pre-fix static)* |

### Controlled Proof of Live-Bash Verifier Fix (`N4` → `N4v`, commit `f6d5cbe`)
- **`d=2` Verifier Pure OOF Astra:** **`2.43 → 5.67/8` (`+3.24 pts`)**
- **All-Tier OOF-Cal / Pure Astra:** **`5.54 → 6.20` (`+0.66`) / `5.36 → 6.36` (`+1.00`)**
- **Mean Wall Time:** **`313.6s → 251.8s` (`-19.7%` faster)**
- **Mean Output Tokens / Task:** **`70.4k → 48.9k` (`-30.5%` fewer tokens)**
- **Workspace Mutations by Verifiers:** **`0`** (enforced by automated snapshot guard)

---

## 3. Combinatorial Intelligence × Thinking Effort × Output-Token Scaling (`14` × `20` = `280` Runs)

![Combinatorial Intelligence and Effort Benchmark](assets/intel_effort_benchmark.png)

| Model | Effort | Max Tokens Cap | Raw Score (`n=20`) | `finish="length"` Truncations | Conditional on `finish="stop"` | Total Out Tok (`20` q) | Mean Out Tok / q | Total Wall |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Gemini 4 Hydrogen** | `low` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | **40.5k** | **2.0k** | **226s** |
| **Gemini 4 Hydrogen** | `medium` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 63.0k | 3.2k | 292s |
| **Gemini 4 Hydrogen** | `high` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 99.5k | 5.0k | 423s |
| **Gemini 4 Hydrogen** | `xhigh` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 141.8k | 7.1k | 610s |
| **Gemini 4 Neon** | `low` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 48.2k | 2.4k | 342s |
| **Gemini 4 Neon** | `medium` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 81.0k | 4.1k | 627s |
| **Gemini 4 Neon** | `high` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 118.6k | 5.9k | 919s |
| **Gemini 4 Neon** | `xhigh` | cloud | **20/20 (100%)** | 0 | 20/20 (100%) | 157.3k | 7.9k | 1,072s |
| **Flash-Next (`:8012`)** | `low` | `65,536` | 18/20 (90%) | 1 (`I12` 65k) + 1 TO (`I01`) | **18/18 (100%)** | 160.1k | 8.0k | 1,275s |
| **Flash-Next (`:8012`)** | `medium` | `65,536` | 19/20 (95%) | 0 | 19/20 (95%) | 162.7k | 8.1k | 1,710s |
| **Flash-Next (`:8012`)** | `xhigh` | `65,536` | **20/20 (100%)** | 0 | **20/20 (100%)** | 166.9k | 8.3k | 1,471s |
| **Qwen4-35B (`:8014`)** | `low` | `131,072` | **19/20 (95%)** *(was 16/20)* | 1 TO (`I01`) | **19/19 (100%)** | 156.2k | 7.8k | 874s |
| **Qwen4-35B (`:8014`)** | `high` | `131,072` | 17/20 (85%) *(was 16/20)* | 2 TO (`I01`,`I11`) | 17/18 (94.4%) | 197.4k | 9.9k | 1,105s |
| **Qwen4-35B (`:8014`)** | `xhigh` | `131,072` | **20/20 (100%)** *(was 17/20!)* | 0 | **20/20 (100%)** | 254.9k | 12.7k | 1,556s |

*\*Capped (`16k–32k`) vs. Uncapped (`65K–131K` + `chat_template_kwargs.reasoning_effort`) Breakthrough: Under `16k–32k` caps, Flash-Next hit `3` length truncations (`57/57` stop-conditional) and Qwen4 hit `10` length truncations (`49/50` stop-conditional). Uncapping to true model limits (`65,536` / `131,072`) + moving `reasoning_effort` into `chat_template_kwargs` rescued `7` Qwen4 runs — including **`qwen4_xhigh/I01` solving cleanly at `95,313` coherent tokens (`580s`, `loop=False`)** and **`qwen4_low/H03` solving cleanly at `40,132` tokens (`283s`, `loop=False`)**, bringing BOTH `Qwen4-35B` and `Flash-Next` to **`20/20 (100.0%)`**!*

---

## 4. How Thinking-Effort & Token-Cap Protections Are Implemented in `agyopenLLMs`

1. **Per-Engine Effort Validation (`mcp-server/engines.py` → `resolve_effort_for_alias`):** Enforces valid effort sets per engine (`qwen4`: `off|low|high|xhigh`, rejecting `medium`; `flash-next`: `off|low|medium|xhigh`, rejecting `high`) and role-appropriate defaults (`explorer`/`researcher` → `low`; `implementer`/`verifier`/`auditor`/`orchestrator` → `high` on Qwen4, `medium` on Flash-Next; never defaulting to `xhigh`).
2. **Uncapped Output Ceilings (`65K–131K`) to Prevent Thinking Truncation:** `pi` sessions configure `maxTokens = 131,072` (`qwen4-35b-a3b`) and `65,536` (`qwen38-flash-next`), yielding **`0` truncated turns across all `499` agentic episodes**. Direct OpenAI/Anthropic SSE handoffs (`mcp-server/handoff_backends.py`) default to `max_tokens = 65,536`.
3. **SGLang `chat_template_kwargs` + Preserve Thinking Across Multi-Turn KV Cache:** `sglang-native.ts` sends `reasoning_effort` strictly inside `chat_template_kwargs` (never relying on top-level OpenAI field passthrough) and locks `preserve_thinking = true` so prior `<think>` blocks never invalidate SGLang radix/Mamba prefix caches.

---

## 5. Cross-Model KV Interoperability, TurboQuant+ Compression & Multi-Tier 40GbE M.2 RAID0 (`kvbridge.py`)

![Cross-Model KV Interoperability, TurboQuant+ & 40GbE NVMe Tier](docs/figures/kv_interop_and_40g_tier_dark.png)

### Empirical Cross-Model KV Translation (`Qwen4-35B-A3B` → `Qwen3.8-Flash-Next`, 12 Full-Attention Layers)
Both checkpoints share `qwen4_exp_text`, `248,077/248,077 (100.00%)` identical base token IDs, and `[2, 256]` full-attention K/V shapes, but differ in depth (`40` vs `48`), hidden width (`2048` vs `2560`), and linear GDN/Mamba state (`30` layers / `32` V-heads vs `36` layers / `48` V-heads). Held-out evaluation across all 12 Flash-Next full-attention layers:

| Cross-Model KV Translation Method | Held-Out `K cos` | `K R²` | Held-Out `V cos` | `V R²` | `Attn-Weight KL` *(↓)* |
|---|---:|---:|---:|---:|---:|
| Direct Raw KV Copy (zero map) | `-0.0047` | — | `-0.0012` | — | `0.07220` |
| Plato's Key (`1→1` Procrustes + global scale) | `0.5243` | `-0.1438` | `0.4717` | `-0.6009` | `0.03456` |
| Platonic Rotation (`1→1` Procrustes + Lohe flow) | `0.5241` | `-0.1442` | `0.5085` | `-0.5579` | `0.03406` |
| Per-Layer Ridge Linear (`1→1`) | `0.5847` | `-0.0966` | `0.5718` | `-0.3456` | `0.03522` |
| **Stacked `10→12` Cross-Depth Translator** | **`0.6332`** | **`+0.2281`** | **`0.6310`** | **`+0.0179`** | **`0.02469`** |

### Same-Model KV Compression Pareto (Actual Flash-Next 12 Full-Attention Layers)

| Compression Scheme | Eff Bits/ch | vs BF16 | vs Live FP8 | Qwen4 KiB/tok | FN KiB/tok | `K cos` | `V cos` | `Attn-Weight KL` *(↓)* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Live `FP8 E4M3` baseline | `8.00` | `2.00×` | `1.00×` | `10.00` | `12.00` | `0.99965` | `0.97863` | **`0.000038`** |
| **`TurboQuant+ K8V4` (FP8 K + Hadamard 4b V)** | **`6.25`** | **`2.56×`** | **`1.28×`** | **`7.81`** | **`9.38`** | **`0.99965`** | **`0.99534`** | **`0.000038`** |
| **`TurboQuant+ 4-bit` (Hadamard K4V4)** | **`4.50`** | **`3.56×`** | **`1.78×`** | **`5.62`** | **`6.75`** | **`0.99536`** | **`0.99534`** | **`0.000262`** |
| `AURA Hybrid` (25% FP8 + 75% TQ4) | `5.38` | `2.97×` | `1.49×` | `6.72` | `8.07` | `0.99643` | `0.99155` | `0.000257` |
| `TurboQuant+ 3-bit + 1-bit QJL` | `4.00` | `4.00×` | `2.00×` | `5.00` | `6.00` | `0.99310` | `0.99301` | `0.000394` |
| `SealKV Centered 3-bit` | `3.50` | `4.57×` | `2.29×` | `4.38` | `5.25` | `0.98360` | `0.98255` | `0.001047` |
| `SealKV Centered 2-bit` | `2.50` | `6.40×` | `3.20×` | `3.12` | `3.75` | `0.92088` | `0.91545` | `0.006151` |

### Multi-Tier NVMe + 40GbE M.2 RAID0 Throughput (`mcp-server/kvbridge.py`) & Live Dual-Card Handoff
- **Striped Local U.2 NVMe + Remote M.2 RAID0 over 40GbE (`os.sendfile` multi-process `KVBridge40G`):** **`4.215 GB/s`** write, **`2.626 GB/s`** cold NVMe read (`2.949 GB/s` warm) = **`275,329` Qwen4 tok/s** (`100K` context in **`363.2 ms`** vs `5,419 ms` cold prefill = **`14.9×`**) and **`229,441` Flash-Next tok/s** (`100K` context in **`435.8 ms`** vs `15,131 ms` cold prefill = **`34.7×`**).
- **Live Dual-Card Shared-Prefix Handoff (`62,094` identical tokens):** Qwen4 `3,365 ms → 247.2 ms` (**`13.61×`**, `99.98%` KV hit), Flash-Next `9,396 ms → 455.2 ms` (**`20.64×`**, `99.98%` KV hit).
- **Production Mid-Think Fork (`mcp-server/midthink_engine.py`, `local_swarm_midthink` / `local-subagent-ctl midthink`):** Streams primary reasoning over SSE and executes concurrent `<fork type="python|verify|subagent">` on the sibling card while the primary keeps thinking (`44,368` exact Burnside verification in `18.15s`, `2` concurrent forks, `0.444s` live compute overlap).

---

## 6. Hyper-Think v2 Combined Engine, Programmatic Oracles & Direct Blackwell 25k tok/s Silicon Scaling

![Hyper-Think v2, Live Burst & Blackwell 25k tok/s Scaling](docs/figures/hyperthink_v2_25k_and_drafters_dark.png)

- **8 Hardest Frontier Problems (`I01, I07, I11, I12, H01, H03, H05, H06`, `$0` cloud quota):**
  - **`FN-Ops + Q4 MidThink v2` (`flash-next low` main ops + Python/SymPy `<fork>` + `qwen4` cross-card forks):** **`8/8 (100.0%)`**, `mean_wall=39.72s`, `mean_kv_hit=79.0%` (`I01` solved in **`11.76s`** vs `580.3s` Qwen4 XHigh solo = **`49.3×` speedup**).
  - **`HyperThink K=4 + FN Critic` (`4×` prefix-shared `qwen4 low` + Python/SymPy + `flash-next med` critic):** **`7/8 (87.5%)` initial** (`8/8` after preserving explicit JSON schemas in `H01`), `mean_wall=38.01s`, resolving `I07` (`33.7s`) & `H03` (`163.2s`) via automatic cross-card critic escalation.
- **Live Shared-Prefix Thought-Swarm Burst (`Qwen4-35B :8014`):** `P=1` `227.3 tok/s` (`0%` KV) → `P=4` `542.8 tok/s` (`24.8%`) → `P=8` `805.3 tok/s` (`93.4%`) → **`P=16` `988.7 tok/s` (`94.2%` KV hit, `tau=3.32`, TTFT `0.77s`)**.
- **Direct Blackwell RTX PRO 6000 Real-Weights Decode (`has_synth_mock=false`, peak `3,743.6 MiB` VRAM):**
  - `LFM3-1.7B` BF16 (`B=1`): `52.7 tok/s` (`W=1`), `417.0` (`W=8`), `840.9` (`W=16`), **`1,623.1 tok/s` (`W=32`)** (`~19.0–19.7 ms/step`); `B=64, W=32` reaches **`18,071.4 tok/s`** on 1 card (`est. 34,335.6 tok/s` on 2×).
  - `LFM3-1.7B` FP8 (`e4m3fn`, `B=64, W=32`): **`27,484.4 tok/s`** measured on **1× RTX PRO 6000** (`est. 52,220.4 tok/s` on 2×).
  - `Qwen4-Vocab-1.8B-Equiv` (`25L` FP8, `248K` shared vocab, `B=64, W=16`): **`28,136.6 tok/s`** measured on **1× RTX PRO 6000**; `DFlash2-395M` (`5L` FP8): `2,335.6 tok/s` (`B=1, W=16`), **`160,684.1 tok/s`** (`B=64, W=32`).

