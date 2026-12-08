import {
  App,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";

interface EngineMetrics {
  gen_throughput_tok_s?: number;
  running_reqs?: number;
  queued_reqs?: number;
  cache_hit_rate_pct?: number;
  kv_used_tokens?: number;
  kv_total_tokens?: number;
  kv_total_human?: string;
  kv_usage_pct?: number;
  kv_memory_gb?: number;
  weight_memory_gb?: number;
  context_len?: number;
  spec_draft_tokens?: number;
  json_metrics?: Record<string, unknown>;
}

interface EngineRow {
  id: string;
  alias: string;
  pi_provider: string;
  tier: string;
  role: string;
  node: string;
  gpu: string;
  display_endpoint: string;
  base_url: string;
  optional: boolean;
  up: boolean;
  status: string;
  models: string[];
  primary_model: string;
  engine: string;
  max_model_len?: number | null;
  ctx_human: string;
  probe_ms: number;
  metrics: EngineMetrics;
  error?: string | null;
}

interface PiWorkerRow {
  pid: number;
  ppid: number;
  elapsed: string;
  cpu_pct: number;
  rss_mb: number;
  mode: string;
  provider: string;
  model: string;
  parent_badge: string;
  cwd: string;
}

interface ModelsSnapshot {
  timestamp_utc: string;
  probe_wall_ms: number;
  summary: {
    up_required: number;
    total_required: number;
    up_total: number;
    total_endpoints: number;
    aggregate_gen_tok_s: number;
    running_reqs: number;
    queued_reqs: number;
    active_pi_workers: number;
  };
  engines: EngineRow[];
  active_pi_workers: PiWorkerRow[];
}

interface CascadeRouteResult {
  tier: string;
  recommended_model: string;
  recommended_model_id: string;
  score: number;
  route_us: number;
  reason: string;
  observables?: Record<string, number>;
}

interface AgySubagentSummary {
  id: string;
  role: string;
  type_name?: string;
  model?: string;
  state: string;
  active: boolean;
  title: string;
  mtime: number;
  updated_utc?: string;
}

interface SwarmBoardPost {
  seq: number;
  agent: string;
  model?: string;
  text: string;
  kind?: string;
  request_id?: string;
  time_local?: string;
  ts_utc?: string;
  ts?: string;
  mtime: number;
  mentions?: string[];
  is_done?: boolean;
  is_blocked?: boolean;
}

interface LiveStreamState {
  is_streaming: boolean;
  thinking: string;
  text: string;
  active_tool: string;
  tokens_est: number;
  live_tok_s?: number | null;
  model?: string;
  agent_label?: string;
}

interface ActiveWorkerStream extends LiveStreamState {
  id: string;
  source?: string;
  title?: string;
  role?: string;
  backend?: string;
  effort?: string;
  status?: string;
}

interface LocalWorkerSummary {
  id: string;
  source: string;
  title: string;
  status: string;
  role?: string;
  backend?: string;
  model?: string;
  effort?: string;
  tok_s?: number | null;
  tmux_session?: string | null;
  parent_job_id?: string | null;
  mtime: number;
  updated_utc?: string;
  latest_output?: string;
  live_stream?: LiveStreamState | null;
}

interface ThreadSummary {
  id: string;
  source: string;
  title: string;
  agent_label?: string;
  status: string;
  pid_alive?: boolean;
  role?: string;
  backend?: string;
  model?: string;
  model_alias?: string;
  effort?: string;
  tok_s?: number | null;
  batch_id?: string | null;
  parent_job_id?: string | null;
  parent_conv_id?: string | null;
  agy_lane_id?: string | null;
  agy_lane_title?: string | null;
  swarm_board_count?: number;
  swarm_last_ts?: string | null;
  agy_subagents_total?: number;
  agy_subagents_active?: number;
  agy_subagents?: AgySubagentSummary[];
  elapsed_s?: number;
  turn_count?: number;
  tool_calls_count?: number;
  prompt_preview?: string;
  cwd?: string;
  is_smoke_test?: boolean;
  mtime?: number;
  updated_utc?: string;
  child_count?: number;
  active_child_count?: number;
}

interface AgyLaneSummary {
  id: string;
  title: string;
  agent_label?: string;
  model?: string;
  status: string;
  turn_count: number;
  child_count: number;
  active_child_count: number;
  swarm_board_count?: number;
  swarm_last_ts?: string | null;
  agy_subagents_total?: number;
  agy_subagents_active?: number;
  agy_subagents?: AgySubagentSummary[];
  mtime: number;
  updated_utc: string;
}

interface ThreadMessage {
  index?: number;
  role: string;
  ts?: string;
  mtime?: number | null;
  title?: string;
  agent_label?: string;
  model?: string;
  system_kind?: string;
  sender_label?: string;
  sender_id?: string;
  sender_model?: string;
  sender_kind?: string;
  text: string;
  chars?: number;
  is_tool_batch?: boolean;
  tool_count?: number;
  tool_summary?: string;
  tool_calls?: Array<{ name?: string; args?: string }>;
  tool_outputs?: string[];
  stop_reason?: string;
  duration_ms?: number;
  tok_s?: number | null;
  is_error?: boolean;
}

interface ChildJobSummary {
  job_id: string;
  parent_job_id?: string | null;
  agy_lane_id?: string | null;
  batch_id?: string | null;
  role: string;
  backend: string;
  model: string;
  model_id?: string;
  effort?: string;
  status: string;
  alive?: boolean;
  elapsed_s?: number;
  task_preview?: string;
  summary?: string;
}

interface LaneRollupAgent {
  id: string;
  source: string;
  kind: string;
  depth: number;
  role: string;
  title: string;
  model: string;
  effort?: string;
  status: string;
  status_bucket: "active" | "done" | "error" | "idle" | string;
  tok_s?: number | null;
  elapsed_s?: number | null;
  done_check_passed?: boolean | null;
  active_tool?: string;
  latest_headline?: string;
  latest_output?: string;
  mtime?: number;
  updated_utc?: string;
  turn_count?: number;
  parent_job_id?: string;
}

interface LaneSubagentEvent {
  agent_id: string;
  source: string;
  agent_title: string;
  agent_role?: string;
  agent_kind: string;
  depth?: number;
  model?: string;
  ts?: string;
  mtime?: number;
  headline?: string;
  text: string;
  tool_summary?: string;
  is_error?: boolean;
  is_result?: boolean;
  active?: boolean;
}

interface LaneRollup {
  lane_id: string;
  lane_title: string;
  coord_model?: string;
  total_agents: number;
  subagent_count: number;
  local_worker_count: number;
  active_count: number;
  done_count: number;
  error_count: number;
  idle_count: number;
  board_count: number;
  total_local_tok_s?: number;
  model_counts?: Record<string, number>;
  agents: LaneRollupAgent[];
  subagent_events: LaneSubagentEvent[];
}

interface AllLaneRollupEntry {
  lane_id: string;
  source: string;
  cli_badge?: string;
  title: string;
  status: string;
  coord_active?: boolean;
  model?: string;
  coord_active_tool?: string;
  coord_headline?: string;
  coord_latest_output?: string;
  mtime?: number;
  updated_utc?: string;
  counts: {
    total_agents: number;
    active: number;
    done: number;
    error: number;
    agy_subs: number;
    local_workers: number;
    board_posts: number;
    tok_s: number;
  };
  model_counts?: Record<string, number>;
  active_agents: LaneRollupAgent[];
  error_agents: LaneRollupAgent[];
  recent_agents: LaneRollupAgent[];
}

interface AllLanesRollupResponse {
  ok: boolean;
  lane_count: number;
  total_agents: number;
  total_active: number;
  total_local_tok_s: number;
  source_counts?: Record<string, number>;
  lanes: AllLaneRollupEntry[];
  updated_utc?: string;
}

interface ThreadDetail {
  ok: boolean;
  source: string;
  id: string;
  thread?: ThreadSummary | null;
  messages: ThreadMessage[];
  live_stream?: LiveStreamState;
  active_worker_streams?: ActiveWorkerStream[];
  tok_s?: number | null;
  swarm_board?: SwarmBoardPost[];
  swarm_board_total?: number;
  swarm_info?: Record<string, unknown> | null;
  agy_subagents?: AgySubagentSummary[];
  local_workers?: LocalWorkerSummary[];
  lane_rollup?: LaneRollup;
  raw_log_tail?: string;
  child_jobs?: ChildJobSummary[];
  updated_utc?: string;
  error?: string;
}

interface OutputEntry {
  ts?: string;
  mtime?: number;
  source: string;
  thread_id: string;
  title: string;
  status: string;
  model?: string;
  agy_lane_id?: string | null;
  agy_lane_title?: string | null;
  kind?: string;
  text: string;
}

interface SubagentJobRow {
  job_id: string;
  parent_job_id?: string | null;
  agy_lane?: string | null;
  parent_conv_id?: string | null;
  role: string;
  backend: string;
  model: string;
  model_id?: string;
  effort: string;
  status: string;
  elapsed_s?: number;
  output_sha16?: string | null;
  answer?: string;
  error?: string;
  task_preview?: string;
  last_lines?: string[];
  alive?: boolean;
}

interface StreamPayload {
  title: string;
  content: string;
  source: string;
  thread_id: string;
  model: string;
  target_conv_id?: string;
}

interface HandoffBackendInfo {
  id: string;
  label: string;
  available: boolean;
  path?: string;
  streaming?: boolean;
  local_only?: boolean;
  protocols?: string[];
}

interface MatchedSkillInfo {
  name: string;
  description: string;
  path: string;
  score?: number;
}

interface GestaltReceiptRow {
  ts_utc?: string;
  job_id?: string;
  role?: string;
  status?: string;
  summary?: string;
}

interface GestaltSnapshot {
  ok: boolean;
  updated_utc?: string;
  gestalt_dir?: string;
  cluster_gestalt_path?: string;
  cluster_gestalt_md?: string;
  lane_id?: string;
  lane8?: string;
  lane_gestalt_path?: string;
  lane_gestalt_md?: string;
  lane_receipts?: GestaltReceiptRow[];
  matched_skills?: MatchedSkillInfo[];
  handoff_backends?: HandoffBackendInfo[];
  active_lanes?: Array<{ id: string; title: string; status?: string }>;
  skills_count?: number;
  error?: string;
}

type AppView = "workspace" | "fleet" | "gestalt";
type RightSelection = "lanes_rollup" | "consolidated" | "new_chat" | "thread";
type DetailViewMode = "lane_stream" | "unified" | "consolidated" | "swarm_board" | "trace";
type LaneStreamFilter = "all" | "active" | "results" | "errors" | "local" | "board";
type AllLanesFilter = "all" | "active" | "errors" | "agy" | "claude" | "codex" | "local";
type SidebarFilter = "all" | "active" | "swarms" | "local";
type AutoStreamMode = "off" | "attach" | "send";

const MAX_IN_FLIGHT = 4;
let inFlightCount = 0;

function esc(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtNum(n: unknown, suffix = "", digits = 1): string {
  if (typeof n !== "number" || Number.isNaN(n)) return "-";
  return `${n.toFixed(digits)}${suffix}`;
}

function fmtAge(mtime?: number): string {
  if (!mtime || mtime <= 0) return "";
  const nowSec = Date.now() / 1000;
  const diff = Math.max(0, Math.floor(nowSec - mtime));
  if (diff < 60) return `${diff}s`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
  return `${Math.floor(diff / 86400)}d`;
}

function fmtChars(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}K chars`;
  return `${n} chars`;
}

function parseIsoSec(ts?: string): number {
  if (!ts) return 0;
  const ms = Date.parse(ts);
  return Number.isFinite(ms) ? ms / 1000 : 0;
}

function isRunningStatus(st?: string): boolean {
  const s = (st || "").toLowerCase();
  return s === "running" || s === "queued" || s === "active" || s === "alive" || s === "waiting" || s === "working";
}

function dotClass(st?: string): string {
  const s = (st || "").toLowerCase();
  if (s === "running" || s === "queued" || s === "active" || s === "alive" || s === "waiting" || s === "working") return "dot-running";
  if (s === "done" || s === "turn_cap") return "dot-done";
  if (s === "error" || s === "timeout" || s === "cancelled") return "dot-error";
  return "dot-idle";
}

function statusPill(e: EngineRow): string {
  if (e.up) return `<span class="pill pill-up"><span class="dot"></span>UP</span>`;
  if (e.optional) return `<span class="pill pill-opt"><span class="dot"></span>OPT</span>`;
  return `<span class="pill pill-down"><span class="dot"></span>DOWN</span>`;
}

function threadStatusPill(st?: string): string {
  const s = (st || "unknown").toLowerCase();
  if (isRunningStatus(s)) {
    return `<span class="pill pill-up"><span class="dot dot-running"></span>${esc(s)}</span>`;
  }
  if (s === "done" || s === "turn_cap") {
    return `<span class="pill pill-accent">${esc(s)}</span>`;
  }
  if (s === "error" || s === "timeout" || s === "cancelled") {
    return `<span class="pill pill-down">${esc(s)}</span>`;
  }
  return `<span class="pill pill-muted">${esc(s)}</span>`;
}

function tierBadge(tier: string): string {
  const t = (tier || "").toLowerCase();
  if (t === "tier3") return `<span class="pill pill-violet">2M FLAGSHIP</span>`;
  if (t.startsWith("tier2")) return `<span class="pill pill-accent">32-SLOT WORKHORSE</span>`;
  if (t === "tier1") return `<span class="pill pill-up">FAST-1.7B · OPT</span>`;
  if (t === "vision") return `<span class="pill pill-opt">VISION · OPT</span>`;
  if (t === "cascade") return `<span class="pill pill-accent">CASCADE ROUTER</span>`;
  return `<span class="pill pill-accent">${esc(t.toUpperCase() || "LOCAL")}</span>`;
}

function shortModelName(m?: string): string {
  if (!m) return "auto";
  const low = m.toLowerCase();
  if (low.includes("qwen4")) return "Qwen4-35B";
  if (low.includes("flash-next") || low.includes("qwen38")) return "Flash-Next";
  if (low.includes("lfm3-vl")) return "LFM3-VL";
  if (low.includes("lfm3")) return "LFM3";
  if (low.includes("gemini-4-neon")) {
    const eff = low.includes("xhigh") ? " (XHigh)" : low.includes("high") ? " (High)" : low.includes("medium") ? " (Med)" : low.includes("low") ? " (Low)" : "";
    return `Gemini 4 Neon${eff}`;
  }
  if (low.includes("gemini-4-hydrogen")) {
    const eff = low.includes("xhigh") ? " (XHigh)" : low.includes("high") ? " (High)" : low.includes("medium") ? " (Med)" : low.includes("low") ? " (Low)" : "";
    return `Gemini 4 Hydrogen${eff}`;
  }
  if (low.includes("gemini-4-argon")) return "Gemini 4 Argon";
  if (low.includes("gemini-4-carbon")) return "Gemini 4 Carbon";
  if (low.includes("claude-fable")) return "Claude Fable";
  if (low.includes("claude-opus-5-5") || low.includes("claude-opus")) {
    const eff = low.includes("high") ? " (High)" : low.includes("medium") ? " (Med)" : low.includes("low") ? " (Low)" : "";
    return `Claude Opus${eff}`;
  }
  if (low.includes("claude-sonnet")) return "Claude Sonnet";
  if (low.includes("claude-haiku")) return "Claude Haiku";
  if (low.includes("gpt-6.2-astra") || low.includes("gpt-6-2-astra")) return "GPT-6.2 Astra";
  if (low.includes("gpt-6.2-sol")) return "GPT-6.2 Sol";
  if (low.includes("gpt-5")) return m.length > 22 ? m.slice(0, 21) : m;
  if (low === "claude-code" || low === "claude") return "Claude Code";
  if (low === "codex") return "Codex CLI";
  if (low === "gemini-cli") return "Gemini CLI";
  if (low === "agy-app") return "AGY App";
  if (low.startsWith("model_placeholder_")) {
    const tag = m.slice("MODEL_PLACEHOLDER_".length).trim();
    return tag ? `AGY Cloud (${tag})` : "AGY Cloud";
  }
  return m.length > 28 ? m.slice(0, 27) + "…" : m;
}

// ---------------------------------------------------------------------------
// Safe XSS-Escaped Markdown Renderer with 1-Click Code Copy & Clickable Paths
// ---------------------------------------------------------------------------
const codeCopyStore = new Map<string, string>();
let codeBlockSeq = 0;

function renderInlineMd(rawEscaped: string): string {
  let out = rawEscaped;
  const inlineCodes: string[] = [];
  out = out.replace(/`([^`\n]+)`/g, (_m, code) => {
    const idx = inlineCodes.length;
    inlineCodes.push(`<code class="inline-code">${code}</code>`);
    return `\u0000IC${idx}\u0000`;
  });
  out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
  out = out.replace(
    /(^|[\s(>])(\/(?:home|mnt|tmp|etc|var|usr)\/[A-Za-z0-9._/@:-]{3,160})/g,
    (_m, pre, fpath) =>
      `${pre}<button type="button" class="path-chip-btn" data-copy-path="${fpath}" title="Copy path">${fpath}</button>`
  );
  out = out.replace(/\u0000IC(\d+)\u0000/g, (_m, idx) => inlineCodes[Number(idx)] || "");
  return out;
}

function renderMarkdownSafe(rawText: string): string {
  const src = String(rawText || "");
  if (!src.trim()) return `<div class="md-body"><p style="color:var(--fg-muted)">(empty)</p></div>`;

  const codeBlocks: string[] = [];
  const tokenText = src.replace(/```([A-Za-z0-9_+-]*)\n([\s\S]*?)```/g, (_m, lang, code) => {
    const id = `cb-${++codeBlockSeq}`;
    codeCopyStore.set(id, code);
    const idx = codeBlocks.length;
    codeBlocks.push(
      `<div class="code-block-wrap">
        <div class="code-block-head">
          <span>${esc(lang || "code")}</span>
          <button type="button" class="copy-btn" data-copy-block="${id}">Copy</button>
        </div>
        <pre><code>${esc(code)}</code></pre>
      </div>`
    );
    return `\n\u0000CB${idx}\u0000\n`;
  });

  const lines = tokenText.split("\n");
  const htmlParts: string[] = [];
  let inList: "ul" | "ol" | null = null;
  let tableRows: string[][] = [];

  const flushList = () => {
    if (inList) {
      htmlParts.push(`</${inList}>`);
      inList = null;
    }
  };

  const flushTable = () => {
    if (tableRows.length === 0) return;
    const bodyRows = tableRows.filter(
      (r) => !r.every((cell) => /^:?-{2,}:?$/.test(cell.trim()))
    );
    if (bodyRows.length > 0) {
      const head = bodyRows[0]
        .map((c) => `<th>${renderInlineMd(esc(c.trim()))}</th>`)
        .join("");
      const body = bodyRows
        .slice(1)
        .map(
          (r) =>
            `<tr>${r.map((c) => `<td>${renderInlineMd(esc(c.trim()))}</td>`).join("")}</tr>`
        )
        .join("");
      htmlParts.push(`<div class="md-table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`);
    }
    tableRows = [];
  };

  for (let li = 0; li < lines.length; li++) {
    const rawLine = lines[li];
    const trimmed = rawLine.trim();
    const cbMatch = /^\u0000CB(\d+)\u0000$/.exec(trimmed);
    if (cbMatch) {
      flushList();
      flushTable();
      htmlParts.push(codeBlocks[Number(cbMatch[1])] || "");
      continue;
    }

    if (trimmed.startsWith("|") && trimmed.endsWith("|") && trimmed.length > 2) {
      flushList();
      const cells = trimmed.slice(1, -1).split("|");
      tableRows.push(cells);
      continue;
    }
    flushTable();

    if (!trimmed) {
      if (inList) {
        let nextNonEmpty = "";
        for (let lj = li + 1; lj < lines.length; lj++) {
          const nt = lines[lj].trim();
          if (nt) {
            nextNonEmpty = nt;
            break;
          }
        }
        if (inList === "ol" && /^\d+\.\s+/.test(nextNonEmpty)) {
          continue;
        }
        if (inList === "ul" && /^[-*•]\s+/.test(nextNonEmpty)) {
          continue;
        }
      }
      flushList();
      continue;
    }

    const hMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (hMatch) {
      flushList();
      const lvl = hMatch[1].length;
      htmlParts.push(`<h${lvl}>${renderInlineMd(esc(hMatch[2]))}</h${lvl}>`);
      continue;
    }

    if (trimmed.startsWith("> ")) {
      flushList();
      htmlParts.push(`<blockquote>${renderInlineMd(esc(trimmed.slice(2)))}</blockquote>`);
      continue;
    }

    const ulMatch = /^[-*•]\s+(.+)$/.exec(trimmed);
    if (ulMatch) {
      if (inList !== "ul") {
        flushList();
        inList = "ul";
        htmlParts.push("<ul>");
      }
      htmlParts.push(`<li>${renderInlineMd(esc(ulMatch[1]))}</li>`);
      continue;
    }

    const olMatch = /^(\d+)\.\s+(.+)$/.exec(trimmed);
    if (olMatch) {
      const olNum = Number(olMatch[1]);
      if (inList !== "ol") {
        flushList();
        inList = "ol";
        htmlParts.push(`<ol start="${olNum}">`);
      }
      htmlParts.push(`<li value="${olNum}">${renderInlineMd(esc(olMatch[2]))}</li>`);
      continue;
    }

    flushList();
    htmlParts.push(`<p>${renderInlineMd(esc(rawLine))}</p>`);
  }

  flushList();
  flushTable();
  return `<div class="md-body">${htmlParts.join("")}</div>`;
}

// ---------------------------------------------------------------------------
// Application State
// ---------------------------------------------------------------------------
let activeView: AppView = "workspace";
let rightSelection: RightSelection = "lanes_rollup";
let detailViewMode: DetailViewMode = "lane_stream";
let laneStreamFilter: LaneStreamFilter = "all";
let laneStreamAgentFilter = "all";
let laneStreamNewestFirst = false;
let laneStreamCompact = false;
let laneRosterShowAll = false;
let allLanesFilter: AllLanesFilter = "all";
let allLanesRollup: AllLanesRollupResponse | null = null;
let allLanesLoading = false;
let threadsLoaded = false;
let hostConvId = "";
let sidebarFilter: SidebarFilter = "all";
let searchQuery = "";
let showSmokeTests = false;
let sidebarCollapsed = typeof window !== "undefined" && window.innerWidth < 860;
let standaloneCollapsed = false;
let swarmRosterFilter = "all";
let showAllThinking = false;
type TopologyPreset =
  | "cooperative"
  | "adaptive-optimal"
  | "midthink"
  | "hyperthink"
  | "multi-card"
  | "qwen4-first"
  | "single-worker"
  | "master-router"
  | "qwen4-orch-fn-subs"
  | "hybrid-external"
  | "custom";
let topologyPreset: TopologyPreset = "cooperative";
let advancedDrawerOpen = false;
let behaviorDrawerOpen = false;
let adaptiveStatus: Record<string, any> | null = null;
let adaptiveDecision: Record<string, any> | null = null;
let adaptiveBusy = false;
let fastPollBusy = false;
let fastPollTimer: number | null = null;

const userExpandedAgy = new Set<string>();
const userCollapsedAgy = new Set<string>();
const expandedOlderSubagents = new Set<string>();

let threadsList: ThreadSummary[] = [];
let agyLanes: AgyLaneSummary[] = [];
let selectedSource = "mcp";
let selectedThreadId = "";
let selectedDetail: ThreadDetail | null = null;
let consolidatedOutputs: OutputEntry[] = [];

// Host Capabilities & Live Stream-to-AGY State
let canSendMessage = false;
let canUpdateContext = false;
let autoStreamMode: AutoStreamMode = "off";
let seededJobBaseline = false;
const prevJobStatuses = new Map<string, string>();
const autoStreamedJobIds = new Set<string>();
const streamPayloadStore = new Map<string, StreamPayload>();
let streamSeq = 0;

// Legacy fallback (-32601) state
let legacyMode = false;
let legacyBannerDismissed = false;
interface FallbackThread {
  id: string;
  title: string;
  model: string;
  role: string;
  backend: string;
  status: string;
  mtime: number;
  messages: ThreadMessage[];
}
const fallbackThreads: FallbackThread[] = [];

// Composer state
let composerText = "";
let composerMode: "reply" | "spawn_child" | "new_chat" = "new_chat";
let compExecMode: "auto" | "orchestrate" | "single" | "midthink" = "orchestrate";
let compModel = "flash-next";
let compEffort = "medium";
let compBackend = "pi";
let compRole = "orchestrator";
let compSubModel = "qwen4";
let compSubEffort = "high";
let compSubBackend = "pi";
let compMaxChildren = 16;
let compVerify = true;
let compCwd = ".";
let caBaseUrl = "http://127.0.0.1:8014/v1";
let caModel = "qwen4-35b-a3b";
let caProtocol: "openai" | "anthropic" = "openai";
let caAuthMode: "local_lan_no_auth" | "api_key_env" | "orchee_secret_name" = "local_lan_no_auth";
let caAuthRef = "";
let isSending = false;

// Gestalt state
let gestaltSnapshot: GestaltSnapshot | null = null;
let gestaltLaneId = "";
let gestaltClusterDraft = "";
let gestaltLaneDraft = "";
let gestaltLoading = false;
let gestaltSavingScope = "";
let gestaltError = "";

// Swarm modal state
let swarmModalOpen = false;
let swarmLaunchMode: "orchestrate" | "midthink" | "fanout" = "orchestrate";
let swarmObjectiveText = "";
let swarmTasksText =
  "Audit code quality, error handling, and security edge cases.\nCheck test coverage and identify missing unit/integration tests.\nReview performance bottlenecks and concurrency safety.";
let swarmOrchModel = "auto";
let swarmOrchEffort = "auto";
let swarmOrchBackend = "pi";
let swarmModel = "auto";
let swarmEffort = "auto";
let swarmBackend = "pi";
let swarmSubBackend = "auto";
let swarmRole = "reviewer";
let swarmConcurrency = 4;
let swarmMaxChildren = 16;
let swarmMaxWaves = 6;
let swarmCwd = ".";
let swarmVerify = false;
let swarmAttachCurrentParent = true;
let isSpawningSwarm = false;

// Fleet state
let currentSnapshot: ModelsSnapshot | null = null;
let currentRoute: CascadeRouteResult | null = null;
let routePromptText = "";
let subagentJobs: SubagentJobRow[] = [];
let isRefreshing = false;
let isRouting = false;
let lastError = "";
let toastMsg = "";
let toastTimer: number | null = null;

// Scroll & collapse tracking
const expandedCollapseIds = new Set<string>();
let stickToBottom = true;
let showNewOutputPill = false;
let lastRenderedStreamKey = "";
let lastMessageCount = 0;

// Poll control
let pollBusy = false;
let pollTimer: number | null = null;

const app = new App(
  { name: "Local LLM Swarm", version: "2.1.0" },
  {},
  { autoResize: false }
);

function showToast(msg: string): void {
  toastMsg = msg;
  const el = document.getElementById("toast-host");
  if (el) {
    el.innerHTML = `<div class="toast">${esc(msg)}</div>`;
  }
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    toastMsg = "";
    const tEl = document.getElementById("toast-host");
    if (tEl) tEl.innerHTML = "";
  }, 2600);
}

async function callToolBounded(name: string, args: Record<string, unknown>): Promise<any> {
  if (inFlightCount >= MAX_IN_FLIGHT) {
    throw new Error("Busy: max 4 concurrent MCP tool calls reached");
  }
  inFlightCount += 1;
  try {
    return await app.callServerTool({ name, arguments: args });
  } finally {
    inFlightCount = Math.max(0, inFlightCount - 1);
  }
}

function isMethodNotFoundErr(err: unknown): boolean {
  const s = err instanceof Error ? err.message : String(err);
  return /-32601|method not found|unknown tool|not found/i.test(s);
}

function isLinkedToChat(): boolean {
  return canSendMessage || canUpdateContext;
}

function registerStreamPayload(payload: StreamPayload): string {
  const id = `sp-${++streamSeq}`;
  streamPayloadStore.set(id, payload);
  return id;
}

function resolveDefaultAgyTargetLane(explicit?: string | null): string {
  if (explicit && explicit !== "standalone") return explicit;
  if (selectedSource === "agy" && selectedThreadId) {
    return selectedDetail?.thread?.agy_lane_id || selectedThreadId;
  }
  const curTh = selectedDetail?.thread || threadsList.find((t) => t.id === selectedThreadId);
  if (curTh?.agy_lane_id && curTh.agy_lane_id !== "standalone") {
    return curTh.agy_lane_id;
  }
  const activeLane = agyLanes.find((a) => isRunningStatus(a.status)) || agyLanes[0];
  return activeLane?.id || "";
}

function formatStreamMarkdown(p: StreamPayload): string {
  const header = `**[Local Swarm · ${p.source}${p.model ? ` · ${p.model}` : ""}] ${p.title}**${p.thread_id ? ` (\`${p.thread_id}\`)` : ""}`;
  return `${header}\n\n${p.content.slice(0, 3200)}`;
}

async function sendPayloadToChat(p: StreamPayload): Promise<void> {
  if (!canSendMessage) {
    showToast("Host does not support sendMessage (open in Side Pane)");
    return;
  }
  try {
    const res = await app.sendMessage({
      role: "user",
      content: [{ type: "text", text: formatStreamMarkdown(p) }],
    });
    if (res?.isError) {
      showToast("Host rejected sendMessage");
    } else {
      showToast(`Sent to AGY chat: ${p.title.slice(0, 32)}`);
    }
  } catch (err) {
    showToast(`Send failed: ${err instanceof Error ? err.message : String(err)}`);
  }
}

async function attachPayloadToContext(p: StreamPayload): Promise<void> {
  if (!canUpdateContext) {
    showToast("Host does not support updateModelContext");
    return;
  }
  try {
    await app.updateModelContext({
      content: [{ type: "text", text: formatStreamMarkdown(p) }],
    });
    showToast(`Attached to AGY context: ${p.title.slice(0, 32)}`);
  } catch (err) {
    showToast(`Attach failed: ${err instanceof Error ? err.message : String(err)}`);
  }
}

async function streamPayloadToAgyLane(p: StreamPayload): Promise<void> {
  const target = resolveDefaultAgyTargetLane(p.target_conv_id);
  if (!target) {
    showToast("No target AGY lane selected/available");
    return;
  }
  try {
    const res = await callToolBounded("local_swarm_stream_to_agy", {
      target_conv_id: target,
      title: p.title,
      content: p.content,
      source: p.source,
      thread_id: p.thread_id,
      model: p.model,
    });
    const sc = res?.structuredContent as Record<string, any> | undefined;
    if (sc?.ok) {
      showToast(`Streamed to AGY ${target.slice(0, 8)} (sha16=${sc.sha16 || "ok"})`);
    } else {
      showToast(`Stream failed: ${sc?.error || "error"}`);
    }
  } catch (err) {
    showToast(`Stream error: ${err instanceof Error ? err.message : String(err)}`);
  }
}

function renderCardStreamActions(p: StreamPayload): string {
  const spId = registerStreamPayload(p);
  if (isLinkedToChat()) {
    return `
      <div class="card-actions-row">
        ${canSendMessage ? `<button type="button" class="btn btn-sm btn-primary" data-stream-action="send" data-sp-id="${spId}">→ Send to Chat</button>` : ""}
        ${canUpdateContext ? `<button type="button" class="btn btn-sm" data-stream-action="attach" data-sp-id="${spId}">+ Attach</button>` : ""}
        <button type="button" class="btn btn-sm" data-stream-action="copy" data-sp-id="${spId}">📋 Copy</button>
      </div>`;
  }
  return `
    <div class="card-actions-row">
      <button type="button" class="btn btn-sm btn-primary" data-stream-action="lane" data-sp-id="${spId}">→ Stream to AGY Lane</button>
      <button type="button" class="btn btn-sm" data-stream-action="copy" data-sp-id="${spId}">📋 Copy</button>
    </div>`;
}

// ---------------------------------------------------------------------------
// Data Fetchers
// ---------------------------------------------------------------------------
async function loadThreads(silent = true): Promise<void> {
  if (legacyMode) {
    threadsLoaded = true;
    return;
  }
  try {
    const res = await callToolBounded("local_swarm_threads", {
      source: "all",
      limit: 160,
      include_tests: showSmokeTests,
    });
    const sc = res?.structuredContent as Record<string, any> | undefined;
    if (sc && Array.isArray(sc.threads)) {
      threadsList = sc.threads as ThreadSummary[];
      agyLanes = (sc.agy_lanes as AgyLaneSummary[]) || [];
      lastError = "";
    }
  } catch (err) {
    if (isMethodNotFoundErr(err)) {
      legacyMode = true;
      renderAll();
      return;
    }
    if (!silent) {
      lastError = `Failed to load threads: ${err instanceof Error ? err.message : String(err)}`;
    }
  } finally {
    threadsLoaded = true;
  }
}

async function loadAllLanesRollup(silent = true): Promise<void> {
  if (legacyMode) return;
  if (!silent) allLanesLoading = true;
  try {
    const res = await callToolBounded("local_swarm_lanes_rollup", { limit: 28, source: "all" });
    const sc = res?.structuredContent as AllLanesRollupResponse | undefined;
    if (sc && Array.isArray(sc.lanes)) {
      allLanesRollup = sc;
      return;
    }
  } catch (err) {
    // Graceful fallback if connected to an older MCP server without local_swarm_lanes_rollup
    if (!isMethodNotFoundErr(err) && !silent) {
      lastError = `Failed to load lanes roll-up: ${err instanceof Error ? err.message : String(err)}`;
    }
  } finally {
    allLanesLoading = false;
  }
  // Synthesize lightweight fallback roll-up from already-loaded agyLanes + threadsList
  if (!allLanesRollup && agyLanes.length > 0) {
    const lanes: AllLaneRollupEntry[] = agyLanes.map((al) => {
      const subs: LaneRollupAgent[] = (al.agy_subagents || []).map((s) => ({
        id: s.id,
        source: "agy",
        kind: "agy_subagent",
        depth: 1,
        role: s.role || s.title || s.id.slice(0, 8),
        title: s.title || s.role || s.id.slice(0, 8),
        model: s.model || "",
        status: s.active ? "active" : "idle",
        status_bucket: s.active ? "active" : "done",
        latest_headline: s.state || "",
        mtime: s.mtime || 0,
      }));
      const lws: LaneRollupAgent[] = threadsList
        .filter((t) => t.source !== "agy" && t.agy_lane_id === al.id)
        .map((t) => ({
          id: t.id,
          source: t.source,
          kind: "local_worker",
          depth: 1,
          role: t.role || t.source,
          title: t.title || t.id,
          model: t.model_alias || t.model || "",
          status: t.status,
          status_bucket: isRunningStatus(t.status) ? "active" : t.status === "error" || t.status === "timeout" ? "error" : "done",
          tok_s: t.tok_s ?? null,
          latest_headline: t.prompt_preview || "",
          mtime: t.mtime || 0,
        }));
      const allA = [...subs, ...lws];
      return {
        lane_id: al.id,
        source: "agy",
        title: al.title || al.id.slice(0, 8),
        status: al.status || "idle",
        coord_active: isRunningStatus(al.status),
        model: al.model || "agy-app",
        coord_headline: "",
        mtime: al.mtime || 0,
        counts: {
          total_agents: 1 + allA.length,
          active: allA.filter((a) => a.status_bucket === "active").length,
          done: allA.filter((a) => a.status_bucket === "done").length,
          error: allA.filter((a) => a.status_bucket === "error").length,
          agy_subs: subs.length,
          local_workers: lws.length,
          board_posts: al.swarm_board_count || 0,
          tok_s: 0,
        },
        active_agents: allA.filter((a) => a.status_bucket === "active"),
        error_agents: allA.filter((a) => a.status_bucket === "error"),
        recent_agents: allA.filter((a) => a.status_bucket !== "active").slice(0, 5),
      };
    });
    allLanesRollup = {
      ok: true,
      lane_count: lanes.length,
      total_agents: lanes.reduce((acc, l) => acc + l.counts.total_agents, 0),
      total_active: lanes.reduce((acc, l) => acc + l.counts.active + (l.coord_active ? 1 : 0), 0),
      total_local_tok_s: 0,
      lanes,
    };
  }
}

async function loadConsolidatedOutputs(silent = true): Promise<void> {
  if (legacyMode) return;
  try {
    const res = await callToolBounded("local_swarm_outputs", {
      lane: "all",
      limit: 100,
    });
    const sc = res?.structuredContent as Record<string, any> | undefined;
    if (sc && Array.isArray(sc.outputs)) {
      const next = sc.outputs as OutputEntry[];
      if (!stickToBottom && next.length > consolidatedOutputs.length) {
        showNewOutputPill = true;
      }
      consolidatedOutputs = next;
    }
  } catch (err) {
    if (isMethodNotFoundErr(err)) {
      legacyMode = true;
      renderAll();
      return;
    }
    if (!silent) {
      lastError = `Failed to load outputs: ${err instanceof Error ? err.message : String(err)}`;
    }
  }
}

async function loadThreadDetail(source: string, threadId: string, silent = true): Promise<void> {
  if (legacyMode) return;
  if (!source || !threadId) return;
  try {
    const res = await callToolBounded("local_swarm_thread_detail", {
      source,
      thread_id: threadId,
      limit: 200,
    });
    const sc = res?.structuredContent as ThreadDetail | undefined;
    if (selectedThreadId !== threadId) return;
    if (sc && sc.ok) {
      const prevLen = selectedDetail?.id === threadId ? (selectedDetail.messages?.length || 0) : 0;
      const nextLen = sc.messages?.length || 0;
      if (selectedDetail?.id === threadId && !stickToBottom && nextLen > prevLen) {
        showNewOutputPill = true;
      }
      selectedDetail = sc;
      lastError = "";
    } else if (!silent && sc?.error) {
      lastError = sc.error;
    }
  } catch (err) {
    if (isMethodNotFoundErr(err)) {
      legacyMode = true;
      renderAll();
      return;
    }
    if (!silent) {
      lastError = `Failed to load thread: ${err instanceof Error ? err.message : String(err)}`;
    }
  }
}

async function refreshModels(silent = true): Promise<void> {
  if (isRefreshing && !silent) return;
  isRefreshing = true;
  if (!silent) renderFleetSection();
  try {
    const res = await callToolBounded("local_models", { include_workers: true, timeout_s: 1.2 });
    if (res?.structuredContent) {
      currentSnapshot = res.structuredContent as ModelsSnapshot;
      lastError = "";
    }
  } catch (err) {
    if (!silent) {
      lastError = `Probe failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  } finally {
    isRefreshing = false;
    updateFleetPill();
    if (activeView === "fleet") renderFleetSection();
  }
}

async function refreshSubagentJobs(checkAutoStream = false): Promise<void> {
  try {
    const res = await callToolBounded("local_subagent_status", { include_finished: true, limit: 35 });
    const sc = res?.structuredContent as Record<string, any> | undefined;
    if (sc && Array.isArray(sc.jobs)) {
      const jobs = sc.jobs as SubagentJobRow[];
      subagentJobs = jobs;

      if (!seededJobBaseline) {
        for (const j of jobs) {
          prevJobStatuses.set(j.job_id, j.status);
          if (j.status === "done" || j.status === "turn_cap") {
            autoStreamedJobIds.add(j.job_id);
          }
        }
        seededJobBaseline = true;
      } else if (checkAutoStream && isLinkedToChat() && autoStreamMode !== "off") {
        for (const j of jobs) {
          const prev = prevJobStatuses.get(j.job_id);
          prevJobStatuses.set(j.job_id, j.status);
          const transitionedToDone =
            (j.status === "done" || j.status === "turn_cap") &&
            (!prev || isRunningStatus(prev)) &&
            !autoStreamedJobIds.has(j.job_id);
          if (transitionedToDone) {
            autoStreamedJobIds.add(j.job_id);
            void autoStreamCompletedJob(j.job_id);
          }
        }
      } else {
        for (const j of jobs) {
          prevJobStatuses.set(j.job_id, j.status);
        }
      }
      if (activeView === "fleet") renderFleetSection();
    }
  } catch {
    // Ignore if legacy mode
  }
}

async function autoStreamCompletedJob(jobId: string): Promise<void> {
  try {
    const r = await callToolBounded("local_subagent_result", { job_id: jobId });
    const sc = r?.structuredContent as Record<string, any> | undefined;
    if (!sc || !sc.answer) return;
    const payload: StreamPayload = {
      title: `${sc.role || "worker"} (${sc.backend || "pi"})`,
      content: String(sc.answer).slice(0, 3200),
      source: `mcp·${sc.backend || "pi"}`,
      thread_id: jobId,
      model: String(sc.model_id || sc.model || ""),
      target_conv_id: String(sc.agy_lane || sc.parent_conv_id || "") || undefined,
    };
    if (autoStreamMode === "send" && canSendMessage) {
      await sendPayloadToChat(payload);
    } else if (autoStreamMode === "attach" && canUpdateContext) {
      await attachPayloadToContext(payload);
    }
  } catch {
    // Best-effort auto-stream
  }
}

async function testCascadeRoute(): Promise<void> {
  if (isRouting) return;
  const text = routePromptText.trim();
  if (!text) return;
  isRouting = true;
  renderFleetSection();
  try {
    const res = await callToolBounded("local_cascade_route", { prompt: text });
    if (res?.structuredContent) {
      currentRoute = res.structuredContent as CascadeRouteResult;
    }
  } catch (err) {
    lastError = `Cascade route failed: ${err instanceof Error ? err.message : String(err)}`;
  } finally {
    isRouting = false;
    renderFleetSection();
  }
}

function isComposerOrchestrating(): boolean {
  return compExecMode === "orchestrate" || (compExecMode === "auto" && (compRole === "orchestrator" || compRole === "coordinator"));
}

function topologyForBackend(preset: TopologyPreset = topologyPreset): string {
  if (preset === "cooperative" || preset === "master-router") return "cooperative_dual";
  if (preset === "hybrid-external") return "hybrid_external";
  if (preset === "qwen4-first") return "qwen4_primary";
  return "multi_card_spread";
}

function getActiveLane8(): string {
  const lane = hostConvId || resolveCurrentAgyLaneId();
  return (lane || "default").slice(0, 8);
}

async function refreshAdaptiveRouting(taskOverride?: string): Promise<void> {
  if (legacyMode || adaptiveBusy) return;
  adaptiveBusy = true;
  try {
    const lane = getActiveLane8();
    const task = (taskOverride ?? (composerText.trim() || selectedDetail?.thread?.title || "Execute task cleanly")).slice(0, 800);
    const [stRes, decRes] = await Promise.all([
      callToolBounded("local_swarm_adaptive_routing", { action: "status", lane }).catch(() => null),
      callToolBounded("local_swarm_adaptive_routing", {
        action: "decide",
        lane,
        parent_mode: "neon",
        task,
      }).catch(() => null),
    ]);
    if (stRes?.structuredContent && stRes.structuredContent.ok !== false) {
      adaptiveStatus = stRes.structuredContent;
    }
    if (decRes?.structuredContent && decRes.structuredContent.ok !== false) {
      adaptiveDecision = decRes.structuredContent;
    }
    renderComposerControls();
  } catch {
    /* fail-open */
  } finally {
    adaptiveBusy = false;
  }
}

async function applyAdaptivePreset(preset: string): Promise<void> {
  if (legacyMode) return;
  try {
    const lane = getActiveLane8();
    const res = await callToolBounded("local_swarm_adaptive_routing", {
      action: preset === "reset" ? "reset" : "preset",
      lane,
      preset: preset === "reset" ? "" : preset,
    });
    const sc = res?.structuredContent;
    if (sc && sc.ok !== false) {
      showToast(`Behavior policy updated: ${sc.preset || preset}`);
      await refreshAdaptiveRouting();
    } else if (sc?.error) {
      showToast(`Behavior update notice: ${String(sc.error).slice(0, 90)}`);
    }
  } catch {
    /* ignore */
  }
}

function startMasterFleetRouter(): void {
  rightSelection = "new_chat";
  activeView = "workspace";
  selectedSource = "";
  selectedThreadId = "";
  selectedDetail = null;
  composerMode = "new_chat";
  applyTopologyPreset("master-router", true);
  composerText =
    "Act as Master Fleet Router: run parallel cross-lane reviews across active AGY lanes using agy-conv-bridge + fleet-autodrive + gpusched, summarize verified gaps, and dispatch prioritized fixes via Orchee / local-to-agy-push without touching protected chats or running GPU trainers.";
  stickToBottom = true;
  renderWorkspaceParts();
  const ta = document.getElementById("composer-ta") as HTMLTextAreaElement | null;
  if (ta) {
    ta.value = composerText;
    ta.focus();
  }
  void refreshAdaptiveRouting(composerText);
}

function applyTopologyPreset(preset: TopologyPreset, syncModal = true): void {
  topologyPreset = preset;
  if (preset === "cooperative") {
    compModel = "qwen4";
    compEffort = "high";
    compRole = "orchestrator";
    compExecMode = "orchestrate";
    compSubModel = "auto";
    compSubEffort = "auto";
    compSubBackend = "pi";
    compVerify = true;
    if (syncModal) {
      swarmOrchModel = "qwen4";
      swarmOrchEffort = "high";
      swarmModel = "auto";
      swarmEffort = "auto";
      swarmSubBackend = "pi";
      swarmRole = "implementer";
      swarmVerify = true;
    }
    showToast("Strategy: Dual-GPU Balanced (Q4 High Orch + Multi-Card Workers + Verify)");
  } else if (preset === "adaptive-optimal") {
    compModel = String(adaptiveDecision?.plan?.model || "auto");
    compEffort = String(adaptiveDecision?.plan?.effort || "auto");
    compRole = String(adaptiveDecision?.plan?.role || "orchestrator");
    compExecMode = adaptiveDecision?.plan?.subcmd === "midthink" ? "midthink" : "orchestrate";
    compSubModel = "qwen4";
    compSubEffort = "high";
    compSubBackend = "pi";
    compVerify = true;
    void applyAdaptivePreset("optimal_adaptive");
    showToast("Strategy: Adaptive Optimal (fleet-route empirical priors)");
  } else if (preset === "midthink") {
    compModel = "flash-next";
    compEffort = "medium";
    compRole = "orchestrator";
    compExecMode = "midthink";
    compSubModel = "qwen4";
    compSubEffort = "high";
    compSubBackend = "pi";
    compVerify = true;
    void applyAdaptivePreset("interleaved_midthink");
    showToast("Strategy: Interleaved Mid-Think (FN <-> Q4 + Python/Bash Oracles)");
  } else if (preset === "hyperthink") {
    compModel = "flash-next";
    compEffort = "xhigh";
    compRole = "orchestrator";
    compExecMode = "midthink";
    compSubModel = "qwen4";
    compSubEffort = "xhigh";
    compSubBackend = "pi";
    compVerify = true;
    void applyAdaptivePreset("hyperthink_rigorous");
    showToast("Strategy: Hyper-Think v2 (K-Branch + Cross-Card Critic)");
  } else if (preset === "single-worker") {
    compModel = "qwen4";
    compEffort = "high";
    compRole = "implementer";
    compExecMode = "single";
    compSubModel = "auto";
    compSubEffort = "auto";
    compSubBackend = "auto";
    compVerify = true;
    showToast("Strategy: Single Local Worker (No subagent fan-out)");
  } else if (preset === "master-router") {
    compModel = "flash-next";
    compEffort = "medium";
    compRole = "orchestrator";
    compExecMode = "orchestrate";
    compSubModel = "qwen4";
    compSubEffort = "high";
    compSubBackend = "pi";
    compVerify = true;
    showToast("Strategy: Master Fleet Router (Parallel Lane Audit + Dispatch)");
  } else if (preset === "qwen4-orch-fn-subs") {
    compModel = "qwen4";
    compEffort = "high";
    compRole = "orchestrator";
    compExecMode = "orchestrate";
    compSubModel = "flash-next";
    compSubEffort = "medium";
    compSubBackend = "pi";
    if (syncModal) {
      swarmOrchModel = "qwen4";
      swarmOrchEffort = "high";
      swarmModel = "flash-next";
      swarmEffort = "medium";
      swarmSubBackend = "pi";
      swarmRole = "explorer";
    }
    showToast("Topology: Qwen4 High Orch → FN 2M Subs");
  } else if (preset === "qwen4-first") {
    compModel = "qwen4";
    compEffort = "high";
    compRole = "orchestrator";
    compExecMode = "orchestrate";
    compSubModel = "qwen4";
    compSubEffort = "high";
    compSubBackend = "pi";
    if (syncModal) {
      swarmOrchModel = "qwen4";
      swarmOrchEffort = "high";
      swarmModel = "qwen4";
      swarmEffort = "high";
      swarmSubBackend = "pi";
    }
    showToast("Strategy: Fast Parallel Qwen4 (32 Slots)");
  } else if (preset === "hybrid-external") {
    compModel = "auto";
    compEffort = "high";
    compRole = "orchestrator";
    compExecMode = "orchestrate";
    compSubModel = "qwen4";
    compSubEffort = "high";
    compSubBackend = "pi";
    if (syncModal) {
      swarmOrchModel = "auto";
      swarmOrchEffort = "high";
      swarmModel = "qwen4";
      swarmEffort = "high";
      swarmSubBackend = "pi";
    }
    showToast("Strategy: Hybrid External (Codex/Grok + Local Subs)");
  } else if (preset === "multi-card") {
    compModel = "auto";
    compEffort = "auto";
    compRole = "orchestrator";
    compExecMode = "auto";
    compSubModel = "auto";
    compSubEffort = "auto";
    compSubBackend = "auto";
    if (syncModal) {
      swarmOrchModel = "auto";
      swarmOrchEffort = "auto";
      swarmModel = "auto";
      swarmEffort = "auto";
      swarmSubBackend = "auto";
    }
    showToast("Strategy: Multi-Card Spread (Auto-Balance Healthy GPUs)");
  }
}

function buildCustomApiSpec(): Record<string, unknown> | undefined {
  const baseUrl = caBaseUrl.trim();
  const modelId = caModel.trim();
  if (!baseUrl || !modelId) return undefined;
  const spec: Record<string, unknown> = {
    base_url: baseUrl,
    model: modelId,
    api_type: caProtocol,
  };
  const ref = caAuthRef.trim();
  if (caAuthMode === "api_key_env" && ref) {
    spec.api_key_env = ref;
  } else if (caAuthMode === "orchee_secret_name" && ref) {
    spec.orchee_secret_name = ref;
  }
  return spec;
}

function resolveCurrentAgyLaneId(): string {
  if (gestaltLaneId) return gestaltLaneId;
  if (selectedSource === "agy" && selectedThreadId) return selectedThreadId;
  const laneFromDetail = selectedDetail?.thread?.agy_lane_id;
  if (laneFromDetail && laneFromDetail !== "standalone") return laneFromDetail;
  if (agyLanes.length > 0) return agyLanes[0].id;
  return "";
}

async function refreshGestalt(silent = false): Promise<void> {
  const targetLane = resolveCurrentAgyLaneId();
  if (targetLane && !gestaltLaneId) gestaltLaneId = targetLane;
  if (!silent) {
    gestaltLoading = true;
    gestaltError = "";
    renderGestaltSection();
  }
  try {
    const res = await callToolBounded("local_swarm_gestalt", {
      lane_id: gestaltLaneId || "",
      query: composerText.trim() || selectedDetail?.thread?.title || "",
    });
    const sc = (res?.structuredContent || {}) as GestaltSnapshot;
    if (sc && sc.ok !== false) {
      gestaltSnapshot = sc;
      const clTa = document.getElementById("gestalt-cluster-ta") as HTMLTextAreaElement | null;
      const lnTa = document.getElementById("gestalt-lane-ta") as HTMLTextAreaElement | null;
      if (!clTa || document.activeElement !== clTa) {
        gestaltClusterDraft = String(sc.cluster_gestalt_md || "");
      }
      if (!lnTa || document.activeElement !== lnTa) {
        gestaltLaneDraft = String(sc.lane_gestalt_md || "");
      }
      gestaltError = "";
    } else if (!silent) {
      gestaltError = String(sc?.error || "Failed to load Gestalt snapshot");
    }
  } catch (err) {
    if (!silent) {
      gestaltError = `Gestalt load failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  } finally {
    gestaltLoading = false;
    if (activeView === "gestalt") renderGestaltSection();
  }
}

async function handleSaveGestalt(scope: "cluster" | "lane"): Promise<void> {
  const content = (scope === "cluster" ? gestaltClusterDraft : gestaltLaneDraft).trim();
  if (!content || gestaltSavingScope) return;
  if (scope === "lane" && !gestaltLaneId) {
    gestaltError = "Select an AGY lane before saving Lane Gestalt.";
    renderGestaltSection();
    return;
  }
  gestaltSavingScope = scope;
  gestaltError = "";
  renderGestaltSection();
  try {
    const res = await callToolBounded("local_swarm_gestalt_update", {
      scope,
      content,
      lane_id: scope === "lane" ? gestaltLaneId : "",
    });
    const sc = (res?.structuredContent || {}) as Record<string, any>;
    if (sc?.ok) {
      showToast(`Saved ${scope} Gestalt (${sc.chars || content.length} chars)`);
      await refreshGestalt(true);
    } else {
      gestaltError = String(sc?.error || "Failed to save Gestalt");
    }
  } catch (err) {
    gestaltError = `Save failed: ${err instanceof Error ? err.message : String(err)}`;
  } finally {
    gestaltSavingScope = "";
    renderGestaltSection();
  }
}

// ---------------------------------------------------------------------------
// Actions: Select, Send, Spawn Child, Spawn Swarm, Stop
// ---------------------------------------------------------------------------
function selectLanesRollup(): void {
  rightSelection = "lanes_rollup";
  activeView = "workspace";
  composerMode = "new_chat";
  stickToBottom = false;
  showNewOutputPill = false;
  lastRenderedStreamKey = "";
  renderWorkspaceParts();
  void loadAllLanesRollup(false).then(() => {
    renderRightHeader();
    renderRightStream(false);
  });
}

function selectConsolidated(): void {
  rightSelection = "consolidated";
  activeView = "workspace";
  composerMode = "new_chat";
  stickToBottom = true;
  showNewOutputPill = false;
  lastRenderedStreamKey = "";
  renderWorkspaceParts();
  void loadConsolidatedOutputs(false).then(() => renderRightStream(true));
}

function startNewLocalChat(): void {
  rightSelection = "new_chat";
  activeView = "workspace";
  selectedSource = "";
  selectedThreadId = "";
  selectedDetail = null;
  composerMode = "new_chat";
  stickToBottom = true;
  renderWorkspaceParts();
  const ta = document.getElementById("composer-ta") as HTMLTextAreaElement | null;
  if (ta) ta.focus();
}

function selectThread(source: string, threadId: string, initialMode?: DetailViewMode): void {
  rightSelection = "thread";
  activeView = "workspace";
  selectedSource = source;
  selectedThreadId = threadId;
  swarmRosterFilter = "all";
  laneStreamFilter = "all";
  laneStreamAgentFilter = "all";
  laneRosterShowAll = false;
  if (initialMode) {
    detailViewMode = initialMode;
  } else if (source === "agy") {
    const agyRow = agyLanes.find((a) => a.id === threadId);
    const hasSwarmKids =
      agyRow &&
      ((agyRow.agy_subagents_total || 0) > 0 || (agyRow.child_count || 0) > 0 || (agyRow.swarm_board_count || 0) > 0);
    detailViewMode = hasSwarmKids ? "lane_stream" : "unified";
  } else if (source === "claude" || source === "codex" || source === "gemini") {
    const hasKids = threadsList.some((t) => t.agy_lane_id === threadId || t.parent_conv_id === threadId);
    detailViewMode = hasKids ? "lane_stream" : "unified";
  } else if (source === "mcp") {
    const hasKids = threadsList.some((t) => t.parent_job_id === threadId);
    detailViewMode = hasKids ? "lane_stream" : "unified";
  } else {
    detailViewMode = "unified";
  }
  stickToBottom = detailViewMode !== "lane_stream";
  showNewOutputPill = false;
  lastRenderedStreamKey = "";
  if (typeof window !== "undefined" && window.innerWidth < 860) {
    sidebarCollapsed = true;
  }

  if (legacyMode) {
    composerMode = "reply";
    renderWorkspaceParts();
    return;
  }

  composerMode = source === "mcp" ? "reply" : "spawn_child";
  renderWorkspaceParts();
  void loadThreadDetail(source, threadId, false).then(() => {
    const th = selectedDetail?.thread;
    if (th?.cwd) compCwd = th.cwd;
    renderWorkspaceParts();
    if (detailViewMode === "lane_stream" && laneStreamNewestFirst) {
      const stream = document.getElementById("chat-stream");
      if (stream) stream.scrollTop = 0;
    } else {
      scrollStreamToBottom(false);
    }
  });
}

async function handleSendComposer(): Promise<void> {
  const text = composerText.trim();
  if (!text || isSending) return;
  isSending = true;
  lastError = "";
  const prevPrompt = text;
  composerText = "";
  const ta = document.getElementById("composer-ta") as HTMLTextAreaElement | null;
  if (ta) {
    ta.value = "";
    ta.style.height = "40px";
  }
  renderComposerControls();

  try {
    if (legacyMode) {
      await handleLegacySend(prevPrompt);
      return;
    }

    const activeThread = selectedDetail?.thread || threadsList.find((t) => t.id === selectedThreadId);
    const canReplyMcp =
      rightSelection === "thread" &&
      selectedSource === "mcp" &&
      composerMode === "reply" &&
      activeThread &&
      !isRunningStatus(activeThread.status);

    if (rightSelection === "thread" && selectedDetail) {
      selectedDetail.messages = [
        ...selectedDetail.messages,
        { role: "user", title: "You", text: prevPrompt, ts: new Date().toISOString(), mtime: Date.now() / 1000 },
      ];
      stickToBottom = true;
      renderRightStream(true);
    }

    if (canReplyMcp) {
      const res = await callToolBounded("local_subagent_send", {
        job_id: selectedThreadId,
        message: prevPrompt,
        timeout_s: 600,
      });
      const sc = res?.structuredContent as Record<string, any> | undefined;
      if (sc?.job_id) {
        selectedSource = "mcp";
        selectedThreadId = String(sc.job_id);
        rightSelection = "thread";
        composerMode = "reply";
        await loadThreads(true);
        await loadThreadDetail("mcp", selectedThreadId, true);
        renderWorkspaceParts();
        scrollStreamToBottom(true);
      }
    } else {
      const args: Record<string, unknown> = {
        task: prevPrompt,
        role: compRole,
        mode: compExecMode,
        model: compBackend === "custom-api" ? caModel.trim() || "custom-model" : compModel,
        effort: compEffort,
        backend: compBackend,
        subagent_model: compSubModel,
        subagent_effort: compSubEffort,
        subagent_backend: compSubBackend,
        max_children: Math.max(1, Math.min(32, Number(compMaxChildren) || 16)),
        verify: compVerify,
        topology: topologyForBackend(),
        include_gestalt: true,
        cwd: compCwd.trim() || ".",
        timeout_s: 600,
      };
      if (compBackend === "custom-api") {
        const ca = buildCustomApiSpec();
        if (!ca) {
          lastError = "custom-api backend requires Endpoint URL and Model ID.";
          isSending = false;
          renderWorkspaceParts();
          return;
        }
        args.custom_api = ca;
      }
      if (composerMode === "spawn_child" && selectedThreadId) {
        if (selectedSource === "agy") {
          args.parent_lane = activeThread?.agy_lane_id || selectedThreadId;
        } else {
          args.parent_job_id = selectedThreadId;
          if (activeThread?.agy_lane_id && activeThread.agy_lane_id !== "standalone") {
            args.parent_lane = activeThread.agy_lane_id;
          }
        }
      }

      const res = await callToolBounded("local_subagent_spawn", args);
      const sc = res?.structuredContent as Record<string, any> | undefined;
      if (sc?.job_id) {
        selectedSource = "mcp";
        selectedThreadId = String(sc.job_id);
        rightSelection = "thread";
        composerMode = "reply";
        await loadThreads(true);
        await loadThreadDetail("mcp", selectedThreadId, true);
        renderWorkspaceParts();
        scrollStreamToBottom(true);
      } else if (res?.isError) {
        lastError = String((sc && sc.error) || "Spawn failed");
      }
    }
  } catch (err) {
    if (isMethodNotFoundErr(err)) {
      legacyMode = true;
      await handleLegacySend(prevPrompt);
    } else {
      lastError = `Send failed: ${err instanceof Error ? err.message : String(err)}`;
      composerText = prevPrompt;
      if (ta) ta.value = prevPrompt;
    }
  } finally {
    isSending = false;
    renderWorkspaceParts();
  }
}

async function handleLegacySend(promptText: string): Promise<void> {
  let ft = fallbackThreads.find((x) => x.id === selectedThreadId);
  if (!ft || composerMode === "new_chat" || rightSelection !== "thread") {
    const id = `local-${Date.now().toString(36)}`;
    ft = {
      id,
      title: promptText.slice(0, 48),
      model: compModel,
      role: compRole,
      backend: compBackend === "omp" ? "pi" : compBackend,
      status: "running",
      mtime: Date.now() / 1000,
      messages: [],
    };
    fallbackThreads.unshift(ft);
    selectedSource = "mcp";
    selectedThreadId = id;
    rightSelection = "thread";
    composerMode = "reply";
  }
  ft.status = "running";
  ft.messages.push({ role: "user", title: "You", text: promptText, ts: new Date().toISOString() });
  stickToBottom = true;
  renderWorkspaceParts();

  try {
    const res = await callToolBounded("local_agent_run", {
      task: promptText,
      model: compModel,
      cwd: compCwd.trim() || ".",
      backend: compBackend === "agy-sdk" ? "agy-sdk" : "pi",
      timeout_s: 240,
    });
    const sc = (res?.structuredContent || {}) as Record<string, any>;
    ft.status = sc.status === "ERROR" ? "error" : "done";
    ft.mtime = Date.now() / 1000;
    ft.messages.push({
      role: "assistant",
      title: `Assistant`,
      agent_label: `${compRole} · ${compBackend}`,
      model: String((sc.routing as any)?.resolved_alias || compModel),
      text: String(sc.answer || sc.error || "(no response)"),
      ts: new Date().toISOString(),
    });
  } catch (err) {
    ft.status = "error";
    ft.messages.push({
      role: "system",
      system_kind: "error",
      title: "Error",
      text: err instanceof Error ? err.message : String(err),
      ts: new Date().toISOString(),
      is_error: true,
    });
  }
  renderWorkspaceParts();
}

async function handleStopThread(jobId: string): Promise<void> {
  if (!jobId) return;
  try {
    await callToolBounded("local_subagent_cancel", { job_id: jobId });
    showToast(`Cancelled ${jobId}`);
    await loadThreads(true);
    if (selectedThreadId === jobId) {
      await loadThreadDetail("mcp", jobId, true);
    }
    if (activeView === "fleet") {
      await refreshSubagentJobs(false);
    }
    renderWorkspaceParts();
  } catch (err) {
    lastError = `Cancel failed: ${err instanceof Error ? err.message : String(err)}`;
    renderErrorBanner();
  }
}

async function handleSpawnSwarmSubmit(): Promise<void> {
  if (isSpawningSwarm) return;
  if (swarmLaunchMode === "midthink") {
    const obj = swarmObjectiveText.trim() || composerText.trim();
    if (!obj) {
      lastError = "Enter a task/objective for Mid-Think Fork.";
      renderErrorBanner();
      return;
    }
    isSpawningSwarm = true;
    renderSwarmModal();
    try {
      const args: Record<string, unknown> = {
        task: obj,
        model: swarmOrchModel === "auto" ? "flash-next" : swarmOrchModel,
        effort: swarmOrchEffort === "auto" ? "low" : swarmOrchEffort,
        cross_model: swarmModel || "auto",
        max_rounds: 5,
        allow_python: true,
        cwd: swarmCwd.trim() || ".",
        wait: false,
        timeout_s: 600,
      };
      if (swarmAttachCurrentParent && selectedThreadId && selectedSource === "agy") {
        args.parent_lane = selectedDetail?.thread?.agy_lane_id || selectedThreadId;
      }
      const res = await callToolBounded("local_swarm_midthink", args);
      const sc = (res?.structuredContent || {}) as Record<string, any>;
      if (res?.isError || !sc?.job_id) {
        lastError = String(sc?.error || "Mid-Think Fork launch failed");
        renderErrorBanner();
      } else {
        swarmModalOpen = false;
        showToast(`Mid-Think Fork ${sc.job_id} (${sc.model || args.model})`);
        await loadThreads(true);
        selectThread("mcp", String(sc.job_id));
      }
    } catch (err) {
      lastError = `Mid-Think failed: ${err instanceof Error ? err.message : String(err)}`;
      renderErrorBanner();
    } finally {
      isSpawningSwarm = false;
      renderSwarmModal();
    }
    return;
  }
  if (swarmLaunchMode === "orchestrate") {
    const obj = swarmObjectiveText.trim() || composerText.trim();
    if (!obj) {
      lastError = "Enter an objective for the Orchestrator + Subagents swarm.";
      renderErrorBanner();
      return;
    }
    isSpawningSwarm = true;
    renderSwarmModal();
    try {
      const args: Record<string, unknown> = {
        objective: obj,
        cwd: swarmCwd.trim() || ".",
        topology: topologyForBackend(),
        model: swarmOrchBackend === "custom-api" ? caModel.trim() || "custom-model" : swarmOrchModel,
        effort: swarmOrchEffort,
        backend: swarmOrchBackend,
        subagent_model: swarmSubBackend === "custom-api" ? caModel.trim() || "custom-model" : swarmModel,
        subagent_effort: swarmEffort,
        subagent_backend: swarmSubBackend,
        max_children: Math.max(1, Math.min(32, Number(swarmMaxChildren) || 16)),
        max_waves: Math.max(1, Math.min(12, Number(swarmMaxWaves) || 6)),
        verify: swarmVerify,
        wait: false,
        include_gestalt: true,
        timeout_s: 900,
      };
      if (swarmAttachCurrentParent && selectedThreadId && selectedSource === "agy") {
        args.parent_lane = selectedDetail?.thread?.agy_lane_id || selectedThreadId;
      }
      const res = await callToolBounded("local_swarm_orchestrate", args);
      const sc = (res?.structuredContent || {}) as Record<string, any>;
      if (res?.isError || !sc?.job_id) {
        lastError = String(sc?.error || "Orchestrator launch failed");
        renderErrorBanner();
      } else {
        swarmModalOpen = false;
        showToast(`Orchestrator ${sc.job_id} (${sc.model || swarmOrchModel} → subs ${sc.subagent_model || swarmModel})`);
        await loadThreads(true);
        selectThread("mcp", String(sc.job_id));
      }
    } catch (err) {
      lastError = `Orchestrate failed: ${err instanceof Error ? err.message : String(err)}`;
      renderErrorBanner();
    } finally {
      isSpawningSwarm = false;
      renderSwarmModal();
    }
    return;
  }

  const lines = swarmTasksText
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 32);
  if (lines.length === 0) return;
  isSpawningSwarm = true;
  renderSwarmModal();

  try {
    if (legacyMode) {
      const res = await callToolBounded("local_agent_fanout", {
        tasks: lines.map((t, i) => ({ id: `w${i + 1}`, task: t, cwd: swarmCwd || "." })),
        model: swarmModel,
        max_parallel: Math.min(6, Math.max(1, swarmConcurrency)),
        timeout_s: 300,
      });
      const sc = (res?.structuredContent || {}) as Record<string, any>;
      const id = `swarm-${Date.now().toString(36)}`;
      fallbackThreads.unshift({
        id,
        title: `Swarm (${lines.length} workers)`,
        model: swarmModel,
        role: swarmRole,
        backend: swarmBackend,
        status: "done",
        mtime: Date.now() / 1000,
        messages: [
          { role: "user", title: "Swarm Prompt", text: lines.join("\n") },
          {
            role: "assistant",
            title: "Swarm Summary",
            agent_label: `${swarmRole} · ${swarmBackend}`,
            model: swarmModel,
            text: String(sc.markdown_table || JSON.stringify(sc.summary || {}, null, 2)),
          },
        ],
      });
      swarmModalOpen = false;
      selectedSource = "mcp";
      selectedThreadId = id;
      rightSelection = "thread";
      renderAll();
      return;
    }

    const args: Record<string, unknown> = {
      tasks: lines.map((t) => ({
        task: t,
        role: swarmRole,
        model: swarmBackend === "custom-api" ? caModel.trim() || "custom-model" : swarmModel,
        effort: swarmEffort,
        backend: swarmBackend,
        cwd: swarmCwd.trim() || ".",
      })),
      concurrency: Math.max(1, Math.min(24, Number(swarmConcurrency) || 4)),
      default_model: swarmBackend === "custom-api" ? caModel.trim() || "custom-model" : swarmModel,
      default_effort: swarmEffort,
      default_backend: swarmBackend,
      topology: topologyForBackend(),
      include_gestalt: true,
      verify: swarmVerify,
      wait: false,
      timeout_s: 600,
    };
    if (swarmBackend === "custom-api") {
      const ca = buildCustomApiSpec();
      if (ca) args.custom_api = ca;
    }
    if (swarmAttachCurrentParent && selectedThreadId) {
      if (selectedSource === "agy") {
        args.parent_lane = selectedDetail?.thread?.agy_lane_id || selectedThreadId;
      } else {
        args.parent_job_id = selectedThreadId;
      }
    }

    const res = await callToolBounded("local_subagent_fanout", args);
    const sc = (res?.structuredContent || {}) as Record<string, any>;
    swarmModalOpen = false;
    showToast(`Spawned swarm ${sc.batch_id || ""} (${(sc.job_ids || []).length} workers)`);
    await loadThreads(true);
    const firstJid = Array.isArray(sc.job_ids) && sc.job_ids[0] ? String(sc.job_ids[0]) : "";
    if (firstJid) {
      selectThread("mcp", firstJid);
    } else {
      renderWorkspaceParts();
    }
  } catch (err) {
    lastError = `Swarm spawn failed: ${err instanceof Error ? err.message : String(err)}`;
  } finally {
    isSpawningSwarm = false;
    renderAll();
  }
}

// ---------------------------------------------------------------------------
// Background Polling (Serialized)
// ---------------------------------------------------------------------------
async function runPollTick(): Promise<void> {
  if (pollBusy || inFlightCount >= MAX_IN_FLIGHT - 1) return;
  pollBusy = true;
  try {
    if (activeView === "fleet") {
      await refreshModels(true);
      await refreshSubagentJobs(true);
    } else if (activeView === "gestalt") {
      await refreshGestalt(true);
    } else {
      await loadThreads(true);
      if (isLinkedToChat() && autoStreamMode !== "off") {
        await refreshSubagentJobs(true);
      }
      if (rightSelection === "lanes_rollup") {
        await loadAllLanesRollup(true);
        renderRightHeader();
        renderRightStream(false);
      } else if (rightSelection === "consolidated") {
        await loadConsolidatedOutputs(true);
        renderRightStream(false);
      } else if (rightSelection === "thread" && selectedSource && selectedThreadId && !legacyMode) {
        await loadThreadDetail(selectedSource, selectedThreadId, true);
        renderRightHeader();
        renderSubagentsBar();
        renderRightStream(false);
      }
      renderSidebarList();
      if (!currentSnapshot || Math.random() < 0.35) {
        await refreshModels(true);
      }
    }
  } finally {
    pollBusy = false;
  }
}

function schedulePolling(): void {
  if (pollTimer !== null) window.clearInterval(pollTimer);
  pollTimer = window.setInterval(() => {
    void runPollTick();
  }, 3000);
  if (fastPollTimer !== null) window.clearInterval(fastPollTimer);
  fastPollTimer = window.setInterval(() => {
    void runFastStreamTick();
  }, 600);
}

async function runFastStreamTick(): Promise<void> {
  if (fastPollBusy || pollBusy || inFlightCount >= 1) return;
  if (activeView !== "workspace" || rightSelection !== "thread" || legacyMode) return;
  if (!selectedSource || !selectedThreadId) return;
  const th = selectedDetail?.thread || threadsList.find((t) => t.id === selectedThreadId);
  const hasActiveWorkerStreams =
    (selectedDetail?.active_worker_streams || []).length > 0 ||
    (selectedDetail?.local_workers || []).some((w) => isRunningStatus(w.status));
  const hasStreamingSelf = Boolean(selectedDetail?.live_stream?.is_streaming);
  if (!isRunningStatus(th?.status) && !hasActiveWorkerStreams && !hasStreamingSelf) return;
  fastPollBusy = true;
  try {
    await loadThreadDetail(selectedSource, selectedThreadId, true);
    renderRightHeader();
    renderRightStream(false);
  } finally {
    fastPollBusy = false;
  }
}

// ---------------------------------------------------------------------------
// Unified Hierarchical Tree Sidebar Renderer
// ---------------------------------------------------------------------------
function renderLocalThreadBranch(
  t: ThreadSummary,
  childrenMap: Map<string, ThreadSummary[]>,
  depth: number,
  q: string
): string {
  const isSel = rightSelection === "thread" && selectedThreadId === t.id && selectedSource === t.source;
  const srcBadge = t.source === "mcp" && t.backend ? `mcp·${t.backend}` : t.source;
  const kids = (childrenMap.get(t.id) || []).filter((c) => {
    if (!q) return true;
    const hay = `${c.title || ""} ${c.id || ""} ${c.role || ""} ${c.model || ""} ${c.prompt_preview || ""}`.toLowerCase();
    return hay.includes(q);
  });
  const cls = depth > 1 ? "tree-branch-item is-l2" : "tree-branch-item";
  const selfHtml = `
    <button type="button" class="${cls} ${isSel ? "is-active" : ""}" data-thread-src="${esc(t.source)}" data-thread-id="${esc(t.id)}">
      <div class="tc-line1">
        <span class="dot ${dotClass(t.status)}"></span>
        <span class="tc-title" title="${esc(t.title)}">${esc(t.title)}</span>
        <span class="tc-age">${esc(fmtAge(t.mtime))}</span>
      </div>
      <div class="tc-line2">
        <span class="chip">${esc(srcBadge)}</span>
        <span class="chip">${esc(shortModelName(t.model_alias || t.model))}</span>
        ${t.effort ? `<span class="chip">${esc(t.effort)}</span>` : ""}
        ${typeof t.tok_s === "number" && t.tok_s > 0 ? `<span class="toks-badge">⚡ ${t.tok_s.toFixed(0)} t/s</span>` : ""}
        ${kids.length > 0 ? `<span class="pill pill-accent" style="padding:0 5px;font-size:10px">↳ ${kids.length}</span>` : ""}
      </div>
    </button>`;
  if (kids.length === 0) return selfHtml;
  return selfHtml + kids.map((k) => renderLocalThreadBranch(k, childrenMap, depth + 1, q)).join("");
}

function renderSidebarList(): void {
  const box = document.getElementById("sb-scroll-body");
  const tabsEl = document.getElementById("sb-tabs-row");
  if (!box) return;

  if (legacyMode) {
    const q = searchQuery.trim().toLowerCase();
    const items = fallbackThreads
      .map((ft) => ({
        id: ft.id,
        source: "mcp",
        title: ft.title,
        status: ft.status,
        role: ft.role,
        backend: ft.backend,
        model: ft.model,
        mtime: ft.mtime,
      }))
      .filter((t) => !q || `${t.title} ${t.id} ${t.model}`.toLowerCase().includes(q));
    if (tabsEl) {
      tabsEl.innerHTML = `<button type="button" class="src-tab is-active" data-sb-filter="all">All <span class="mono">${items.length}</span></button>`;
    }
    box.innerHTML =
      items.length === 0
        ? `<div class="empty-state" style="padding:14px 6px">No local threads yet. Start typing below!</div>`
        : `<div class="thread-list">${items.map((t) => renderLocalThreadBranch(t, new Map(), 1, "")).join("")}</div>`;
    return;
  }

  // Merge AGY parent records from threadsList + agyLanes
  const agyMap = new Map<string, ThreadSummary>();
  for (const t of threadsList) {
    if (t.source === "agy") agyMap.set(t.id, t);
  }
  for (const l of agyLanes) {
    if (!agyMap.has(l.id)) {
      agyMap.set(l.id, {
        id: l.id,
        source: "agy",
        title: l.title,
        agent_label: l.agent_label,
        model: l.model,
        status: l.status,
        turn_count: l.turn_count,
        child_count: l.child_count,
        active_child_count: l.active_child_count,
        swarm_board_count: l.swarm_board_count,
        swarm_last_ts: l.swarm_last_ts,
        agy_subagents_total: l.agy_subagents_total,
        agy_subagents_active: l.agy_subagents_active,
        agy_subagents: l.agy_subagents,
        mtime: l.mtime,
        updated_utc: l.updated_utc,
      });
    }
  }
  const agyNodes = Array.from(agyMap.values()).sort((a, b) => {
    const aAct = isRunningStatus(a.status) || (a.agy_subagents_active || 0) > 0 || (a.active_child_count || 0) > 0 ? 1 : 0;
    const bAct = isRunningStatus(b.status) || (b.agy_subagents_active || 0) > 0 || (b.active_child_count || 0) > 0 ? 1 : 0;
    if (aAct !== bAct) return bAct - aAct;
    return (b.mtime || 0) - (a.mtime || 0);
  });

  const localThreads = threadsList.filter((t) => t.source !== "agy");
  const activeCount =
    agyNodes.filter((a) => isRunningStatus(a.status) || (a.agy_subagents_active || 0) > 0 || (a.active_child_count || 0) > 0).length +
    localThreads.filter((t) => isRunningStatus(t.status)).length;
  const swarmsCount =
    agyNodes.filter((a) => (a.swarm_board_count || 0) > 0 || (a.agy_subagents_total || 0) > 0 || (a.child_count || 0) > 0).length +
    localThreads.filter((t) => Boolean(t.batch_id) || (t.child_count || 0) > 0).length;

  if (tabsEl) {
    const filters: Array<[SidebarFilter, string, number]> = [
      ["all", "All", agyNodes.length + localThreads.length],
      ["active", "Active", activeCount],
      ["swarms", "Swarms", swarmsCount],
      ["local", "Local Only", localThreads.length],
    ];
    tabsEl.innerHTML = filters
      .map(
        ([k, lbl, cnt]) =>
          `<button type="button" class="src-tab ${sidebarFilter === k ? "is-active" : ""}" data-sb-filter="${k}">${lbl}<span class="mono" style="opacity:.75">${cnt}</span></button>`
      )
      .join("");
  }

  const q = searchQuery.trim().toLowerCase();
  const matchesQuery = (hay: string) => !q || hay.toLowerCase().includes(q);

  // Group local threads by parent_job_id and agy_lane_id
  const localById = new Map(localThreads.map((t) => [t.id, t]));
  const childrenByJobId = new Map<string, ThreadSummary[]>();
  const rootLocals: ThreadSummary[] = [];
  for (const t of localThreads) {
    if (t.parent_job_id && localById.has(t.parent_job_id)) {
      const arr = childrenByJobId.get(t.parent_job_id) || [];
      arr.push(t);
      childrenByJobId.set(t.parent_job_id, arr);
    } else {
      rootLocals.push(t);
    }
  }

  const localsByAgy = new Map<string, ThreadSummary[]>();
  const standaloneRoots: ThreadSummary[] = [];
  for (const t of rootLocals) {
    const lane = t.agy_lane_id || "";
    if (lane && lane !== "standalone" && agyMap.has(lane) && sidebarFilter !== "local") {
      const arr = localsByAgy.get(lane) || [];
      arr.push(t);
      localsByAgy.set(lane, arr);
    } else {
      standaloneRoots.push(t);
    }
  }

  const selectedLaneOfCurrent =
    selectedDetail?.thread?.agy_lane_id ||
    threadsList.find((x) => x.id === selectedThreadId)?.agy_lane_id ||
    "";

  let agyTreeHtml = "";
  if (sidebarFilter !== "local") {
    const agyCards: string[] = [];
    for (const agy of agyNodes) {
      const ownedLocals = localsByAgy.get(agy.id) || [];
      const fullSubList =
        selectedDetail?.id === agy.id && Array.isArray(selectedDetail.agy_subagents)
          ? selectedDetail.agy_subagents
          : agy.agy_subagents || [];
      const sbCount = agy.swarm_board_count || 0;
      const subTotal = agy.agy_subagents_total || fullSubList.length;
      const subActive = agy.agy_subagents_active || fullSubList.filter((s) => s.active).length;
      const localActive = ownedLocals.filter((w) => isRunningStatus(w.status)).length;
      const hasActive = isRunningStatus(agy.status) || subActive > 0 || localActive > 0;

      if (sidebarFilter === "active" && !hasActive) continue;
      if (sidebarFilter === "swarms" && sbCount === 0 && subTotal === 0 && ownedLocals.length === 0) continue;

      const selfMatches = matchesQuery(`${agy.title} ${agy.id} ${agy.prompt_preview || ""} ${agy.cwd || ""}`);
      const childMatches =
        ownedLocals.some((w) => matchesQuery(`${w.title} ${w.id} ${w.role || ""} ${w.model || ""} ${w.prompt_preview || ""}`)) ||
        fullSubList.some((s) => matchesQuery(`${s.title} ${s.role} ${s.id}`));
      if (q && !selfMatches && !childMatches) continue;

      let expanded =
        selectedThreadId === agy.id ||
        selectedLaneOfCurrent === agy.id ||
        hasActive ||
        (q.length > 0 && childMatches);
      if (userExpandedAgy.has(agy.id)) expanded = true;
      if (userCollapsedAgy.has(agy.id)) expanded = false;

      const isSel = rightSelection === "thread" && selectedSource === "agy" && selectedThreadId === agy.id;
      const hasChildren = sbCount > 0 || ownedLocals.length > 0 || subTotal > 0;

      let childrenHtml = "";
      if (expanded && hasChildren) {
        const parts: string[] = [];
        // 1. Swarm Board node
        if (sbCount > 0) {
          const sbSel = isSel && detailViewMode === "swarm_board";
          parts.push(`
            <button type="button" class="tree-branch-item is-board ${sbSel ? "is-active" : ""}" data-open-swarm-board="${esc(agy.id)}">
              <div class="tc-line1">
                <span>📋</span>
                <span class="tc-title">Swarm Board (${sbCount} posts)</span>
                <span class="tc-age">${esc(fmtAge(parseIsoSec(agy.swarm_last_ts || "")))}</span>
              </div>
            </button>`);
        }

        // 2. Local Workers owned by this AGY lane
        for (const w of ownedLocals) {
          if (q && !selfMatches && !matchesQuery(`${w.title} ${w.id} ${w.role || ""} ${w.model || ""} ${w.prompt_preview || ""}`)) {
            continue;
          }
          parts.push(renderLocalThreadBranch(w, childrenByJobId, 1, q));
        }

        // 3. AGY Subagents: active/waiting + up to 3 most recent finished + "+ N older subagents"
        const activeSubs = fullSubList.filter((s) => s.active);
        const finishedSubs = fullSubList.filter((s) => !s.active);
        const showAllOlder = expandedOlderSubagents.has(agy.id);
        const shownFinished = showAllOlder ? finishedSubs : finishedSubs.slice(0, 3);
        const shownSubs = [...activeSubs, ...shownFinished];

        for (const sub of shownSubs) {
          if (q && !selfMatches && !matchesQuery(`${sub.title} ${sub.role} ${sub.id}`)) continue;
          const subSel = rightSelection === "thread" && selectedSource === "agy" && selectedThreadId === sub.id;
          parts.push(`
            <button type="button" class="tree-branch-item ${subSel ? "is-active" : ""}" data-thread-src="agy" data-thread-id="${esc(sub.id)}">
              <div class="tc-line1">
                <span class="dot ${sub.active ? "dot-running" : "dot-idle"}"></span>
                <span class="tc-title" title="${esc(sub.role || sub.title)}">${esc(sub.role || sub.title)}</span>
                <span class="tc-age">${esc(fmtAge(sub.mtime))}</span>
              </div>
              <div class="tc-line2">
                <span class="chip">agy-sub</span>
                ${sub.model ? `<span class="chip chip-model">${esc(shortModelName(sub.model))}</span>` : ""}
                <span class="chip">${sub.active ? "active" : "killed"}</span>
              </div>
            </button>`);
        }

        const hiddenCount = Math.max(0, subTotal - shownSubs.length);
        if (hiddenCount > 0 && !showAllOlder) {
          parts.push(`
            <button type="button" class="tree-older-btn" data-expand-older-subs="${esc(agy.id)}">
              + ${hiddenCount} older subagent${hiddenCount === 1 ? "" : "s"}
            </button>`);
        } else if (showAllOlder && finishedSubs.length > 3) {
          parts.push(`
            <button type="button" class="tree-older-btn" data-collapse-older-subs="${esc(agy.id)}">
              − Collapse older subagents
            </button>`);
        }

        if (parts.length > 0) {
          childrenHtml = `<div class="tree-children">${parts.join("")}</div>`;
        }
      }

      agyCards.push(`
        <div class="tree-agy-node">
          <div class="tree-agy-row ${isSel && detailViewMode !== "swarm_board" ? "is-active" : ""}">
            <button type="button" class="tree-chevron-btn" data-toggle-agy="${esc(agy.id)}" title="${expanded ? "Collapse" : "Expand"}">
              ${hasChildren ? (expanded ? "▾" : "▸") : "·"}
            </button>
            <button type="button" class="tree-agy-main-btn" data-thread-src="agy" data-thread-id="${esc(agy.id)}">
              <div class="tc-line1">
                <span class="dot ${dotClass(hasActive ? "active" : agy.status)}"></span>
                <span class="tc-title" title="${esc(agy.title)}">${esc(agy.title)}</span>
                <span class="tc-age">${esc(fmtAge(agy.mtime))}</span>
              </div>
              <div class="tc-line2">
                <span class="chip">agy</span>
                ${sbCount > 0 ? `<span class="chip">📋 ${sbCount}</span>` : ""}
                ${subActive + localActive > 0 ? `<span class="pill pill-up" style="padding:0 5px;font-size:10px">${subActive + localActive}⚡</span>` : ""}
                ${ownedLocals.length > 0 ? `<span class="chip">⚙ ${ownedLocals.length}</span>` : ""}
                ${subTotal > 0 ? `<span class="chip">sub ${subTotal}</span>` : ""}
              </div>
            </button>
          </div>
          ${childrenHtml}
        </div>`);
    }
    if (agyCards.length > 0) {
      agyTreeHtml = `<div class="tree-group">${agyCards.join("")}</div>`;
    }
  }

  // Standalone Local Chats & Swarms section at bottom
  const filteredStandalone = standaloneRoots.filter((t) => {
    const kids = childrenByJobId.get(t.id) || [];
    const anyActive = isRunningStatus(t.status) || kids.some((k) => isRunningStatus(k.status));
    if (sidebarFilter === "active" && !anyActive) return false;
    if (sidebarFilter === "swarms" && !t.batch_id && kids.length === 0) return false;
    if (q) {
      const hay = `${t.title || ""} ${t.id || ""} ${t.role || ""} ${t.model || ""} ${t.prompt_preview || ""} ${t.cwd || ""}`;
      const kidMatch = kids.some((k) => matchesQuery(`${k.title} ${k.id} ${k.role || ""} ${k.model || ""}`));
      if (!matchesQuery(hay) && !kidMatch) return false;
    }
    return true;
  });

  const standaloneHtml =
    filteredStandalone.length > 0
      ? `
        <div class="sb-section-head" id="toggle-standalone-group" style="margin-top:4px">
          <span>${standaloneCollapsed ? "▸" : "▾"} Standalone Local Chats &amp; Swarms (${filteredStandalone.length})</span>
        </div>
        ${
          standaloneCollapsed
            ? ""
            : `<div class="thread-list" style="padding-left:4px">${filteredStandalone
                .map((t) => renderLocalThreadBranch(t, childrenByJobId, 1, q))
                .join("")}</div>`
        }`
      : "";

  box.innerHTML =
    !agyTreeHtml && !standaloneHtml
      ? !threadsLoaded
        ? `<div class="empty-state" style="padding:14px 6px">Loading fleet threads…</div>`
        : `<div class="empty-state" style="padding:14px 6px">No matching threads. Click <strong>+ New Local Chat</strong> or adjust filter!</div>`
      : `${agyTreeHtml}${standaloneHtml}`;

  const pinnedLanes = document.getElementById("btn-lanes-rollup-pinned");
  if (pinnedLanes) {
    pinnedLanes.classList.toggle("is-active", activeView === "workspace" && rightSelection === "lanes_rollup");
    const cntEl = pinnedLanes.querySelector(".lanes-rollup-cnt");
    if (cntEl && allLanesRollup) {
      cntEl.textContent = `${allLanesRollup.total_active} active`;
    }
  }
  const pinned = document.getElementById("btn-consolidated-pinned");
  if (pinned) {
    pinned.classList.toggle("is-active", activeView === "workspace" && rightSelection === "consolidated");
  }
}

function updateFleetPill(): void {
  const pill = document.getElementById("header-fleet-pill");
  if (!pill) return;
  const engines = currentSnapshot?.engines || [];
  const q4 = engines.find((e) => e.alias === "qwen4");
  const fn = engines.find((e) => e.alias === "flash-next");
  const q4r = q4?.metrics?.running_reqs ?? "-";
  const fnr = fn?.metrics?.running_reqs ?? "-";
  const tok = currentSnapshot?.summary?.aggregate_gen_tok_s;
  const tokStr = typeof tok === "number" ? `${tok.toFixed(0)} t/s` : "-";
  pill.innerHTML = `<span class="dot"></span>Q4: ${esc(q4r)}/32 · FN: ${esc(fnr)}/8 · ${esc(tokStr)}`;
}

function renderHostLinkBadge(): string {
  if (isLinkedToChat()) {
    return `
      <span class="pill pill-up" title="Connected to AGY conversation side pane">
        <span class="dot dot-running"></span>Linked to Chat
      </span>
      <label class="sel-group" style="font-size:11px;color:var(--fg-secondary)">Auto-Stream
        <select id="sel-autostream" class="sel-input">
          <option value="off" ${autoStreamMode === "off" ? "selected" : ""}>Off</option>
          <option value="attach" ${autoStreamMode === "attach" ? "selected" : ""}>Attach</option>
          <option value="send" ${autoStreamMode === "send" ? "selected" : ""}>Send</option>
        </select>
      </label>`;
  }
  return `<span class="chip" title="Open via + → Local LLM Swarm inside any AGY conversation to send/attach live">Side Pane: + → Local LLM Swarm for live chat streaming</span>`;
}

function renderRightHeader(): void {
  const el = document.getElementById("ws-header-slot");
  if (!el) return;

  if (activeView === "fleet") {
    const sum = currentSnapshot?.summary;
    el.innerHTML = `
      <div class="ws-head-left">
        <button type="button" class="btn btn-sm" id="btn-toggle-sb" title="Toggle Sidebar">☰</button>
        <div class="ws-title-group">
          <div class="ws-title-row">
            <span class="ws-title">Fleet &amp; Serving Telemetry</span>
            <span class="pill ${sum && sum.up_required === sum.total_required ? "pill-up" : "pill-opt"}">
              <span class="dot"></span>${esc(sum?.up_required ?? "-")}/${esc(sum?.total_required ?? "-")} Core UP
            </span>
          </div>
          <div class="ws-subrow">Zeta GPU1/GPU2 + Delta LFM3/VL · $0 Cloud Quota</div>
        </div>
      </div>
      <div class="ws-head-right">
        <button type="button" class="btn btn-sm" id="btn-back-workspace">← Back to Workspace</button>
        <button type="button" class="btn btn-sm btn-primary" id="btn-refresh-fleet" ${isRefreshing ? "disabled" : ""}>
          ${isRefreshing ? "Refreshing…" : "Refresh Live Probe"}
        </button>
      </div>`;
    return;
  }

  let title = "🌐 All Lanes Swarm Roll-Up";
  let subHtml = allLanesRollup
    ? `<span class="chip">${allLanesRollup.lane_count} lanes</span><span class="chip">${allLanesRollup.total_agents} total agents</span><span class="pill pill-up"><span class="dot"></span>${allLanesRollup.total_active} active</span>${allLanesRollup.total_local_tok_s > 0 ? `<span class="toks-badge">⚡ ${allLanesRollup.total_local_tok_s.toFixed(0)} t/s</span>` : ""}`
    : `Executive live summary across every coordinator, subagent, swarm worker, and local GPU lane`;
  let parentBreadcrumb = "";
  let runningStopId = "";

  if (rightSelection === "consolidated") {
    title = "★ Consolidated Local Outputs";
    subHtml = `Chronological summary across active AGY, Swarm, MCP, omp &amp; Pi lanes`;
  } else if (rightSelection === "new_chat") {
    title = "New Local Conversation";
    subHtml = `Type below to launch on Qwen4 (:8014 DFlash2 high) or Flash-Next (:8012 medium) at $0 cloud quota`;
  } else if (rightSelection === "thread") {
    const ft = legacyMode ? fallbackThreads.find((x) => x.id === selectedThreadId) : null;
    const th = selectedDetail?.thread || threadsList.find((x) => x.id === selectedThreadId);
    title = ft?.title || th?.title || selectedThreadId || "Thread";
    const status = ft?.status || th?.status || "unknown";
    const model = ft?.model || th?.model_alias || th?.model || "auto";
    const backend = ft?.backend || th?.backend || selectedSource;
    const effort = th?.effort || "";
    const agentLabel = th?.agent_label || "";
    const elapsed = typeof th?.elapsed_s === "number" ? `${th.elapsed_s.toFixed(1)}s` : "";
    if (th?.parent_job_id) {
      parentBreadcrumb = `<button type="button" class="link-btn" data-jump-src="mcp" data-jump-id="${esc(th.parent_job_id)}">↑ Parent: ${esc(th.parent_job_id)}</button>`;
    } else if (th?.parent_conv_id) {
      parentBreadcrumb = `<button type="button" class="link-btn" data-jump-src="agy" data-jump-id="${esc(th.parent_conv_id)}">↑ Parent AGY: ${esc(th.agy_lane_title || th.parent_conv_id.slice(0, 8))}</button>`;
    } else if (th?.agy_lane_id && th.agy_lane_id !== selectedThreadId && th.agy_lane_id !== "standalone") {
      parentBreadcrumb = `<button type="button" class="link-btn" data-jump-src="agy" data-jump-id="${esc(th.agy_lane_id)}">↑ AGY: ${esc(th.agy_lane_title || th.agy_lane_id.slice(0, 8))}</button>`;
    }
    if (selectedSource === "mcp" && isRunningStatus(status) && !legacyMode) {
      runningStopId = selectedThreadId;
    }
    const sbCount = selectedDetail?.swarm_board_total ?? th?.swarm_board_count ?? 0;
    const lwCount = selectedDetail?.local_workers?.length ?? 0;
    const laneTokS =
      selectedDetail?.live_stream?.live_tok_s ??
      selectedDetail?.tok_s ??
      th?.tok_s ??
      null;
    subHtml = [
      threadStatusPill(status),
      agentLabel ? `<span class="chip">${esc(agentLabel)}</span>` : `<span class="chip">${esc(selectedSource)}·${esc(backend)}</span>`,
      `<span class="chip chip-model">${esc(shortModelName(model))}${effort ? ` (${esc(effort)})` : ""}</span>`,
      typeof laneTokS === "number" && laneTokS > 0 ? `<span class="toks-badge">⚡ ${laneTokS.toFixed(1)} t/s</span>` : "",
      elapsed ? `<span class="chip">${esc(elapsed)}</span>` : "",
      sbCount > 0 ? `<span class="chip">📋 ${sbCount} swarm</span>` : "",
      lwCount > 0 ? `<span class="chip">⚙ ${lwCount} workers</span>` : "",
      parentBreadcrumb,
    ]
      .filter(Boolean)
      .join("");
  }

  const isAgy = selectedSource === "agy";
  const hasRollup = isAgy || Boolean(selectedDetail?.lane_rollup) || selectedSource === "claude" || selectedSource === "codex" || selectedSource === "gemini" || selectedSource === "mcp";
  const lrCount =
    selectedDetail?.lane_rollup?.total_agents ??
    (1 + (selectedDetail?.agy_subagents?.length || 0) + (selectedDetail?.local_workers?.length || 0));
  const viewPills =
    rightSelection === "thread"
      ? `
      <div class="view-pills">
        ${
          hasRollup
            ? `<button type="button" class="view-pill ${detailViewMode === "lane_stream" ? "is-active" : ""}" data-view-mode="lane_stream">⚡ Lane Stream${lrCount > 1 ? ` (${lrCount})` : ""}</button>`
            : ""
        }
        <button type="button" class="view-pill ${detailViewMode === "unified" ? "is-active" : ""}" data-view-mode="unified">Unified Chat</button>
        <button type="button" class="view-pill ${detailViewMode === "consolidated" ? "is-active" : ""}" data-view-mode="consolidated">Consolidated</button>
        ${
          isAgy
            ? `<button type="button" class="view-pill ${detailViewMode === "swarm_board" ? "is-active" : ""}" data-view-mode="swarm_board">Swarm Board</button>`
            : ""
        }
        <button type="button" class="view-pill ${detailViewMode === "trace" ? "is-active" : ""}" data-view-mode="trace">Full Trace</button>
      </div>
      <button type="button" class="btn btn-sm ${showAllThinking ? "btn-primary" : ""}" id="btn-toggle-thinking" title="Expand or collapse all thinking blocks">◌ Thinking${showAllThinking ? " ▾" : ""}</button>`
      : "";

  el.innerHTML = `
    <div class="ws-head-left">
      <button type="button" class="btn btn-sm sb-reopen-edge" id="btn-toggle-sb" title="Toggle Sidebar">${sidebarCollapsed ? "☰ Lanes" : "☰"}</button>
      <div class="ws-title-group">
        <div class="ws-title-row">
          <span class="ws-title" title="${esc(title)}">${esc(title)}</span>
        </div>
        <div class="ws-subrow">${subHtml}</div>
      </div>
    </div>
    <div class="ws-head-right">
      ${renderHostLinkBadge()}
      ${viewPills}
      ${
        rightSelection === "thread" && !legacyMode
          ? `<button type="button" class="btn btn-sm" id="btn-spawn-child-quick" title="Spawn child subagent under this thread">+ Subagent</button>`
          : ""
      }
      ${
        runningStopId
          ? `<button type="button" class="btn btn-sm btn-danger" id="btn-stop-thread" data-stop-id="${esc(runningStopId)}">Stop</button>`
          : ""
      }
      <button type="button" class="fleet-pill" id="header-fleet-pill" title="Open Fleet & Engines"></button>
    </div>`;
  updateFleetPill();
}

function renderSubagentsBar(): void {
  const el = document.getElementById("subagents-bar-slot");
  if (!el) return;
  if (activeView !== "workspace" || rightSelection !== "thread" || legacyMode) {
    el.innerHTML = "";
    return;
  }
  const childJobs = selectedDetail?.child_jobs || [];
  const agySubs = (selectedDetail?.agy_subagents || []).filter((s) => s.active);
  if (childJobs.length === 0 && agySubs.length === 0) {
    el.innerHTML = "";
    return;
  }
  const chips: string[] = [];
  for (const s of agySubs.slice(0, 8)) {
    chips.push(`
      <button type="button" class="subagent-chip" data-jump-src="agy" data-jump-id="${esc(s.id)}" title="${esc(s.role)}${s.model ? ` (${s.model})` : ""}">
        <span class="dot dot-running"></span>
        <strong>${esc(s.role)}</strong>
        ${s.model ? `<span class="chip chip-model">${esc(shortModelName(s.model))}</span>` : `<span class="chip">agy-sub</span>`}
      </button>`);
  }
  for (const c of childJobs.slice(0, 14)) {
    chips.push(`
      <button type="button" class="subagent-chip" data-jump-src="mcp" data-jump-id="${esc(c.job_id)}" title="${esc(c.task_preview || c.job_id)}">
        <span class="dot ${dotClass(c.status)}"></span>
        <strong>${esc(c.role)}</strong>
        <span class="chip">${esc(shortModelName(c.model))}</span>
        <span class="mono" style="color:var(--fg-muted)">${typeof c.elapsed_s === "number" ? `${c.elapsed_s.toFixed(1)}s` : ""}</span>
        ${c.summary ? `<span class="subagent-chip-sum">${esc(c.summary)}</span>` : ""}
      </button>`);
  }
  el.innerHTML = `
    <div class="subagents-bar">
      <span class="subagents-label">Active / Child (${agySubs.length + childJobs.length})</span>
      ${chips.join("")}
    </div>`;
}

function renderCollapsibleChip(
  key: string,
  kind: "thinking" | "tool" | "system",
  title: string,
  body: string
): string {
  const open = (kind === "thinking" && showAllThinking) || expandedCollapseIds.has(key);
  const cls = kind === "thinking" ? "is-thinking" : kind === "tool" ? "is-tool" : "is-system";
  return `
    <div class="collapse-chip ${cls}">
      <button type="button" class="collapse-trigger" data-collapse-key="${esc(key)}">
        <span>${esc(title)}</span>
        <span class="mono" style="font-size:10px">${open ? "Hide ▾" : "Show ▸"}</span>
      </button>
      ${open ? `<div class="collapse-body mono">${esc(body)}</div>` : ""}
    </div>`;
}

function extractCleanUserTask(rawText: string): {
  roleTag: string;
  body: string;
  gestaltBlock: string;
  orchBlock: string;
} {
  let src = String(rawText || "");
  let gestaltBlock = "";
  let orchBlock = "";

  const closedGestalt = /<GESTALT_CONTEXT>([\s\S]*?)<\/GESTALT_CONTEXT>/i.exec(src);
  if (closedGestalt) {
    gestaltBlock = closedGestalt[1].trim();
    src = (src.slice(0, closedGestalt.index) + src.slice(closedGestalt.index + closedGestalt[0].length)).trim();
  } else {
    const openGestalt = /<GESTALT_CONTEXT>([\s\S]*?)(?=\n(?:=== RECURSIVE MULTI-CARD ORCHESTRATION MODE ===|Role:\s*|Task:\s*\n))/i.exec(src);
    if (openGestalt) {
      gestaltBlock = openGestalt[1].trim();
      src = (src.slice(0, openGestalt.index) + src.slice(openGestalt.index + openGestalt[0].length)).trim();
    }
  }

  const orchRe = /===\s*RECURSIVE MULTI-CARD ORCHESTRATION MODE\s*===([\s\S]*?)===\s*END ORCHESTRATION MODE\s*===/i.exec(src);
  if (orchRe) {
    orchBlock = orchRe[1].trim();
    src = (src.slice(0, orchRe.index) + src.slice(orchRe.index + orchRe[0].length)).trim();
  }

  const m = /^Role:\s*([^\n(]+)(?:[^\n]*)\n+(?:Scoped files:[\s\S]*?\n+)?(?:Prior conversation context:[\s\S]*?\n+)?Autonomous execution contract:[\s\S]*?\n+Task:\s*\n([\s\S]*)$/i.exec(
    src.trim()
  );
  if (m) {
    return { roleTag: m[1].trim(), body: m[2].trim(), gestaltBlock, orchBlock };
  }
  return { roleTag: "", body: src.trim(), gestaltBlock, orchBlock };
}

function classifySystemMessageClient(m: ThreadMessage): {
  system_kind: string;
  title: string;
  sender_label: string;
  sender_model: string;
  sender_kind: string;
  sender_id: string;
} {
  if (m.system_kind) {
    return {
      system_kind: m.system_kind,
      title: m.title || "System Prompt / Runtime",
      sender_label: m.sender_label || "Runtime",
      sender_model: m.sender_model || m.model || "",
      sender_kind: m.sender_kind || "",
      sender_id: m.sender_id || "",
    };
  }
  const txt = m.text || "";
  const low = txt.toLowerCase();
  if (low.includes("plan mode is off") || low.includes("[plan review") || low.includes("<plan>")) {
    return { system_kind: "harness_plan", title: "AGY Harness · Plan Handoff", sender_label: "AGY Harness", sender_model: "", sender_kind: "system", sender_id: "" };
  }
  if (low.includes("task id ") && low.includes("finished")) {
    return { system_kind: "task_done", title: "Background Task Result", sender_label: "Background Task", sender_model: "", sender_kind: "task", sender_id: "" };
  }
  if (low.includes("[quota]")) {
    return { system_kind: "quota", title: "Quota Notice", sender_label: "Quota Monitor", sender_model: "", sender_kind: "system", sender_id: "" };
  }
  return { system_kind: "system_prompt", title: m.title || "System Prompt / Runtime", sender_label: "Runtime", sender_model: "", sender_kind: "system", sender_id: "" };
}

function renderMessageItem(
  m: ThreadMessage,
  keyPrefix: string,
  idx: number,
  mode: DetailViewMode,
  fallbackAgentLabel: string,
  fallbackModel: string
): string {
  const msgKey = `${keyPrefix}:${m.index ?? idx}:${m.role}`;
  if (m.role === "thinking") {
    if (mode === "consolidated") return "";
    const chars = m.chars || (m.text || "").length;
    return renderCollapsibleChip(msgKey, "thinking", `◌ Thinking (${fmtChars(chars)})`, m.text || "");
  }
  if (m.role === "tool" || m.is_tool_batch) {
    if (mode === "consolidated") return "";
    const sumTitle = m.tool_summary
      ? `⚙ ${m.tool_count || 1} tool call(s): ${m.tool_summary}`
      : `⚙ ${m.title || "Tool call"}`;
    const bodyParts: string[] = [];
    if (Array.isArray(m.tool_calls) && m.tool_calls.length > 0) {
      for (const tc of m.tool_calls) {
        bodyParts.push(`▸ ${tc.name || "tool"}${tc.args ? ` ${tc.args}` : ""}`);
      }
    }
    if (Array.isArray(m.tool_outputs) && m.tool_outputs.length > 0) {
      for (const o of m.tool_outputs as any[]) {
        if (typeof o === "string") bodyParts.push(o);
        else if (o && typeof o === "object") bodyParts.push(`[${o.name || "out"}] ${o.text || ""}`);
      }
    } else if (m.text && bodyParts.length === 0) {
      bodyParts.push(m.text);
    }
    const errChip = m.is_error
      ? `<div class="tool-err-chip"><strong>✖ Tool Error: ${esc(m.title || "tool")}</strong><span class="mono">${esc((m.text || "").slice(0, 260))}</span></div>`
      : "";
    return errChip + renderCollapsibleChip(msgKey, "tool", sumTitle, bodyParts.join("\n"));
  }

  if (m.role === "system") {
    if (m.is_error) {
      return `
        <div class="turn-card role-error">
          <div class="turn-head">
            <span class="turn-role-label">✖ ${esc(m.title && m.title !== "System Prompt / Runtime" ? m.title : "ERROR")}</span>
            <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
          </div>
          ${renderMarkdownSafe(m.text)}
        </div>`;
    }
    const clsInfo = classifySystemMessageClient(m);
    if (clsInfo.system_kind === "peer_message") {
      if (mode === "consolidated") return "";
      const kindBadge =
        clsInfo.sender_kind === "subagent"
          ? "SUBAGENT"
          : clsInfo.sender_kind === "swarm_worker"
          ? "SWARM WORKER"
          : "PEER LANE";
      const sidChip =
        clsInfo.sender_id && clsInfo.sender_label.toLowerCase() !== clsInfo.sender_id.toLowerCase()
          ? `<span class="chip mono">${esc(clsInfo.sender_id)}</span>`
          : "";
      const modelChip = clsInfo.sender_model
        ? `<span class="chip chip-model" title="${esc(clsInfo.sender_model)}">${esc(shortModelName(clsInfo.sender_model))}</span>`
        : "";
      return `
        <div class="turn-card role-peer">
          <div class="turn-head">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="turn-role-label">📨 ${kindBadge} · ${esc(clsInfo.sender_label)}</span>
              ${sidChip}
              ${modelChip}
            </div>
            <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
          </div>
          ${renderMarkdownSafe(m.text)}
        </div>`;
    }
    if (mode === "consolidated") {
      return "";
    }
    if (mode === "trace") {
      return `
        <div class="turn-card role-system">
          <div class="turn-head">
            <span class="turn-role-label">· ${esc(clsInfo.title)}</span>
            <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
          </div>
          ${renderMarkdownSafe(m.text)}
        </div>`;
    }
    const ch = (m.text || "").length;
    return renderCollapsibleChip(
      msgKey,
      "system",
      `· ${clsInfo.title} (${fmtChars(ch)}) — click to expand`,
      m.text || ""
    );
  }

  if (m.role === "user") {
    const cleanedUser = extractCleanUserTask(m.text);
    const metaChips: string[] = [];
    if (cleanedUser.gestaltBlock && mode !== "consolidated") {
      metaChips.push(
        renderCollapsibleChip(
          `${msgKey}:gestalt`,
          "system",
          `▸ Gestalt Context (${fmtChars(cleanedUser.gestaltBlock.length)}) — click to inspect`,
          cleanedUser.gestaltBlock
        )
      );
    }
    if (cleanedUser.orchBlock && mode !== "consolidated") {
      metaChips.push(
        renderCollapsibleChip(
          `${msgKey}:orch-proto`,
          "system",
          `▸ Orchestration Protocol (${fmtChars(cleanedUser.orchBlock.length)}) — click to inspect`,
          cleanedUser.orchBlock
        )
      );
    }
    const uFullKey = `${msgKey}:user-full`;
    const isLongUser = cleanedUser.body.length > 1800 && mode !== "trace";
    const uOpen = expandedCollapseIds.has(uFullKey);
    const shownBody = isLongUser && !uOpen ? cleanedUser.body.slice(0, 1100).trimEnd() + "\n\n…" : cleanedUser.body;
    const expandBtn = isLongUser
      ? `<div style="margin-top:6px"><button type="button" class="btn-mini" data-collapse-key="${esc(uFullKey)}">${
          uOpen ? "Collapse prompt ▴" : `Show full prompt (${fmtChars(cleanedUser.body.length)}) ▾`
        }</button></div>`
      : "";
    return `
      <div class="turn-card role-user">
        <div class="turn-head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
            <span class="turn-role-label">▸ USER</span>
            ${cleanedUser.roleTag ? `<span class="chip">Role: ${esc(cleanedUser.roleTag)}</span>` : ""}
          </div>
          <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
        </div>
        ${metaChips.length > 0 ? `<div class="user-meta-chips">${metaChips.join("")}</div>` : ""}
        ${renderMarkdownSafe(shownBody)}
        ${expandBtn}
      </div>`;
  }

  // Assistant bubble with explicit agent identity + model badge + tok/s
  const agentName = m.agent_label || fallbackAgentLabel || "Assistant";
  const modelStr = m.model || fallbackModel || "";
  return `
    <div class="turn-card role-assistant">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <span class="turn-role-label">◆ ${esc(agentName)}</span>
          ${modelStr ? `<span class="chip chip-model" title="${esc(modelStr)}">${esc(shortModelName(modelStr))}</span>` : ""}
          ${typeof m.tok_s === "number" && m.tok_s > 0 ? `<span class="toks-badge">⚡ ${m.tok_s.toFixed(0)} t/s</span>` : ""}
        </div>
        <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
      </div>
      ${renderMarkdownSafe(m.text)}
    </div>`;
}

function renderSwarmPostCard(post: SwarmBoardPost, laneId: string, fullWidth = false): string {
  const mentions = (post.mentions || []).map((mn) => `<span class="chip chip-mention">@${esc(mn)}</span>`).join("");
  const statusBadges: string[] = [];
  if (post.is_done) statusBadges.push(`<span class="pill pill-up">DONE</span>`);
  else if (post.is_blocked) statusBadges.push(`<span class="pill pill-down">BLOCKED</span>`);
  else if (post.kind === "brief") statusBadges.push(`<span class="pill pill-violet">BRIEF</span>`);
  const actionsHtml =
    post.is_done || post.is_blocked || fullWidth
      ? renderCardStreamActions({
          title: `Swarm @${post.agent} #${post.seq}`,
          content: post.text,
          source: "agy-swarm",
          thread_id: `#${post.seq}`,
          model: post.agent,
          target_conv_id: laneId,
        })
      : "";
  return `
    <div class="inline-swarm-card ${fullWidth ? "is-full" : ""}">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
          <span class="pill pill-violet">📋 SWARM · @${esc(post.agent)} [#${esc(post.seq)}]</span>
          ${post.model ? `<span class="chip chip-model" title="${esc(post.model)}">${esc(shortModelName(post.model))}</span>` : ""}
          ${statusBadges.join("")}
          ${mentions}
        </div>
        <span class="turn-ts">${esc((post.ts_utc || post.ts || post.time_local || "").replace("T", " ").slice(0, 19))}</span>
      </div>
      ${renderMarkdownSafe(post.text)}
      ${actionsHtml}
    </div>`;
}

function renderLocalWorkerCard(w: LocalWorkerSummary, laneId: string): string {
  const ls = w.live_stream;
  const isWRun = isRunningStatus(w.status);
  const outText = (w.latest_output || "").trim();
  const liveTokS = (ls?.live_tok_s && ls.live_tok_s > 0 ? ls.live_tok_s : w.tok_s) ?? null;
  const actionsHtml = outText
    ? renderCardStreamActions({
        title: w.title || `${w.role || "worker"} (${w.source})`,
        content: outText,
        source: w.source,
        thread_id: w.id,
        model: w.model || w.backend || "",
        target_conv_id: laneId,
      })
    : "";
  let bodyHtml = "";
  if (isWRun && ls && (ls.thinking || ls.text || ls.active_tool)) {
    const thinkPrev = ls.thinking ? ls.thinking.trim().split("\n").slice(-4).join("\n") : "";
    const thinkBox = thinkPrev
      ? `<div class="live-think-box"><span><span class="pulse-dot" style="background:var(--violet)"></span> ◌ Live Thinking (${fmtChars(ls.thinking.length)})</span><pre class="live-think-pre">${esc(thinkPrev)}</pre></div>`
      : "";
    const toolBox = ls.active_tool
      ? `<div class="live-tool-pill"><span class="pulse-dot" style="background:var(--amber)"></span>⚙ ${esc(ls.active_tool)}</div>`
      : "";
    const streamTxt = ls.text
      ? `<div>${renderMarkdownSafe(ls.text)}<span class="stream-cursor"></span></div>`
      : `<div style="color:var(--fg-secondary);font-size:12px"><span class="pulse-dot"></span> ${ls.thinking ? "Reasoning before output…" : "Streaming live tokens…"}<span class="stream-cursor"></span></div>`;
    bodyHtml = `${thinkBox}${toolBox}${streamTxt}`;
  } else {
    bodyHtml = renderMarkdownSafe(outText || (isWRun ? "(worker running — waiting for first tokens…)" : "(no output)"));
  }
  return `
    <div class="inline-worker-card">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
          <span class="pill pill-up">${isWRun ? '<span class="pulse-dot"></span>' : ""}⚙ LOCAL · [${esc(w.source)}${w.backend && w.backend !== w.source ? `·${esc(w.backend)}` : ""}]</span>
          <strong style="font-size:12px">${esc(w.title || w.id)}</strong>
          ${threadStatusPill(w.status)}
          ${w.model ? `<span class="chip chip-model" title="${esc(w.model)}">${esc(shortModelName(w.model))}${w.effort ? ` · ${esc(w.effort)}` : ""}</span>` : ""}
          ${typeof liveTokS === "number" && liveTokS > 0 ? `<span class="toks-badge">⚡ ${liveTokS.toFixed(0)} t/s</span>` : ""}
        </div>
        <div style="display:flex;align-items:center;gap:6px">
          <span class="turn-ts">${isWRun ? "LIVE" : esc((w.updated_utc || "").replace("T", " ").slice(0, 19))}</span>
          <button type="button" class="btn btn-sm" data-jump-src="${esc(w.source)}" data-jump-id="${esc(w.id)}">Inspect</button>
        </div>
      </div>
      ${bodyHtml}
      ${actionsHtml}
    </div>`;
}

function isWorkingStepMessage(m: ThreadMessage, nextMsg?: ThreadMessage): boolean {
  if (m.role === "tool" || m.is_tool_batch) return true;
  if (m.role === "assistant" && Array.isArray(m.tool_calls) && m.tool_calls.length > 0) return true;
  if (m.role === "thinking" && nextMsg) {
    if (nextMsg.role === "tool" || nextMsg.is_tool_batch) return true;
    if (nextMsg.role === "assistant" && Array.isArray(nextMsg.tool_calls) && nextMsg.tool_calls.length > 0) return true;
  }
  return false;
}

function renderWorkingStepsAccordion(
  group: ThreadMessage[],
  keyPrefix: string,
  groupIdx: number,
  autoExpand = false
): string {
  const stepKey = `steps:${keyPrefix}:${groupIdx}`;
  const isToggled = expandedCollapseIds.has(stepKey);
  const open = autoExpand ? !isToggled : isToggled;
  const toolCounts = new Map<string, number>();
  let stepCount = 0;
  let totalDurMs = 0;
  const errorAlerts: string[] = [];
  let latestPreview = "";

  for (const m of group) {
    if (m.role === "assistant" && Array.isArray(m.tool_calls)) {
      stepCount += 1;
      if (typeof m.duration_ms === "number" && m.duration_ms > 0) {
        totalDurMs += m.duration_ms;
      }
      if ((m.text || "").trim()) {
        latestPreview = m.text.trim().replace(/\s+/g, " ").slice(0, 140);
      }
      for (const tc of m.tool_calls) {
        const nm = tc.name || "tool";
        toolCounts.set(nm, (toolCounts.get(nm) || 0) + 1);
        if (!(m.text || "").trim()) {
          latestPreview = `⚙ ${nm}${tc.args ? `(${String(tc.args).slice(0, 90)})` : ""}`;
        }
      }
    } else if ((m.role === "tool" || m.is_tool_batch) && m.tool_summary) {
      if (!latestPreview) {
        latestPreview = String(m.tool_summary).slice(0, 140);
      }
      if (m.is_tool_batch && Array.isArray(m.tool_calls) && m.tool_calls.length > 0) {
        for (const tc of m.tool_calls) {
          const nm = tc.name || "tool";
          toolCounts.set(nm, (toolCounts.get(nm) || 0) + 1);
          latestPreview = `⚙ ${nm}${tc.args ? `(${String(tc.args).slice(0, 90)})` : ""}`;
        }
      }
    } else if (m.role === "thinking" && (m.text || "").trim()) {
      latestPreview = `◌ ${m.text.trim().replace(/\s+/g, " ").slice(-140)}`;
    }
    if (m.is_error) {
      errorAlerts.push(
        `<div class="tool-err-chip"><strong>✖ Tool Error: ${esc(m.title || "tool")}</strong><span class="mono">${esc((m.text || "").slice(0, 260))}</span></div>`
      );
    }
  }

  const effectiveSteps = Math.max(stepCount, group.filter((m) => m.role === "tool" || m.is_tool_batch).length, 1);
  const topTools = Array.from(toolCounts.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 5)
    .map(([nm, cnt]) => (cnt > 1 ? `${nm}×${cnt}` : nm))
    .join(", ");
  const durStr = totalDurMs >= 100 ? ` · ${(totalDurMs / 1000).toFixed(1)}s` : "";
  const summaryLabel = `⚡ Working Steps (${effectiveSteps} step${effectiveSteps === 1 ? "" : "s"}${topTools ? `: ${topTools}` : ""}${durStr}) — click to inspect`;

  let bodyHtml = "";
  if (open) {
    const stepRows = group
      .map((m, si) => {
        if (m.role === "thinking") {
          const tKey = `${stepKey}:th:${si}`;
          return renderCollapsibleChip(tKey, "thinking", `◌ Thinking (${fmtChars(m.chars || (m.text || "").length)})`, m.text || "");
        }
        if (m.role === "assistant") {
          const tcs = (m.tool_calls || [])
            .map((tc) => `<div class="mono" style="font-size:11px;color:#fcd34d">⚙ ${esc(tc.name || "tool")}(${esc(tc.args || "")})</div>`)
            .join("");
          const narr = m.text ? `<div style="color:var(--fg-secondary)">${esc(m.text.slice(0, 400))}</div>` : "";
          return `<div class="step-row">${narr}${tcs}</div>`;
        }
        const outTxt = m.text || "";
        return `<div class="step-row"><div class="mono" style="font-size:11px;color:${m.is_error ? "#fda4af" : "var(--fg-muted)"}">${esc(m.title || "tool")}: ${esc(outTxt.slice(0, 320))}</div></div>`;
      })
      .join("");
    bodyHtml = `<div class="steps-body">${stepRows}</div>`;
  } else if (latestPreview) {
    bodyHtml = `<div class="steps-preview">Latest: ${esc(latestPreview)}</div>`;
  }

  return (
    errorAlerts.join("") +
    `<div class="steps-accordion">
      <button type="button" class="steps-trigger" data-collapse-key="${esc(stepKey)}">
        <span>${esc(summaryLabel)}</span>
        <span class="mono" style="font-size:10.5px">${open ? "Hide ▾" : "Show ▸"}</span>
      </button>
      ${bodyHtml}
    </div>`
  );
}

function renderLiveStreamCard(ls?: LiveStreamState, th?: ThreadSummary | null): string {
  if (!ls) return "";
  const isRun = isRunningStatus(th?.status);
  if (!isRun && !ls.is_streaming) return "";
  if (!ls.thinking && !ls.text && !ls.active_tool && !isRun) return "";

  const thinkKey = `live-think:${th?.id || "cur"}`;
  const thinkOpen = showAllThinking || expandedCollapseIds.has(thinkKey);
  const thinkLines = (ls.thinking || "").trim().split("\n");
  const thinkPreview = thinkOpen ? ls.thinking : thinkLines.slice(-4).join("\n");

  const thinkBox = ls.thinking
    ? `
      <div class="live-think-box">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
          <span><span class="pulse-dot" style="background:var(--violet)"></span> ◌ Live Thinking… (${fmtChars(ls.thinking.length)})</span>
          <button type="button" class="btn btn-sm" data-collapse-key="${esc(thinkKey)}">${thinkOpen ? "Compact 4L" : "Expand"}</button>
        </div>
        <pre class="live-think-pre">${esc(thinkPreview)}</pre>
      </div>`
    : "";

  const toolBox = ls.active_tool
    ? `<div class="live-tool-pill"><span class="pulse-dot" style="background:var(--amber)"></span>⚙ Running tool: ${esc(ls.active_tool)}</div>`
    : "";

  const textBox = ls.text
    ? `<div>${renderMarkdownSafe(ls.text)}<span class="stream-cursor"></span></div>`
    : `<div style="color:var(--fg-secondary);font-size:12px"><span class="pulse-dot"></span> ${ls.thinking ? "Reasoning before output…" : th?.source === "agy" ? "Active turn in progress…" : "Streaming from local GPU…"}<span class="stream-cursor"></span></div>`;

  const cardModel = ls.model || th?.model || "";
  const cardLabel = ls.agent_label || th?.agent_label || th?.title || "";
  return `
    <div class="live-stream-card">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <span class="pill pill-up"><span class="pulse-dot"></span>◆ Streaming${cardLabel ? ` · ${esc(cardLabel.slice(0, 32))}` : " Output…"}</span>
          ${cardModel ? `<span class="chip chip-model" title="${esc(cardModel)}">${esc(shortModelName(cardModel))}</span>` : ""}
          ${typeof ls.live_tok_s === "number" && ls.live_tok_s > 0 ? `<span class="toks-badge">⚡ ${ls.live_tok_s.toFixed(1)} t/s</span>` : ""}
          ${ls.tokens_est > 0 ? `<span class="chip">~${ls.tokens_est} tok</span>` : ""}
        </div>
        <span class="turn-ts">LIVE 600ms</span>
      </div>
      ${thinkBox}
      ${toolBox}
      ${textBox}
    </div>`;
}

function renderActiveWorkerStreams(streams?: ActiveWorkerStream[]): string {
  if (!Array.isArray(streams) || streams.length === 0) return "";
  return streams
    .slice(0, 4)
    .map((aws) => {
      const thinkKey = `live-think:${aws.id}`;
      const thinkOpen = showAllThinking || expandedCollapseIds.has(thinkKey);
      const thinkLines = (aws.thinking || "").trim().split("\n");
      const thinkPreview = thinkOpen ? aws.thinking : thinkLines.slice(-4).join("\n");
      const thinkBox = aws.thinking
        ? `<div class="live-think-box">
             <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
               <span><span class="pulse-dot" style="background:var(--violet)"></span> ◌ Live Thinking (${fmtChars(aws.thinking.length)})</span>
               <button type="button" class="btn btn-sm" data-collapse-key="${esc(thinkKey)}">${thinkOpen ? "Compact 4L" : "Expand"}</button>
             </div>
             <pre class="live-think-pre">${esc(thinkPreview)}</pre>
           </div>`
        : "";
      const toolBox = aws.active_tool
        ? `<div class="live-tool-pill"><span class="pulse-dot" style="background:var(--amber)"></span>⚙ ${esc(aws.active_tool)}</div>`
        : "";
      const textBox = aws.text
        ? `<div>${renderMarkdownSafe(aws.text)}<span class="stream-cursor"></span></div>`
        : `<div style="color:var(--fg-secondary);font-size:12px"><span class="pulse-dot"></span> ${aws.thinking ? "Reasoning before output…" : "Streaming live from local worker…"}<span class="stream-cursor"></span></div>`;
      return `
        <div class="live-stream-card">
          <div class="turn-head">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="pill pill-up"><span class="pulse-dot"></span>⚡ LIVE WORKER · ${esc(aws.role || "worker")}</span>
              <span class="chip mono">${esc(aws.id)}</span>
              ${aws.model ? `<span class="chip chip-model" title="${esc(aws.model)}">${esc(shortModelName(aws.model))}${aws.effort ? ` · ${esc(aws.effort)}` : ""}</span>` : ""}
              ${typeof aws.live_tok_s === "number" && aws.live_tok_s > 0 ? `<span class="toks-badge">⚡ ${aws.live_tok_s.toFixed(1)} t/s</span>` : ""}
              ${aws.tokens_est > 0 ? `<span class="chip">~${aws.tokens_est} tok</span>` : ""}
            </div>
            <div style="display:flex;align-items:center;gap:6px">
              <span class="turn-ts">LIVE 600ms</span>
              <button type="button" class="btn btn-sm" data-jump-src="${esc(aws.source || "mcp")}" data-jump-id="${esc(aws.id)}">Inspect</button>
            </div>
          </div>
          ${thinkBox}
          ${toolBox}
          ${textBox}
        </div>`;
    })
    .join("");
}

function scrollStreamToBottom(smooth = false): void {
  const stream = document.getElementById("chat-stream");
  if (!stream) return;
  stream.scrollTo({
    top: stream.scrollHeight,
    behavior: smooth ? "smooth" : "auto",
  });
  stickToBottom = true;
  showNewOutputPill = false;
  const pill = document.getElementById("jump-bottom-pill");
  if (pill) pill.style.display = "none";
}

function renderRollupAgentRow(a: LaneRollupAgent, keyPrefix: string, allowFilter: boolean): string {
  const dotCls =
    a.status_bucket === "active"
      ? "is-active"
      : a.status_bucket === "error"
      ? "is-err"
      : a.status_bucket === "done"
      ? "is-done"
      : "is-idle";
  const kindLabel =
    a.kind === "local_worker"
      ? `d${a.depth || 1}·${a.source}`
      : a.kind === "swarm_worker"
      ? "swarm"
      : "sub";
  const expKey = `${keyPrefix}:ag:${a.id}`;
  const isExp = expandedCollapseIds.has(expKey);
  const isFiltered = allowFilter && laneStreamAgentFilter === a.id;
  const tokBadge =
    typeof a.tok_s === "number" && a.tok_s > 0
      ? `<span class="toks-badge" style="font-size:10px;padding:0 5px">⚡ ${a.tok_s.toFixed(0)} t/s</span>`
      : "";
  const toolChip = a.active_tool ? `<span class="chip mono" style="color:#fcd34d">⚙ ${esc(a.active_tool)}</span>` : "";
  const hasOut = Boolean((a.latest_output || "").trim());
  const age = fmtAge(a.mtime);
  return `
    <div class="lr-agent-row ${isFiltered ? "is-selected" : ""}">
      <div class="lr-agent-main">
        <span class="lr-dot ${dotCls}" title="${esc(a.status)}"></span>
        <span class="chip mono" style="font-size:10px;padding:0 5px">${esc(kindLabel)}</span>
        <strong class="lr-agent-title" title="${esc(a.title)}">${esc(a.title)}</strong>
        ${a.model ? `<span class="chip chip-model" title="${esc(a.model)}">${esc(shortModelName(a.model))}</span>` : ""}
        ${tokBadge}
        ${toolChip}
        <span class="lr-agent-hl" title="${esc(a.latest_headline || "")}">${esc(a.latest_headline || a.status)}</span>
      </div>
      <div class="lr-agent-actions">
        ${age ? `<span class="mono" style="font-size:10px;color:var(--fg-muted)">${esc(age)}</span>` : ""}
        ${
          allowFilter
            ? `<button type="button" class="btn-mini ${isFiltered ? "is-on" : ""}" data-lane-agent="${esc(isFiltered ? "all" : a.id)}" title="Filter stream to this agent">${isFiltered ? "Filtered" : "Filter"}</button>`
            : ""
        }
        ${
          hasOut
            ? `<button type="button" class="btn-mini" data-collapse-key="${esc(expKey)}" title="Expand latest output inline">${isExp ? "Hide ▾" : "Read ▸"}</button>`
            : ""
        }
        <button type="button" class="btn-mini" data-jump-src="${esc(a.source)}" data-jump-id="${esc(a.id)}" title="Open full dedicated conversation">↗</button>
      </div>
    </div>
    ${
      isExp && hasOut
        ? `<div class="lr-agent-expanded">${renderMarkdownSafe(a.latest_output || "")}</div>`
        : ""
    }`;
}

function renderAllLanesRollupHtml(): string {
  if (allLanesLoading && !allLanesRollup) {
    return `<div class="empty-state">Gathering live roll-up across all lanes and subagents…</div>`;
  }
  const data = allLanesRollup;
  if (!data || !Array.isArray(data.lanes) || data.lanes.length === 0) {
    return `<div class="empty-state">No active lanes found yet. Click <strong>↻</strong> to refresh or start a local chat below.</div>`;
  }
  const lanes = data.lanes.filter((ln) => {
    if (allLanesFilter === "active") return ln.coord_active || ln.counts.active > 0;
    if (allLanesFilter === "errors") return ln.counts.error > 0;
    if (allLanesFilter === "agy") return ln.source === "agy";
    if (allLanesFilter === "claude") return ln.source === "claude";
    if (allLanesFilter === "codex") return ln.source === "codex";
    if (allLanesFilter === "local") return ln.source === "mcp" || ln.source === "pi" || ln.source === "gemini";
    return true;
  });

  const cntAgy = data.lanes.filter((l) => l.source === "agy").length;
  const cntCl = data.lanes.filter((l) => l.source === "claude").length;
  const cntCx = data.lanes.filter((l) => l.source === "codex").length;
  const cntLoc = data.lanes.filter((l) => l.source === "mcp" || l.source === "pi" || l.source === "gemini").length;

  const filterBar = `
    <div class="lr-topbar">
      <div class="lr-kpi-row">
        <span class="lr-kpi"><strong>${data.lane_count}</strong> Lanes</span>
        <span class="lr-kpi"><strong>${data.total_agents}</strong> Total Agents</span>
        <span class="lr-kpi is-green"><strong>${data.total_active}</strong> Active</span>
        ${data.total_local_tok_s > 0 ? `<span class="lr-kpi is-cyan"><strong>⚡ ${data.total_local_tok_s.toFixed(0)}</strong> Local t/s</span>` : ""}
      </div>
      <div class="view-pills" style="flex-wrap:wrap">
        <button type="button" class="view-pill ${allLanesFilter === "all" ? "is-active" : ""}" data-all-lanes-filter="all">All (${data.lanes.length})</button>
        <button type="button" class="view-pill ${allLanesFilter === "active" ? "is-active" : ""}" data-all-lanes-filter="active">⚡ Active (${data.lanes.filter((l) => l.coord_active || l.counts.active > 0).length})</button>
        <button type="button" class="view-pill ${allLanesFilter === "errors" ? "is-active" : ""}" data-all-lanes-filter="errors">✖ Err (${data.lanes.filter((l) => l.counts.error > 0).length})</button>
        ${cntAgy > 0 ? `<button type="button" class="view-pill ${allLanesFilter === "agy" ? "is-active" : ""}" data-all-lanes-filter="agy">AGY (${cntAgy})</button>` : ""}
        ${cntCl > 0 ? `<button type="button" class="view-pill ${allLanesFilter === "claude" ? "is-active" : ""}" data-all-lanes-filter="claude">Claude (${cntCl})</button>` : ""}
        ${cntCx > 0 ? `<button type="button" class="view-pill ${allLanesFilter === "codex" ? "is-active" : ""}" data-all-lanes-filter="codex">Codex (${cntCx})</button>` : ""}
        ${cntLoc > 0 ? `<button type="button" class="view-pill ${allLanesFilter === "local" ? "is-active" : ""}" data-all-lanes-filter="local">MCP/Pi (${cntLoc})</button>` : ""}
        <button type="button" class="btn btn-sm" id="btn-refresh-lanes-rollup" title="Refresh all lanes">↻</button>
      </div>
    </div>`;

  if (lanes.length === 0) {
    return `${filterBar}<div class="empty-state">No lanes match the selected filter.</div>`;
  }

  const cards = lanes
    .map((ln) => {
      const c = ln.counts;
      const age = fmtAge(ln.mtime);
      const coordExpKey = `alllanes:coord:${ln.lane_id}`;
      const coordExp = expandedCollapseIds.has(coordExpKey);
      const shownAgents: LaneRollupAgent[] = [
        ...(ln.active_agents || []).slice(0, 6),
        ...(ln.error_agents || []).slice(0, 3),
        ...(ln.recent_agents || []).slice(0, (ln.active_agents || []).length > 0 ? 3 : 5),
      ];
      const hiddenCount = Math.max(0, (c.total_agents - 1) - shownAgents.length);
      const groupedModels = new Map<string, number>();
      for (const [m, cnt] of Object.entries(ln.model_counts || {})) {
        const lbl = shortModelName(m);
        groupedModels.set(lbl, (groupedModels.get(lbl) || 0) + cnt);
      }
      const modelPills = Array.from(groupedModels.entries())
        .sort((a, b) => b[1] - a[1])
        .slice(0, 4)
        .map(([lbl, cnt]) => `<span class="chip chip-model">${cnt}× ${esc(lbl)}</span>`)
        .join("");
      const cliBadge = ln.cli_badge || (ln.source === "claude" ? "Claude Code" : ln.source === "codex" ? "Codex CLI" : ln.source === "mcp" ? "MCP Swarm" : ln.source.toUpperCase());
      const badgeCls = ln.source === "claude" ? "is-claude" : ln.source === "codex" ? "is-codex" : ln.source === "mcp" || ln.source === "pi" ? "is-localcli" : "is-agy";
      return `
        <div class="lr-lane-card ${c.active > 0 || ln.coord_active ? "is-live" : ""}">
          <div class="lr-lane-head">
            <div class="lr-lane-title-wrap">
              ${threadStatusPill(ln.status)}
              <span class="lr-cli-badge ${badgeCls}">${esc(cliBadge)}</span>
              <button type="button" class="lr-lane-title-btn" data-open-lane-stream="${esc(ln.lane_id)}" data-open-lane-src="${esc(ln.source || "agy")}" title="Open Unified Lane Stream for this lane">
                ${esc(ln.title)}
              </button>
              ${ln.model && ln.model !== "agy-app" ? `<span class="chip chip-model" title="${esc(ln.model)}">${esc(shortModelName(ln.model))}</span>` : ""}
              ${ln.coord_active_tool ? `<span class="chip mono" style="color:#fcd34d">⚙ ${esc(ln.coord_active_tool)}</span>` : ""}
              ${age ? `<span class="mono" style="font-size:11px;color:var(--fg-muted)">${esc(age)}</span>` : ""}
            </div>
            <div class="lr-lane-head-actions">
              <button type="button" class="btn btn-sm btn-primary" data-open-lane-stream="${esc(ln.lane_id)}" data-open-lane-src="${esc(ln.source || "agy")}">⚡ Lane Stream (${c.total_agents})</button>
              <button type="button" class="btn btn-sm" data-jump-src="${esc(ln.source || "agy")}" data-jump-id="${esc(ln.lane_id)}">Chat</button>
            </div>
          </div>
          ${
            ln.coord_headline
              ? `<div class="lr-coord-line">
                   <span class="chip" style="font-size:10px">Coordinator</span>
                   <span class="lr-coord-hl">${esc(ln.coord_headline)}</span>
                   ${ln.coord_latest_output ? `<button type="button" class="btn-mini" data-collapse-key="${esc(coordExpKey)}">${coordExp ? "Hide ▾" : "Read ▸"}</button>` : ""}
                 </div>
                 ${coordExp && ln.coord_latest_output ? `<div class="lr-agent-expanded">${renderMarkdownSafe(ln.coord_latest_output)}</div>` : ""}`
              : ""
          }
          <div class="lr-lane-meta-row">
            <span class="chip">${c.agy_subs} agy-subs</span>
            <span class="chip">${c.local_workers} local</span>
            ${c.active > 0 ? `<span class="pill pill-up" style="font-size:10px;padding:0 6px">${c.active} active</span>` : ""}
            ${c.done > 0 ? `<span class="chip" style="color:#34d399">✓ ${c.done} done</span>` : ""}
            ${c.error > 0 ? `<span class="pill pill-down" style="font-size:10px;padding:0 6px">✖ ${c.error} err</span>` : ""}
            ${c.board_posts > 0 ? `<span class="chip">📋 ${c.board_posts} board</span>` : ""}
            ${c.tok_s > 0 ? `<span class="toks-badge">⚡ ${c.tok_s.toFixed(0)} t/s</span>` : ""}
            ${modelPills}
          </div>
          ${
            shownAgents.length > 0
              ? `<div class="lr-agent-list">
                   ${shownAgents.map((a) => renderRollupAgentRow(a, `all:${ln.lane_id}`, false)).join("")}
                   ${
                     hiddenCount > 0
                       ? `<button type="button" class="lr-more-btn" data-open-lane-stream="${esc(ln.lane_id)}" data-open-lane-src="${esc(ln.source || "agy")}">+ ${hiddenCount} more agents in this lane — open ⚡ Lane Stream →</button>`
                       : ""
                   }
                 </div>`
              : ""
          }
        </div>`;
    })
    .join("");

  return `${filterBar}<div class="lr-lanes-grid">${cards}</div>`;
}

function renderLaneStreamHtml(
  th: ThreadSummary | undefined,
  lr: LaneRollup | undefined,
  msgs: ThreadMessage[],
  swarmPosts: SwarmBoardPost[],
  localWorkers: LocalWorkerSummary[],
  ls: LiveStreamState | undefined,
  aws: ActiveWorkerStream[],
  laneId: string
): string {
  const agents = lr?.agents || [];
  const subEvents = lr?.subagent_events || [];
  const groupedModels = new Map<string, number>();
  for (const [m, cnt] of Object.entries(lr?.model_counts || {})) {
    const lbl = shortModelName(m);
    groupedModels.set(lbl, (groupedModels.get(lbl) || 0) + cnt);
  }
  const modelPills = Array.from(groupedModels.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6)
    .map(([lbl, cnt]) => `<span class="chip chip-model">${cnt}× ${esc(lbl)}</span>`)
    .join("");

  const visibleAgents = laneRosterShowAll ? agents : agents.slice(0, 10);
  const hiddenAgents = Math.max(0, agents.length - visibleAgents.length);

  const summaryHeader = `
    <div class="lr-summary-box">
      <div class="lr-kpi-row">
        <span class="lr-kpi"><strong>${lr?.total_agents ?? 1}</strong> Agents in Lane</span>
        <span class="lr-kpi is-green"><strong>${lr?.active_count ?? 0}</strong> Active</span>
        <span class="lr-kpi"><strong>${lr?.done_count ?? 0}</strong> Done</span>
        ${(lr?.error_count ?? 0) > 0 ? `<span class="lr-kpi is-red"><strong>${lr?.error_count}</strong> Errors</span>` : ""}
        <span class="lr-kpi"><strong>${lr?.board_count ?? swarmPosts.length}</strong> Board</span>
        ${(lr?.total_local_tok_s ?? 0) > 0 ? `<span class="lr-kpi is-cyan"><strong>⚡ ${(lr?.total_local_tok_s || 0).toFixed(0)}</strong> t/s</span>` : ""}
        ${modelPills}
      </div>
      ${
        agents.length > 0
          ? `<div class="lr-agent-list" style="margin-top:8px">
               ${visibleAgents.map((a) => renderRollupAgentRow(a, `lane:${laneId}`, true)).join("")}
               ${
                 hiddenAgents > 0
                   ? `<button type="button" class="lr-more-btn" data-lane-roster-more="1">Show all ${agents.length} agents (+${hiddenAgents} more)</button>`
                   : agents.length > 10
                   ? `<button type="button" class="lr-more-btn" data-lane-roster-more="0">Collapse roster to top 10</button>`
                   : ""
               }
             </div>`
          : `<div style="font-size:12px;color:var(--fg-muted);margin-top:6px">No child subagents or local workers linked to this lane yet.</div>`
      }
    </div>`;

  // Build unified interleaved stream across Coordinator + ALL AGY Subagents + ALL Local Workers + Swarm Board
  interface UnifiedEvent {
    key: string;
    mtime: number;
    ts: string;
    agentId: string;
    agentLabel: string;
    source: string;
    kind: "coord" | "subagent" | "local" | "board" | "peer";
    depthTag: string;
    model: string;
    tokS?: number | null;
    isActive: boolean;
    isResult: boolean;
    isError: boolean;
    headline: string;
    text: string;
    toolSummary?: string;
  }

  const events: UnifiedEvent[] = [];
  const coordModel = th?.model_alias || th?.model || lr?.coord_model || "";
  const coordLabel = th?.title || "Coordinator";
  const coordActive = isRunningStatus(th?.status);

  msgs.forEach((m, i) => {
    const mt = m.mtime || parseIsoSec(m.ts) || 0;
    if (m.role === "assistant") {
      const txt = (m.text || "").trim();
      const tcCount = Array.isArray(m.tool_calls) ? m.tool_calls.length : 0;
      if (!txt && tcCount === 0) return;
      if (!txt && tcCount > 0 && laneStreamFilter !== "all") return;
      const toolSum = tcCount > 0 ? m.tool_calls!.map((tc) => tc.name || "tool").slice(0, 4).join(", ") : "";
      const hl = txt ? txt.split("\n").find((l) => l.trim().length > 6)?.replace(/^[#>*\-\s]+/, "").slice(0, 170) || txt.slice(0, 170) : `Tool calls: ${toolSum}`;
      events.push({
        key: `coord:${i}:${mt}`,
        mtime: mt,
        ts: m.ts || "",
        agentId: laneId,
        agentLabel: coordLabel,
        source: "agy",
        kind: "coord",
        depthTag: "d0·COORD",
        model: m.model || coordModel,
        isActive: coordActive,
        isResult: tcCount === 0 && txt.length >= 40,
        isError: false,
        headline: hl,
        text: txt || `Tool calls: ${toolSum}`,
        toolSummary: toolSum,
      });
    } else if (m.role === "system" && m.system_kind === "peer_message") {
      events.push({
        key: `peer:${i}:${mt}`,
        mtime: mt,
        ts: m.ts || "",
        agentId: m.sender_id || `peer-${i}`,
        agentLabel: m.sender_label || "Peer",
        source: "agy",
        kind: "peer",
        depthTag: "PEER",
        model: m.sender_model || m.model || "",
        isActive: false,
        isResult: true,
        isError: false,
        headline: (m.text || "").split("\n")[0]?.slice(0, 170) || "",
        text: m.text || "",
      });
    } else if (m.role === "system" && m.is_error) {
      events.push({
        key: `cerr:${i}:${mt}`,
        mtime: mt,
        ts: m.ts || "",
        agentId: laneId,
        agentLabel: coordLabel,
        source: "agy",
        kind: "coord",
        depthTag: "d0·ERR",
        model: coordModel,
        isActive: false,
        isResult: false,
        isError: true,
        headline: (m.text || "").slice(0, 170),
        text: m.text || "",
      });
    }
  });

  subEvents.forEach((se, i) => {
    events.push({
      key: `sub:${se.agent_id}:${i}:${se.mtime || 0}`,
      mtime: se.mtime || parseIsoSec(se.ts) || 0,
      ts: se.ts || "",
      agentId: se.agent_id,
      agentLabel: se.agent_title || se.agent_role || se.agent_id.slice(0, 8),
      source: "agy",
      kind: "subagent",
      depthTag: se.agent_kind === "swarm_worker" ? "d1·SWARM" : "d1·SUB",
      model: se.model || "",
      isActive: Boolean(se.active),
      isResult: Boolean(se.is_result),
      isError: Boolean(se.is_error),
      headline: se.headline || se.text.slice(0, 170),
      text: se.text || "",
      toolSummary: se.tool_summary,
    });
  });

  localWorkers.forEach((w, i) => {
    const stLow = (w.status || "").toLowerCase();
    const isAct = isRunningStatus(w.status);
    const isErr = stLow === "error" || stLow === "timeout" || stLow === "failed";
    const isRes = stLow === "done" || stLow === "turn_cap";
    const matchAg = agents.find((a) => a.id === w.id);
    const txt = (w.latest_output || "").trim() || `${w.role || w.source} (${w.status})`;
    events.push({
      key: `lw:${w.id}:${i}`,
      mtime: w.mtime || parseIsoSec(w.updated_utc) || 0,
      ts: w.updated_utc || "",
      agentId: w.id,
      agentLabel: w.title || w.id,
      source: w.source,
      kind: "local",
      depthTag: `d${matchAg?.depth || 1}·${(w.source || "mcp").toUpperCase()}`,
      model: w.model || "",
      tokS: w.tok_s ?? null,
      isActive: isAct,
      isResult: isRes,
      isError: isErr,
      headline: matchAg?.latest_headline || txt.split("\n")[0]?.slice(0, 170) || "",
      text: txt,
    });
  });

  swarmPosts.forEach((p, i) => {
    events.push({
      key: `brd:${p.seq || i}`,
      mtime: p.mtime || parseIsoSec(p.ts) || 0,
      ts: p.ts || "",
      agentId: `board:${p.agent}`,
      agentLabel: `@${p.agent}`,
      source: "agy",
      kind: "board",
      depthTag: `BOARD #${p.seq || i + 1}`,
      model: p.model || "",
      isActive: false,
      isResult: Boolean(p.is_done),
      isError: /blocked|fail|error/i.test(p.text || ""),
      headline: (p.text || "").split("\n")[0]?.slice(0, 170) || "",
      text: p.text || "",
    });
  });

  const filtered = events.filter((ev) => {
    if (laneStreamAgentFilter !== "all" && ev.agentId !== laneStreamAgentFilter) return false;
    if (laneStreamFilter === "active") return ev.isActive;
    if (laneStreamFilter === "results") return ev.isResult;
    if (laneStreamFilter === "errors") return ev.isError;
    if (laneStreamFilter === "local") return ev.kind === "local";
    if (laneStreamFilter === "board") return ev.kind === "board";
    return true;
  });

  filtered.sort((a, b) => (laneStreamNewestFirst ? b.mtime - a.mtime : a.mtime - b.mtime));
  const capped = filtered.slice(0, 160);

  const activeAgentObj = laneStreamAgentFilter !== "all" ? agents.find((a) => a.id === laneStreamAgentFilter) : null;
  const filterBar = `
    <div class="lr-filter-bar">
      <div class="view-pills">
        <button type="button" class="view-pill ${laneStreamFilter === "all" ? "is-active" : ""}" data-lane-filter="all">All (${events.length})</button>
        <button type="button" class="view-pill ${laneStreamFilter === "active" ? "is-active" : ""}" data-lane-filter="active">⚡ Active</button>
        <button type="button" class="view-pill ${laneStreamFilter === "results" ? "is-active" : ""}" data-lane-filter="results">✓ Results</button>
        <button type="button" class="view-pill ${laneStreamFilter === "errors" ? "is-active" : ""}" data-lane-filter="errors">✖ Errors</button>
        <button type="button" class="view-pill ${laneStreamFilter === "local" ? "is-active" : ""}" data-lane-filter="local">⚙ Local (${localWorkers.length})</button>
        <button type="button" class="view-pill ${laneStreamFilter === "board" ? "is-active" : ""}" data-lane-filter="board">📌 Board (${swarmPosts.length})</button>
      </div>
      <div style="display:flex;align-items:center;gap:6px">
        ${
          activeAgentObj
            ? `<button type="button" class="btn-mini is-on" data-lane-agent="all">✕ ${esc(activeAgentObj.title.slice(0, 26))}</button>`
            : ""
        }
        <button type="button" class="btn-mini" data-lane-compact="toggle" title="Toggle Full vs Compact outputs">${laneStreamCompact ? "Compact (340c)" : "Full Output"}</button>
        <button type="button" class="btn-mini" data-lane-sort="toggle" title="Toggle stream order">${laneStreamNewestFirst ? "Newest First ▾" : "Chronological ▴"}</button>
      </div>
    </div>`;

  const liveTop = [renderLiveStreamCard(ls, th), renderActiveWorkerStreams(aws)].filter(Boolean).join("");

  const cardsHtml =
    capped.length === 0
      ? `<div class="empty-state" style="padding:22px">No events match the current filter.</div>`
      : capped
          .map((ev) => {
            const expKey = `ls_ev:${ev.key}`;
            const isExp = expandedCollapseIds.has(expKey);
            const isLong = laneStreamCompact
              ? ev.text.length > 360 || ev.text.split("\n").length > 5
              : ev.text.length > 6000 || ev.text.split("\n").length > 80;
            const kindCls =
              ev.isError
                ? "ev-err"
                : ev.kind === "coord"
                ? "ev-coord"
                : ev.kind === "local"
                ? "ev-local"
                : ev.kind === "board"
                ? "ev-board"
                : ev.kind === "peer"
                ? "ev-peer"
                : "ev-sub";
            const previewText = isExp || !isLong ? ev.text : ev.text.slice(0, laneStreamCompact ? 340 : 5600).trimEnd() + "…";
            const tokChip =
              typeof ev.tokS === "number" && ev.tokS > 0
                ? `<span class="toks-badge" style="font-size:10px">⚡ ${ev.tokS.toFixed(0)} t/s</span>`
                : "";
            return `
              <div class="lr-ev-card ${kindCls}">
                <div class="lr-ev-head">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0">
                    <span class="chip mono lr-depth-tag">${esc(ev.depthTag)}</span>
                    <strong class="lr-ev-agent">${esc(ev.agentLabel)}</strong>
                    ${ev.model ? `<span class="chip chip-model" title="${esc(ev.model)}">${esc(shortModelName(ev.model))}</span>` : ""}
                    ${tokChip}
                    ${ev.isError ? `<span class="pill pill-down" style="font-size:9.5px;padding:0 5px">ERROR</span>` : ev.isResult ? `<span class="pill pill-up" style="font-size:9.5px;padding:0 5px">RESULT</span>` : ""}
                    ${ev.toolSummary ? `<span class="chip mono" style="font-size:10px;color:#fcd34d">⚙ ${esc(ev.toolSummary)}</span>` : ""}
                  </div>
                  <div style="display:flex;align-items:center;gap:6px;flex-shrink:0">
                    <span class="turn-ts">${esc((ev.ts || "").replace("T", " ").slice(0, 19) || fmtAge(ev.mtime))}</span>
                    ${
                      ev.kind === "subagent" || ev.kind === "local"
                        ? `<button type="button" class="btn-mini" data-jump-src="${esc(ev.source)}" data-jump-id="${esc(ev.agentId)}" title="Open dedicated conversation">↗</button>`
                        : ""
                    }
                  </div>
                </div>
                <div class="lr-ev-body">${renderMarkdownSafe(previewText)}</div>
                ${
                  isLong
                    ? `<div class="lr-ev-foot"><button type="button" class="btn-mini" data-collapse-key="${esc(expKey)}">${isExp ? "Collapse ▴" : `Expand full output (${fmtChars(ev.text.length)}) ▾`}</button></div>`
                    : ""
                }
              </div>`;
          })
          .join("");

  return `${summaryHeader}${filterBar}${liveTop}<div class="lr-stream-list">${cardsHtml}</div>`;
}

function renderRightStream(forceScrollBottom = false): void {
  const stream = document.getElementById("chat-stream");
  if (!stream || activeView !== "workspace") return;

  const distFromBottom = stream.scrollHeight - stream.scrollTop - stream.clientHeight;
  if (forceScrollBottom) {
    stickToBottom = true;
  } else if (stream.scrollHeight > stream.clientHeight) {
    stickToBottom = distFromBottom < 80;
  }

  streamPayloadStore.clear();
  let html = "";
  let newKey = "";

  if (rightSelection === "lanes_rollup") {
    const lrSig = allLanesRollup
      ? `${allLanesRollup.updated_utc || ""}:${allLanesRollup.lane_count}:${allLanesRollup.total_active}:${allLanesFilter}:${expandedCollapseIds.size}`
      : `loading:${allLanesLoading}`;
    newKey = `lanes_rollup:${lrSig}`;
    html = renderAllLanesRollupHtml();
  } else if (rightSelection === "consolidated") {
    if (legacyMode) {
      html = `
        <div class="empty-state">
          <h3>Local LLM Swarm (Compatibility Mode)</h3>
          <p>Start typing below to run local agents on Qwen4 (:8014) &amp; Flash-Next (:8012), or click <strong>⚡ Spawn Swarm</strong> for parallel multi-worker runs.</p>
        </div>`;
      newKey = "legacy-consolidated";
    } else if (consolidatedOutputs.length === 0) {
      html = `<div class="empty-state">No consolidated outputs yet. Start a new local chat or spawn a swarm below!</div>`;
      newKey = "empty-consolidated";
    } else {
      const ordered = [...consolidatedOutputs].reverse();
      newKey = `cons:${ordered.length}:${ordered[ordered.length - 1]?.ts || ""}:${isLinkedToChat()}`;
      html = ordered
        .map((o) => {
          const actHtml =
            o.kind === "worker_output" || o.kind === "assistant"
              ? renderCardStreamActions({
                  title: o.agy_lane_title || o.title || o.thread_id,
                  content: o.text,
                  source: o.source,
                  thread_id: o.thread_id,
                  model: o.model || "",
                  target_conv_id: o.agy_lane_id || undefined,
                })
              : "";
          return `
            <div class="output-card">
              <div class="output-card-head">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                  <span class="mono" style="color:var(--fg-muted)">${esc((o.ts || "").replace("T", " ").slice(0, 19))}</span>
                  <button type="button" class="link-btn" data-jump-src="${esc(o.source)}" data-jump-id="${esc(o.thread_id)}">
                    ${esc(o.agy_lane_title || o.title || o.thread_id)}
                  </button>
                  ${threadStatusPill(o.status)}
                  ${o.model ? `<span class="chip chip-model">${esc(shortModelName(o.model))}</span>` : ""}
                </div>
                <span class="chip">${esc(o.source)}</span>
              </div>
              ${renderMarkdownSafe(o.text)}
              ${actHtml}
            </div>`;
        })
        .join("");
    }
  } else if (rightSelection === "new_chat") {
    newKey = "new_chat";
    html = `
      <div class="empty-state" style="margin:auto;max-width:520px">
        <h3 style="margin:0 0 8px;color:var(--fg-primary)">Start a Local Conversation ($0 Cloud Quota)</h3>
        <p style="color:var(--fg-secondary);margin:0 0 12px">
          Default <strong>auto</strong> routing targets <strong>Qwen4 (:8014, DFlash2 B=8, effort=high, 32 slots)</strong> and overflows to <strong>Flash-Next (:8012, effort=medium, 2M ctx + vision)</strong>.
        </p>
        <div style="display:flex;flex-wrap:wrap;gap:6px;justify-content:center">
          <span class="chip">Role: ${esc(compRole)}</span>
          <span class="chip">Model: ${esc(compModel)}</span>
          <span class="chip">Backend: ${esc(compBackend)}</span>
        </div>
      </div>`;
  } else if (rightSelection === "thread") {
    const msgs: ThreadMessage[] = legacyMode
      ? fallbackThreads.find((x) => x.id === selectedThreadId)?.messages || []
      : selectedDetail?.messages || [];
    const swarmPosts: SwarmBoardPost[] = legacyMode ? [] : selectedDetail?.swarm_board || [];
    const localWorkers: LocalWorkerSummary[] = legacyMode ? [] : selectedDetail?.local_workers || [];
    const th = selectedDetail?.thread || threadsList.find((x) => x.id === selectedThreadId);
    const laneId = th?.agy_lane_id || selectedThreadId;
    const fallbackAgentLabel = th?.agent_label || th?.title || "Assistant";
    const fallbackModel = th?.model_alias || th?.model || "";

    if (!legacyMode && (!selectedDetail || selectedDetail.id !== selectedThreadId)) {
      html = `<div class="empty-state">Loading conversation turns…</div>`;
      newKey = `loading:${selectedThreadId}`;
    } else if (detailViewMode === "lane_stream" && (selectedSource === "agy" || selectedDetail?.lane_rollup || selectedSource === "claude" || selectedSource === "codex" || selectedSource === "gemini" || selectedSource === "mcp")) {
      const lr = selectedDetail?.lane_rollup;
      const ls = selectedDetail?.live_stream;
      const aws = selectedDetail?.active_worker_streams || [];
      const awsSig = aws.map((w) => `${w.id}:${w.thinking.length}:${w.text.length}:${w.active_tool}:${w.live_tok_s ?? ""}`).join("|");
      newKey = `lstream:${selectedThreadId}:${lr?.total_agents ?? 0}:${lr?.active_count ?? 0}:${lr?.subagent_events?.length ?? 0}:${msgs.length}:${swarmPosts.length}:${localWorkers.length}:${laneStreamFilter}:${laneStreamAgentFilter}:${laneStreamNewestFirst}:${laneStreamCompact}:${laneRosterShowAll}:${expandedCollapseIds.size}:${ls?.is_streaming ? `${ls.thinking.length}:${ls.text.length}:${ls.active_tool}` : "0"}:${awsSig}`;
      html = renderLaneStreamHtml(th, lr, msgs, swarmPosts, localWorkers, ls, aws, laneId);
    } else if (detailViewMode === "swarm_board" && selectedSource === "agy") {
      const agents = new Map<string, number>();
      for (const p of swarmPosts) {
        agents.set(p.agent, (agents.get(p.agent) || 0) + 1);
      }
      const rosterPills = [
        `<button type="button" class="view-pill ${swarmRosterFilter === "all" ? "is-active" : ""}" data-swarm-roster="all">All (${swarmPosts.length})</button>`,
        ...Array.from(agents.entries())
          .sort((a, b) => b[1] - a[1])
          .slice(0, 14)
          .map(
            ([ag, cnt]) =>
              `<button type="button" class="view-pill ${swarmRosterFilter === ag ? "is-active" : ""}" data-swarm-roster="${esc(ag)}">@${esc(ag)} (${cnt})</button>`
          ),
      ];
      const filteredPosts =
        swarmRosterFilter === "all"
          ? swarmPosts
          : swarmPosts.filter(
              (p) => p.agent === swarmRosterFilter || (p.mentions || []).includes(swarmRosterFilter)
            );
      const expectedSb = selectedDetail?.swarm_board_total || th?.swarm_board_count || 0;
      newKey = `sb:${selectedThreadId}:${swarmPosts.length}:${expectedSb}:${swarmRosterFilter}:${isLinkedToChat()}`;
      html =
        swarmPosts.length === 0
          ? expectedSb > 0
            ? `<div class="empty-state">
                <div>Lane reports <strong>${expectedSb}</strong> Swarm Board posts, but the detail payload returned 0 (stale MCP server process or transient timeout). Reload the <code>local-llm-swarm</code> MCP server or click Retry.</div>
                <div style="margin-top:10px"><button type="button" class="btn btn-sm" id="btn-retry-thread-detail">↻ Retry Swarm Board</button></div>
              </div>`
            : `<div class="empty-state">No Swarm Board posts recorded for this conversation.</div>`
          : `<div class="swarm-filter-bar">${rosterPills.join("")}</div>` +
            filteredPosts.map((p) => renderSwarmPostCard(p, laneId, true)).join("");
    } else if (msgs.length === 0 && swarmPosts.length === 0 && localWorkers.length === 0 && !selectedDetail?.live_stream?.is_streaming && !isRunningStatus(th?.status)) {
      html = `<div class="empty-state">No parsed turns yet. Try switching to Full Trace or inspect raw log.</div>`;
      newKey = `empty:${selectedThreadId}`;
    } else {
      type TimelineItem =
        | { kind: "msg"; mtime: number; order: number; msg: ThreadMessage; idx: number }
        | { kind: "swarm"; mtime: number; order: number; post: SwarmBoardPost }
        | { kind: "worker"; mtime: number; order: number; worker: LocalWorkerSummary };

      const timeline: TimelineItem[] = [];
      const hasVisibleFinalAsst = msgs.some(
        (m) =>
          m.role === "assistant" &&
          !(Array.isArray(m.tool_calls) && m.tool_calls.length > 0) &&
          (m.text || "").trim().length > 0
      );
      let prevMt = 0;
      msgs.forEach((m, i) => {
        const mt = m.mtime || parseIsoSec(m.ts) || prevMt + 0.001;
        prevMt = mt;
        if (detailViewMode === "consolidated") {
          const isToolOnlyAsst = m.role === "assistant" && Array.isArray(m.tool_calls) && m.tool_calls.length > 0;
          const allowWorkWhenEmpty = !hasVisibleFinalAsst && (m.role === "tool" || m.is_tool_batch || isToolOnlyAsst || m.role === "thinking");
          if ((m.role !== "user" && m.role !== "assistant" && !(m.role === "system" && m.is_error) && !allowWorkWhenEmpty) || (isToolOnlyAsst && hasVisibleFinalAsst)) return;
        }
        timeline.push({ kind: "msg", mtime: mt, order: i, msg: m, idx: i });
      });

      if (selectedSource === "agy") {
        swarmPosts.forEach((p, i) => {
          if (detailViewMode === "consolidated" && !p.is_done) return;
          timeline.push({ kind: "swarm", mtime: p.mtime || 0, order: 10000 + (p.seq || i), post: p });
        });
        localWorkers.forEach((w, i) => {
          const stLow = (w.status || "").toLowerCase();
          if (detailViewMode === "consolidated" && stLow !== "done" && stLow !== "turn_cap") return;
          timeline.push({ kind: "worker", mtime: w.mtime || 0, order: 20000 + i, worker: w });
        });
      }

      timeline.sort((a, b) => (a.mtime !== b.mtime ? a.mtime - b.mtime : a.order - b.order));
      const ls = selectedDetail?.live_stream;
      const aws = selectedDetail?.active_worker_streams || [];
      const awsSig = aws.map((w) => `${w.id}:${w.thinking.length}:${w.text.length}:${w.active_tool}:${w.live_tok_s ?? ""}`).join("|");
      newKey = `th:${selectedThreadId}:${detailViewMode}:${msgs.length}:${swarmPosts.length}:${localWorkers.length}:${expandedCollapseIds.size}:${showAllThinking}:${isLinkedToChat()}:${ls?.is_streaming ? `${ls.thinking.length}:${ls.text.length}:${ls.active_tool}:${ls.live_tok_s}` : "0"}:${awsSig}`;

      const renderedChunks: string[] = [];
      const lrBanner = selectedDetail?.lane_rollup;
      if (lrBanner && lrBanner.total_agents > 1 && detailViewMode === "unified") {
        renderedChunks.push(`
          <div class="lr-pulse-banner">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0">
              <strong style="color:#bae6fd">⚡ Lane Swarm Pulse:</strong>
              <span><strong>${lrBanner.total_agents}</strong> agents</span>
              ${lrBanner.active_count > 0 ? `<span class="pill pill-up" style="font-size:10px;padding:0 6px">${lrBanner.active_count} active</span>` : ""}
              ${lrBanner.error_count > 0 ? `<span class="pill pill-down" style="font-size:10px;padding:0 6px">${lrBanner.error_count} err</span>` : ""}
              ${lrBanner.total_local_tok_s > 0 ? `<span class="toks-badge" style="font-size:10px">⚡ ${lrBanner.total_local_tok_s.toFixed(0)} t/s</span>` : ""}
              <span style="font-size:11.5px;color:var(--fg-secondary)">See all subagents, local workers &amp; board posts interleaved in one view</span>
            </div>
            <button type="button" class="btn btn-sm btn-primary" data-view-mode="lane_stream">Open ⚡ Lane Stream →</button>
          </div>`);
      }
      let ti = 0;
      while (ti < timeline.length) {
        const item = timeline[ti];
        if (item.kind === "msg" && (detailViewMode === "unified" || (detailViewMode === "consolidated" && !hasVisibleFinalAsst))) {
          const nextItem = timeline[ti + 1];
          const nextMsg = nextItem && nextItem.kind === "msg" ? nextItem.msg : undefined;
          if (isWorkingStepMessage(item.msg, nextMsg)) {
            const group: ThreadMessage[] = [item.msg];
            let tj = ti + 1;
            while (tj < timeline.length && timeline[tj].kind === "msg") {
              const curM = (timeline[tj] as { kind: "msg"; msg: ThreadMessage }).msg;
              const nxtItem = timeline[tj + 1];
              const nxtM = nxtItem && nxtItem.kind === "msg" ? nxtItem.msg : undefined;
              if (!isWorkingStepMessage(curM, nxtM)) break;
              group.push(curM);
              tj += 1;
            }
            const hasLaterWorking = timeline
              .slice(tj)
              .some(
                (it) =>
                  it.kind === "msg" &&
                  (it.msg.role === "tool" ||
                    it.msg.is_tool_batch ||
                    (it.msg.role === "assistant" && Array.isArray(it.msg.tool_calls) && it.msg.tool_calls.length > 0))
              );
            const autoExp = (!hasVisibleFinalAsst || isRunningStatus(th?.status)) && !hasLaterWorking;
            renderedChunks.push(renderWorkingStepsAccordion(group, selectedThreadId, ti, autoExp));
            ti = tj;
            continue;
          }
        }
        if (item.kind === "msg") {
          renderedChunks.push(
            renderMessageItem(item.msg, selectedThreadId, item.idx, detailViewMode, fallbackAgentLabel, fallbackModel)
          );
        } else if (item.kind === "swarm") {
          renderedChunks.push(renderSwarmPostCard(item.post, laneId, false));
        } else {
          renderedChunks.push(renderLocalWorkerCard(item.worker, laneId));
        }
        ti += 1;
      }

      const liveCard = renderLiveStreamCard(ls, th);
      if (liveCard) renderedChunks.push(liveCard);
      const workerStreamsHtml = renderActiveWorkerStreams(aws);
      if (workerStreamsHtml) renderedChunks.push(workerStreamsHtml);

      html = renderedChunks.filter(Boolean).join("");
      if (!html && isRunningStatus(th?.status)) {
        html = `<div class="empty-state">Worker is running — waiting for first tokens…</div>`;
      }

      if (detailViewMode === "trace" && selectedDetail?.raw_log_tail) {
        html += renderCollapsibleChip(
          `${selectedThreadId}:raw-log`,
          "tool",
          "Raw Worker Log Tail",
          selectedDetail.raw_log_tail
        );
      }
    }
  }

  const isTopFirstView =
    rightSelection === "lanes_rollup" ||
    (rightSelection === "thread" && detailViewMode === "lane_stream" && laneStreamNewestFirst);
  const prevCount = lastMessageCount;
  const curCount = (selectedDetail?.messages?.length || 0) + (selectedDetail?.swarm_board?.length || 0) || consolidatedOutputs.length;
  const changed = newKey !== lastRenderedStreamKey || stream.innerHTML === "";
  if (changed) {
    lastRenderedStreamKey = newKey;
    lastMessageCount = curCount;
    const prevScrollTop = stream.scrollTop;
    stream.innerHTML = html;
    if (isTopFirstView) {
      stream.scrollTop = forceScrollBottom ? 0 : prevScrollTop;
      showNewOutputPill = false;
    } else if (stickToBottom || forceScrollBottom) {
      stream.scrollTop = stream.scrollHeight;
      showNewOutputPill = false;
    } else {
      stream.scrollTop = prevScrollTop;
      if (curCount > prevCount) showNewOutputPill = true;
    }
  }

  const jumpPill = document.getElementById("jump-bottom-pill");
  if (jumpPill) {
    jumpPill.style.display = !isTopFirstView && showNewOutputPill && !stickToBottom ? "inline-flex" : "none";
  }
}

function renderComposerControls(): void {
  const topEl = document.getElementById("composer-top-slot");
  const sendBtn = document.getElementById("btn-send-composer") as HTMLButtonElement | null;
  if (sendBtn) {
    sendBtn.disabled = isSending;
    sendBtn.textContent = isSending ? "Sending…" : "Send";
  }
  if (!topEl) return;

  const canReply = rightSelection === "thread" && (selectedSource === "mcp" || legacyMode);
  const childTarget =
    selectedThreadId && rightSelection === "thread"
      ? `↳ Child of ${selectedThreadId.slice(0, 14)}`
      : "Spawn Child Subagent";

  const whyLine = Array.isArray(adaptiveDecision?.why) && adaptiveDecision.why.length > 0
    ? `${adaptiveDecision.preset || "adaptive"}: ${String(adaptiveDecision.why[adaptiveDecision.why.length - 1] || adaptiveDecision.why[0])}`
    : adaptiveStatus?.policy?.preset
    ? `policy: ${String(adaptiveStatus.policy.preset)} (lane ${getActiveLane8()})`
    : "";

  topEl.innerHTML = `
    <div class="composer-mode-toggle">
      ${
        canReply
          ? `<button type="button" class="view-pill ${composerMode === "reply" ? "is-active" : ""}" data-comp-mode="reply">Mode: Reply</button>`
          : ""
      }
      <button type="button" class="view-pill ${composerMode === "spawn_child" ? "is-active" : ""}" data-comp-mode="spawn_child" ${
    !selectedThreadId || rightSelection !== "thread" ? "disabled" : ""
  }>${esc(childTarget)}</button>
      <button type="button" class="view-pill ${composerMode === "new_chat" ? "is-active" : ""}" data-comp-mode="new_chat">New Local Chat</button>
    </div>
    ${whyLine ? `<span class="why-pill" title="${esc((adaptiveDecision?.why || []).join("\n"))}">🧭 ${esc(whyLine)}</span>` : ""}
    <span style="color:var(--fg-muted)">Enter to send · Shift+Enter newline</span>`;

  const advBtn = document.getElementById("btn-toggle-advanced");
  if (advBtn) advBtn.textContent = `⚙ Advanced ${advancedDrawerOpen ? "▴" : "▾"}`;
  const behBtn = document.getElementById("btn-toggle-behavior");
  if (behBtn) behBtn.textContent = `🧭 Behavior ${behaviorDrawerOpen ? "▴" : "▾"}`;

  const advEl = document.getElementById("composer-advanced-drawer");
  if (advEl) advEl.style.display = advancedDrawerOpen ? "flex" : "none";

  const behSlot = document.getElementById("composer-behavior-slot");
  if (behSlot) {
    if (!behaviorDrawerOpen) {
      behSlot.style.display = "none";
      behSlot.innerHTML = "";
    } else {
      const pol = adaptiveStatus?.policy || adaptiveDecision || {};
      const activePreset = String(pol.preset || adaptiveDecision?.preset || "optimal_adaptive");
      const degraded: any[] = Array.isArray(adaptiveStatus?.degraded_buckets) ? adaptiveStatus.degraded_buckets : [];
      const presetPills = [
        ["optimal_adaptive", "Adaptive Optimal"],
        ["interleaved_midthink", "Interleaved Mid-Think"],
        ["hyperthink_rigorous", "Hyper-Think"],
        ["pure_local_cooperative", "Cooperative Dual"],
        ["fast_scout", "Fast Scout"],
        ["neon_collaborative", "Neon Collab"],
      ];
      const degText =
        degraded.length > 0
          ? degraded
              .slice(0, 4)
              .map((d: any) =>
                typeof d === "string"
                  ? d
                  : `${d.bucket || d.role || "?"} ${d.model || ""}@${d.effort || ""} (${Math.round((d.timeout_rate || 0) * 100)}% TO)`,
              )
              .join(" · ")
          : "No degraded buckets flagged";
      behSlot.style.display = "flex";
      behSlot.innerHTML = `
        <div class="behavior-drawer">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <strong>🧭 Session Behavior &amp; Priors (lane <span class="mono">${esc(getActiveLane8())}</span> · preset <span class="mono">${esc(activePreset)}</span>)</strong>
            <div style="display:flex;gap:4px;flex-wrap:wrap">
              ${presetPills
                .map(
                  ([pv, pl]) =>
                    `<button type="button" class="btn-mini ${activePreset === pv ? "is-on" : ""}" data-behavior-preset="${esc(pv)}">${esc(pl)}</button>`,
                )
                .join("")}
              <button type="button" class="btn-mini" data-behavior-preset="reset">Reset</button>
            </div>
          </div>
          <div style="color:var(--fg-muted)">
            Priors (${esc(adaptiveStatus?.priors_jobs_mined ?? "live")} jobs): ${esc(degText)}
          </div>
          ${
            Array.isArray(adaptiveDecision?.why) && adaptiveDecision.why.length > 0
              ? `<div class="mono" style="font-size:10px;color:#cbd5e1">${adaptiveDecision.why.map((w: any) => esc(String(w))).join(" | ")}</div>`
              : ""
          }
        </div>`;
    }
  }

  const lblModel = document.getElementById("lbl-comp-model");
  if (lblModel) {
    lblModel.textContent = isComposerOrchestrating() ? "Orch Model" : "Model";
  }

  const subRow = document.getElementById("subagent-selectors-row");
  if (subRow) {
    const showSub = isComposerOrchestrating() || topologyPreset === "custom";
    subRow.style.display = showSub ? "flex" : "none";
  }

  const syncVal = (id: string, v: string) => {
    const node = document.getElementById(id) as HTMLSelectElement | HTMLInputElement | null;
    if (node && document.activeElement !== node && node.value !== v) node.value = v;
  };
  syncVal("sel-topology", topologyPreset);
  syncVal("sel-exec-mode", compExecMode);
  syncVal("sel-model", compModel);
  syncVal("sel-effort", compEffort);
  syncVal("sel-backend", compBackend);
  syncVal("sel-role", compRole);
  syncVal("sel-sub-model", compSubModel);
  syncVal("sel-sub-effort", compSubEffort);
  syncVal("sel-sub-backend", compSubBackend);
  syncVal("sel-sub-max", String(compMaxChildren));
  const chkVerify = document.getElementById("chk-comp-verify") as HTMLInputElement | null;
  if (chkVerify) chkVerify.checked = compVerify;

  const caSlot = document.getElementById("custom-api-slot");
  if (caSlot) {
    if (compBackend === "custom-api") {
      if (caSlot.style.display !== "flex" || !document.getElementById("ca-base-url")) {
        caSlot.style.display = "flex";
        caSlot.innerHTML = `
          <div class="custom-api-row" style="width:100%">
            <label class="sel-group">Endpoint URL
              <input id="ca-base-url" type="text" class="ca-input" style="width:190px" placeholder="https://api.openai.com/v1" value="${esc(caBaseUrl)}" />
            </label>
            <label class="sel-group">Model ID
              <input id="ca-model" type="text" class="ca-input" style="width:130px" placeholder="gpt-5 / qwen4" value="${esc(caModel)}" />
            </label>
            <label class="sel-group">API Type
              <select id="ca-protocol" class="sel-input">
                <option value="openai" ${caProtocol === "openai" ? "selected" : ""}>openai</option>
                <option value="anthropic" ${caProtocol === "anthropic" ? "selected" : ""}>anthropic</option>
              </select>
            </label>
            <label class="sel-group">Auth
              <select id="ca-auth-mode" class="sel-input">
                <option value="local_lan_no_auth" ${caAuthMode === "local_lan_no_auth" ? "selected" : ""}>Local LAN (no key)</option>
                <option value="api_key_env" ${caAuthMode === "api_key_env" ? "selected" : ""}>Env Var Name</option>
                <option value="orchee_secret_name" ${caAuthMode === "orchee_secret_name" ? "selected" : ""}>Orchee Secret Name</option>
              </select>
            </label>
            ${
              caAuthMode === "local_lan_no_auth"
                ? ""
                : `<label class="sel-group">Secret/Env Name
                    <input id="ca-auth-ref" type="text" class="ca-input" style="width:135px" placeholder="${caAuthMode === "api_key_env" ? "OPENAI_API_KEY" : "openai_api_key"}" value="${esc(caAuthRef)}" />
                  </label>`
            }
          </div>`;
      }
    } else {
      caSlot.style.display = "none";
      caSlot.innerHTML = "";
    }
  }
}

function renderErrorBanner(): void {
  const el = document.getElementById("banners-slot");
  if (!el) return;
  const parts: string[] = [];
  if (legacyMode && !legacyBannerDismissed) {
    parts.push(`
      <div class="warn-banner">
        <span>Reload <code>local-llm-swarm</code> in Plugins Manager once to enable persistent multi-turn thread history &amp; hierarchical AGY-tree sync.</span>
        <button type="button" class="btn btn-sm" id="btn-dismiss-legacy">Dismiss</button>
      </div>`);
  }
  if (lastError) {
    parts.push(`<div class="err-banner">${esc(lastError)}</div>`);
  }
  el.innerHTML = parts.join("");
}

function syncViewSlots(): void {
  const wsBtn = document.getElementById("mode-btn-ws");
  const flBtn = document.getElementById("mode-btn-fleet");
  const geBtn = document.getElementById("mode-btn-gestalt");
  if (wsBtn) wsBtn.classList.toggle("is-active", activeView === "workspace");
  if (flBtn) flBtn.classList.toggle("is-active", activeView === "fleet");
  if (geBtn) geBtn.classList.toggle("is-active", activeView === "gestalt");

  const wsBody = document.getElementById("workspace-body-slot");
  const flSlot = document.getElementById("fleet-pane-slot");
  const geSlot = document.getElementById("gestalt-pane-slot");
  if (wsBody) wsBody.style.display = activeView === "workspace" ? "flex" : "none";
  if (flSlot) flSlot.style.display = activeView === "fleet" ? "flex" : "none";
  if (geSlot) geSlot.style.display = activeView === "gestalt" ? "flex" : "none";
}

function renderWorkspaceParts(): void {
  syncViewSlots();
  renderErrorBanner();
  renderSidebarList();
  renderRightHeader();
  renderSubagentsBar();
  renderRightStream(false);
  renderComposerControls();
}

// ---------------------------------------------------------------------------
// Fleet & Engines Renderer
// ---------------------------------------------------------------------------
function renderEngineCard(e: EngineRow): string {
  const m = e.metrics || {};
  const tokS = typeof m.gen_throughput_tok_s === "number" ? `${m.gen_throughput_tok_s.toFixed(1)}` : "-";
  const reqs =
    typeof m.running_reqs === "number" || typeof m.queued_reqs === "number"
      ? `${m.running_reqs ?? 0} / ${m.queued_reqs ?? 0}`
      : "-";
  const cacheHit = typeof m.cache_hit_rate_pct === "number" ? `${m.cache_hit_rate_pct.toFixed(1)}%` : "-";

  let kvBlock = "";
  if (typeof m.kv_usage_pct === "number") {
    const pct = Math.max(0, Math.min(100, m.kv_usage_pct));
    const kvDetail = [
      `${pct.toFixed(1)}%`,
      m.kv_total_human ? `pool ${m.kv_total_human}` : "",
      typeof m.kv_memory_gb === "number" ? `${m.kv_memory_gb.toFixed(1)} GB` : "",
    ]
      .filter(Boolean)
      .join(" · ");
    kvBlock = `
      <div class="kv-wrap">
        <div class="kv-head"><span>KV Cache</span><span class="mono">${esc(kvDetail)}</span></div>
        <div class="kv-bar"><div class="kv-fill" style="width:${pct.toFixed(1)}%"></div></div>
      </div>`;
  } else if (m.json_metrics) {
    const jm = m.json_metrics;
    kvBlock = `
      <div class="kv-head">
        <span>Cascade Proxy Counters</span>
        <span class="mono">reqs=${esc(jm["requests_total"] ?? "-")} · med=${esc(jm["route_us_median"] ?? "-")} µs</span>
      </div>`;
  }

  return `
    <div class="engine-card ${e.up ? "is-up" : "is-down"}">
      <div class="engine-top">
        <div>
          <div class="engine-name"><span>${esc(e.alias)}</span>${tierBadge(e.tier)}</div>
          <div class="engine-node">${esc(e.node)} · ${esc(e.gpu)}</div>
        </div>
        ${statusPill(e)}
      </div>
      <div class="meta-row">
        <span class="chip">${esc(e.primary_model)}</span>
        <span class="chip">${esc(e.ctx_human)} ctx</span>
        <span class="chip">${esc(e.display_endpoint)}</span>
      </div>
      <div class="metrics-grid">
        <div class="metric-cell"><span class="metric-k">Decode tok/s</span><span class="metric-v">${esc(tokS)}</span></div>
        <div class="metric-cell"><span class="metric-k">Reqs (R/Q)</span><span class="metric-v">${esc(reqs)}</span></div>
        <div class="metric-cell"><span class="metric-k">Hit / Probe</span><span class="metric-v">${esc(cacheHit)} · ${fmtNum(e.probe_ms, "ms", 0)}</span></div>
      </div>
      ${kvBlock}
      ${!e.up && e.error ? `<div class="engine-node mono">${esc(e.error)}</div>` : ""}
    </div>`;
}

function renderFleetSection(): void {
  const el = document.getElementById("fleet-pane-slot");
  if (!el || activeView !== "fleet") return;

  const snap = currentSnapshot;
  const sum = snap?.summary;
  const kpis = snap
    ? `
      <div class="kpi-grid">
        <div class="kpi-card">
          <span class="kpi-label">Core Engines</span>
          <span class="kpi-value">${esc(sum?.up_required)}/${esc(sum?.total_required)}</span>
          <span class="kpi-sub">${esc(sum?.up_total)}/${esc(sum?.total_endpoints)} incl. optional</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Aggregate Decode</span>
          <span class="kpi-value">${fmtNum(sum?.aggregate_gen_tok_s, "", 1)} <span style="font-size:12px;color:var(--fg-secondary)">tok/s</span></span>
          <span class="kpi-sub">Live SGLang / Cascade</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">In-Flight Reqs</span>
          <span class="kpi-value">${esc(sum?.running_reqs)} / ${esc(sum?.queued_reqs)}</span>
          <span class="kpi-sub">Running / Queued</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Active pi Workers</span>
          <span class="kpi-value">${esc(sum?.active_pi_workers)}</span>
          <span class="kpi-sub">Local CLI &amp; subagents</span>
        </div>
      </div>`
    : `<div class="panel"><div class="empty-state">Probing Zeta &amp; Delta engines…</div></div>`;

  const enginesHtml = snap
    ? `<div class="engine-grid">${snap.engines.map(renderEngineCard).join("")}</div>`
    : "";

  const routeResHtml = currentRoute
    ? `
      <div class="route-result">
        <div class="route-top">
          ${tierBadge(currentRoute.tier)}
          <span class="chip">${esc(currentRoute.recommended_model)} (${esc(currentRoute.recommended_model_id)})</span>
          <span class="chip">score ${currentRoute.score.toFixed(4)}</span>
          <span class="chip">${currentRoute.route_us.toFixed(1)} µs</span>
        </div>
        <div class="engine-node">${esc(currentRoute.reason)}</div>
      </div>`
    : "";

  const jobsHtml =
    subagentJobs.length === 0
      ? `<div class="empty-state">No async subagent jobs recorded yet.</div>`
      : `
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Job</th><th>Role</th><th>Model</th><th>Status</th><th>Elapsed</th><th>Actions</th></tr>
            </thead>
            <tbody>
              ${subagentJobs
                .slice(0, 20)
                .map(
                  (j) => `
                <tr>
                  <td class="mono"><button type="button" class="link-btn" data-jump-src="mcp" data-jump-id="${esc(j.job_id)}">${esc(j.job_id)}</button></td>
                  <td><span class="chip">${esc(j.role)}</span></td>
                  <td class="mono">${esc(j.model)} (${esc(j.effort)})</td>
                  <td>${threadStatusPill(j.status)}</td>
                  <td class="mono">${typeof j.elapsed_s === "number" ? `${j.elapsed_s.toFixed(1)}s` : "-"}</td>
                  <td>
                    ${
                      isRunningStatus(j.status)
                        ? `<button type="button" class="btn btn-sm btn-danger" data-stop-id="${esc(j.job_id)}" data-action="local_subagent_cancel">Cancel</button>`
                        : `<button type="button" class="btn btn-sm" data-jump-src="mcp" data-jump-id="${esc(j.job_id)}">Inspect</button>`
                    }
                  </td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>`;

  const workers = snap?.active_pi_workers || [];
  const workersHtml =
    workers.length === 0
      ? `<div class="empty-state">No active local <code>pi</code> processes detected right now.</div>`
      : `
        <div class="table-wrap">
          <table>
            <thead><tr><th>PID</th><th>Mode</th><th>Model</th><th>Elapsed</th><th>CPU</th><th>RSS</th><th>Parent</th></tr></thead>
            <tbody>
              ${workers
                .map(
                  (w) => `
                <tr>
                  <td class="mono">${esc(w.pid)}</td>
                  <td><span class="chip">${esc(w.mode)}</span></td>
                  <td class="mono">${esc(w.model)}</td>
                  <td class="mono">${esc(w.elapsed)}</td>
                  <td class="mono">${fmtNum(w.cpu_pct, "%", 1)}</td>
                  <td class="mono">${fmtNum(w.rss_mb, " MB", 0)}</td>
                  <td class="mono">${esc(w.parent_badge || "-")}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>`;

  el.innerHTML = `
    <div class="fleet-scroll">
      ${kpis}
      <div>
        <div class="section-head"><span class="section-title">Dual-GPU &amp; Delta Local Serving Engines</span></div>
        ${enginesHtml}
      </div>
      <div class="panel">
        <div class="section-head" style="margin-bottom:0">
          <span class="section-title">Async Local Subagents</span>
          <button type="button" class="btn btn-sm" id="btn-refresh-subagents" data-tool="local_subagent_status">Refresh Jobs</button>
        </div>
        ${jobsHtml}
      </div>
      <div class="panel">
        <div class="section-head" style="margin-bottom:0">
          <span class="section-title">E-Means 64 Zero-Backbone Cascade Router (~150 µs)</span>
        </div>
        <div class="router-row">
          <textarea id="route-prompt" class="router-input" rows="2" placeholder="Paste any prompt to test Tier 1 / Tier 2 / Tier 3 routing…">${esc(routePromptText)}</textarea>
          <button type="button" id="btn-route" class="btn" ${isRouting ? "disabled" : ""}>${isRouting ? "Routing…" : "Route"}</button>
        </div>
        ${routeResHtml}
      </div>
      <div class="panel">
        <div class="section-head" style="margin-bottom:0"><span class="section-title">Active Local pi Processes</span></div>
        ${workersHtml}
      </div>
    </div>`;
}

function renderGestaltSection(): void {
  const el = document.getElementById("gestalt-pane-slot");
  if (!el) return;

  const snap = gestaltSnapshot;
  const lanes = agyLanes.length > 0 ? agyLanes : (snap?.active_lanes || []);
  const laneOptions = [
    `<option value="" ${!gestaltLaneId ? "selected" : ""}>(Cluster Only / No Lane)</option>`,
    ...lanes.map(
      (l) =>
        `<option value="${esc(l.id)}" ${gestaltLaneId === l.id ? "selected" : ""}>${esc(l.title || l.id.slice(0, 12))} (${esc(l.id.slice(0, 8))})</option>`
    ),
  ].join("");

  const backendsHtml = (snap?.handoff_backends || [])
    .map(
      (b) =>
        `<span class="pill ${b.available ? "pill-up" : "pill-muted"}" title="${esc(b.path || b.id)}"><span class="dot"></span>${esc(b.id)}</span>`
    )
    .join("");

  const skillsHtml =
    (snap?.matched_skills || []).length > 0
      ? (snap?.matched_skills || [])
          .map(
            (s) =>
              `<span class="skill-chip" title="${esc(s.path)}: ${esc(s.description)}"><span>✦ ${esc(s.name)}</span></span>`
          )
          .join("")
      : `<span style="color:var(--fg-muted);font-size:11.5px">No specific domain skills matched yet (${esc(snap?.skills_count ?? 0)} indexed).</span>`;

  const receiptsHtml =
    (snap?.lane_receipts || []).length > 0
      ? (snap?.lane_receipts || [])
          .slice(-8)
          .reverse()
          .map(
            (r) =>
              `<div class="step-row">
                <div style="display:flex;justify-content:space-between;gap:8px;font-size:11px">
                  <span><strong>${esc(r.role || "worker")}</strong> · <code>${esc(r.job_id || "-")}</code></span>
                  <span class="mono" style="color:var(--fg-muted)">${esc(r.status || "")} · ${esc(String(r.ts_utc || "").slice(11, 19))}</span>
                </div>
                <div style="color:var(--fg-secondary);font-size:11.5px">${esc(r.summary || "")}</div>
              </div>`
          )
          .join("")
      : `<div style="color:var(--fg-muted);font-size:11.5px">No persisted receipts for this lane yet.</div>`;

  el.innerHTML = `
    <div class="gestalt-scroll">
      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
        <div style="display:flex;align-items:center;gap:8px">
          <span class="ws-title">Cluster &amp; Lane Gestalt</span>
          <span class="pill pill-accent">${esc(snap?.skills_count ?? 0)} Skills Indexed</span>
        </div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <label class="sel-group" style="font-size:11px">Lane
            <select id="gestalt-lane-select" class="sel-input" style="max-width:240px">${laneOptions}</select>
          </label>
          <button type="button" class="btn btn-sm" id="btn-refresh-gestalt" ${gestaltLoading ? "disabled" : ""}>${gestaltLoading ? "Loading…" : "↻ Refresh"}</button>
          <button type="button" class="btn btn-sm" id="btn-back-workspace">← Back to Workspace</button>
        </div>
      </div>
      ${gestaltError ? `<div class="err-banner">${esc(gestaltError)}</div>` : ""}
      <div class="panel" style="gap:8px">
        <div class="section-head" style="margin-bottom:0"><span class="section-title">Execution &amp; Handoff Backends</span></div>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${backendsHtml || `<span style="color:var(--fg-muted);font-size:11.5px">Click Refresh to probe backends.</span>`}</div>
        <div class="section-head" style="margin-bottom:0;margin-top:4px"><span class="section-title">Auto-Matched Active Skills</span></div>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${skillsHtml}</div>
      </div>
      <div class="gestalt-grid">
        <div class="panel">
          <div class="section-head" style="margin-bottom:0">
            <span class="section-title">Cluster Gestalt</span>
            <button type="button" class="btn btn-sm btn-primary" id="btn-save-cluster-gestalt" ${gestaltSavingScope ? "disabled" : ""}>
              ${gestaltSavingScope === "cluster" ? "Saving…" : "Save Cluster Gestalt"}
            </button>
          </div>
          <div style="font-size:11px;color:var(--fg-muted)" class="mono">${esc(snap?.cluster_gestalt_path || "~/.local/state/local-llm-swarm-mcp/gestalt/cluster_gestalt.md")}</div>
          <textarea id="gestalt-cluster-ta" class="gestalt-editor">${esc(gestaltClusterDraft)}</textarea>
        </div>
        <div class="panel">
          <div class="section-head" style="margin-bottom:0">
            <span class="section-title">Selected Lane Gestalt ${gestaltLaneId ? `(${esc(gestaltLaneId.slice(0, 8))})` : ""}</span>
            <button type="button" class="btn btn-sm btn-primary" id="btn-save-lane-gestalt" ${!gestaltLaneId || gestaltSavingScope ? "disabled" : ""}>
              ${gestaltSavingScope === "lane" ? "Saving…" : "Save Lane Gestalt"}
            </button>
          </div>
          <div style="font-size:11px;color:var(--fg-muted)" class="mono">${esc(snap?.lane_gestalt_path || "(Select an AGY lane above)")}</div>
          <textarea id="gestalt-lane-ta" class="gestalt-editor" ${!gestaltLaneId ? "disabled" : ""}>${esc(gestaltLaneDraft)}</textarea>
        </div>
      </div>
      <div class="panel">
        <div class="section-head" style="margin-bottom:0"><span class="section-title">Recent Lane Gestalt Receipts</span></div>
        <div style="display:flex;flex-direction:column;gap:6px">${receiptsHtml}</div>
      </div>
    </div>`;
}

function renderSwarmModal(): void {
  const slot = document.getElementById("modal-slot");
  if (!slot) return;
  if (!swarmModalOpen) {
    slot.innerHTML = "";
    return;
  }
  const hasParent = Boolean(selectedThreadId && rightSelection === "thread");
  const modelOpts = ["auto", "qwen4", "flash-next", "cascade", "lfm3"];
  const effortOpts = ["auto", "xhigh", "high", "medium", "low", "off"];
  const backendOpts = ["pi", "omp", "agy-sdk", "codex", "grok", "custom-api"];
  const subBackendOpts = ["auto", "pi", "omp", "agy-sdk", "codex", "grok", "custom-api"];
  const topoOpts: Array<[TopologyPreset, string]> = [
    ["cooperative", "Cooperative Dual (Recommended: FN 2M Orch + Qwen4 High Subs + Verify)"],
    ["adaptive-optimal", "Adaptive Optimal (fleet-route Priors + Auto-Escalate)"],
    ["midthink", "Interleaved Mid-Think (FN <-> Q4 + Python/Bash Oracles)"],
    ["hyperthink", "Hyper-Think v2 (K-Branch Swarm + Cross-Card Critic)"],
    ["multi-card", "Multi-Card Spread (Auto-Balance Healthy GPUs)"],
    ["qwen4-first", "Fast Parallel Qwen4 (Q4 High Orch + Q4 High Subs, 32 Slots)"],
    ["single-worker", "Single Local Worker (No Subagent Fan-Out)"],
    ["master-router", "Master Fleet Router (Parallel Lane Audit + Routed Dispatch)"],
    ["custom", "Custom (Pick Orch + Subagents)"],
  ];

  const orchBodyHtml = `
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <label class="sel-group">Topology
        <select id="sw-topology" class="sel-input">
          ${topoOpts.map(([val, lbl]) => `<option value="${val}" ${topologyPreset === val ? "selected" : ""}>${esc(lbl)}</option>`).join("")}
        </select>
      </label>
    </div>
    <div class="field-col">
      <span>Orchestrator Objective (splits across subagents automatically):</span>
      <textarea id="swarm-obj-ta" class="modal-textarea" placeholder="Describe the multi-part goal for the autonomous orchestrator + its spawned subagents…">${esc(swarmObjectiveText)}</textarea>
    </div>
    <div class="swarm-section-box">
      <div class="swarm-section-title">🧠 Orchestrator (Planner / Coordinator)</div>
      <div class="modal-grid">
        <label class="field-col">
          Orch Model
          <select id="sw-orch-model" class="sel-input">
            ${modelOpts.map((m) => `<option value="${m}" ${swarmOrchModel === m ? "selected" : ""}>${m}</option>`).join("")}
          </select>
        </label>
        <label class="field-col">
          Orch Effort
          <select id="sw-orch-effort" class="sel-input">
            ${effortOpts.map((e) => `<option value="${e}" ${swarmOrchEffort === e ? "selected" : ""}>${e}</option>`).join("")}
          </select>
        </label>
        <label class="field-col">
          Orch Backend
          <select id="sw-orch-backend" class="sel-input">
            ${backendOpts.map((b) => `<option value="${b}" ${swarmOrchBackend === b ? "selected" : ""}>${b}</option>`).join("")}
          </select>
        </label>
      </div>
    </div>
    <div class="swarm-section-box">
      <div class="swarm-section-title">↳ Spawned Subagents (Worker Pool Defaults)</div>
      <div class="modal-grid">
        <label class="field-col">
          Subagent Model
          <select id="sw-model" class="sel-input">
            ${modelOpts.map((m) => `<option value="${m}" ${swarmModel === m ? "selected" : ""}>${m}</option>`).join("")}
          </select>
        </label>
        <label class="field-col">
          Subagent Effort
          <select id="sw-effort" class="sel-input">
            ${effortOpts.map((e) => `<option value="${e}" ${swarmEffort === e ? "selected" : ""}>${e}</option>`).join("")}
          </select>
        </label>
        <label class="field-col">
          Subagent Backend
          <select id="sw-sub-backend" class="sel-input">
            ${subBackendOpts.map((b) => `<option value="${b}" ${swarmSubBackend === b ? "selected" : ""}>${b}</option>`).join("")}
          </select>
        </label>
        <label class="field-col">
          Max Subagents (1..32)
          <input id="sw-max-children" type="number" min="1" max="32" class="sel-input" value="${esc(swarmMaxChildren)}" />
        </label>
        <label class="field-col">
          Max Waves (1..12)
          <input id="sw-max-waves" type="number" min="1" max="12" class="sel-input" value="${esc(swarmMaxWaves)}" />
        </label>
        <label class="field-col">
          CWD
          <input id="sw-cwd" type="text" class="sel-input mono" value="${esc(swarmCwd)}" />
        </label>
      </div>
    </div>`;

  const fanoutBodyHtml = `
    <div style="display:flex;flex-wrap:wrap;gap:6px">
      <button type="button" class="btn btn-sm" data-preset="review">Preset: Parallel Code Review (3x)</button>
      <button type="button" class="btn btn-sm" data-preset="audit">Preset: Multi-File Audit (4x)</button>
      <button type="button" class="btn btn-sm" data-preset="verify">Preset: Research + Verify (2x)</button>
      <button type="button" class="btn btn-sm" data-preset="eight">Preset: 8-Way Workers (8x)</button>
    </div>
    <div class="field-col">
      <span>Tasks (one task per line, 2..32 parallel workers):</span>
      <textarea id="swarm-tasks-ta" class="modal-textarea">${esc(swarmTasksText)}</textarea>
    </div>
    <div class="modal-grid">
      <label class="field-col">
        Model
        <select id="sw-model" class="sel-input">
          ${modelOpts.map((m) => `<option value="${m}" ${swarmModel === m ? "selected" : ""}>${m}</option>`).join("")}
        </select>
      </label>
      <label class="field-col">
        Backend
        <select id="sw-backend" class="sel-input">
          ${backendOpts.map((b) => `<option value="${b}" ${swarmBackend === b ? "selected" : ""}>${b}</option>`).join("")}
        </select>
      </label>
      <label class="field-col">
        Role
        <select id="sw-role" class="sel-input">
          ${["reviewer", "explorer", "implementer", "verifier", "auditor", "researcher", "coordinator", "orchestrator"]
            .map((r) => `<option value="${r}" ${swarmRole === r ? "selected" : ""}>${r}</option>`)
            .join("")}
        </select>
      </label>
      <label class="field-col">
        Effort
        <select id="sw-effort" class="sel-input">
          ${effortOpts.map((e) => `<option value="${e}" ${swarmEffort === e ? "selected" : ""}>${e}</option>`).join("")}
        </select>
      </label>
      <label class="field-col">
        Concurrency (1..24)
        <input id="sw-conc" type="number" min="1" max="24" class="sel-input" value="${esc(swarmConcurrency)}" />
      </label>
      <label class="field-col">
        CWD
        <input id="sw-cwd" type="text" class="sel-input mono" value="${esc(swarmCwd)}" />
      </label>
    </div>`;

  slot.innerHTML = `
    <div class="modal-backdrop" id="swarm-modal-backdrop">
      <div class="modal-card">
        <div class="modal-head">
          <strong>⚡ Spawn Swarm (Orchestrator + Subagents / Parallel Workers)</strong>
          <button type="button" class="btn btn-sm" id="btn-close-swarm-modal">✕</button>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:6px">
          <button type="button" class="view-pill ${swarmLaunchMode === "orchestrate" ? "is-active" : ""}" data-swarm-launch-mode="orchestrate">🧠 Orchestrator + Subagents</button>
          <button type="button" class="view-pill ${swarmLaunchMode === "midthink" ? "is-active" : ""}" data-swarm-launch-mode="midthink">⚡ Mid-Think Fork</button>
          <button type="button" class="view-pill ${swarmLaunchMode === "fanout" ? "is-active" : ""}" data-swarm-launch-mode="fanout">⚡ Parallel Flat Workers (2..32)</button>
        </div>
        ${swarmLaunchMode === "fanout" ? fanoutBodyHtml : orchBodyHtml}
        <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
          <div style="display:flex;gap:12px;font-size:11.5px;color:var(--fg-secondary)">
            <label><input id="sw-verify" type="checkbox" ${swarmVerify ? "checked" : ""} /> Two-stage cross-card verifier</label>
            ${
              hasParent
                ? `<label><input id="sw-parent" type="checkbox" ${swarmAttachCurrentParent ? "checked" : ""} /> Attach under <code>${esc(selectedThreadId.slice(0, 12))}</code></label>`
                : ""
            }
          </div>
          <div style="display:flex;gap:8px">
            <button type="button" class="btn" id="btn-cancel-swarm-modal">Cancel</button>
            <button type="button" class="btn btn-primary" id="btn-launch-swarm" ${isSpawningSwarm ? "disabled" : ""}>
              ${isSpawningSwarm ? "Launching…" : swarmLaunchMode === "midthink" ? "⚡ Launch Mid-Think Fork" : swarmLaunchMode === "orchestrate" ? "🧠 Launch Orchestrator + Subagents" : "⚡ Launch Parallel Swarm"}
            </button>
          </div>
        </div>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Root Shell Mount (Mounted Once; Targeted Inner Updates Keep Inputs Alive!)
// ---------------------------------------------------------------------------
function renderAll(): void {
  const root = document.getElementById("root");
  if (!root) return;

  if (!document.getElementById("app-shell-root")) {
    root.innerHTML = `
      <div class="app-shell" id="app-shell-root">
        <aside class="sidebar ${sidebarCollapsed ? "is-collapsed" : ""}" id="app-sidebar">
          <div class="sb-top">
            <div class="sb-brand-row">
              <div class="sb-brand">⚡ Local LLM Swarm</div>
              <div style="display:flex;align-items:center;gap:4px">
                <span class="pill pill-up" style="font-size:9.5px;padding:1px 6px">$0 Quota</span>
                <button type="button" class="btn btn-sm" id="btn-collapse-sb" title="Minimize Sidebar">‹</button>
              </div>
            </div>
            <div class="mode-switch">
              <button type="button" class="mode-btn is-active" id="mode-btn-ws">Workspace</button>
              <button type="button" class="mode-btn" id="mode-btn-fleet">Fleet &amp; Engines</button>
              <button type="button" class="mode-btn" id="mode-btn-gestalt">Gestalt</button>
            </div>
            <div class="sb-actions">
              <button type="button" class="btn btn-sm btn-primary" id="btn-new-chat">+ New Local Chat</button>
              <button type="button" class="btn btn-sm" id="btn-open-swarm">⚡ Spawn Swarm</button>
              <button type="button" class="btn btn-sm" id="btn-master-router" title="Launch Master Fleet Router across active lanes">🧭 Master Router</button>
            </div>
            <input type="text" id="sb-search-input" class="sb-search" placeholder="Filter AGY, swarms, workers… (/)" value="${esc(searchQuery)}" />
          </div>
          <div class="sb-pinned">
            <button type="button" class="pinned-item is-active" id="btn-lanes-rollup-pinned">
              <span>🌐 All Lanes Roll-Up</span>
              <span class="chip lanes-rollup-cnt">Live</span>
            </button>
            <button type="button" class="pinned-item" id="btn-consolidated-pinned">
              <span>★ Consolidated Outputs</span>
              <span class="chip">All</span>
            </button>
          </div>
          <div class="sb-tabs" id="sb-tabs-row"></div>
          <div class="sb-scroll" id="sb-scroll-body"></div>
          <div class="sb-footer">
            <label><input type="checkbox" id="chk-smoke-tests" ${showSmokeTests ? "checked" : ""} /> Show smoke tests</label>
            <button type="button" class="btn btn-sm" id="btn-sb-refresh" title="Refresh threads">↻</button>
          </div>
        </aside>

        <main class="main-pane">
          <div class="ws-header" id="ws-header-slot"></div>
          <div id="banners-slot"></div>
          <div id="subagents-bar-slot"></div>

          <div class="stream-wrap" id="workspace-body-slot">
            <div class="chat-stream" id="chat-stream"></div>
            <button type="button" class="jump-bottom-pill" id="jump-bottom-pill" style="display:none">↓ Latest outputs</button>
            <div class="composer-wrap" id="composer-wrap">
              <div class="composer-top-row" id="composer-top-slot"></div>
              <div class="composer-box">
                <textarea id="composer-ta" class="composer-input" rows="2" placeholder="Message local Qwen4 / Flash-Next swarm…"></textarea>
                <button type="button" class="btn btn-primary" id="btn-send-composer" style="height:40px;padding:0 16px">Send</button>
              </div>
              <div id="custom-api-slot" style="display:none"></div>
              <div class="composer-selectors">
                <label class="sel-group">Routing Strategy
                  <select id="sel-topology" class="sel-input" title="High-level multi-GPU routing & orchestration strategy">
                    <option value="adaptive-optimal">Adaptive Optimal (Recommended: Q4 High Orch + Dual-Card Spill + FN Low Scouts)</option>
                    <option value="cooperative">Dual-GPU Balanced (Q4 High Orch + Multi-Card Workers + Cross-Card Verify)</option>
                    <option value="midthink">Interleaved Mid-Think (FN &lt;-&gt; Q4 + Python/Bash Oracles)</option>
                    <option value="hyperthink">Hyper-Think v2 (K-Branch Swarm + Cross-Card Critic)</option>
                    <option value="multi-card">Multi-Card Spread (Auto-Balance Healthy GPUs)</option>
                    <option value="qwen4-first">Fast Parallel Qwen4 (Q4 High Orch + Q4 High Subs, 32 Slots)</option>
                    <option value="single-worker">Single Local Worker (No Subagent Fan-Out)</option>
                    <option value="master-router">Master Fleet Router (Parallel Lane Audit + Dispatch)</option>
                    <option value="custom">Custom (Configure Low-Level Knobs)</option>
                  </select>
                </label>
                <button type="button" class="btn btn-sm" id="btn-toggle-advanced" title="Toggle low-level model/effort/backend controls">⚙ Advanced ▾</button>
                <button type="button" class="btn btn-sm" id="btn-toggle-behavior" title="Inspect adaptive_priors.json &amp; per-session fleet-route preset">🧭 Behavior ▾</button>
              </div>
              <div id="composer-behavior-slot" style="display:none"></div>
              <div class="composer-advanced-drawer" id="composer-advanced-drawer" style="display:none">
                <div class="composer-selectors">
                  <label class="sel-group">Mode
                    <select id="sel-exec-mode" class="sel-input" title="Execution mode">
                      <option value="auto">auto (by role)</option>
                      <option value="orchestrate">orchestrate (Orch + Subs)</option>
                      <option value="midthink">midthink (Mid-Think Fork)</option>
                      <option value="single">single (1 agent)</option>
                    </select>
                  </label>
                  <label class="sel-group"><span id="lbl-comp-model">Orch Model</span>
                    <select id="sel-model" class="sel-input">
                      <option value="auto">auto (Qwen4-first, FN overflow)</option>
                      <option value="qwen4">qwen4 (:8014)</option>
                      <option value="flash-next">flash-next (:8012)</option>
                      <option value="cascade">cascade</option>
                      <option value="lfm3">lfm3 (:8113)</option>
                    </select>
                  </label>
                  <label class="sel-group">Effort
                    <select id="sel-effort" class="sel-input">
                      <option value="auto">auto</option>
                      <option value="xhigh">xhigh</option>
                      <option value="high">high</option>
                      <option value="medium">medium</option>
                      <option value="low">low</option>
                      <option value="off">off</option>
                    </select>
                  </label>
                  <label class="sel-group">Backend
                    <select id="sel-backend" class="sel-input">
                      <option value="pi">pi</option>
                      <option value="omp">omp</option>
                      <option value="agy-sdk">agy-sdk</option>
                      <option value="codex">codex</option>
                      <option value="grok">grok</option>
                      <option value="custom-api">custom-api</option>
                    </select>
                  </label>
                  <label class="sel-group">Role
                    <select id="sel-role" class="sel-input">
                      <option value="coordinator">coordinator</option>
                      <option value="orchestrator">orchestrator</option>
                      <option value="general">general</option>
                      <option value="implementer">implementer</option>
                      <option value="explorer">explorer</option>
                      <option value="verifier">verifier</option>
                      <option value="auditor">auditor</option>
                      <option value="researcher">researcher</option>
                    </select>
                  </label>
                  <label class="sel-group">CWD
                    <input id="sel-cwd" type="text" class="sel-cwd" value="${esc(compCwd)}" />
                  </label>
                </div>
                <div class="subagent-selectors" id="subagent-selectors-row">
                  <span class="sub-row-badge">↳ Subagents</span>
                  <label class="sel-group">Model
                    <select id="sel-sub-model" class="sel-input" title="Model inherited by spawned child subagents">
                      <option value="auto">auto (Balanced)</option>
                      <option value="qwen4">qwen4 (:8014)</option>
                      <option value="flash-next">flash-next (:8012)</option>
                      <option value="cascade">cascade</option>
                      <option value="lfm3">lfm3 (:8113)</option>
                    </select>
                  </label>
                  <label class="sel-group">Effort
                    <select id="sel-sub-effort" class="sel-input" title="Effort inherited by spawned child subagents">
                      <option value="auto">auto</option>
                      <option value="xhigh">xhigh</option>
                      <option value="high">high</option>
                      <option value="medium">medium</option>
                      <option value="low">low</option>
                      <option value="off">off</option>
                    </select>
                  </label>
                  <label class="sel-group">Backend
                    <select id="sel-sub-backend" class="sel-input" title="Backend inherited by spawned child subagents">
                      <option value="auto">auto (inherit)</option>
                      <option value="pi">pi</option>
                      <option value="omp">omp</option>
                      <option value="agy-sdk">agy-sdk</option>
                      <option value="codex">codex</option>
                      <option value="grok">grok</option>
                      <option value="custom-api">custom-api</option>
                    </select>
                  </label>
                  <label class="sel-group">Max Subs
                    <input id="sel-sub-max" type="number" min="1" max="32" class="sel-input" style="width:52px" value="${esc(compMaxChildren)}" />
                  </label>
                  <label class="sel-group" style="cursor:pointer">
                    <input id="chk-comp-verify" type="checkbox" ${compVerify ? "checked" : ""} /> Cross-Card Verify
                  </label>
                </div>
              </div>
            </div>
          </div>

          <div id="fleet-pane-slot" style="display:none;flex:1;min-height:0;flex-direction:column"></div>
          <div id="gestalt-pane-slot" style="display:none;flex:1;min-height:0;flex-direction:column"></div>
        </main>
      </div>
      <div id="modal-slot"></div>
      <div id="toast-host"></div>`;

    bindGlobalEvents();
  }

  const sb = document.getElementById("app-sidebar");
  if (sb) sb.classList.toggle("is-collapsed", sidebarCollapsed);

  syncViewSlots();

  const cwdInput = document.getElementById("sel-cwd") as HTMLInputElement | null;
  if (cwdInput && document.activeElement !== cwdInput) cwdInput.value = compCwd;

  renderWorkspaceParts();
  if (activeView === "fleet") {
    renderFleetSection();
  } else if (activeView === "gestalt") {
    renderGestaltSection();
  }
  renderSwarmModal();
}

function bindGlobalEvents(): void {
  const root = document.getElementById("root");
  if (!root) return;

  root.addEventListener("click", (ev) => {
    const target = ev.target as HTMLElement | null;
    if (!target) return;

    const copyBtn = target.closest("[data-copy-block]") as HTMLElement | null;
    if (copyBtn) {
      const bid = copyBtn.getAttribute("data-copy-block") || "";
      const txt = codeCopyStore.get(bid) || "";
      if (navigator.clipboard && txt) {
        void navigator.clipboard.writeText(txt).then(() => showToast("Code copied"));
      }
      return;
    }

    const pathBtn = target.closest("[data-copy-path]") as HTMLElement | null;
    if (pathBtn) {
      const p = pathBtn.getAttribute("data-copy-path") || "";
      if (navigator.clipboard && p) {
        void navigator.clipboard.writeText(p).then(() => showToast(`Copied ${p}`));
      }
      return;
    }

    const colBtn = target.closest("[data-collapse-key]") as HTMLElement | null;
    if (colBtn) {
      const key = colBtn.getAttribute("data-collapse-key") || "";
      if (expandedCollapseIds.has(key)) expandedCollapseIds.delete(key);
      else expandedCollapseIds.add(key);
      renderRightStream(false);
      return;
    }

    const streamBtn = target.closest("[data-stream-action]") as HTMLElement | null;
    if (streamBtn) {
      const act = streamBtn.getAttribute("data-stream-action") || "";
      const spId = streamBtn.getAttribute("data-sp-id") || "";
      const payload = streamPayloadStore.get(spId);
      if (!payload) return;
      if (act === "send") void sendPayloadToChat(payload);
      else if (act === "attach") void attachPayloadToContext(payload);
      else if (act === "lane") void streamPayloadToAgyLane(payload);
      else if (act === "copy" && navigator.clipboard) {
        void navigator.clipboard.writeText(formatStreamMarkdown(payload)).then(() => showToast("Copied output"));
      }
      return;
    }

    const filterBtn = target.closest("[data-sb-filter]") as HTMLElement | null;
    if (filterBtn) {
      sidebarFilter = (filterBtn.getAttribute("data-sb-filter") || "all") as SidebarFilter;
      renderSidebarList();
      return;
    }

    const toggleAgyBtn = target.closest("[data-toggle-agy]") as HTMLElement | null;
    if (toggleAgyBtn) {
      const aid = toggleAgyBtn.getAttribute("data-toggle-agy") || "";
      if (!aid) return;
      if (userExpandedAgy.has(aid)) {
        userExpandedAgy.delete(aid);
        userCollapsedAgy.add(aid);
      } else if (userCollapsedAgy.has(aid)) {
        userCollapsedAgy.delete(aid);
        userExpandedAgy.add(aid);
      } else {
        // Flip default state
        const isDefaultExp =
          selectedThreadId === aid ||
          isRunningStatus(agyLanes.find((a) => a.id === aid)?.status);
        if (isDefaultExp) userCollapsedAgy.add(aid);
        else userExpandedAgy.add(aid);
      }
      renderSidebarList();
      return;
    }

    const boardBtn = target.closest("[data-open-swarm-board]") as HTMLElement | null;
    if (boardBtn) {
      const aid = boardBtn.getAttribute("data-open-swarm-board") || "";
      if (aid) {
        userExpandedAgy.add(aid);
        userCollapsedAgy.delete(aid);
        selectThread("agy", aid, "swarm_board");
      }
      return;
    }

    const expOlderBtn = target.closest("[data-expand-older-subs]") as HTMLElement | null;
    if (expOlderBtn) {
      const aid = expOlderBtn.getAttribute("data-expand-older-subs") || "";
      if (aid) {
        expandedOlderSubagents.add(aid);
        renderSidebarList();
        if (selectedDetail?.id !== aid) {
          void loadThreadDetail("agy", aid, true).then(() => renderSidebarList());
        }
      }
      return;
    }

    const colOlderBtn = target.closest("[data-collapse-older-subs]") as HTMLElement | null;
    if (colOlderBtn) {
      const aid = colOlderBtn.getAttribute("data-collapse-older-subs") || "";
      if (aid) {
        expandedOlderSubagents.delete(aid);
        renderSidebarList();
      }
      return;
    }

    const rosterBtn = target.closest("[data-swarm-roster]") as HTMLElement | null;
    if (rosterBtn) {
      swarmRosterFilter = rosterBtn.getAttribute("data-swarm-roster") || "all";
      renderRightStream(false);
      return;
    }

    const allLanesFiltBtn = target.closest("[data-all-lanes-filter]") as HTMLElement | null;
    if (allLanesFiltBtn) {
      allLanesFilter = (allLanesFiltBtn.getAttribute("data-all-lanes-filter") || "all") as AllLanesFilter;
      renderRightStream(false);
      return;
    }

    const openLaneStreamBtn = target.closest("[data-open-lane-stream]") as HTMLElement | null;
    if (openLaneStreamBtn) {
      const lid = openLaneStreamBtn.getAttribute("data-open-lane-stream") || "";
      const lsrc = openLaneStreamBtn.getAttribute("data-open-lane-src") || "agy";
      if (lid) {
        if (lsrc === "agy") userCollapsedAgy.delete(lid);
        selectThread(lsrc, lid, "lane_stream");
      }
      return;
    }

    const laneFiltBtn = target.closest("[data-lane-filter]") as HTMLElement | null;
    if (laneFiltBtn) {
      laneStreamFilter = (laneFiltBtn.getAttribute("data-lane-filter") || "all") as LaneStreamFilter;
      renderRightStream(false);
      return;
    }

    const laneAgBtn = target.closest("[data-lane-agent]") as HTMLElement | null;
    if (laneAgBtn) {
      laneStreamAgentFilter = laneAgBtn.getAttribute("data-lane-agent") || "all";
      renderRightStream(false);
      return;
    }

    const laneSortBtn = target.closest("[data-lane-sort]") as HTMLElement | null;
    if (laneSortBtn) {
      laneStreamNewestFirst = !laneStreamNewestFirst;
      renderRightStream(false);
      return;
    }

    const laneCompactBtn = target.closest("[data-lane-compact]") as HTMLElement | null;
    if (laneCompactBtn) {
      laneStreamCompact = !laneStreamCompact;
      renderRightStream(false);
      return;
    }

    const behPresetBtn = target.closest("[data-behavior-preset]") as HTMLElement | null;
    if (behPresetBtn) {
      const pv = behPresetBtn.getAttribute("data-behavior-preset") || "";
      if (pv) {
        void applyAdaptivePreset(pv);
      }
      return;
    }

    const laneMoreBtn = target.closest("[data-lane-roster-more]") as HTMLElement | null;
    if (laneMoreBtn) {
      laneRosterShowAll = laneMoreBtn.getAttribute("data-lane-roster-more") === "1";
      renderRightStream(false);
      return;
    }

    const threadBtn = target.closest("[data-thread-id]") as HTMLElement | null;
    if (threadBtn) {
      const src = threadBtn.getAttribute("data-thread-src") || "mcp";
      const tid = threadBtn.getAttribute("data-thread-id") || "";
      if (src === "agy") {
        userCollapsedAgy.delete(tid);
      }
      selectThread(src, tid);
      return;
    }

    const jumpBtn = target.closest("[data-jump-id]") as HTMLElement | null;
    if (jumpBtn) {
      const src = jumpBtn.getAttribute("data-jump-src") || "mcp";
      const tid = jumpBtn.getAttribute("data-jump-id") || "";
      selectThread(src, tid, "unified");
      return;
    }

    if (target.closest("#btn-retry-thread-detail")) {
      lastRenderedStreamKey = "";
      void loadThreadDetail(selectedSource, selectedThreadId, false).then(() => renderWorkspaceParts());
      return;
    }

    const viewBtn = target.closest("[data-view-mode]") as HTMLElement | null;
    if (viewBtn) {
      detailViewMode = (viewBtn.getAttribute("data-view-mode") || "unified") as DetailViewMode;
      lastRenderedStreamKey = "";
      renderRightHeader();
      renderRightStream(true);
      return;
    }

    const compModeBtn = target.closest("[data-comp-mode]") as HTMLElement | null;
    if (compModeBtn) {
      const m = compModeBtn.getAttribute("data-comp-mode") as "reply" | "spawn_child" | "new_chat";
      if (m) {
        composerMode = m;
        renderComposerControls();
        const ta = document.getElementById("composer-ta") as HTMLTextAreaElement | null;
        if (ta) ta.focus();
      }
      return;
    }

    const stopBtn = target.closest("[data-stop-id]") as HTMLElement | null;
    if (stopBtn) {
      const sid = stopBtn.getAttribute("data-stop-id") || "";
      void handleStopThread(sid);
      return;
    }

    const launchModeBtn = target.closest("[data-swarm-launch-mode]") as HTMLElement | null;
    if (launchModeBtn) {
      const lm = launchModeBtn.getAttribute("data-swarm-launch-mode") as "orchestrate" | "midthink" | "fanout" | null;
      if (lm) {
        swarmLaunchMode = lm;
        renderSwarmModal();
      }
      return;
    }

    const presetBtn = target.closest("[data-preset]") as HTMLElement | null;
    if (presetBtn) {
      const p = presetBtn.getAttribute("data-preset");
      if (p === "review") {
        swarmRole = "reviewer";
        swarmConcurrency = 3;
        swarmTasksText =
          "Review architecture, interfaces, and potential bugs.\nCheck error handling, timeouts, and edge-case safety.\nReview tests and verify missing regression coverage.";
      } else if (p === "audit") {
        swarmRole = "auditor";
        swarmConcurrency = 4;
        swarmTasksText =
          "Audit input validation, path safety, and secret redaction.\nAudit concurrency locks, race conditions, and state persistence.\nAudit external process cleanup and timeout handling.\nAudit error paths and recovery behavior.";
      } else if (p === "verify") {
        swarmRole = "researcher";
        swarmConcurrency = 2;
        swarmVerify = true;
        swarmTasksText =
          "Inspect the relevant modules and summarize exact file/function locations.\nTrace end-to-end data flow and verify invariants against tests.";
      } else if (p === "eight") {
        swarmRole = "explorer";
        swarmConcurrency = 8;
        swarmTasksText = Array.from({ length: 8 }, (_, i) => `Worker ${i + 1}: Inspect slice #${i + 1} of the target workspace and report concise findings.`).join("\n");
      }
      renderSwarmModal();
      return;
    }

    const id = target.id || target.closest("button")?.id || "";
    switch (id) {
      case "mode-btn-ws":
      case "btn-back-workspace":
        activeView = "workspace";
        renderAll();
        break;
      case "mode-btn-fleet":
      case "header-fleet-pill":
        activeView = "fleet";
        renderAll();
        void refreshModels(false);
        void refreshSubagentJobs(false);
        break;
      case "mode-btn-gestalt":
        activeView = "gestalt";
        renderAll();
        void refreshGestalt(false);
        break;
      case "btn-refresh-gestalt":
        void refreshGestalt(false);
        break;
      case "btn-save-cluster-gestalt":
        void handleSaveGestalt("cluster");
        break;
      case "btn-save-lane-gestalt":
        void handleSaveGestalt("lane");
        break;
      case "btn-toggle-sb":
        sidebarCollapsed = !sidebarCollapsed;
        renderAll();
        break;
      case "btn-collapse-sb":
        sidebarCollapsed = true;
        renderAll();
        break;
      case "btn-master-router":
        startMasterFleetRouter();
        break;
      case "btn-toggle-advanced":
        advancedDrawerOpen = !advancedDrawerOpen;
        renderComposerControls();
        break;
      case "btn-toggle-behavior":
        behaviorDrawerOpen = !behaviorDrawerOpen;
        renderComposerControls();
        if (behaviorDrawerOpen) {
          void refreshAdaptiveRouting();
        }
        break;
      case "btn-new-chat":
        startNewLocalChat();
        break;
      case "btn-lanes-rollup-pinned":
        selectLanesRollup();
        break;
      case "btn-refresh-lanes-rollup":
        void loadAllLanesRollup(false).then(() => {
          renderRightHeader();
          renderRightStream(false);
        });
        break;
      case "btn-consolidated-pinned":
        selectConsolidated();
        break;
      case "btn-open-swarm":
        if (!swarmObjectiveText.trim() && composerText.trim()) {
          swarmObjectiveText = composerText.trim();
        }
        swarmModalOpen = true;
        renderSwarmModal();
        break;
      case "btn-close-swarm-modal":
      case "btn-cancel-swarm-modal":
        swarmModalOpen = false;
        renderSwarmModal();
        break;
      case "btn-launch-swarm":
        void handleSpawnSwarmSubmit();
        break;
      case "btn-send-composer":
        void handleSendComposer();
        break;
      case "btn-spawn-child-quick":
        composerMode = "spawn_child";
        renderComposerControls();
        (document.getElementById("composer-ta") as HTMLTextAreaElement | null)?.focus();
        break;
      case "jump-bottom-pill":
        scrollStreamToBottom(true);
        break;
      case "btn-toggle-thinking":
        showAllThinking = !showAllThinking;
        renderRightHeader();
        renderRightStream(false);
        break;
      case "toggle-standalone-group":
        standaloneCollapsed = !standaloneCollapsed;
        renderSidebarList();
        break;
      case "btn-sb-refresh":
        void loadThreads(false).then(() => renderSidebarList());
        break;
      case "btn-refresh-fleet":
        void refreshModels(false);
        break;
      case "btn-refresh-subagents":
        void refreshSubagentJobs(false);
        break;
      case "btn-route":
        void testCascadeRoute();
        break;
      case "btn-dismiss-legacy":
        legacyBannerDismissed = true;
        renderErrorBanner();
        break;
      default:
        break;
    }
  });

  root.addEventListener("input", (ev) => {
    const t = ev.target as HTMLElement | null;
    if (!t) return;
    if (t.id === "sb-search-input") {
      searchQuery = (t as HTMLInputElement).value;
      renderSidebarList();
    } else if (t.id === "composer-ta") {
      const ta = t as HTMLTextAreaElement;
      composerText = ta.value;
      ta.style.height = "auto";
      ta.style.height = `${Math.min(150, Math.max(40, ta.scrollHeight))}px`;
    } else if (t.id === "sel-cwd") {
      compCwd = (t as HTMLInputElement).value;
    } else if (t.id === "route-prompt") {
      routePromptText = (t as HTMLTextAreaElement).value;
    } else if (t.id === "swarm-obj-ta") {
      swarmObjectiveText = (t as HTMLTextAreaElement).value;
    } else if (t.id === "swarm-tasks-ta") {
      swarmTasksText = (t as HTMLTextAreaElement).value;
    } else if (t.id === "sw-conc") {
      swarmConcurrency = Number((t as HTMLInputElement).value) || 4;
    } else if (t.id === "sw-max-children") {
      swarmMaxChildren = Math.max(1, Math.min(32, Number((t as HTMLInputElement).value) || 16));
    } else if (t.id === "sw-max-waves") {
      swarmMaxWaves = Math.max(1, Math.min(12, Number((t as HTMLInputElement).value) || 6));
    } else if (t.id === "sel-sub-max") {
      compMaxChildren = Math.max(1, Math.min(32, Number((t as HTMLInputElement).value) || 16));
    } else if (t.id === "sw-cwd") {
      swarmCwd = (t as HTMLInputElement).value;
    } else if (t.id === "ca-base-url") {
      caBaseUrl = (t as HTMLInputElement).value;
    } else if (t.id === "ca-model") {
      caModel = (t as HTMLInputElement).value;
    } else if (t.id === "ca-auth-ref") {
      caAuthRef = (t as HTMLInputElement).value;
    } else if (t.id === "gestalt-cluster-ta") {
      gestaltClusterDraft = (t as HTMLTextAreaElement).value;
    } else if (t.id === "gestalt-lane-ta") {
      gestaltLaneDraft = (t as HTMLTextAreaElement).value;
    }
  });

  root.addEventListener("change", (ev) => {
    const t = ev.target as HTMLElement | null;
    if (!t) return;
    if (t.id === "sel-topology" || t.id === "sw-topology") {
      const preset = (t as HTMLSelectElement).value as TopologyPreset;
      applyTopologyPreset(preset, true);
      renderComposerControls();
      if (swarmModalOpen) renderSwarmModal();
    } else if (t.id === "sel-exec-mode") {
      compExecMode = (t as HTMLSelectElement).value as "auto" | "orchestrate" | "single" | "midthink";
      renderComposerControls();
    } else if (t.id === "sel-model") {
      compModel = (t as HTMLSelectElement).value;
      topologyPreset = "custom";
      renderComposerControls();
    } else if (t.id === "sel-effort") {
      compEffort = (t as HTMLSelectElement).value;
      topologyPreset = "custom";
      renderComposerControls();
    } else if (t.id === "sel-backend") {
      compBackend = (t as HTMLSelectElement).value;
      renderComposerControls();
    } else if (t.id === "sel-role") {
      compRole = (t as HTMLSelectElement).value;
      renderComposerControls();
    } else if (t.id === "sel-sub-model") {
      compSubModel = (t as HTMLSelectElement).value;
      topologyPreset = "custom";
      renderComposerControls();
    } else if (t.id === "sel-sub-effort") {
      compSubEffort = (t as HTMLSelectElement).value;
      topologyPreset = "custom";
      renderComposerControls();
    } else if (t.id === "sel-sub-backend") {
      compSubBackend = (t as HTMLSelectElement).value;
      topologyPreset = "custom";
      renderComposerControls();
    } else if (t.id === "chk-comp-verify") {
      compVerify = (t as HTMLInputElement).checked;
    } else if (t.id === "ca-protocol") {
      caProtocol = (t as HTMLSelectElement).value as "openai" | "anthropic";
    } else if (t.id === "ca-auth-mode") {
      caAuthMode = (t as HTMLSelectElement).value as "local_lan_no_auth" | "api_key_env" | "orchee_secret_name";
      const caSlot = document.getElementById("custom-api-slot");
      if (caSlot) caSlot.innerHTML = "";
      renderComposerControls();
    } else if (t.id === "gestalt-lane-select") {
      gestaltLaneId = (t as HTMLSelectElement).value;
      void refreshGestalt(false);
    } else if (t.id === "sel-autostream") autoStreamMode = (t as HTMLSelectElement).value as AutoStreamMode;
    else if (t.id === "sw-orch-model") swarmOrchModel = (t as HTMLSelectElement).value;
    else if (t.id === "sw-orch-effort") swarmOrchEffort = (t as HTMLSelectElement).value;
    else if (t.id === "sw-orch-backend") swarmOrchBackend = (t as HTMLSelectElement).value;
    else if (t.id === "sw-model") swarmModel = (t as HTMLSelectElement).value;
    else if (t.id === "sw-backend") swarmBackend = (t as HTMLSelectElement).value;
    else if (t.id === "sw-sub-backend") swarmSubBackend = (t as HTMLSelectElement).value;
    else if (t.id === "sw-role") swarmRole = (t as HTMLSelectElement).value;
    else if (t.id === "sw-effort") swarmEffort = (t as HTMLSelectElement).value;
    else if (t.id === "sw-verify") swarmVerify = (t as HTMLInputElement).checked;
    else if (t.id === "sw-parent") swarmAttachCurrentParent = (t as HTMLInputElement).checked;
    else if (t.id === "chk-smoke-tests") {
      showSmokeTests = (t as HTMLInputElement).checked;
      void loadThreads(true).then(() => renderSidebarList());
    }
  });

  root.addEventListener("keydown", (ev) => {
    const t = ev.target as HTMLElement | null;
    if (t && t.id === "composer-ta" && ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      void handleSendComposer();
      return;
    }
    if (ev.key === "/" && document.activeElement?.tagName !== "TEXTAREA" && document.activeElement?.tagName !== "INPUT") {
      ev.preventDefault();
      (document.getElementById("sb-search-input") as HTMLInputElement | null)?.focus();
    } else if (ev.key === "Escape") {
      if (swarmModalOpen) {
        swarmModalOpen = false;
        renderSwarmModal();
      } else if (document.activeElement?.id === "sb-search-input" && searchQuery) {
        searchQuery = "";
        (document.activeElement as HTMLInputElement).value = "";
        renderSidebarList();
      }
    }
  });

  const streamEl = document.getElementById("chat-stream");
  if (streamEl) {
    streamEl.addEventListener("scroll", () => {
      const dist = streamEl.scrollHeight - streamEl.scrollTop - streamEl.clientHeight;
      stickToBottom = dist < 80;
      if (stickToBottom) {
        showNewOutputPill = false;
        const pill = document.getElementById("jump-bottom-pill");
        if (pill) pill.style.display = "none";
      }
    });
  }
}

// ---------------------------------------------------------------------------
// SEP-1865 Lifecycle Handlers (Registered BEFORE app.connect)
// ---------------------------------------------------------------------------
app.ontoolinput = () => {
  // Host tool invocation started
};

app.ontoolresult = (result) => {
  if (result?.structuredContent && typeof result.structuredContent === "object") {
    const sc = result.structuredContent as Record<string, unknown>;
    if (Array.isArray(sc["engines"])) {
      currentSnapshot = sc as unknown as ModelsSnapshot;
      updateFleetPill();
      if (activeView === "fleet") renderFleetSection();
    } else if (Array.isArray(sc["jobs"])) {
      subagentJobs = sc["jobs"] as SubagentJobRow[];
      if (activeView === "fleet") renderFleetSection();
    }
  }
};

app.ontoolcancelled = () => {
  isRefreshing = false;
  isRouting = false;
  isSending = false;
  renderAll();
};

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (ctx?.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts);
  const hc: any = ctx || {};
  const cid = String(hc.conversationId || hc.parent_conv_id || hc.threadId || "").trim();
  if (cid) hostConvId = cid;
};

async function boot(): Promise<void> {
  if (typeof window !== "undefined") {
    let lastW = window.innerWidth;
    window.addEventListener("resize", () => {
      const w = window.innerWidth;
      if (lastW >= 860 && w < 860 && !sidebarCollapsed) {
        sidebarCollapsed = true;
        renderAll();
      }
      lastW = w;
    });
    const sp = new URLSearchParams(window.location.search);
    const qLane = sp.get("lane") || sp.get("conv") || sp.get("conversationId") || "";
    if (qLane) hostConvId = qLane.trim();
  }
  renderAll();
  try {
    await app.connect();
    const ctx = app.getHostContext();
    if (ctx?.theme) applyDocumentTheme(ctx.theme);
    if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
    if (ctx?.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts);
    const hc: any = ctx || {};
    const cid = String(hc.conversationId || hc.parent_conv_id || hc.threadId || "").trim();
    if (cid) hostConvId = cid;

    const caps = app.getHostCapabilities();
    canSendMessage = Boolean((caps as any)?.message);
    canUpdateContext = Boolean((caps as any)?.updateModelContext);
    if (canSendMessage || canUpdateContext) {
      autoStreamMode = "attach";
    }

    if (caps?.serverTools) {
      await loadThreads(true);
      if (hostConvId) {
        const matchedLane = agyLanes.find((a) => a.id === hostConvId || a.id.startsWith(hostConvId));
        const matchedThread = matchedLane
          ? null
          : threadsList.find((t) => t.id === hostConvId || t.id.startsWith(hostConvId));
        if (matchedLane) {
          selectThread("agy", matchedLane.id, "lane_stream");
        } else if (matchedThread) {
          selectThread(matchedThread.source || "agy", matchedThread.id, "lane_stream");
        }
      }
      renderWorkspaceParts();
      await Promise.allSettled([
        loadAllLanesRollup(true),
        loadConsolidatedOutputs(true),
        refreshModels(true),
        refreshAdaptiveRouting(),
        isLinkedToChat() ? refreshSubagentJobs(false) : Promise.resolve(),
      ]);
      renderWorkspaceParts();
      if (rightSelection !== "lanes_rollup") {
        scrollStreamToBottom(false);
      }
      schedulePolling();
    }
  } catch (err) {
    lastError = `MCP App host connect notice: ${err instanceof Error ? err.message : String(err)}`;
    renderErrorBanner();
  }
}

void boot();
