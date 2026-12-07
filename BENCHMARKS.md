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
