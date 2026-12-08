// AGY Local LLMs — Standalone Cross-Platform Electron Command Deck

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
  json_metrics?: Record<string, unknown>;
}

interface EngineRow {
  id: string;
  alias: string;
  tier: string;
  role: string;
  node: string;
  gpu: string;
  display_endpoint: string;
  optional: boolean;
  up: boolean;
  status: string;
  primary_model: string;
  engine: string;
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
  tok_s?: number | null;
}

interface ModelsSnapshot {
  timestamp_utc: string;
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
}

interface AgySubagentSummary {
  id: string;
  role: string;
  state: string;
  active: boolean;
  title: string;
  mtime: number;
}

interface SwarmBoardPost {
  seq: number;
  agent: string;
  text: string;
  kind?: string;
  time_local?: string;
  ts_utc?: string;
  ts?: string;
  mtime: number;
  mentions?: string[];
  is_done?: boolean;
  is_blocked?: boolean;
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
  tmux_session?: string | null;
  parent_job_id?: string | null;
  tok_s?: number | null;
  mtime: number;
  updated_utc?: string;
  latest_output?: string;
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
  tmux_session?: string | null;
  tok_s?: number | null;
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
  tok_s?: number | null;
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
  tool_outputs?: unknown[];
  is_error?: boolean;
}

interface ChildJobSummary {
  job_id: string;
  parent_job_id?: string | null;
  role: string;
  backend: string;
  model: string;
  status: string;
  elapsed_s?: number;
  task_preview?: string;
  summary?: string;
}

interface ThreadDetail {
  ok: boolean;
  source: string;
  id: string;
  thread?: ThreadSummary | null;
  messages: ThreadMessage[];
  swarm_board?: SwarmBoardPost[];
  swarm_board_total?: number;
  agy_subagents?: AgySubagentSummary[];
  local_workers?: LocalWorkerSummary[];
  lane_rollup?: any;
  raw_log_tail?: string;
  child_jobs?: ChildJobSummary[];
  meta?: Record<string, unknown>;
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

interface StreamDeltaPayload {
  jobId: string;
  thinking: string;
  text: string;
  active_tool: string | null;
  tool_calls_count: number;
  live_tok_s: number | null;
  done: boolean;
  offset: number;
}

interface AppConfig {
  mode: "mcp" | "remote";
  remoteUrl: string;
  topologyPreset: string;
  mcpBinAvailable: boolean;
  mcpConnected: boolean;
  platform: string;
  homeDir: string;
}

interface SwarmDesktopApi {
  callTool: (name: string, args?: Record<string, unknown>) => Promise<any>;
  httpGet: (path: string) => Promise<{ ok: boolean; status: number; data: any; error?: string }>;
  subscribeStream: (jobId: string) => Promise<any>;
  unsubscribeStream: (jobId: string) => Promise<any>;
  onStreamDelta: (cb: (p: StreamDeltaPayload) => void) => () => void;
  onJobStatus: (cb: (p: { jobId: string; status: string; tok_s?: number | null }) => void) => () => void;
  setConnectionMode: (mode: "mcp" | "remote", remoteUrl?: string) => Promise<any>;
  setTopologyPreset: (preset: string) => Promise<any>;
  getConfig: () => Promise<AppConfig>;
  notify: (title: string, body: string) => Promise<any>;
  openExternal: (url: string) => Promise<any>;
  openTmux: (sessionName: string) => Promise<any>;
  runExternalHandoff: (req: Record<string, unknown>) => Promise<any>;
  listHandoffs: () => Promise<any>;
  cancelHandoff: (jobId: string) => Promise<any>;
  getSecretNames: () => Promise<{ ok: boolean; externalSecrets: Array<{ name: string; allowed: boolean }>; envVars: Array<{ name: string; isSet: boolean }> }>;
}

declare global {
  interface Window {
    swarmDesktop: SwarmDesktopApi;
  }
}

type LayoutMode = "single" | "split2" | "deck4" | "fleet";
type PaneSelection = "lanes_rollup" | "consolidated" | "new_chat" | "thread";
type DetailViewMode = "lane_stream" | "unified" | "consolidated" | "swarm_board" | "trace";
type SidebarFilter = "all" | "active" | "swarms" | "local" | "handoff";
type ComposerBackend = "pi" | "omp" | "agy-sdk" | "codex" | "grok" | "custom-api";

interface DeckPane {
  slot: number;
  selection: PaneSelection;
  source: string;
  threadId: string;
  detailViewMode: DetailViewMode;
  detail: ThreadDetail | null;
  stickToBottom: boolean;
  showNewOutputPill: boolean;
  swarmRosterFilter: string;
  lastRenderKey: string;
}

interface StreamPayload {
  title: string;
  content: string;
  source: string;
  thread_id: string;
  model: string;
  target_conv_id?: string;
}

// ---------------------------------------------------------------------------
// Helpers & XSS-Safe Markdown
// ---------------------------------------------------------------------------
function esc(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtAge(mtime?: number): string {
  if (!mtime || mtime <= 0) return "";
  const diff = Math.max(0, Math.floor(Date.now() / 1000 - mtime));
  if (diff < 60) return `${diff}s`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h`;
  return `${Math.floor(diff / 86400)}d`;
}

function parseIsoSec(ts?: string): number {
  if (!ts) return 0;
  const ms = Date.parse(ts);
  return Number.isFinite(ms) ? ms / 1000 : 0;
}

function isRunningStatus(st?: string): boolean {
  const s = (st || "").toLowerCase();
  return ["running", "queued", "active", "alive", "waiting", "working"].includes(s);
}

function dotClass(st?: string): string {
  const s = (st || "").toLowerCase();
  if (isRunningStatus(s)) return "dot-running";
  if (s === "done" || s === "turn_cap") return "dot-done";
  if (s === "error" || s === "timeout" || s === "cancelled") return "dot-error";
  return "dot-idle";
}

function threadStatusPill(st?: string): string {
  const s = (st || "unknown").toLowerCase();
  if (isRunningStatus(s)) return `<span class="pill pill-up"><span class="dot dot-running"></span>${esc(s)}</span>`;
  if (s === "done" || s === "turn_cap") return `<span class="pill pill-accent">${esc(s)}</span>`;
  if (s === "error" || s === "timeout" || s === "cancelled") return `<span class="pill pill-down">${esc(s)}</span>`;
  return `<span class="pill pill-muted">${esc(s)}</span>`;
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
    return `Neon${eff}`;
  }
  if (low.includes("gemini-4-hydrogen")) {
    const eff = low.includes("xhigh") ? " (XHigh)" : low.includes("high") ? " (High)" : low.includes("medium") ? " (Med)" : low.includes("low") ? " (Low)" : "";
    return `Hydrogen${eff}`;
  }
  if (low === "agy-app") return "agy-app";
  return m.length > 24 ? m.slice(0, 23) + "…" : m;
}

function fmtTokBadge(tok?: number | null): string {
  if (typeof tok !== "number" || !Number.isFinite(tok) || tok <= 0) return "";
  return `<span class="chip chip-tok">⚡ ${tok >= 100 ? tok.toFixed(0) : tok.toFixed(1)} t/s</span>`;
}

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
    (_m, pre, fpath) => `${pre}<button type="button" class="path-chip-btn" data-copy-path="${fpath}" title="Copy path">${fpath}</button>`
  );
  out = out.replace(/\u0000IC(\d+)\u0000/g, (_m, idx) => inlineCodes[Number(idx)] || "");
  return out;
}

function renderMarkdownSafe(rawText: string): string {
  const src = String(rawText || "");
  if (!src.trim()) return `<div class="md-body"><p style="color:var(--text-3)">(empty)</p></div>`;
  const codeBlocks: string[] = [];
  const tokenText = src.replace(/```([A-Za-z0-9_+-]*)\n([\s\S]*?)```/g, (_m, lang, code) => {
    const id = `cb-${++codeBlockSeq}`;
    codeCopyStore.set(id, code);
    const idx = codeBlocks.length;
    codeBlocks.push(
      `<div class="code-block-wrap">
        <div class="code-block-head"><span>${esc(lang || "code")}</span><button type="button" class="copy-btn" data-copy-block="${id}">Copy</button></div>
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
    const bodyRows = tableRows.filter((r) => !r.every((cell) => /^:?-{2,}:?$/.test(cell.trim())));
    if (bodyRows.length > 0) {
      const head = bodyRows[0].map((c) => `<th>${renderInlineMd(esc(c.trim()))}</th>`).join("");
      const body = bodyRows.slice(1).map((r) => `<tr>${r.map((c) => `<td>${renderInlineMd(esc(c.trim()))}</td>`).join("")}</tr>`).join("");
      htmlParts.push(`<div class="md-table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`);
    }
    tableRows = [];
  };

  for (const rawLine of lines) {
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
      tableRows.push(trimmed.slice(1, -1).split("|"));
      continue;
    }
    flushTable();
    if (!trimmed) {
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
    const olMatch = /^\d+\.\s+(.+)$/.exec(trimmed);
    if (olMatch) {
      if (inList !== "ol") {
        flushList();
        inList = "ol";
        htmlParts.push("<ol>");
      }
      htmlParts.push(`<li>${renderInlineMd(esc(olMatch[1]))}</li>`);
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
let appConfig: AppConfig = {
  mode: "mcp",
  remoteUrl: "http://127.0.0.1:8791",
  topologyPreset: "cooperative",
  mcpBinAvailable: true,
  mcpConnected: false,
  platform: "linux",
  homeDir: ".",
};

let layoutMode: LayoutMode = "single";
let focusedPaneIdx = 0;
let sidebarCollapsed = false;
let sidebarFilter: SidebarFilter = "all";
let searchQuery = "";
let showSmokeTests = false;
let standaloneCollapsed = false;
let handoffsCollapsed = false;

const panes: DeckPane[] = [0, 1, 2, 3].map((slot) => ({
  slot,
  selection: slot === 0 ? "lanes_rollup" : "new_chat",
  source: "",
  threadId: "",
  detailViewMode: "unified",
  detail: null,
  stickToBottom: true,
  showNewOutputPill: false,
  swarmRosterFilter: "all",
  lastRenderKey: "",
}));

const userExpandedAgy = new Set<string>();
const userCollapsedAgy = new Set<string>();
const expandedOlderSubagents = new Set<string>();
const expandedCollapseIds = new Set<string>();

let allLanesRollup: any = null;
let allLanesFilter = "all";
let threadsList: ThreadSummary[] = [];
let agyLanes: AgyLaneSummary[] = [];
let consolidatedOutputs: OutputEntry[] = [];
let currentSnapshot: ModelsSnapshot | null = null;
let liveApiState: any = null;
let subagentJobs: any[] = [];
let currentRoute: CascadeRouteResult | null = null;
let routePromptText = "";
let isRouting = false;
let isRefreshing = false;
let lastError = "";

// Real-time 100ms stream buffers keyed by jobId
const liveStreams = new Map<string, StreamDeltaPayload>();
const subscribedStreamIds = new Set<string>();

// Stream-to-AGY payload store
const streamPayloadStore = new Map<string, StreamPayload>();
let streamSeq = 0;

// Composer State
let composerText = "";
let composerMode: "reply" | "spawn_child" | "new_chat" = "new_chat";
let compBackend: ComposerBackend = "pi";
let compModel = "auto";
let compCustomModel = "";
let compEffort = "auto";
let compRole = "coordinator";
let compCwd = ".";
let compOpenTmux = false;
let compEndpointUrl = "http://127.0.0.1:8014/v1/chat/completions";
let compSecretSource: "none" | "env" | "secret-cmd" = "none";
let compSecretName = "";
let availableSecretNames: { externalSecrets: Array<{ name: string; allowed: boolean }>; envVars: Array<{ name: string; isSet: boolean }> } = {
  externalSecrets: [],
  envVars: [],
};
let isSending = false;

// Modals & Command Palette
let swarmModalOpen = false;
let swarmTasksText =
  "Audit code quality, error handling, and security edge cases.\nCheck test coverage and identify missing unit/integration tests.\nReview performance bottlenecks and concurrency safety.";
let swarmModel = "auto";
let swarmEffort = "auto";
let swarmBackend = "pi";
let swarmRole = "reviewer";
let swarmConcurrency = 4;
let swarmCwd = ".";
let swarmVerify = false;
let swarmAttachCurrentParent = true;
let isSpawningSwarm = false;

let connModalOpen = false;
let connDraftMode: "mcp" | "remote" = "mcp";
let connDraftUrl = "http://127.0.0.1:8791";
let connTestStatus = "";

let paletteOpen = false;
let paletteQuery = "";
let paletteSelectedIdx = 0;

let toastTimer: number | null = null;
let pollBusy = false;
let pollTimer: number | null = null;

function showToast(msg: string): void {
  const el = document.getElementById("toast-host");
  if (el) el.innerHTML = `<div class="toast">${esc(msg)}</div>`;
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    const tEl = document.getElementById("toast-host");
    if (tEl) tEl.innerHTML = "";
  }, 2600);
}

function visiblePaneCount(): number {
  if (layoutMode === "single") return 1;
  if (layoutMode === "split2") return 2;
  if (layoutMode === "deck4") return 4;
  return 0;
}

function getFocusedPane(): DeckPane {
  const maxIdx = Math.max(0, visiblePaneCount() - 1);
  if (focusedPaneIdx > maxIdx) focusedPaneIdx = 0;
  return panes[focusedPaneIdx];
}

function syncStreamSubscriptions(): void {
  const desired = new Set<string>();
  const vis = visiblePaneCount();
  for (let i = 0; i < vis; i++) {
    const p = panes[i];
    if (p.selection === "thread" && (p.source === "mcp" || p.source === "handoff") && p.threadId) {
      const th = p.detail?.thread || threadsList.find((t) => t.id === p.threadId);
      if (!th || isRunningStatus(th.status) || !p.detail || p.detail.messages.length === 0) {
        desired.add(p.threadId);
      }
    }
  }
  for (const jid of subscribedStreamIds) {
    if (!desired.has(jid)) {
      subscribedStreamIds.delete(jid);
      void window.swarmDesktop.unsubscribeStream(jid);
    }
  }
  for (const jid of desired) {
    if (!subscribedStreamIds.has(jid)) {
      subscribedStreamIds.add(jid);
      void window.swarmDesktop.subscribeStream(jid);
    }
  }
}

// ---------------------------------------------------------------------------
// Data Fetchers
// ---------------------------------------------------------------------------
async function loadThreads(): Promise<void> {
  try {
    const res = await window.swarmDesktop.callTool("local_swarm_threads", {
      source: "all",
      limit: 160,
      include_tests: showSmokeTests,
    });
    const sc = res?.structuredContent;
    if (sc && Array.isArray(sc.threads)) {
      threadsList = sc.threads as ThreadSummary[];
      agyLanes = (sc.agy_lanes as AgyLaneSummary[]) || [];
      lastError = "";
    }
  } catch (err) {
    lastError = `Threads load error: ${err instanceof Error ? err.message : String(err)}`;
  }
}

async function loadAllLanesRollup(): Promise<void> {
  try {
    const res = await window.swarmDesktop.callTool("local_swarm_lanes_rollup", { limit: 25, source: "all" });
    const sc = res?.structuredContent;
    if (sc && Array.isArray(sc.lanes)) {
      allLanesRollup = sc;
      return;
    }
  } catch {
    // ignore
  }
  try {
    const r = await window.swarmDesktop.httpGet("/api/lanes-rollup?limit=25&source=all");
    if (r?.ok && r.data && Array.isArray(r.data.lanes)) {
      allLanesRollup = r.data;
    }
  } catch {
    // ignore
  }
}

async function loadConsolidatedOutputs(): Promise<void> {
  try {
    const res = await window.swarmDesktop.callTool("local_swarm_outputs", { lane: "all", limit: 100 });
    const sc = res?.structuredContent;
    if (sc && Array.isArray(sc.outputs)) {
      consolidatedOutputs = sc.outputs as OutputEntry[];
    }
  } catch {
    // ignore
  }
}

async function loadPaneDetail(paneIdx: number): Promise<void> {
  const pane = panes[paneIdx];
  if (!pane || pane.selection !== "thread" || !pane.source || !pane.threadId) return;
  try {
    const res = await window.swarmDesktop.callTool("local_swarm_thread_detail", {
      source: pane.source,
      thread_id: pane.threadId,
      limit: 200,
    });
    const sc = res?.structuredContent as ThreadDetail | undefined;
    if (sc && sc.ok) {
      const prevLen = pane.detail?.id === pane.threadId ? pane.detail.messages?.length || 0 : 0;
      const nextLen = sc.messages?.length || 0;
      if (pane.detail?.id === pane.threadId && !pane.stickToBottom && nextLen > prevLen) {
        pane.showNewOutputPill = true;
      }
      pane.detail = sc;
    }
  } catch {
    // ignore
  }
}

async function refreshFleet(): Promise<void> {
  if (isRefreshing) return;
  isRefreshing = true;
  try {
    const [modelsRes, stateRes, jobsRes] = await Promise.all([
      window.swarmDesktop.callTool("local_models", { include_workers: true, timeout_s: 1.2 }),
      window.swarmDesktop.httpGet("/api/state"),
      appConfig.mode === "mcp"
        ? window.swarmDesktop.callTool("local_subagent_status", { include_finished: true, limit: 35 })
        : Promise.resolve(null),
    ]);
    if (modelsRes?.structuredContent?.engines) {
      currentSnapshot = modelsRes.structuredContent as ModelsSnapshot;
    }
    if (stateRes?.ok && stateRes.data) {
      liveApiState = stateRes.data;
    }
    if (jobsRes?.structuredContent?.jobs) {
      subagentJobs = jobsRes.structuredContent.jobs;
    }
  } catch {
    // ignore
  } finally {
    isRefreshing = false;
    renderFleetBar();
    if (layoutMode === "fleet") renderFleetGestaltView();
  }
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------
function openInPane(paneIdx: number, source: string, threadId: string, viewMode?: DetailViewMode): void {
  const pane = panes[paneIdx];
  if (!pane) return;
  if (layoutMode === "fleet") layoutMode = "single";
  focusedPaneIdx = paneIdx;
  pane.selection = "thread";
  pane.source = source;
  pane.threadId = threadId;
  pane.swarmRosterFilter = "all";
  if (viewMode) {
    pane.detailViewMode = viewMode;
  } else if (source === "agy" || source === "claude" || source === "codex" || source === "gemini" || source === "mcp") {
    const hasKids = source === "agy"
      ? ((agyLanes.find((a) => a.id === threadId)?.agy_subagents_total || 0) > 0 || threadsList.some((t) => t.agy_lane_id === threadId))
      : threadsList.some((t) => t.agy_lane_id === threadId || t.parent_conv_id === threadId || t.parent_job_id === threadId);
    pane.detailViewMode = hasKids ? "lane_stream" : "unified";
  } else {
    pane.detailViewMode = "unified";
  }
  pane.stickToBottom = true;
  pane.showNewOutputPill = false;
  pane.lastRenderKey = "";

  composerMode = source === "mcp" ? "reply" : "spawn_child";
  syncStreamSubscriptions();
  renderAll();
  void loadPaneDetail(paneIdx).then(() => {
    const th = pane.detail?.thread;
    if (th?.cwd) compCwd = th.cwd;
    renderAll();
    scrollPaneToBottom(paneIdx, false);
  });
}

function pinCurrentToNextPane(fromIdx: number): void {
  const srcPane = panes[fromIdx];
  if (!srcPane) return;
  if (layoutMode === "single") layoutMode = "split2";
  const targetIdx = (fromIdx + 1) % visiblePaneCount();
  const dst = panes[targetIdx];
  dst.selection = srcPane.selection;
  dst.source = srcPane.source;
  dst.threadId = srcPane.threadId;
  dst.detailViewMode = srcPane.detailViewMode;
  dst.detail = srcPane.detail;
  dst.stickToBottom = true;
  dst.lastRenderKey = "";
  focusedPaneIdx = targetIdx;
  syncStreamSubscriptions();
  renderAll();
  showToast(`Pinned to Pane #${targetIdx + 1}`);
}

function closeDeckPane(paneIdx: number): void {
  const pane = panes[paneIdx];
  if (!pane) return;
  pane.selection = "new_chat";
  pane.source = "";
  pane.threadId = "";
  pane.detail = null;
  pane.lastRenderKey = "";
  if (layoutMode === "split2" && paneIdx === 1) layoutMode = "single";
  focusedPaneIdx = 0;
  syncStreamSubscriptions();
  renderAll();
}

function applyTopologyPreset(preset: string): void {
  appConfig.topologyPreset = preset;
  void window.swarmDesktop.setTopologyPreset(preset);
  if (preset === "cooperative") {
    compBackend = "pi";
    compModel = "auto";
    compEffort = "auto";
    showToast("Preset: Cooperative Dual-GPU (FN 2M Orch → Q4 32-Slot Workers)");
  } else if (preset === "qwen4-high") {
    compBackend = "pi";
    compModel = "qwen4";
    compEffort = "high";
    showToast("Preset: Qwen4-First (High Effort, 32 Slots)");
  } else if (preset === "hybrid-external") {
    compBackend = "codex";
    compModel = "";
    compEffort = "high";
    showToast("Preset: Hybrid + External Handoff (Codex/Grok/Custom API ready)");
  }
  renderFleetBar();
  renderComposer();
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
  renderComposer();

  const pane = getFocusedPane();
  const activeThread = pane.detail?.thread || threadsList.find((t) => t.id === pane.threadId);
  const targetModel =
    compBackend === "codex" || compBackend === "grok" || compBackend === "custom-api"
      ? compCustomModel.trim() || (compBackend === "custom-api" ? "default" : "auto")
      : compModel;

  try {
    // External handoffs (Codex CLI, Grok CLI, Custom API)
    if (compBackend === "codex" || compBackend === "grok" || compBackend === "custom-api") {
      const res = await window.swarmDesktop.runExternalHandoff({
        backend: compBackend,
        prompt: prevPrompt,
        model: targetModel,
        effort: compEffort,
        role: compRole,
        cwd: compCwd.trim() || appConfig.homeDir,
        parentJobId: composerMode === "spawn_child" && pane.source !== "agy" ? pane.threadId : null,
        parentLane: activeThread?.agy_lane_id || (pane.source === "agy" ? pane.threadId : null),
        endpointUrl: compEndpointUrl.trim(),
        secretSource: compSecretSource,
        secretName: compSecretName.trim(),
        openInTmux: compOpenTmux,
      });
      if (res?.ok && res.job_id) {
        await loadThreads();
        openInPane(focusedPaneIdx, "handoff", String(res.job_id), "unified");
        showToast(`Dispatched ${compBackend} handoff (${res.job_id})`);
      } else {
        lastError = res?.error || `${compBackend} handoff failed`;
        composerText = prevPrompt;
      }
      return;
    }

    if (appConfig.mode === "remote") {
      lastError = "Remote HTTP mode (:8791) is read-only for local spawns. Use MCP Stdio on Local-Host or switch backend.";
      composerText = prevPrompt;
      return;
    }

    const canReplyMcp =
      pane.selection === "thread" &&
      pane.source === "mcp" &&
      composerMode === "reply" &&
      activeThread &&
      !isRunningStatus(activeThread.status);

    if (canReplyMcp) {
      const res = await window.swarmDesktop.callTool("local_subagent_send", {
        job_id: pane.threadId,
        message: prevPrompt,
        timeout_s: 600,
      });
      const sc = res?.structuredContent;
      if (sc?.job_id) {
        await loadThreads();
        openInPane(focusedPaneIdx, "mcp", String(sc.job_id), "unified");
      } else {
        lastError = sc?.error || "Follow-up send failed";
        composerText = prevPrompt;
      }
    } else {
      const args: Record<string, unknown> = {
        task: prevPrompt,
        role: compRole,
        model: compModel,
        effort: compEffort,
        backend: compBackend,
        cwd: compCwd.trim() || appConfig.homeDir,
        timeout_s: 600,
      };
      if (composerMode === "spawn_child" && pane.threadId && pane.selection === "thread") {
        if (pane.source === "agy") {
          args.parent_lane = activeThread?.agy_lane_id || pane.threadId;
        } else {
          args.parent_job_id = pane.threadId;
          if (activeThread?.agy_lane_id && activeThread.agy_lane_id !== "standalone") {
            args.parent_lane = activeThread.agy_lane_id;
          }
        }
      }
      const res = await window.swarmDesktop.callTool("local_subagent_spawn", args);
      const sc = res?.structuredContent;
      if (sc?.job_id) {
        await loadThreads();
        openInPane(focusedPaneIdx, "mcp", String(sc.job_id), "unified");
      } else {
        lastError = sc?.error || "Spawn failed";
        composerText = prevPrompt;
      }
    }
  } catch (err) {
    lastError = err instanceof Error ? err.message : String(err);
    composerText = prevPrompt;
  } finally {
    isSending = false;
    renderAll();
  }
}

async function handleSpawnSwarmSubmit(): Promise<void> {
  const lines = swarmTasksText.split("\n").map((s) => s.trim()).filter(Boolean).slice(0, 32);
  if (lines.length === 0 || isSpawningSwarm) return;
  isSpawningSwarm = true;
  renderModals();

  try {
    const pane = getFocusedPane();
    const args: Record<string, unknown> = {
      tasks: lines.map((t) => ({
        task: t,
        role: swarmRole,
        model: swarmModel,
        effort: swarmEffort,
        backend: swarmBackend,
        cwd: swarmCwd.trim() || appConfig.homeDir,
      })),
      concurrency: Math.max(1, Math.min(24, Number(swarmConcurrency) || 4)),
      default_model: swarmModel,
      default_effort: swarmEffort,
      default_backend: swarmBackend,
      verify: swarmVerify,
      wait: false,
      timeout_s: 600,
    };
    if (swarmAttachCurrentParent && pane.threadId && pane.selection === "thread") {
      if (pane.source === "agy") args.parent_lane = pane.detail?.thread?.agy_lane_id || pane.threadId;
      else args.parent_job_id = pane.threadId;
    }
    const res = await window.swarmDesktop.callTool("local_subagent_fanout", args);
    const sc = res?.structuredContent;
    swarmModalOpen = false;
    if (sc?.job_ids?.length) {
      showToast(`Spawned swarm ${sc.batch_id || ""} (${sc.job_ids.length} workers)`);
      await loadThreads();
      openInPane(focusedPaneIdx, "mcp", String(sc.job_ids[0]), "unified");
    } else {
      lastError = sc?.error || "Swarm spawn failed";
    }
  } catch (err) {
    lastError = err instanceof Error ? err.message : String(err);
  } finally {
    isSpawningSwarm = false;
    renderAll();
  }
}

function registerStreamPayload(p: StreamPayload): string {
  const id = `sp-${++streamSeq}`;
  streamPayloadStore.set(id, p);
  return id;
}

async function streamPayloadToAgy(p: StreamPayload): Promise<void> {
  const pane = getFocusedPane();
  const target =
    (p.target_conv_id && p.target_conv_id !== "standalone" ? p.target_conv_id : "") ||
    (pane.source === "agy" ? pane.threadId : pane.detail?.thread?.agy_lane_id || "") ||
    agyLanes[0]?.id ||
    "";
  if (!target) {
    showToast("No AGY lane available to stream into");
    return;
  }
  const res = await window.swarmDesktop.callTool("local_swarm_stream_to_agy", {
    target_conv_id: target,
    title: p.title,
    content: p.content,
    source: p.source,
    thread_id: p.thread_id,
    model: p.model,
  });
  const sc = res?.structuredContent;
  if (sc?.ok) showToast(`Streamed to AGY ${target.slice(0, 8)} (sha16=${sc.sha16 || "ok"})`);
  else showToast(`Stream failed: ${sc?.error || "error"}`);
}

// ---------------------------------------------------------------------------
// Renderers: Top 44px Command Deck Fleet Bar
// ---------------------------------------------------------------------------
function renderFleetBar(): void {
  const el = document.getElementById("fleet-bar-slot");
  if (!el) return;

  const engines = currentSnapshot?.engines || [];
  const apiEngs = (liveApiState?.engines || []) as any[];
  const q4 = engines.find((e) => e.alias === "qwen4");
  const fn = engines.find((e) => e.alias === "flash-next");
  const cas = engines.find((e) => e.alias === "cascade");

  const apiQ4 = apiEngs.find((e) => e.port === 8014);
  const apiFn = apiEngs.find((e) => e.port === 8012);

  const q4Up = q4 ? q4.up : Boolean(apiQ4?.up);
  const fnUp = fn ? fn.up : Boolean(apiFn?.up);
  const casUp = cas ? cas.up : Boolean(liveApiState?.engines_summary?.cascade_up);

  const q4Reqs = q4?.metrics?.running_reqs ?? apiQ4?.running_reqs ?? 0;
  const fnReqs = fn?.metrics?.running_reqs ?? apiFn?.running_reqs ?? 0;
  const q4Tok = q4?.metrics?.gen_throughput_tok_s ?? apiQ4?.decode_tokps;
  const fnTok = fn?.metrics?.gen_throughput_tok_s ?? apiFn?.decode_tokps;
  const q4Kv = q4?.metrics?.kv_total_human || (apiQ4 ? "9.2M" : "");
  const fnKv = fn?.metrics?.kv_total_human || (apiFn ? "6.4M" : "");

  const totalRun = Number(q4Reqs || 0) + Number(fnReqs || 0);
  const slotPct = Math.min(100, Math.round((totalRun / 40) * 100));
  const aggTok =
    currentSnapshot?.summary?.aggregate_gen_tok_s ??
    ((Number(q4Tok) || 0) + (Number(fnTok) || 0));

  el.innerHTML = `
    <div class="fb-left">
      <div class="brand-pill">⚡ AGY Local LLMs</div>
    </div>
    <div class="fb-center">
      <div class="engine-strip">
        <button type="button" class="eng-chip ${q4Up ? "is-up" : "is-down"}" data-set-layout="fleet" title="Local-Host GPU1 Qwen4 :8014 (32 slots)">
          <span class="dot ${q4Up ? "dot-running" : "dot-error"}"></span>
          <strong>GPU1 Q4</strong>
          <span class="mono">${q4Reqs}/32</span>
          ${typeof q4Tok === "number" ? `<span class="mono" style="color:var(--green)">${q4Tok.toFixed(0)} t/s</span>` : ""}
          ${q4Kv ? `<span class="mono" style="color:var(--text-3)">KV ${esc(q4Kv)}</span>` : ""}
        </button>
        <button type="button" class="eng-chip ${fnUp ? "is-up" : "is-down"}" data-set-layout="fleet" title="Local-Host GPU2 Flash-Next :8012 (8 slots, 2M ctx)">
          <span class="dot ${fnUp ? "dot-running" : "dot-error"}"></span>
          <strong>GPU2 FN</strong>
          <span class="mono">${fnReqs}/8</span>
          ${typeof fnTok === "number" && fnTok > 0 ? `<span class="mono" style="color:var(--green)">${fnTok.toFixed(0)} t/s</span>` : ""}
          ${fnKv ? `<span class="mono" style="color:var(--text-3)">KV ${esc(fnKv)}</span>` : ""}
        </button>
        <button type="button" class="eng-chip ${casUp ? "is-up" : "is-down"}" data-set-layout="fleet" title="E-Means 64 Cascade Router :8020">
          <span class="dot ${casUp ? "dot-running" : "dot-error"}"></span>
          <span>Cascade :8020</span>
        </button>
        <div class="eng-slot-bar" title="40-Slot Fleet Occupancy & Aggregate Decode Speed">
          <span class="mono">${totalRun}/40</span>
          <div class="slot-track"><div class="slot-fill" style="width:${slotPct}%"></div></div>
          <strong class="mono" style="color:var(--green)">${Number(aggTok || 0).toFixed(0)} t/s</strong>
        </div>
      </div>
      <select id="sel-topology-preset" class="preset-select" title="Topology Preset">
        <option value="cooperative" ${appConfig.topologyPreset === "cooperative" ? "selected" : ""}>Cooperative Dual-GPU (FN 2M Orch → Q4 32-Slot)</option>
        <option value="qwen4-high" ${appConfig.topologyPreset === "qwen4-high" ? "selected" : ""}>Qwen4-First (High · 32 Slots)</option>
        <option value="hybrid-external" ${appConfig.topologyPreset === "hybrid-external" ? "selected" : ""}>Hybrid + External Handoff (Codex/Grok/API)</option>
      </select>
    </div>
    <div class="fb-right">
      <div class="layout-switch">
        <button type="button" class="layout-btn ${layoutMode === "single" ? "is-active" : ""}" data-set-layout="single">Single</button>
        <button type="button" class="layout-btn ${layoutMode === "split2" ? "is-active" : ""}" data-set-layout="split2">Split 2</button>
        <button type="button" class="layout-btn ${layoutMode === "deck4" ? "is-active" : ""}" data-set-layout="deck4">Deck 4</button>
        <button type="button" class="layout-btn ${layoutMode === "fleet" ? "is-active" : ""}" data-set-layout="fleet">Fleet &amp; Gestalt</button>
      </div>
      <button type="button" class="btn btn-sm" id="btn-open-palette" title="Command Palette (Ctrl/Cmd+K)">⌘K</button>
      <button type="button" class="btn btn-sm btn-primary" id="btn-open-swarm">⚡ Swarm</button>
      <button type="button" class="btn btn-sm" id="btn-open-conn" title="Switch MCP Stdio vs Remote :8791">
        ⚙ ${appConfig.mode === "mcp" ? "MCP" : "Remote"}
      </button>
    </div>`;
}

// ---------------------------------------------------------------------------
// Renderers: Left Hierarchical Sidebar
// ---------------------------------------------------------------------------
function renderLocalBranch(t: ThreadSummary, childrenMap: Map<string, ThreadSummary[]>, depth: number, q: string): string {
  const focused = getFocusedPane();
  const isSel = focused.selection === "thread" && focused.threadId === t.id && focused.source === t.source;
  const srcBadge = t.source === "mcp" && t.backend ? `mcp·${t.backend}` : t.source === "handoff" ? `handoff·${t.backend}` : t.source;
  const live = liveStreams.get(t.id);
  const tokVal = live?.live_tok_s ?? t.tok_s ?? null;
  const kids = (childrenMap.get(t.id) || []).filter((c) => {
    if (!q) return true;
    return `${c.title} ${c.id} ${c.role || ""} ${c.model || ""} ${c.prompt_preview || ""}`.toLowerCase().includes(q);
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
        ${fmtTokBadge(tokVal)}
        ${t.tmux_session ? `<span class="chip">⌘ tmux</span>` : ""}
        ${kids.length > 0 ? `<span class="pill pill-accent" style="padding:0 5px;font-size:10px">↳ ${kids.length}</span>` : ""}
      </div>
    </button>`;
  if (kids.length === 0) return selfHtml;
  return selfHtml + kids.map((k) => renderLocalBranch(k, childrenMap, depth + 1, q)).join("");
}

function renderSidebar(): void {
  const box = document.getElementById("sb-scroll-body");
  const tabsEl = document.getElementById("sb-tabs-row");
  if (!box) return;

  const agyMap = new Map<string, ThreadSummary>();
  for (const t of threadsList) {
    if (t.source === "agy") agyMap.set(t.id, t);
  }
  for (const l of agyLanes) {
    if (!agyMap.has(l.id)) {
      agyMap.set(l.id, { ...l, source: "agy" });
    }
  }
  const agyNodes = Array.from(agyMap.values()).sort((a, b) => {
    const aAct = isRunningStatus(a.status) || (a.agy_subagents_active || 0) > 0 || (a.active_child_count || 0) > 0 ? 1 : 0;
    const bAct = isRunningStatus(b.status) || (b.agy_subagents_active || 0) > 0 || (b.active_child_count || 0) > 0 ? 1 : 0;
    if (aAct !== bAct) return bAct - aAct;
    return (b.mtime || 0) - (a.mtime || 0);
  });

  const handoffThreads = threadsList.filter((t) => t.source === "handoff");
  const localThreads = threadsList.filter((t) => t.source !== "agy" && t.source !== "handoff");

  if (tabsEl) {
    const activeCnt =
      agyNodes.filter((a) => isRunningStatus(a.status) || (a.agy_subagents_active || 0) > 0 || (a.active_child_count || 0) > 0).length +
      localThreads.filter((t) => isRunningStatus(t.status)).length +
      handoffThreads.filter((t) => isRunningStatus(t.status)).length;
    const swarmCnt =
      agyNodes.filter((a) => (a.swarm_board_count || 0) > 0 || (a.agy_subagents_total || 0) > 0).length +
      localThreads.filter((t) => Boolean(t.batch_id) || (t.child_count || 0) > 0).length;
    const filters: Array<[SidebarFilter, string, number]> = [
      ["all", "All", agyNodes.length + localThreads.length + handoffThreads.length],
      ["active", "Active", activeCnt],
      ["swarms", "Swarms", swarmCnt],
      ["local", "Local", localThreads.length],
      ["handoff", "Handoffs", handoffThreads.length],
    ];
    tabsEl.innerHTML = filters
      .map(([k, lbl, cnt]) => `<button type="button" class="src-tab ${sidebarFilter === k ? "is-active" : ""}" data-sb-filter="${k}">${lbl} <span class="mono">${cnt}</span></button>`)
      .join("");
  }

  const q = searchQuery.trim().toLowerCase();
  const matchesQ = (hay: string) => !q || hay.toLowerCase().includes(q);
  const focused = getFocusedPane();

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

  let agyTreeHtml = "";
  if (sidebarFilter !== "local" && sidebarFilter !== "handoff") {
    const cards: string[] = [];
    for (const agy of agyNodes) {
      const ownedLocals = localsByAgy.get(agy.id) || [];
      const fullSubs = focused.detail?.id === agy.id && Array.isArray(focused.detail.agy_subagents) ? focused.detail.agy_subagents : agy.agy_subagents || [];
      const sbCount = agy.swarm_board_count || 0;
      const subTotal = agy.agy_subagents_total || fullSubs.length;
      const subActive = agy.agy_subagents_active || fullSubs.filter((s) => s.active).length;
      const localActive = ownedLocals.filter((w) => isRunningStatus(w.status)).length;
      const hasActive = isRunningStatus(agy.status) || subActive > 0 || localActive > 0;

      if (sidebarFilter === "active" && !hasActive) continue;
      if (sidebarFilter === "swarms" && sbCount === 0 && subTotal === 0 && ownedLocals.length === 0) continue;

      const selfMatch = matchesQ(`${agy.title} ${agy.id} ${agy.prompt_preview || ""} ${agy.cwd || ""}`);
      const childMatch =
        ownedLocals.some((w) => matchesQ(`${w.title} ${w.id} ${w.role || ""} ${w.model || ""}`)) ||
        fullSubs.some((s) => matchesQ(`${s.title} ${s.role} ${s.id}`));
      if (q && !selfMatch && !childMatch) continue;

      let expanded = focused.threadId === agy.id || hasActive || (q.length > 0 && childMatch);
      if (userExpandedAgy.has(agy.id)) expanded = true;
      if (userCollapsedAgy.has(agy.id)) expanded = false;

      const isSel = focused.selection === "thread" && focused.source === "agy" && focused.threadId === agy.id;
      const hasKids = sbCount > 0 || ownedLocals.length > 0 || subTotal > 0;

      // Aggregate tok/s across lane or owned workers
      const laneTok =
        agy.tok_s ||
        ownedLocals.reduce((mx, w) => Math.max(mx, liveStreams.get(w.id)?.live_tok_s || w.tok_s || 0), 0) ||
        null;

      let childrenHtml = "";
      if (expanded && hasKids) {
        const parts: string[] = [];
        if (sbCount > 0) {
          const sbSel = isSel && focused.detailViewMode === "swarm_board";
          parts.push(`
            <button type="button" class="tree-branch-item is-board ${sbSel ? "is-active" : ""}" data-open-swarm-board="${esc(agy.id)}">
              <div class="tc-line1">
                <span>📋</span>
                <span class="tc-title">Swarm Board (${sbCount} posts)</span>
                <span class="tc-age">${esc(fmtAge(parseIsoSec(agy.swarm_last_ts || "")))}</span>
              </div>
            </button>`);
        }
        for (const w of ownedLocals) {
          if (q && !selfMatch && !matchesQ(`${w.title} ${w.id} ${w.role || ""} ${w.model || ""}`)) continue;
          parts.push(renderLocalBranch(w, childrenByJobId, 1, q));
        }
        const activeSubs = fullSubs.filter((s) => s.active);
        const finSubs = fullSubs.filter((s) => !s.active);
        const showAll = expandedOlderSubagents.has(agy.id);
        const shownSubs = [...activeSubs, ...(showAll ? finSubs : finSubs.slice(0, 3))];
        for (const sub of shownSubs) {
          if (q && !selfMatch && !matchesQ(`${sub.title} ${sub.role} ${sub.id}`)) continue;
          const subSel = focused.selection === "thread" && focused.source === "agy" && focused.threadId === sub.id;
          parts.push(`
            <button type="button" class="tree-branch-item ${subSel ? "is-active" : ""}" data-thread-src="agy" data-thread-id="${esc(sub.id)}">
              <div class="tc-line1">
                <span class="dot ${sub.active ? "dot-running" : "dot-idle"}"></span>
                <span class="tc-title">${esc(sub.role || sub.title)}</span>
                <span class="tc-age">${esc(fmtAge(sub.mtime))}</span>
              </div>
              <div class="tc-line2"><span class="chip">agy-sub</span><span class="chip">${sub.active ? "active" : "killed"}</span></div>
            </button>`);
        }
        const hidden = Math.max(0, subTotal - shownSubs.length);
        if (hidden > 0 && !showAll) {
          parts.push(`<button type="button" class="tree-older-btn" data-expand-older-subs="${esc(agy.id)}">+ ${hidden} older subagents</button>`);
        } else if (showAll && finSubs.length > 3) {
          parts.push(`<button type="button" class="tree-older-btn" data-collapse-older-subs="${esc(agy.id)}">− Collapse older</button>`);
        }
        if (parts.length > 0) childrenHtml = `<div class="tree-children">${parts.join("")}</div>`;
      }

      cards.push(`
        <div class="tree-agy-node">
          <div class="tree-agy-row ${isSel && focused.detailViewMode !== "swarm_board" ? "is-active" : ""}">
            <button type="button" class="tree-chevron-btn" data-toggle-agy="${esc(agy.id)}">${hasKids ? (expanded ? "▾" : "▸") : "·"}</button>
            <button type="button" class="tree-agy-main-btn" data-thread-src="agy" data-thread-id="${esc(agy.id)}">
              <div class="tc-line1">
                <span class="dot ${dotClass(hasActive ? "active" : agy.status)}"></span>
                <span class="tc-title" title="${esc(agy.title)}">${esc(agy.title)}</span>
                <span class="tc-age">${esc(fmtAge(agy.mtime))}</span>
              </div>
              <div class="tc-line2">
                <span class="chip">★ agy</span>
                ${fmtTokBadge(laneTok)}
                ${subActive + localActive > 0 ? `<span class="pill pill-up" style="padding:0 5px;font-size:10px">${subActive + localActive} live</span>` : ""}
                ${sbCount > 0 ? `<span class="chip">${sbCount} swarm</span>` : ""}
              </div>
            </button>
          </div>
          ${childrenHtml}
        </div>`);
    }
    if (cards.length > 0) {
      agyTreeHtml = `<div class="sb-section-head"><span>AGY Conversations (${cards.length})</span></div><div class="tree-group">${cards.join("")}</div>`;
    }
  }

  const filteredStandalone =
    sidebarFilter === "handoff"
      ? []
      : standaloneRoots.filter((t) => {
          const kids = childrenByJobId.get(t.id) || [];
          const anyAct = isRunningStatus(t.status) || kids.some((k) => isRunningStatus(k.status));
          if (sidebarFilter === "active" && !anyAct) return false;
          if (sidebarFilter === "swarms" && !t.batch_id && kids.length === 0) return false;
          if (q && !matchesQ(`${t.title} ${t.id} ${t.role || ""} ${t.model || ""} ${t.prompt_preview || ""}`)) return false;
          return true;
        });

  const standaloneHtml =
    filteredStandalone.length > 0
      ? `<div class="sb-section-head" id="toggle-standalone-group" style="margin-top:4px">
          <span>${standaloneCollapsed ? "▸" : "▾"} Standalone Local Chats &amp; Swarms (${filteredStandalone.length})</span>
        </div>
        ${standaloneCollapsed ? "" : `<div class="tree-group">${filteredStandalone.map((t) => renderLocalBranch(t, childrenByJobId, 1, q)).join("")}</div>`}`
      : "";

  const filteredHandoffs =
    sidebarFilter === "local"
      ? []
      : handoffThreads.filter((t) => {
          if (sidebarFilter === "active" && !isRunningStatus(t.status)) return false;
          if (q && !matchesQ(`${t.title} ${t.id} ${t.backend || ""} ${t.model || ""}`)) return false;
          return true;
        });

  const handoffsHtml =
    filteredHandoffs.length > 0
      ? `<div class="sb-section-head" id="toggle-handoffs-group" style="margin-top:4px">
          <span>${handoffsCollapsed ? "▸" : "▾"} External Handoffs (${filteredHandoffs.length})</span>
        </div>
        ${handoffsCollapsed ? "" : `<div class="tree-group">${filteredHandoffs.map((t) => renderLocalBranch(t, new Map(), 1, q)).join("")}</div>`}`
      : "";

  box.innerHTML =
    !agyTreeHtml && !standaloneHtml && !handoffsHtml
      ? `<div class="empty-state">No matching lanes. Click <strong>+ New Chat</strong> or switch filter!</div>`
      : `${agyTreeHtml}${standaloneHtml}${handoffsHtml}`;

  const pinnedLr = document.getElementById("btn-lanes-rollup-pinned");
  if (pinnedLr) {
    pinnedLr.classList.toggle("is-active", layoutMode !== "fleet" && focused.selection === "lanes_rollup");
  }
  const pinned = document.getElementById("btn-consolidated-pinned");
  if (pinned) {
    pinned.classList.toggle("is-active", layoutMode !== "fleet" && focused.selection === "consolidated");
  }
}

// ---------------------------------------------------------------------------
// Renderers: Conversation Panes (Single / Split 2 / Deck 4)
// ---------------------------------------------------------------------------
function renderCardStreamActions(p: StreamPayload): string {
  const spId = registerStreamPayload(p);
  return `
    <div class="card-actions-row">
      <button type="button" class="btn btn-sm btn-primary" data-stream-action="lane" data-sp-id="${spId}">→ Stream to AGY Lane</button>
      <button type="button" class="btn btn-sm" data-stream-action="copy" data-sp-id="${spId}">📋 Copy</button>
    </div>`;
}

function renderMessageItem(m: ThreadMessage, keyPrefix: string, idx: number, mode: DetailViewMode, fallbackAgent: string, fallbackModel: string): string {
  const msgKey = `${keyPrefix}:${m.index ?? idx}:${m.role}`;
  if (m.role === "thinking") {
    if (mode === "consolidated") return "";
    const open = expandedCollapseIds.has(msgKey);
    const chars = m.chars || (m.text || "").length;
    return `
      <div class="collapse-chip">
        <button type="button" class="collapse-trigger" data-collapse-key="${esc(msgKey)}">
          <span>◌ Thinking (${chars} chars)</span><span class="mono">${open ? "Hide ▾" : "Show ▸"}</span>
        </button>
        ${open ? `<div class="collapse-body mono">${esc(m.text || "")}</div>` : ""}
      </div>`;
  }
  if (m.role === "tool" || m.is_tool_batch) {
    if (mode === "consolidated") return "";
    const open = expandedCollapseIds.has(msgKey);
    const title = m.tool_summary ? `⚙ ${m.tool_count || 1} tool call(s): ${m.tool_summary}` : `⚙ ${m.title || "Tool call"}`;
    const body = (m.tool_calls || []).map((tc) => `▸ ${tc.name || "tool"} ${tc.args || ""}`).join("\n") || m.text || "";
    return `
      <div class="collapse-chip">
        <button type="button" class="collapse-trigger" data-collapse-key="${esc(msgKey)}">
          <span>${esc(title)}</span><span class="mono">${open ? "Hide ▾" : "Show ▸"}</span>
        </button>
        ${open ? `<div class="collapse-body mono">${esc(body)}</div>` : ""}
      </div>`;
  }
  if (m.role === "system") {
    if (m.is_error) {
      return `<div class="turn-card role-error"><div class="turn-head"><span class="turn-role-label">✖ ERROR</span><span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span></div>${renderMarkdownSafe(m.text)}</div>`;
    }
    const low = (m.text || "").toLowerCase();
    if (m.system_kind === "peer_message") {
      if (mode === "consolidated") return "";
      const kindBadge =
        m.sender_kind === "subagent"
          ? "SUBAGENT"
          : m.sender_kind === "swarm_worker"
          ? "SWARM WORKER"
          : "PEER LANE";
      const sLabel = m.sender_label || "Peer";
      const sModel = m.sender_model || m.model || "";
      const sidChip =
        m.sender_id && sLabel.toLowerCase() !== m.sender_id.toLowerCase()
          ? `<span class="chip mono">${esc(m.sender_id)}</span>`
          : "";
      const modelChip = sModel
        ? `<span class="chip chip-model" title="${esc(sModel)}">${esc(shortModelName(sModel))}</span>`
        : "";
      return `
        <div class="turn-card role-peer">
          <div class="turn-head">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span class="turn-role-label">📨 ${kindBadge} · ${esc(sLabel)}</span>
              ${sidChip}
              ${modelChip}
            </div>
            <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
          </div>
          ${renderMarkdownSafe(m.text)}
        </div>`;
    }
    if (mode === "consolidated") return "";
    const sysTitle = low.includes("plan mode") || low.includes("<plan>") ? "AGY Harness · Plan / Directive" : m.title || "System / Runtime";
    if (mode === "trace") {
      return `<div class="turn-card"><div class="turn-head"><span class="turn-role-label">· ${esc(sysTitle)}</span><span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span></div>${renderMarkdownSafe(m.text)}</div>`;
    }
    const open = expandedCollapseIds.has(msgKey);
    return `
      <div class="collapse-chip">
        <button type="button" class="collapse-trigger" data-collapse-key="${esc(msgKey)}">
          <span>· ${esc(sysTitle)} (${(m.text || "").length} chars)</span><span class="mono">${open ? "Hide ▾" : "Show ▸"}</span>
        </button>
        ${open ? `<div class="collapse-body mono">${esc(m.text || "")}</div>` : ""}
      </div>`;
  }
  if (m.role === "user") {
    return `<div class="turn-card role-user"><div class="turn-head"><span class="turn-role-label">▸ USER</span><span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span></div>${renderMarkdownSafe(m.text)}</div>`;
  }
  const agentName = m.agent_label || fallbackAgent || "Assistant";
  const modelStr = m.model || fallbackModel || "";
  return `
    <div class="turn-card role-assistant">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <span class="turn-role-label">◆ ${esc(agentName)}</span>
          ${modelStr ? `<span class="chip chip-model">${esc(modelStr)}</span>` : ""}
        </div>
        <span class="turn-ts">${esc((m.ts || "").replace("T", " ").slice(0, 19))}</span>
      </div>
      ${renderMarkdownSafe(m.text)}
    </div>`;
}

function renderSwarmPostCard(post: SwarmBoardPost, laneId: string, fullWidth: boolean): string {
  const mentions = (post.mentions || []).map((m) => `<span class="chip chip-mention">@${esc(m)}</span>`).join("");
  const badge = post.is_done ? `<span class="pill pill-up">DONE</span>` : post.is_blocked ? `<span class="pill pill-down">BLOCKED</span>` : post.kind === "brief" ? `<span class="pill pill-violet">BRIEF</span>` : "";
  const actions =
    post.is_done || post.is_blocked || fullWidth
      ? renderCardStreamActions({ title: `Swarm @${post.agent} #${post.seq}`, content: post.text, source: "agy-swarm", thread_id: `#${post.seq}`, model: post.agent, target_conv_id: laneId })
      : "";
  return `
    <div class="inline-swarm-card">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
          <span class="pill pill-violet">📋 SWARM · @${esc(post.agent)} [#${esc(post.seq)}]</span>
          ${badge}${mentions}
        </div>
        <span class="turn-ts">${esc((post.ts_utc || post.ts || post.time_local || "").replace("T", " ").slice(0, 19))}</span>
      </div>
      ${renderMarkdownSafe(post.text)}
      ${actions}
    </div>`;
}

function renderLocalWorkerCard(w: LocalWorkerSummary, laneId: string): string {
  const out = (w.latest_output || "").trim();
  const actions = out
    ? renderCardStreamActions({ title: w.title || `${w.role || "worker"} (${w.source})`, content: out, source: w.source, thread_id: w.id, model: w.model || w.backend || "", target_conv_id: laneId })
    : "";
  return `
    <div class="inline-worker-card">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">
          <span class="pill pill-up">⚙ LOCAL · ${esc(w.source)}</span>
          <strong>${esc(w.title || w.id)}</strong>
          ${threadStatusPill(w.status)}
          ${w.model ? `<span class="chip chip-model">${esc(shortModelName(w.model))}</span>` : ""}
          ${fmtTokBadge(w.tok_s)}
        </div>
        <div style="display:flex;align-items:center;gap:5px">
          ${w.tmux_session ? `<button type="button" class="btn btn-sm" data-open-tmux="${esc(w.tmux_session)}">tmux</button>` : ""}
          <button type="button" class="btn btn-sm" data-jump-src="${esc(w.source)}" data-jump-id="${esc(w.id)}">Inspect</button>
        </div>
      </div>
      ${renderMarkdownSafe(out || "(worker active — streaming…)")}
      ${actions}
    </div>`;
}

function renderLiveStreamingBubble(pane: DeckPane, delta: StreamDeltaPayload, isRunning: boolean): string {
  if (!delta.text && !delta.thinking && !delta.active_tool) return "";
  const thKey = `live-think:${pane.slot}:${pane.threadId}`;
  const thOpen = expandedCollapseIds.has(thKey);
  const thinkChip = delta.thinking
    ? `<div class="collapse-chip">
        <button type="button" class="collapse-trigger" data-collapse-key="${esc(thKey)}">
          <span>◌ Live Thinking (${delta.thinking.length} chars)</span><span class="mono">${thOpen ? "Hide ▾" : "Show ▸"}</span>
        </button>
        ${thOpen ? `<div class="collapse-body mono">${esc(delta.thinking)}</div>` : ""}
      </div>`
    : "";
  const toolBadge = delta.active_tool ? `<span class="pill pill-accent"><span class="tool-spinner"></span> ${esc(delta.active_tool)}</span>` : "";
  const tokBadge = fmtTokBadge(delta.live_tok_s);
  return `
    <div class="turn-card role-streaming">
      <div class="turn-head">
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
          <span class="turn-role-label">${isRunning && !delta.done ? "⚡ LIVE STREAM" : "⚡ STREAM CAPTURE"}</span>
          ${tokBadge}
          ${toolBadge}
        </div>
        <span class="turn-ts mono">offset ${delta.offset}B</span>
      </div>
      ${thinkChip}
      <div class="md-body">${renderMarkdownSafe(delta.text || "")}${isRunning && !delta.done ? `<span class="stream-cursor">▌</span>` : ""}</div>
    </div>`;
}

function scrollPaneToBottom(paneIdx: number, smooth = false): void {
  const el = document.getElementById(`pane-stream-${paneIdx}`);
  if (!el) return;
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  const p = panes[paneIdx];
  if (p) {
    p.stickToBottom = true;
    p.showNewOutputPill = false;
  }
  const pill = document.getElementById(`jump-pill-${paneIdx}`);
  if (pill) pill.style.display = "none";
}


function renderElectronAllLanesRollup(): string {
  const data = allLanesRollup;
  if (!data || !Array.isArray(data.lanes) || data.lanes.length === 0) {
    return `<div class="empty-state">Gathering live roll-up across AGY, Claude Code, Codex CLI, and MCP swarms…</div>`;
  }
  const lanes = data.lanes.filter((ln: any) => {
    if (allLanesFilter === "active") return ln.coord_active || (ln.counts?.active || 0) > 0;
    if (allLanesFilter === "errors") return (ln.counts?.error || 0) > 0;
    if (allLanesFilter === "agy") return ln.source === "agy";
    if (allLanesFilter === "claude") return ln.source === "claude";
    if (allLanesFilter === "codex") return ln.source === "codex";
    if (allLanesFilter === "local") return ln.source === "mcp" || ln.source === "pi" || ln.source === "gemini";
    return true;
  });
  const filterBar = `
    <div class="lr-topbar">
      <div class="lr-kpi-row">
        <span class="lr-kpi"><strong>${data.lane_count}</strong> Lanes</span>
        <span class="lr-kpi"><strong>${data.total_agents}</strong> Agents</span>
        <span class="lr-kpi is-green"><strong>${data.total_active}</strong> Active</span>
        ${data.total_local_tok_s > 0 ? `<span class="lr-kpi is-cyan"><strong>⚡ ${Number(data.total_local_tok_s).toFixed(0)}</strong> t/s</span>` : ""}
      </div>
      <div class="view-pills">
        ${["all", "active", "errors", "agy", "claude", "codex", "local"].map((f) => `<button type="button" class="view-pill ${allLanesFilter === f ? "is-active" : ""}" data-all-lanes-filter="${f}">${f}</button>`).join("")}
      </div>
    </div>`;
  const cards = lanes.map((ln: any) => {
    const c = ln.counts || {};
    const badge = ln.cli_badge || String(ln.source || "").toUpperCase();
    const subs = [...(ln.active_agents || []).slice(0, 5), ...(ln.recent_agents || []).slice(0, 3)];
    return `
      <div class="lr-lane-card ${c.active > 0 || ln.coord_active ? "is-live" : ""}">
        <div class="lr-lane-head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;flex:1">
            ${threadStatusPill(ln.status)}
            <span class="lr-cli-badge">${esc(badge)}</span>
            <button type="button" class="lr-lane-title-btn" data-open-lane-stream="${esc(ln.lane_id)}" data-open-lane-src="${esc(ln.source || "agy")}">${esc(ln.title)}</button>
            ${ln.model ? `<span class="chip chip-model">${esc(shortModelName(ln.model))}</span>` : ""}
          </div>
          <button type="button" class="btn btn-sm btn-primary" data-open-lane-stream="${esc(ln.lane_id)}" data-open-lane-src="${esc(ln.source || "agy")}">⚡ Lane Stream (${c.total_agents || 1})</button>
        </div>
        ${ln.coord_headline ? `<div class="lr-coord-line"><span class="chip">Coordinator</span><span class="lr-coord-hl">${esc(ln.coord_headline)}</span></div>` : ""}
        ${subs.length > 0 ? `<div class="lr-agent-list">${subs.map((a: any) => `<div class="lr-agent-row"><span class="lr-agent-title">${esc(a.title)}</span><span class="chip chip-model">${esc(shortModelName(a.model || ""))}</span><span class="lr-agent-hl">${esc(a.latest_headline || a.status)}</span></div>`).join("")}</div>` : ""}
      </div>`;
  }).join("");
  return `${filterBar}<div class="lr-lanes-grid">${cards}</div>`;
}

function renderElectronLaneStream(pane: DeckPane, msgs: ThreadMessage[], swarmPosts: SwarmBoardPost[], localWorkers: LocalWorkerSummary[]): string {
  const lr = pane.detail?.lane_rollup;
  const th = pane.detail?.thread;
  const agents = lr?.agents || [];
  const subEvents = lr?.subagent_events || [];
  const events: Array<{ mtime: number; tag: string; agent: string; model: string; text: string }> = [];
  msgs.forEach((m) => {
    if (m.role === "assistant" && (m.text || "").trim()) {
      events.push({ mtime: m.mtime || parseIsoSec(m.ts) || 0, tag: "d0·COORD", agent: th?.title || "Coordinator", model: m.model || th?.model || "", text: m.text });
    }
  });
  subEvents.forEach((se: any) => events.push({ mtime: se.mtime || parseIsoSec(se.ts) || 0, tag: "d1·SUB", agent: se.agent_title || "Subagent", model: se.model || "", text: se.text || se.headline || "" }));
  localWorkers.forEach((w) => events.push({ mtime: w.mtime || 0, tag: `d1·${(w.source || "MCP").toUpperCase()}`, agent: w.title || w.id, model: w.model || "", text: w.latest_output || w.role || "" }));
  swarmPosts.forEach((p) => events.push({ mtime: p.mtime || 0, tag: `BOARD #${p.seq}`, agent: `@${p.agent}`, model: p.model || "", text: p.text || "" }));
  events.sort((a, b) => b.mtime - a.mtime);
  const kpi = `<div class="lr-summary-box"><div class="lr-kpi-row"><span class="lr-kpi"><strong>${lr?.total_agents ?? 1}</strong> Agents</span><span class="lr-kpi is-green"><strong>${lr?.active_count ?? 0}</strong> Active</span><span class="lr-kpi"><strong>${agents.length}</strong> Children</span></div></div>`;
  const list = events.slice(0, 120).map((ev) => `<div class="lr-ev-card"><div class="lr-ev-head"><span class="chip mono">${esc(ev.tag)}</span><strong>${esc(ev.agent)}</strong>${ev.model ? `<span class="chip chip-model">${esc(shortModelName(ev.model))}</span>` : ""}</div><div class="lr-ev-body">${renderMarkdownSafe(ev.text.slice(0, 900))}</div></div>`).join("");
  return `${kpi}<div class="lr-stream-list">${list || '<div class="empty-state">No events yet.</div>'}</div>`;
}

function renderDeckPaneHtml(pane: DeckPane): string {
  const isFocused = pane.slot === focusedPaneIdx;
  const th = pane.detail?.thread || threadsList.find((t) => t.id === pane.threadId);
  const liveDelta = pane.threadId ? liveStreams.get(pane.threadId) : undefined;
  const tokVal = liveDelta?.live_tok_s ?? th?.tok_s ?? null;

  let title = "★ All Consolidated Outputs";
  let subHtml = `<span>Chronological summary across AGY, Swarm, MCP, omp, Pi &amp; Handoffs</span>`;
  let runningStopId = "";

  if (pane.selection === "new_chat") {
    title = "New Local / Handoff Conversation";
    subHtml = `<span>Ready on <strong>${esc(compBackend)}</strong> · ${esc(compModel)} ($0 local or external on demand)</span>`;
  } else if (pane.selection === "thread") {
    title = th?.title || pane.threadId || "Thread";
    const status = th?.status || "unknown";
    const agentLabel = th?.agent_label || `${pane.source}·${th?.backend || pane.source}`;
    const modelStr = th?.model_alias || th?.model || "auto";
    const effort = th?.effort ? ` (${th.effort})` : "";
    if ((pane.source === "mcp" || pane.source === "handoff") && isRunningStatus(status)) {
      runningStopId = pane.threadId;
    }
    subHtml = [
      threadStatusPill(status),
      `<span class="chip">${esc(agentLabel)}</span>`,
      `<span class="chip chip-model">${esc(shortModelName(modelStr))}${esc(effort)}</span>`,
      fmtTokBadge(tokVal),
      th?.tmux_session ? `<button type="button" class="btn btn-sm" data-open-tmux="${esc(th.tmux_session)}">⌘ Attach tmux</button>` : "",
    ]
      .filter(Boolean)
      .join("");
  }

  const viewPills =
    pane.selection === "thread"
      ? `<div class="view-pills">
          <button type="button" class="view-pill ${pane.detailViewMode === "lane_stream" ? "is-active" : ""}" data-pane-view="lane_stream" data-pane-slot="${pane.slot}">⚡ Lane Stream</button>
          <button type="button" class="view-pill ${pane.detailViewMode === "unified" ? "is-active" : ""}" data-pane-view="unified" data-pane-slot="${pane.slot}">Unified</button>
          <button type="button" class="view-pill ${pane.detailViewMode === "consolidated" ? "is-active" : ""}" data-pane-view="consolidated" data-pane-slot="${pane.slot}">Consolidated</button>
          ${pane.source === "agy" ? `<button type="button" class="view-pill ${pane.detailViewMode === "swarm_board" ? "is-active" : ""}" data-pane-view="swarm_board" data-pane-slot="${pane.slot}">Swarm Board</button>` : ""}
          <button type="button" class="view-pill ${pane.detailViewMode === "trace" ? "is-active" : ""}" data-pane-view="trace" data-pane-slot="${pane.slot}">Trace</button>
        </div>`
      : "";

  const childJobs = pane.detail?.child_jobs || [];
  const agySubs = (pane.detail?.agy_subagents || []).filter((s) => s.active);
  const subBarHtml =
    pane.selection === "thread" && (childJobs.length > 0 || agySubs.length > 0)
      ? `<div class="subagents-bar">
          <span class="mono" style="font-size:10.5px;color:var(--text-3)">Active/Child (${agySubs.length + childJobs.length})</span>
          ${agySubs.slice(0, 6).map((s) => `<button type="button" class="subagent-chip" data-jump-src="agy" data-jump-id="${esc(s.id)}"><span class="dot dot-running"></span><strong>${esc(s.role)}</strong></button>`).join("")}
          ${childJobs.slice(0, 10).map((c) => `<button type="button" class="subagent-chip" data-jump-src="mcp" data-jump-id="${esc(c.job_id)}"><span class="dot ${dotClass(c.status)}"></span><strong>${esc(c.role)}</strong><span class="chip">${esc(shortModelName(c.model))}</span></button>`).join("")}
        </div>`
      : "";

  // Stream body HTML
  let streamHtml = "";
  if (pane.selection === "lanes_rollup") {
    streamHtml = renderElectronAllLanesRollup();
  } else if (pane.selection === "consolidated") {
    const ordered = [...consolidatedOutputs].reverse();
    streamHtml =
      ordered.length === 0
        ? `<div class="empty-state">No consolidated outputs yet.</div>`
        : ordered
            .map((o) => {
              const act =
                o.kind === "worker_output" || o.kind === "assistant"
                  ? renderCardStreamActions({ title: o.agy_lane_title || o.title || o.thread_id, content: o.text, source: o.source, thread_id: o.thread_id, model: o.model || "", target_conv_id: o.agy_lane_id || undefined })
                  : "";
              return `<div class="output-card">
                <div class="output-card-head">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                    <span class="mono" style="color:var(--text-3)">${esc((o.ts || "").replace("T", " ").slice(0, 19))}</span>
                    <button type="button" class="link-btn" data-jump-src="${esc(o.source)}" data-jump-id="${esc(o.thread_id)}">${esc(o.agy_lane_title || o.title || o.thread_id)}</button>
                    ${threadStatusPill(o.status)}
                    ${o.model ? `<span class="chip chip-model">${esc(shortModelName(o.model))}</span>` : ""}
                  </div>
                  <span class="chip">${esc(o.source)}</span>
                </div>
                ${renderMarkdownSafe(o.text)}
                ${act}
              </div>`;
            })
            .join("");
  } else if (pane.selection === "new_chat") {
    streamHtml = `
      <div class="empty-state" style="margin:auto;max-width:540px">
        <h3 style="margin:0 0 8px;color:var(--text)">AGY Local LLMs &amp; On-Demand External Handoff</h3>
        <p style="margin:0 0 12px;color:var(--text-2)">Local Qwen4 (:8014 DFlash2 B=8, 32 slots) &amp; Flash-Next (:8012 2M ctx) run at $0 cloud quota, or pick <strong>codex</strong>, <strong>grok</strong>, or <strong>custom-api</strong> below.</p>
        <div style="display:flex;gap:6px;justify-content:center;flex-wrap:wrap">
          <span class="chip">Backend: ${esc(compBackend)}</span>
          <span class="chip">Model: ${esc(compModel)}</span>
          <span class="chip">Role: ${esc(compRole)}</span>
        </div>
      </div>`;
  } else if (pane.selection === "thread") {
    const msgs = pane.detail?.messages || [];
    const swarmPosts = pane.detail?.swarm_board || [];
    const localWorkers = pane.detail?.local_workers || [];
    const laneId = th?.agy_lane_id || pane.threadId;

    if (!pane.detail || pane.detail.id !== pane.threadId) {
      streamHtml = liveDelta ? renderLiveStreamingBubble(pane, liveDelta, true) : `<div class="empty-state">Loading thread turns…</div>`;
    } else if (pane.detailViewMode === "lane_stream") {
      streamHtml = renderElectronLaneStream(pane, msgs, swarmPosts, localWorkers);
    } else if (pane.detailViewMode === "swarm_board" && pane.source === "agy") {
      const agents = new Map<string, number>();
      for (const p of swarmPosts) agents.set(p.agent, (agents.get(p.agent) || 0) + 1);
      const rosterPills = [
        `<button type="button" class="view-pill ${pane.swarmRosterFilter === "all" ? "is-active" : ""}" data-swarm-roster="all" data-pane-slot="${pane.slot}">All (${swarmPosts.length})</button>`,
        ...Array.from(agents.entries()).sort((a, b) => b[1] - a[1]).slice(0, 12).map(([ag, cnt]) => `<button type="button" class="view-pill ${pane.swarmRosterFilter === ag ? "is-active" : ""}" data-swarm-roster="${esc(ag)}" data-pane-slot="${pane.slot}">@${esc(ag)} (${cnt})</button>`),
      ];
      const filtered = pane.swarmRosterFilter === "all" ? swarmPosts : swarmPosts.filter((p) => p.agent === pane.swarmRosterFilter || (p.mentions || []).includes(pane.swarmRosterFilter));
      streamHtml = swarmPosts.length === 0 ? `<div class="empty-state">No Swarm Board posts.</div>` : `<div class="swarm-filter-bar">${rosterPills.join("")}</div>` + filtered.map((p) => renderSwarmPostCard(p, laneId, true)).join("");
    } else {
      type Item = { kind: "msg"; mtime: number; order: number; msg: ThreadMessage; idx: number } | { kind: "swarm"; mtime: number; order: number; post: SwarmBoardPost } | { kind: "worker"; mtime: number; order: number; worker: LocalWorkerSummary };
      const tl: Item[] = [];
      let prevMt = 0;
      msgs.forEach((m, i) => {
        const mt = m.mtime || parseIsoSec(m.ts) || prevMt + 0.001;
        prevMt = mt;
        if (pane.detailViewMode === "consolidated" && m.role !== "user" && m.role !== "assistant" && !(m.role === "system" && m.is_error)) return;
        tl.push({ kind: "msg", mtime: mt, order: i, msg: m, idx: i });
      });
      if (pane.source === "agy") {
        swarmPosts.forEach((p, i) => {
          if (pane.detailViewMode === "consolidated" && !p.is_done) return;
          tl.push({ kind: "swarm", mtime: p.mtime || 0, order: 10000 + (p.seq || i), post: p });
        });
        localWorkers.forEach((w, i) => {
          const st = (w.status || "").toLowerCase();
          if (pane.detailViewMode === "consolidated" && st !== "done" && st !== "turn_cap") return;
          tl.push({ kind: "worker", mtime: w.mtime || 0, order: 20000 + i, worker: w });
        });
      }
      tl.sort((a, b) => (a.mtime !== b.mtime ? a.mtime - b.mtime : a.order - b.order));
      streamHtml = tl
        .map((it) => {
          if (it.kind === "msg") return renderMessageItem(it.msg, `${pane.slot}:${pane.threadId}`, it.idx, pane.detailViewMode, th?.agent_label || th?.title || "Assistant", th?.model_alias || th?.model || "");
          if (it.kind === "swarm") return renderSwarmPostCard(it.post, laneId, false);
          return renderLocalWorkerCard(it.worker, laneId);
        })
        .filter(Boolean)
        .join("");

      const isRun = isRunningStatus(th?.status);
      if (liveDelta && (isRun || !msgs.some((m) => m.role === "assistant"))) {
        streamHtml += renderLiveStreamingBubble(pane, liveDelta, isRun);
      }
      if (!streamHtml) {
        streamHtml = `<div class="empty-state">${isRun ? "Worker running — waiting for first tokens…" : "No parsed turns yet."}</div>`;
      }
      if (pane.detailViewMode === "trace" && pane.detail?.raw_log_tail) {
        const rk = `raw:${pane.slot}:${pane.threadId}`;
        const open = expandedCollapseIds.has(rk);
        streamHtml += `<div class="collapse-chip"><button type="button" class="collapse-trigger" data-collapse-key="${esc(rk)}"><span>Raw Log Tail</span><span class="mono">${open ? "Hide ▾" : "Show ▸"}</span></button>${open ? `<div class="collapse-body mono">${esc(pane.detail.raw_log_tail)}</div>` : ""}</div>`;
      }
    }
  }

  const streamAgyBtn =
    pane.selection === "thread" && pane.detail?.messages?.length
      ? (() => {
          const lastAsst = [...pane.detail.messages].reverse().find((m) => m.role === "assistant");
          if (!lastAsst) return "";
          const spId = registerStreamPayload({ title: title, content: lastAsst.text, source: pane.source, thread_id: pane.threadId, model: th?.model || "", target_conv_id: th?.agy_lane_id || undefined });
          return `<button type="button" class="btn btn-sm" data-stream-action="lane" data-sp-id="${spId}" title="Stream latest output to AGY Lane">→ AGY</button>`;
        })()
      : "";

  return `
    <section class="deck-pane ${isFocused ? "is-focused" : ""}" data-focus-pane="${pane.slot}">
      <header class="pane-header">
        <div class="pane-head-left">
          ${pane.slot === 0 ? `<button type="button" class="btn btn-sm" id="btn-toggle-sb" title="Toggle Sidebar">☰</button>` : ""}
          <span class="pane-slot-badge">#${pane.slot + 1}</span>
          <div class="pane-title-col">
            <div class="pane-title" title="${esc(title)}">${esc(title)}</div>
            <div class="pane-sub">${subHtml}</div>
          </div>
        </div>
        <div class="pane-head-right">
          ${viewPills}
          ${pane.selection === "thread" ? `<button type="button" class="btn btn-sm" data-spawn-child-pane="${pane.slot}">+ Subagent</button>` : ""}
          ${streamAgyBtn}
          <button type="button" class="btn btn-sm" data-pin-pane="${pane.slot}" title="Pin to next Deck pane">Pin</button>
          ${visiblePaneCount() > 1 ? `<button type="button" class="btn btn-sm" data-close-pane="${pane.slot}" title="Close pane">✕</button>` : ""}
          ${runningStopId ? `<button type="button" class="btn btn-sm btn-danger" data-stop-id="${esc(runningStopId)}" data-stop-src="${esc(pane.source)}">Stop</button>` : ""}
        </div>
      </header>
      ${subBarHtml}
      <div class="pane-stream-wrap">
        <div class="chat-stream" id="pane-stream-${pane.slot}" data-pane-stream="${pane.slot}">${streamHtml}</div>
        <button type="button" class="jump-bottom-pill" id="jump-pill-${pane.slot}" data-jump-bottom="${pane.slot}" style="display:${pane.showNewOutputPill && !pane.stickToBottom ? "inline-flex" : "none"}">↓ Latest outputs</button>
      </div>
    </section>`;
}

function renderDeckGrid(): void {
  const slot = document.getElementById("deck-grid-slot");
  if (!slot || layoutMode === "fleet") return;
  const count = visiblePaneCount();
  slot.className = `deck-grid ${layoutMode === "single" ? "mode-single" : layoutMode === "split2" ? "mode-split2" : "mode-deck4"}`;
  streamPayloadStore.clear();

  // Preserve scroll positions for panes that are not stickToBottom
  const savedScrolls = new Map<number, number>();
  for (let i = 0; i < count; i++) {
    const el = document.getElementById(`pane-stream-${i}`);
    if (el) savedScrolls.set(i, el.scrollTop);
  }

  slot.innerHTML = panes.slice(0, count).map((p) => renderDeckPaneHtml(p)).join("");

  for (let i = 0; i < count; i++) {
    const p = panes[i];
    const el = document.getElementById(`pane-stream-${i}`);
    if (!el) continue;
    if (p.stickToBottom) {
      el.scrollTop = el.scrollHeight;
    } else if (savedScrolls.has(i)) {
      el.scrollTop = savedScrolls.get(i) || 0;
    }
    el.addEventListener("scroll", () => {
      const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
      p.stickToBottom = dist < 80;
      if (p.stickToBottom) {
        p.showNewOutputPill = false;
        const jp = document.getElementById(`jump-pill-${i}`);
        if (jp) jp.style.display = "none";
      }
    });
  }
}

// ---------------------------------------------------------------------------
// Renderers: Multi-Backend Composer
// ---------------------------------------------------------------------------
function renderComposer(): void {
  const wrap = document.getElementById("composer-slot");
  if (!wrap) return;
  if (layoutMode === "fleet") {
    wrap.style.display = "none";
    return;
  }
  wrap.style.display = "flex";

  const pane = getFocusedPane();
  const canReply = pane.selection === "thread" && pane.source === "mcp";
  const childLabel = pane.threadId && pane.selection === "thread" ? `↳ Child of ${pane.threadId.slice(0, 12)}` : "Spawn Child Subagent";

  const topEl = document.getElementById("composer-top-slot");
  if (topEl) {
    topEl.innerHTML = `
      <div class="composer-mode-toggle">
        <span class="pane-slot-badge">Target: Pane #${pane.slot + 1}</span>
        ${canReply ? `<button type="button" class="view-pill ${composerMode === "reply" ? "is-active" : ""}" data-comp-mode="reply">Reply</button>` : ""}
        <button type="button" class="view-pill ${composerMode === "spawn_child" ? "is-active" : ""}" data-comp-mode="spawn_child" ${!pane.threadId || pane.selection !== "thread" ? "disabled" : ""}>${esc(childLabel)}</button>
        <button type="button" class="view-pill ${composerMode === "new_chat" ? "is-active" : ""}" data-comp-mode="new_chat">New Local Chat</button>
      </div>
      <span style="color:var(--text-3)">Enter send · Shift+Enter newline · ⌘K palette</span>`;
  }

  const sendBtn = document.getElementById("btn-send-composer") as HTMLButtonElement | null;
  if (sendBtn) {
    sendBtn.disabled = isSending;
    sendBtn.textContent = isSending ? "Dispatching…" : compBackend === "codex" || compBackend === "grok" || compBackend === "custom-api" ? "Handoff" : "Send";
  }

  const extRow = document.getElementById("composer-ext-slot");
  if (extRow) {
    if (compBackend === "custom-api") {
      extRow.style.display = "flex";
      const secretOpts = [
        ...availableSecretNames.externalSecrets.map((s) => `<option value="secret-cmd:${esc(s.name)}">secret-cmd: ${esc(s.name)}${s.allowed ? "" : " (locked)"}</option>`),
        ...availableSecretNames.envVars.map((e) => `<option value="env:${esc(e.name)}">env: ${esc(e.name)}${e.isSet ? " (set)" : ""}</option>`),
      ].join("");
      extRow.innerHTML = `
        <label class="sel-group">Endpoint URL
          <input id="ext-endpoint-url" type="text" class="sel-input mono" style="width:270px" value="${esc(compEndpointUrl)}" placeholder="https://api.example.com/v1/chat/completions" />
        </label>
        <label class="sel-group">Model ID
          <input id="ext-custom-model" type="text" class="sel-input mono" style="width:140px" value="${esc(compCustomModel)}" placeholder="gpt-5 / grok-3 / qwen4" />
        </label>
        <label class="sel-group">Auth Source
          <select id="ext-secret-source" class="sel-input">
            <option value="none" ${compSecretSource === "none" ? "selected" : ""}>No Auth</option>
            <option value="env" ${compSecretSource === "env" ? "selected" : ""}>Env Var Name</option>
            <option value="secret-cmd" ${compSecretSource === "secret-cmd" ? "selected" : ""}>secret-cmd Name</option>
          </select>
        </label>
        ${
          compSecretSource !== "none"
            ? `<label class="sel-group">Key Name (never raw key)
                <input id="ext-secret-name" list="secret-names-datalist" type="text" class="sel-input mono" style="width:165px" value="${esc(compSecretName)}" placeholder="OPENAI_API_KEY" />
                <datalist id="secret-names-datalist">${secretOpts}</datalist>
              </label>`
            : ""
        }`;
    } else if (compBackend === "codex" || compBackend === "grok") {
      extRow.style.display = "flex";
      extRow.innerHTML = `
        <span class="pill pill-violet">External CLI Handoff · ${esc(compBackend.toUpperCase())}</span>
        <label class="sel-group">Model Override
          <input id="ext-custom-model" type="text" class="sel-input mono" style="width:160px" value="${esc(compCustomModel)}" placeholder="default (e.g. gpt-6.2-astra / grok)" />
        </label>
        <label class="sel-group" style="cursor:pointer">
          <input id="ext-open-tmux" type="checkbox" ${compOpenTmux ? "checked" : ""} /> Launch interactive tmux session
        </label>`;
    } else {
      extRow.style.display = "none";
      extRow.innerHTML = "";
    }
  }
}

// ---------------------------------------------------------------------------
// Renderers: Fleet & Gestalt View
// ---------------------------------------------------------------------------
function renderFleetGestaltView(): void {
  const el = document.getElementById("fleet-pane-slot");
  if (!el || layoutMode !== "fleet") return;

  const snap = currentSnapshot;
  const sum = snap?.summary;
  const engines = snap?.engines || [];
  const zGpus = (liveApiState?.cluster?.zeta_hw?.gpus || []) as any[];
  const dGpus = (liveApiState?.cluster?.delta_hw?.gpus || []) as any[];
  const agents = (liveApiState?.agents || []) as any[];
  const handoffs = (liveApiState?.handoffs || []) as any[];
  const advisories = (liveApiState?.advisories || []) as any[];
  const budget = liveApiState?.dynamic_worker_budget;

  const enginesHtml = engines
    .map((e) => {
      const m = e.metrics || {};
      const tok = typeof m.gen_throughput_tok_s === "number" ? `${m.gen_throughput_tok_s.toFixed(1)}` : "-";
      const reqs = typeof m.running_reqs === "number" ? `${m.running_reqs} / ${m.queued_reqs ?? 0}` : "-";
      const hit = typeof m.cache_hit_rate_pct === "number" ? `${m.cache_hit_rate_pct.toFixed(1)}%` : "-";
      const kvPct = typeof m.kv_usage_pct === "number" ? Math.max(0, Math.min(100, m.kv_usage_pct)) : null;
      return `
        <div class="engine-card ${e.up ? "is-up" : ""}">
          <div class="engine-top">
            <div>
              <div class="engine-name"><span>${esc(e.alias)}</span><span class="chip">${esc(e.tier.toUpperCase())}</span></div>
              <div class="engine-node">${esc(e.node)} · ${esc(e.gpu)} · ${esc(e.display_endpoint)}</div>
            </div>
            <span class="pill ${e.up ? "pill-up" : "pill-down"}"><span class="dot"></span>${e.up ? "UP" : "DOWN"}</span>
          </div>
          <div class="meta-row"><span class="chip">${esc(e.primary_model)}</span><span class="chip">${esc(e.ctx_human)} ctx</span></div>
          <div class="metrics-grid">
            <div class="metric-cell"><span class="metric-k">Decode tok/s</span><span class="metric-v" style="color:var(--green)">${esc(tok)}</span></div>
            <div class="metric-cell"><span class="metric-k">Reqs (R/Q)</span><span class="metric-v">${esc(reqs)}</span></div>
            <div class="metric-cell"><span class="metric-k">Hit · Probe</span><span class="metric-v">${esc(hit)} · ${Math.round(e.probe_ms || 0)}ms</span></div>
          </div>
          ${
            kvPct !== null
              ? `<div class="kv-wrap"><div class="kv-head"><span>KV Cache (${esc(m.kv_total_human || "")})</span><span class="mono">${kvPct.toFixed(1)}%</span></div><div class="kv-bar"><div class="kv-fill" style="width:${kvPct.toFixed(1)}%"></div></div></div>`
              : ""
          }
        </div>`;
    })
    .join("");

  const gestaltHtml =
    zGpus.length > 0
      ? `<div class="panel">
          <div class="section-head">
            <span class="section-title">Local-Host 4× RTX PRO 6000 &amp; Cluster Gestalt</span>
            ${budget ? `<span class="pill pill-up">${esc(budget.level)} · cap=${esc(budget.worker_ctx_cap_human)} · P≤${esc(budget.fanout_p_cap)}</span>` : ""}
          </div>
          <div class="engine-grid">
            ${zGpus
              .map(
                (g) => `
              <div class="engine-card ${g.is_serving ? "is-up" : ""}">
                <div class="engine-top">
                  <strong>Local-Host GPU${esc(g.index)} · ${esc(g.role || "Compute")}</strong>
                  <span class="chip">${g.is_serving ? "SERVING" : "TRAIN"}</span>
                </div>
                <div class="metrics-grid">
                  <div class="metric-cell"><span class="metric-k">VRAM</span><span class="metric-v">${Math.round((g.vram_used_mib || 0) / 1024)}/${Math.round((g.vram_total_mib || 0) / 1024)}G</span></div>
                  <div class="metric-cell"><span class="metric-k">Util / Temp</span><span class="metric-v">${esc(g.util_pct)}% · ${esc(g.temp_c)}°C</span></div>
                  <div class="metric-cell"><span class="metric-k">Power</span><span class="metric-v">${Math.round(g.power_w || 0)}W</span></div>
                </div>
              </div>`
              )
              .join("")}
            ${dGpus
              .map(
                (g) => `
              <div class="engine-card">
                <div class="engine-top"><strong>Delta GPU${esc(g.index)} · ${esc(g.name || g.role || "")}</strong><span class="chip">DELTA</span></div>
                <div class="metrics-grid">
                  <div class="metric-cell"><span class="metric-k">VRAM</span><span class="metric-v">${Math.round((g.vram_used_mib || 0) / 1024)}/${Math.round((g.vram_total_mib || 0) / 1024)}G</span></div>
                  <div class="metric-cell"><span class="metric-k">Util / Temp</span><span class="metric-v">${esc(g.util_pct)}% · ${esc(g.temp_c)}°C</span></div>
                  <div class="metric-cell"><span class="metric-k">Power</span><span class="metric-v">${Math.round(g.power_w || 0)}W</span></div>
                </div>
              </div>`
              )
              .join("")}
          </div>
        </div>`
      : "";

  const agentsTableHtml =
    agents.length > 0
      ? `<div class="panel">
          <div class="section-head"><span class="section-title">Live Cluster Agents &amp; Per-Lane tok/s (${agents.length})</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Agent / Lane</th><th>State</th><th>tok/s</th><th>Ctx</th><th>Hit%</th><th>Active Tool</th><th>tmux</th></tr></thead>
              <tbody>
                ${agents
                  .slice(0, 20)
                  .map(
                    (a) => `<tr>
                    <td><strong>${esc(a.display_title || a.role)}</strong><div class="mono" style="font-size:10.5px;color:var(--text-3)">${esc(a.program_label || a.cwd || "")}</div></td>
                    <td>${threadStatusPill(a.state)}</td>
                    <td class="mono" style="color:var(--green)">${a.last_tokps || a.last_think_tokps ? `${Number(a.last_tokps || a.last_think_tokps).toFixed(1)}` : "-"}</td>
                    <td class="mono">${a.ctx_tokens ? `${Math.round(a.ctx_tokens / 1000)}k` : "-"}</td>
                    <td class="mono">${a.cache_hit_pct != null ? `${a.cache_hit_pct}%` : "-"}</td>
                    <td class="mono">${esc(a.active_tool || "-")}</td>
                    <td>${a.tmux_session ? `<button type="button" class="btn btn-sm" data-open-tmux="${esc(a.tmux_session)}">${esc(a.tmux_session.slice(0, 18))}</button>` : "-"}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>`
      : "";

  const handoffsTable =
    handoffs.length > 0
      ? `<div class="panel">
          <div class="section-head"><span class="section-title">AGY App Handoff Registry (${handoffs.length})</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Conv</th><th>Status</th><th>Harness</th><th>Bead / Target</th><th>Summary</th></tr></thead>
              <tbody>
                ${handoffs
                  .slice(0, 12)
                  .map(
                    (h) => `<tr>
                    <td class="mono">${esc((h.conv_id || "").slice(0, 8))}</td>
                    <td>${threadStatusPill(h.status)}</td>
                    <td><span class="chip">${esc(h.harness || "pi")}</span></td>
                    <td class="mono">${esc(h.bead || h.local_target || "-")}</td>
                    <td>${esc((h.last_return_summary || h.objective || "").slice(0, 120))}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>`
      : "";

  const advHtml =
    advisories.length > 0
      ? `<div class="panel"><div class="section-head"><span class="section-title">Cluster Advisories</span></div>${advisories.map((ad) => `<div class="chip" style="border-color:var(--amber);color:var(--amber)">${esc(ad.title)}: ${esc(ad.detail || "")}</div>`).join("")}</div>`
      : "";

  el.innerHTML = `
    <div class="fleet-scroll">
      <div class="section-head">
        <span class="section-title" style="font-size:15px">Fleet &amp; Gestalt Telemetry</span>
        <div style="display:flex;gap:6px">
          <button type="button" class="btn btn-sm" data-set-layout="single">← Back to Workspace</button>
          <button type="button" class="btn btn-sm btn-primary" id="btn-refresh-fleet">${isRefreshing ? "Refreshing…" : "↻ Refresh Probe"}</button>
        </div>
      </div>
      <div class="kpi-grid">
        <div class="kpi-card"><span class="kpi-label">Core Engines UP</span><span class="kpi-value">${esc(sum?.up_required ?? "-")}/${esc(sum?.total_required ?? "-")}</span><span class="kpi-sub">${esc(sum?.up_total ?? "-")}/${esc(sum?.total_endpoints ?? "-")} total</span></div>
        <div class="kpi-card"><span class="kpi-label">Aggregate Decode</span><span class="kpi-value" style="color:var(--green)">${typeof sum?.aggregate_gen_tok_s === "number" ? sum.aggregate_gen_tok_s.toFixed(1) : "-"} <span style="font-size:12px">t/s</span></span><span class="kpi-sub">Local-Host + Cascade</span></div>
        <div class="kpi-card"><span class="kpi-label">40-Slot Occupancy</span><span class="kpi-value">${esc(sum?.running_reqs ?? "-")} / 40</span><span class="kpi-sub">Queued: ${esc(sum?.queued_reqs ?? 0)}</span></div>
        <div class="kpi-card"><span class="kpi-label">Active Local Workers</span><span class="kpi-value">${esc(sum?.active_pi_workers ?? agents.length)}</span><span class="kpi-sub">$0 Cloud Quota</span></div>
      </div>
      ${advHtml}
      <div class="engine-grid">${enginesHtml}</div>
      ${gestaltHtml}
      ${agentsTableHtml}
      ${handoffsTable}
      <div class="panel">
        <div class="section-head"><span class="section-title">E-Means 64 Zero-Backbone Cascade Router (~150 µs)</span></div>
        <div class="router-row">
          <textarea id="route-prompt" class="router-input" rows="2" placeholder="Paste any prompt to test Tier 1 / Tier 2 / Tier 3 routing…">${esc(routePromptText)}</textarea>
          <button type="button" id="btn-route" class="btn btn-primary" ${isRouting ? "disabled" : ""}>${isRouting ? "Routing…" : "Route"}</button>
        </div>
        ${
          currentRoute
            ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                <span class="pill pill-accent">${esc(currentRoute.tier)}</span>
                <span class="chip">${esc(currentRoute.recommended_model)} (${esc(currentRoute.recommended_model_id)})</span>
                <span class="chip mono">score ${currentRoute.score.toFixed(4)} · ${currentRoute.route_us.toFixed(1)} µs</span>
                <span style="color:var(--text-2);font-size:11.5px">${esc(currentRoute.reason)}</span>
              </div>`
            : ""
        }
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// Renderers: Modals & Command Palette
// ---------------------------------------------------------------------------
interface PaletteItem {
  id: string;
  label: string;
  sub: string;
  badge: string;
  run: () => void;
}

function getPaletteItems(): PaletteItem[] {
  const items: PaletteItem[] = [
    { id: "act-new", label: "New Local Chat", sub: "Open fresh composer on focused pane", badge: "Action", run: () => { panes[focusedPaneIdx].selection = "new_chat"; layoutMode = layoutMode === "fleet" ? "single" : layoutMode; renderAll(); } },
    { id: "act-swarm", label: "Spawn Parallel Swarm (2–32)", sub: "Fan out across Qwen4 & Flash-Next slots", badge: "Action", run: () => { swarmModalOpen = true; renderModals(); } },
    { id: "act-codex", label: "Hand Off to Codex CLI", sub: "Switch composer to codex external handoff", badge: "Handoff", run: () => { compBackend = "codex"; renderComposer(); (document.getElementById("composer-ta") as HTMLTextAreaElement)?.focus(); } },
    { id: "act-grok", label: "Hand Off to Grok CLI", sub: "Switch composer to grok external handoff", badge: "Handoff", run: () => { compBackend = "grok"; renderComposer(); (document.getElementById("composer-ta") as HTMLTextAreaElement)?.focus(); } },
    { id: "act-api", label: "Custom API Agent Call", sub: "Configure endpoint + secret/env name (no raw keys)", badge: "Handoff", run: () => { compBackend = "custom-api"; renderComposer(); } },
    { id: "lay-1", label: "Layout: Single Focus", sub: "1 full-screen pane", badge: "Layout", run: () => { layoutMode = "single"; renderAll(); } },
    { id: "lay-2", label: "Layout: Split 2 (1×2)", sub: "Side-by-side dual panes", badge: "Layout", run: () => { layoutMode = "split2"; renderAll(); } },
    { id: "lay-4", label: "Layout: Deck 4 (2×2)", sub: "Command Deck 4-pane command deck", badge: "Layout", run: () => { layoutMode = "deck4"; renderAll(); } },
    { id: "lay-fl", label: "Layout: Fleet & Gestalt", sub: "GPU/KV/E-Means + Cluster Gestalt inspector", badge: "Layout", run: () => { layoutMode = "fleet"; renderAll(); void refreshFleet(); } },
    { id: "act-conn", label: "Connection Settings (MCP Stdio / Remote :8791)", sub: "Switch transport mode or SSH tunnel URL", badge: "Settings", run: () => { connModalOpen = true; connDraftMode = appConfig.mode; connDraftUrl = appConfig.remoteUrl; renderModals(); } },
  ];

  for (const a of agyLanes) {
    items.push({ id: `agy:${a.id}`, label: a.title, sub: `AGY Lane · ${a.id.slice(0, 8)}`, badge: a.swarm_board_count ? `📋 ${a.swarm_board_count}` : "AGY", run: () => openInPane(focusedPaneIdx, "agy", a.id, "unified") });
    if ((a.swarm_board_count || 0) > 0) {
      items.push({ id: `sb:${a.id}`, label: `Swarm Board: ${a.title}`, sub: `${a.swarm_board_count} posts`, badge: "Board", run: () => openInPane(focusedPaneIdx, "agy", a.id, "swarm_board") });
    }
  }
  for (const t of threadsList.filter((x) => x.source !== "agy").slice(0, 60)) {
    items.push({ id: `${t.source}:${t.id}`, label: t.title, sub: `${t.source} · ${shortModelName(t.model)} · ${t.status}`, badge: t.tok_s ? `${t.tok_s} t/s` : t.source, run: () => openInPane(focusedPaneIdx, t.source, t.id, "unified") });
  }
  const q = paletteQuery.trim().toLowerCase();
  if (!q) return items.slice(0, 20);
  return items.filter((it) => `${it.label} ${it.sub} ${it.badge}`.toLowerCase().includes(q)).slice(0, 24);
}

function renderModals(): void {
  const slot = document.getElementById("modal-slot");
  if (!slot) return;

  if (paletteOpen) {
    const items = getPaletteItems();
    if (paletteSelectedIdx >= items.length) paletteSelectedIdx = Math.max(0, items.length - 1);
    slot.innerHTML = `
      <div class="modal-backdrop" id="palette-backdrop">
        <div class="palette-card">
          <input id="palette-input" class="palette-input" type="text" placeholder="Jump to AGY lane, Swarm Board, worker, layout, Codex/Grok handoff…" value="${esc(paletteQuery)}" autofocus />
          <div class="palette-list">
            ${
              items.length === 0
                ? `<div class="empty-state">No matches</div>`
                : items
                    .map(
                      (it, idx) => `
                  <button type="button" class="palette-item ${idx === paletteSelectedIdx ? "is-selected" : ""}" data-palette-idx="${idx}">
                    <div><strong>${esc(it.label)}</strong><div style="font-size:11px;color:var(--text-3)">${esc(it.sub)}</div></div>
                    <span class="chip">${esc(it.badge)}</span>
                  </button>`
                    )
                    .join("")
            }
          </div>
        </div>
      </div>`;
    setTimeout(() => (document.getElementById("palette-input") as HTMLInputElement | null)?.focus(), 10);
    return;
  }

  if (connModalOpen) {
    slot.innerHTML = `
      <div class="modal-backdrop" id="conn-backdrop">
        <div class="modal-card">
          <div class="modal-head">
            <strong>⚙ Connection Transport (Dual-Mode)</strong>
            <button type="button" class="btn btn-sm" id="btn-close-conn">✕</button>
          </div>
          <div class="field-col">
            <label><input type="radio" name="conn-mode" value="mcp" ${connDraftMode === "mcp" ? "checked" : ""} ${!appConfig.mcpBinAvailable ? "disabled" : ""} /> <strong>Local MCP Stdio</strong> (Default on Local-Host — full read + write + 100ms token streaming)</label>
            <label><input type="radio" name="conn-mode" value="remote" ${connDraftMode === "remote" ? "checked" : ""} /> <strong>Remote HTTP / SSH Tunnel</strong> (macOS/Linux desktop parallel to AGY App)</label>
          </div>
          <label class="field-col">Remote URL (e.g. via <code>ssh -L 8791:127.0.0.1:8791 &lt;gpu-host&gt;</code>)
            <input id="conn-url-input" type="text" class="sel-input mono" value="${esc(connDraftUrl)}" />
          </label>
          <div style="font-size:11px;color:var(--text-3)">${esc(connTestStatus || `Active: ${appConfig.mode} (${appConfig.mode === "mcp" ? "local-llm-swarm-mcp stdio" : appConfig.remoteUrl})`)}</div>
          <div style="display:flex;justify-content:flex-end;gap:8px">
            <button type="button" class="btn" id="btn-test-conn">Test :8791</button>
            <button type="button" class="btn btn-primary" id="btn-save-conn">Apply</button>
          </div>
        </div>
      </div>`;
    return;
  }

  if (swarmModalOpen) {
    const pane = getFocusedPane();
    const hasParent = Boolean(pane.threadId && pane.selection === "thread");
    slot.innerHTML = `
      <div class="modal-backdrop" id="swarm-backdrop">
        <div class="modal-card">
          <div class="modal-head">
            <strong>⚡ Spawn Parallel Local Swarm (2–32 Workers)</strong>
            <button type="button" class="btn btn-sm" id="btn-close-swarm">✕</button>
          </div>
          <div class="field-col">Tasks (one per line):
            <textarea id="swarm-tasks-ta" class="modal-textarea">${esc(swarmTasksText)}</textarea>
          </div>
          <div class="modal-grid">
            <label class="field-col">Model<select id="sw-model" class="sel-input">${["auto", "qwen4", "flash-next", "lfm3"].map((m) => `<option value="${m}" ${swarmModel === m ? "selected" : ""}>${m}</option>`).join("")}</select></label>
            <label class="field-col">Backend<select id="sw-backend" class="sel-input">${["pi", "omp", "agy-sdk"].map((b) => `<option value="${b}" ${swarmBackend === b ? "selected" : ""}>${b}</option>`).join("")}</select></label>
            <label class="field-col">Role<select id="sw-role" class="sel-input">${["reviewer", "explorer", "implementer", "verifier", "auditor", "researcher", "coordinator"].map((r) => `<option value="${r}" ${swarmRole === r ? "selected" : ""}>${r}</option>`).join("")}</select></label>
            <label class="field-col">Effort<select id="sw-effort" class="sel-input">${["auto", "high", "medium", "low", "off"].map((e) => `<option value="${e}" ${swarmEffort === e ? "selected" : ""}>${e}</option>`).join("")}</select></label>
            <label class="field-col">Concurrency (1..24)<input id="sw-conc" type="number" min="1" max="24" class="sel-input" value="${esc(swarmConcurrency)}" /></label>
            <label class="field-col">CWD<input id="sw-cwd" type="text" class="sel-input mono" value="${esc(swarmCwd)}" /></label>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
            <div style="display:flex;gap:12px;font-size:11.5px;color:var(--text-2)">
              <label><input id="sw-verify" type="checkbox" ${swarmVerify ? "checked" : ""} /> Two-stage verifier</label>
              ${hasParent ? `<label><input id="sw-parent" type="checkbox" ${swarmAttachCurrentParent ? "checked" : ""} /> Attach under <code>${esc(pane.threadId.slice(0, 12))}</code></label>` : ""}
            </div>
            <div style="display:flex;gap:8px">
              <button type="button" class="btn" id="btn-cancel-swarm">Cancel</button>
              <button type="button" class="btn btn-primary" id="btn-launch-swarm" ${isSpawningSwarm ? "disabled" : ""}>${isSpawningSwarm ? "Launching…" : "⚡ Launch Swarm"}</button>
            </div>
          </div>
        </div>
      </div>`;
    return;
  }

  slot.innerHTML = "";
}

// ---------------------------------------------------------------------------
// Root Shell & Event Wiring
// ---------------------------------------------------------------------------
function renderAll(): void {
  const root = document.getElementById("root");
  if (!root) return;

  if (!document.getElementById("app-frame-root")) {
    root.innerHTML = `
      <div class="app-frame" id="app-frame-root">
        <header class="fleet-bar" id="fleet-bar-slot"></header>
        <div class="body-shell">
          <aside class="sidebar" id="app-sidebar">
            <div class="sb-top">
              <div class="sb-actions">
                <button type="button" class="btn btn-sm btn-primary" id="btn-new-chat">+ New Chat</button>
                <button type="button" class="btn btn-sm" id="btn-open-swarm-sb">⚡ Swarm</button>
              </div>
              <input type="text" id="sb-search-input" class="sb-search" placeholder="Filter AGY, workers, handoffs… (/)" value="${esc(searchQuery)}" />
            </div>
            <div class="sb-pinned">
              <button type="button" class="pinned-item is-active" id="btn-lanes-rollup-pinned">
                <span>🌐 All Lanes Roll-Up</span>
                <span class="chip">All CLIs</span>
              </button>
              <button type="button" class="pinned-item" id="btn-consolidated-pinned">
                <span>★ All Consolidated Outputs</span>
                <span class="chip">All</span>
              </button>
            </div>
            <div class="sb-tabs" id="sb-tabs-row"></div>
            <div class="sb-scroll" id="sb-scroll-body"></div>
            <div class="sb-footer">
              <label><input type="checkbox" id="chk-smoke-tests" ${showSmokeTests ? "checked" : ""} /> Smoke tests</label>
              <button type="button" class="btn btn-sm" id="btn-sb-refresh" title="Refresh">↻</button>
            </div>
          </aside>
          <main class="main-area">
            <div id="err-banner-slot"></div>
            <div id="deck-grid-slot" class="deck-grid mode-single"></div>
            <div id="fleet-pane-slot" style="display:none;flex:1;min-height:0;flex-direction:column"></div>
            <div class="composer-wrap" id="composer-slot">
              <div class="composer-top-row" id="composer-top-slot"></div>
              <div id="composer-ext-slot" class="composer-ext-row" style="display:none"></div>
              <div class="composer-box">
                <textarea id="composer-ta" class="composer-input" rows="2" placeholder="Message local Qwen4 / Flash-Next swarm or external CLI handoff…"></textarea>
                <button type="button" class="btn btn-primary" id="btn-send-composer" style="height:40px;padding:0 16px">Send</button>
              </div>
              <div class="composer-selectors">
                <label class="sel-group">Backend
                  <select id="sel-backend" class="sel-input">
                    <option value="pi">pi (Local)</option>
                    <option value="omp">omp (Local)</option>
                    <option value="agy-sdk">agy-sdk (Local)</option>
                    <option value="codex">codex (Codex CLI Handoff)</option>
                    <option value="grok">grok (Grok CLI Handoff)</option>
                    <option value="custom-api">custom-api (Custom Endpoint)</option>
                  </select>
                </label>
                <label class="sel-group">Model
                  <select id="sel-model" class="sel-input">
                    <option value="auto">auto (Qwen4→FN)</option>
                    <option value="qwen4">qwen4 (:8014)</option>
                    <option value="flash-next">flash-next (:8012)</option>
                    <option value="cascade">cascade (:8020)</option>
                    <option value="lfm3">lfm3 (:8113)</option>
                  </select>
                </label>
                <label class="sel-group">Effort
                  <select id="sel-effort" class="sel-input">
                    <option value="auto">auto</option>
                    <option value="high">high</option>
                    <option value="medium">medium</option>
                    <option value="low">low</option>
                    <option value="off">off</option>
                  </select>
                </label>
                <label class="sel-group">Role
                  <select id="sel-role" class="sel-input">
                    <option value="coordinator">coordinator</option>
                    <option value="general">general</option>
                    <option value="implementer">implementer</option>
                    <option value="explorer">explorer</option>
                    <option value="verifier">verifier</option>
                    <option value="auditor">auditor</option>
                    <option value="researcher">researcher</option>
                  </select>
                </label>
                <label class="sel-group">CWD
                  <input id="sel-cwd" type="text" class="sel-input mono" style="width:170px" value="${esc(compCwd)}" />
                </label>
              </div>
            </div>
          </main>
        </div>
      </div>
      <div id="modal-slot"></div>
      <div id="toast-host"></div>`;
    bindGlobalEvents();
  }

  const sb = document.getElementById("app-sidebar");
  if (sb) sb.classList.toggle("is-collapsed", sidebarCollapsed);

  const errEl = document.getElementById("err-banner-slot");
  if (errEl) errEl.innerHTML = lastError ? `<div class="err-banner">${esc(lastError)}</div>` : "";

  const deckEl = document.getElementById("deck-grid-slot");
  const fleetEl = document.getElementById("fleet-pane-slot");
  if (deckEl) deckEl.style.display = layoutMode === "fleet" ? "none" : "grid";
  if (fleetEl) fleetEl.style.display = layoutMode === "fleet" ? "flex" : "none";

  const selBackend = document.getElementById("sel-backend") as HTMLSelectElement | null;
  if (selBackend && selBackend.value !== compBackend) selBackend.value = compBackend;
  const selModel = document.getElementById("sel-model") as HTMLSelectElement | null;
  if (selModel && selModel.value !== compModel) selModel.value = compModel;
  const selEffort = document.getElementById("sel-effort") as HTMLSelectElement | null;
  if (selEffort && selEffort.value !== compEffort) selEffort.value = compEffort;
  const selRole = document.getElementById("sel-role") as HTMLSelectElement | null;
  if (selRole && selRole.value !== compRole) selRole.value = compRole;

  renderFleetBar();
  renderSidebar();
  if (layoutMode === "fleet") renderFleetGestaltView();
  else renderDeckGrid();
  renderComposer();
  renderModals();
}

function bindGlobalEvents(): void {
  const root = document.getElementById("root");
  if (!root) return;

  root.addEventListener("click", (ev) => {
    const t = ev.target as HTMLElement | null;
    if (!t) return;

    const focusPaneEl = t.closest("[data-focus-pane]") as HTMLElement | null;
    if (focusPaneEl) {
      const slotIdx = Number(focusPaneEl.getAttribute("data-focus-pane"));
      if (Number.isFinite(slotIdx) && slotIdx !== focusedPaneIdx) {
        focusedPaneIdx = slotIdx;
        document.querySelectorAll(".deck-pane").forEach((el) => {
          el.classList.toggle("is-focused", Number(el.getAttribute("data-focus-pane")) === focusedPaneIdx);
        });
        renderComposer();
      }
    }

    const copyBtn = t.closest("[data-copy-block]") as HTMLElement | null;
    if (copyBtn) {
      const txt = codeCopyStore.get(copyBtn.getAttribute("data-copy-block") || "") || "";
      if (navigator.clipboard && txt) void navigator.clipboard.writeText(txt).then(() => showToast("Code copied"));
      return;
    }

    const pathBtn = t.closest("[data-copy-path]") as HTMLElement | null;
    if (pathBtn) {
      const p = pathBtn.getAttribute("data-copy-path") || "";
      if (navigator.clipboard && p) void navigator.clipboard.writeText(p).then(() => showToast(`Copied ${p}`));
      return;
    }

    const colBtn = t.closest("[data-collapse-key]") as HTMLElement | null;
    if (colBtn) {
      const k = colBtn.getAttribute("data-collapse-key") || "";
      if (expandedCollapseIds.has(k)) expandedCollapseIds.delete(k);
      else expandedCollapseIds.add(k);
      renderDeckGrid();
      return;
    }

    const streamBtn = t.closest("[data-stream-action]") as HTMLElement | null;
    if (streamBtn) {
      const act = streamBtn.getAttribute("data-stream-action") || "";
      const p = streamPayloadStore.get(streamBtn.getAttribute("data-sp-id") || "");
      if (!p) return;
      if (act === "lane") void streamPayloadToAgy(p);
      else if (act === "copy" && navigator.clipboard) {
        void navigator.clipboard.writeText(p.content).then(() => showToast("Copied output"));
      }
      return;
    }

    const tmuxBtn = t.closest("[data-open-tmux]") as HTMLElement | null;
    if (tmuxBtn) {
      const sess = tmuxBtn.getAttribute("data-open-tmux") || "";
      void window.swarmDesktop.openTmux(sess).then((res) => {
        if (res?.launched) showToast(`Launched terminal for tmux: ${sess}`);
        else if (res?.command && navigator.clipboard) {
          void navigator.clipboard.writeText(res.command);
          showToast(`Copied: ${res.command}`);
        } else showToast(res?.error || "tmux unavailable");
      });
      return;
    }

    const layoutBtn = t.closest("[data-set-layout]") as HTMLElement | null;
    if (layoutBtn) {
      layoutMode = (layoutBtn.getAttribute("data-set-layout") || "single") as LayoutMode;
      syncStreamSubscriptions();
      renderAll();
      if (layoutMode === "fleet") void refreshFleet();
      return;
    }

    const filterBtn = t.closest("[data-sb-filter]") as HTMLElement | null;
    if (filterBtn) {
      sidebarFilter = (filterBtn.getAttribute("data-sb-filter") || "all") as SidebarFilter;
      renderSidebar();
      return;
    }

    const toggleAgy = t.closest("[data-toggle-agy]") as HTMLElement | null;
    if (toggleAgy) {
      const aid = toggleAgy.getAttribute("data-toggle-agy") || "";
      if (userExpandedAgy.has(aid)) {
        userExpandedAgy.delete(aid);
        userCollapsedAgy.add(aid);
      } else if (userCollapsedAgy.has(aid)) {
        userCollapsedAgy.delete(aid);
        userExpandedAgy.add(aid);
      } else {
        const isDef = getFocusedPane().threadId === aid || isRunningStatus(agyLanes.find((x) => x.id === aid)?.status);
        if (isDef) userCollapsedAgy.add(aid);
        else userExpandedAgy.add(aid);
      }
      renderSidebar();
      return;
    }

    const sbBtn = t.closest("[data-open-swarm-board]") as HTMLElement | null;
    if (sbBtn) {
      const aid = sbBtn.getAttribute("data-open-swarm-board") || "";
      if (aid) {
        userExpandedAgy.add(aid);
        userCollapsedAgy.delete(aid);
        openInPane(focusedPaneIdx, "agy", aid, "swarm_board");
      }
      return;
    }

    const expBtn = t.closest("[data-expand-older-subs]") as HTMLElement | null;
    if (expBtn) {
      expandedOlderSubagents.add(expBtn.getAttribute("data-expand-older-subs") || "");
      renderSidebar();
      return;
    }
    const colSubBtn = t.closest("[data-collapse-older-subs]") as HTMLElement | null;
    if (colSubBtn) {
      expandedOlderSubagents.delete(colSubBtn.getAttribute("data-collapse-older-subs") || "");
      renderSidebar();
      return;
    }

    const threadBtn = t.closest("[data-thread-id]") as HTMLElement | null;
    if (threadBtn) {
      const src = threadBtn.getAttribute("data-thread-src") || "mcp";
      const tid = threadBtn.getAttribute("data-thread-id") || "";
      if (src === "agy") userCollapsedAgy.delete(tid);
      openInPane(focusedPaneIdx, src, tid, "unified");
      return;
    }

    const allLanesFilt = t.closest("[data-all-lanes-filter]") as HTMLElement | null;
    if (allLanesFilt) {
      allLanesFilter = allLanesFilt.getAttribute("data-all-lanes-filter") || "all";
      renderDeckGrid();
      return;
    }

    const openLrBtn = t.closest("[data-open-lane-stream]") as HTMLElement | null;
    if (openLrBtn) {
      const lid = openLrBtn.getAttribute("data-open-lane-stream") || "";
      const lsrc = openLrBtn.getAttribute("data-open-lane-src") || "agy";
      if (lid) openInPane(focusedPaneIdx, lsrc, lid, "lane_stream");
      return;
    }

    const jumpBtn = t.closest("[data-jump-id]") as HTMLElement | null;
    if (jumpBtn) {
      openInPane(focusedPaneIdx, jumpBtn.getAttribute("data-jump-src") || "mcp", jumpBtn.getAttribute("data-jump-id") || "", "unified");
      return;
    }

    const paneViewBtn = t.closest("[data-pane-view]") as HTMLElement | null;
    if (paneViewBtn) {
      const slotIdx = Number(paneViewBtn.getAttribute("data-pane-slot"));
      const vm = paneViewBtn.getAttribute("data-pane-view") as DetailViewMode;
      if (panes[slotIdx]) {
        panes[slotIdx].detailViewMode = vm;
        renderDeckGrid();
      }
      return;
    }

    const rosterBtn = t.closest("[data-swarm-roster]") as HTMLElement | null;
    if (rosterBtn) {
      const slotIdx = Number(rosterBtn.getAttribute("data-pane-slot"));
      if (panes[slotIdx]) {
        panes[slotIdx].swarmRosterFilter = rosterBtn.getAttribute("data-swarm-roster") || "all";
        renderDeckGrid();
      }
      return;
    }

    const pinBtn = t.closest("[data-pin-pane]") as HTMLElement | null;
    if (pinBtn) {
      pinCurrentToNextPane(Number(pinBtn.getAttribute("data-pin-pane")));
      return;
    }

    const closeBtn = t.closest("[data-close-pane]") as HTMLElement | null;
    if (closeBtn) {
      closeDeckPane(Number(closeBtn.getAttribute("data-close-pane")));
      return;
    }

    const spawnChildBtn = t.closest("[data-spawn-child-pane]") as HTMLElement | null;
    if (spawnChildBtn) {
      focusedPaneIdx = Number(spawnChildBtn.getAttribute("data-spawn-child-pane")) || 0;
      composerMode = "spawn_child";
      renderComposer();
      (document.getElementById("composer-ta") as HTMLTextAreaElement | null)?.focus();
      return;
    }

    const stopBtn = t.closest("[data-stop-id]") as HTMLElement | null;
    if (stopBtn) {
      const sid = stopBtn.getAttribute("data-stop-id") || "";
      const ssrc = stopBtn.getAttribute("data-stop-src") || "mcp";
      const fn = ssrc === "handoff" ? window.swarmDesktop.cancelHandoff(sid) : window.swarmDesktop.callTool("local_subagent_cancel", { job_id: sid });
      void fn.then(() => {
        showToast(`Cancelled ${sid}`);
        void loadThreads().then(() => renderAll());
      });
      return;
    }

    const compModeBtn = t.closest("[data-comp-mode]") as HTMLElement | null;
    if (compModeBtn) {
      composerMode = (compModeBtn.getAttribute("data-comp-mode") || "new_chat") as "reply" | "spawn_child" | "new_chat";
      renderComposer();
      return;
    }

    const jbBtn = t.closest("[data-jump-bottom]") as HTMLElement | null;
    if (jbBtn) {
      scrollPaneToBottom(Number(jbBtn.getAttribute("data-jump-bottom")), true);
      return;
    }

    const palItem = t.closest("[data-palette-idx]") as HTMLElement | null;
    if (palItem) {
      const idx = Number(palItem.getAttribute("data-palette-idx"));
      const items = getPaletteItems();
      if (items[idx]) {
        paletteOpen = false;
        renderModals();
        items[idx].run();
      }
      return;
    }

    if (t.id === "palette-backdrop") {
      paletteOpen = false;
      renderModals();
      return;
    }
    if (t.id === "conn-backdrop") {
      connModalOpen = false;
      renderModals();
      return;
    }
    if (t.id === "swarm-backdrop") {
      swarmModalOpen = false;
      renderModals();
      return;
    }

    const id = t.id || t.closest("button")?.id || "";
    switch (id) {
      case "btn-toggle-sb":
        sidebarCollapsed = !sidebarCollapsed;
        renderAll();
        break;
      case "btn-new-chat":
        if (layoutMode === "fleet") layoutMode = "single";
        panes[focusedPaneIdx].selection = "new_chat";
        panes[focusedPaneIdx].source = "";
        panes[focusedPaneIdx].threadId = "";
        panes[focusedPaneIdx].detail = null;
        composerMode = "new_chat";
        renderAll();
        (document.getElementById("composer-ta") as HTMLTextAreaElement | null)?.focus();
        break;
      case "btn-lanes-rollup-pinned":
        if (layoutMode === "fleet") layoutMode = "single";
        panes[focusedPaneIdx].selection = "lanes_rollup";
        renderAll();
        void loadAllLanesRollup().then(() => renderDeckGrid());
        break;
      case "btn-consolidated-pinned":
        if (layoutMode === "fleet") layoutMode = "single";
        panes[focusedPaneIdx].selection = "consolidated";
        renderAll();
        void loadConsolidatedOutputs().then(() => renderDeckGrid());
        break;
      case "btn-open-swarm":
      case "btn-open-swarm-sb":
        swarmModalOpen = true;
        renderModals();
        break;
      case "btn-close-swarm":
      case "btn-cancel-swarm":
        swarmModalOpen = false;
        renderModals();
        break;
      case "btn-launch-swarm":
        void handleSpawnSwarmSubmit();
        break;
      case "btn-open-palette":
        paletteOpen = true;
        paletteQuery = "";
        paletteSelectedIdx = 0;
        renderModals();
        break;
      case "btn-open-conn":
        connModalOpen = true;
        connDraftMode = appConfig.mode;
        connDraftUrl = appConfig.remoteUrl;
        connTestStatus = "";
        renderModals();
        break;
      case "btn-close-conn":
        connModalOpen = false;
        renderModals();
        break;
      case "btn-test-conn":
        connTestStatus = "Probing remote /healthz…";
        renderModals();
        void window.swarmDesktop.httpGet("/healthz").then((r) => {
          connTestStatus = r.ok ? `Connected OK (${r.status})` : `Failed: ${r.error || r.status}`;
          renderModals();
        });
        break;
      case "btn-save-conn":
        void window.swarmDesktop.setConnectionMode(connDraftMode, connDraftUrl).then((res) => {
          if (res?.ok) {
            appConfig.mode = res.mode;
            appConfig.remoteUrl = res.remoteUrl;
            appConfig.mcpConnected = Boolean(res.mcpConnected);
            connModalOpen = false;
            showToast(`Mode: ${appConfig.mode}`);
            void loadThreads().then(() => void loadConsolidatedOutputs()).then(() => void refreshFleet()).then(() => renderAll());
          } else {
            connTestStatus = `Error: ${res?.error || "failed"}`;
            renderModals();
          }
        });
        break;
      case "btn-send-composer":
        void handleSendComposer();
        break;
      case "toggle-standalone-group":
        standaloneCollapsed = !standaloneCollapsed;
        renderSidebar();
        break;
      case "toggle-handoffs-group":
        handoffsCollapsed = !handoffsCollapsed;
        renderSidebar();
        break;
      case "btn-sb-refresh":
        void loadThreads().then(() => renderSidebar());
        break;
      case "btn-refresh-fleet":
        void refreshFleet();
        break;
      case "btn-route":
        if (routePromptText.trim() && !isRouting) {
          isRouting = true;
          renderFleetGestaltView();
          void window.swarmDesktop.callTool("local_cascade_route", { prompt: routePromptText.trim() }).then((r) => {
            if (r?.structuredContent) currentRoute = r.structuredContent;
            isRouting = false;
            renderFleetGestaltView();
          });
        }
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
      renderSidebar();
    } else if (t.id === "composer-ta") {
      const ta = t as HTMLTextAreaElement;
      composerText = ta.value;
      ta.style.height = "auto";
      ta.style.height = `${Math.min(150, Math.max(40, ta.scrollHeight))}px`;
    } else if (t.id === "sel-cwd") compCwd = (t as HTMLInputElement).value;
    else if (t.id === "ext-endpoint-url") compEndpointUrl = (t as HTMLInputElement).value;
    else if (t.id === "ext-custom-model") compCustomModel = (t as HTMLInputElement).value;
    else if (t.id === "ext-secret-name") {
      const val = (t as HTMLInputElement).value;
      if (val.startsWith("secret-cmd:")) {
        compSecretSource = "secret-cmd";
        compSecretName = val.slice(7);
        (t as HTMLInputElement).value = compSecretName;
      } else if (val.startsWith("env:")) {
        compSecretSource = "env";
        compSecretName = val.slice(4);
        (t as HTMLInputElement).value = compSecretName;
      } else {
        compSecretName = val;
      }
    } else if (t.id === "palette-input") {
      paletteQuery = (t as HTMLInputElement).value;
      paletteSelectedIdx = 0;
      const list = document.querySelector(".palette-list");
      if (list) {
        const items = getPaletteItems();
        list.innerHTML = items.length === 0 ? `<div class="empty-state">No matches</div>` : items.map((it, idx) => `<button type="button" class="palette-item ${idx === paletteSelectedIdx ? "is-selected" : ""}" data-palette-idx="${idx}"><div><strong>${esc(it.label)}</strong><div style="font-size:11px;color:var(--text-3)">${esc(it.sub)}</div></div><span class="chip">${esc(it.badge)}</span></button>`).join("");
      }
    } else if (t.id === "conn-url-input") connDraftUrl = (t as HTMLInputElement).value;
    else if (t.id === "swarm-tasks-ta") swarmTasksText = (t as HTMLTextAreaElement).value;
    else if (t.id === "sw-conc") swarmConcurrency = Number((t as HTMLInputElement).value) || 4;
    else if (t.id === "sw-cwd") swarmCwd = (t as HTMLInputElement).value;
    else if (t.id === "route-prompt") routePromptText = (t as HTMLTextAreaElement).value;
  });

  root.addEventListener("change", (ev) => {
    const t = ev.target as HTMLElement | null;
    if (!t) return;
    if (t.id === "sel-topology-preset") applyTopologyPreset((t as HTMLSelectElement).value);
    else if (t.id === "sel-backend") {
      compBackend = (t as HTMLSelectElement).value as ComposerBackend;
      if (compBackend === "custom-api") {
        void window.swarmDesktop.getSecretNames().then((res) => {
          if (res?.ok) {
            availableSecretNames = { externalSecrets: res.externalSecrets || [], envVars: res.envVars || [] };
            renderComposer();
          }
        });
      }
      renderComposer();
    } else if (t.id === "sel-model") compModel = (t as HTMLSelectElement).value;
    else if (t.id === "sel-effort") compEffort = (t as HTMLSelectElement).value;
    else if (t.id === "sel-role") compRole = (t as HTMLSelectElement).value;
    else if (t.id === "ext-secret-source") {
      compSecretSource = (t as HTMLSelectElement).value as "none" | "env" | "secret-cmd";
      renderComposer();
    } else if (t.id === "ext-open-tmux") compOpenTmux = (t as HTMLInputElement).checked;
    else if (t.id === "chk-smoke-tests") {
      showSmokeTests = (t as HTMLInputElement).checked;
      void loadThreads().then(() => renderSidebar());
    } else if ((t as HTMLInputElement).name === "conn-mode") {
      connDraftMode = (t as HTMLInputElement).value as "mcp" | "remote";
    } else if (t.id === "sw-model") swarmModel = (t as HTMLSelectElement).value;
    else if (t.id === "sw-backend") swarmBackend = (t as HTMLSelectElement).value;
    else if (t.id === "sw-role") swarmRole = (t as HTMLSelectElement).value;
    else if (t.id === "sw-effort") swarmEffort = (t as HTMLSelectElement).value;
    else if (t.id === "sw-verify") swarmVerify = (t as HTMLInputElement).checked;
    else if (t.id === "sw-parent") swarmAttachCurrentParent = (t as HTMLInputElement).checked;
  });

  window.addEventListener("keydown", (ev) => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      paletteOpen = !paletteOpen;
      paletteQuery = "";
      paletteSelectedIdx = 0;
      renderModals();
      return;
    }
    if (paletteOpen) {
      const items = getPaletteItems();
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        paletteSelectedIdx = (paletteSelectedIdx + 1) % Math.max(1, items.length);
        renderModals();
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        paletteSelectedIdx = (paletteSelectedIdx - 1 + Math.max(1, items.length)) % Math.max(1, items.length);
        renderModals();
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        if (items[paletteSelectedIdx]) {
          paletteOpen = false;
          renderModals();
          items[paletteSelectedIdx].run();
        }
      } else if (ev.key === "Escape") {
        paletteOpen = false;
        renderModals();
      }
      return;
    }
    const activeEl = document.activeElement;
    if (activeEl?.id === "composer-ta" && ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      void handleSendComposer();
      return;
    }
    if (ev.key === "/" && activeEl?.tagName !== "TEXTAREA" && activeEl?.tagName !== "INPUT") {
      ev.preventDefault();
      (document.getElementById("sb-search-input") as HTMLInputElement | null)?.focus();
    } else if (ev.key === "Escape") {
      if (swarmModalOpen || connModalOpen) {
        swarmModalOpen = false;
        connModalOpen = false;
        renderModals();
      }
    }
  });
}

// ---------------------------------------------------------------------------
// Real-Time 100ms Stream & Poll Loop
// ---------------------------------------------------------------------------
async function runPollTick(): Promise<void> {
  if (pollBusy) return;
  pollBusy = true;
  try {
    await loadThreads();
    const vis = visiblePaneCount();
    const jobs: Promise<void>[] = [];
    for (let i = 0; i < vis; i++) {
      if (panes[i].selection === "thread") jobs.push(loadPaneDetail(i));
    }
    if (panes.slice(0, vis).some((p) => p.selection === "lanes_rollup")) {
      jobs.push(loadAllLanesRollup());
    }
    if (panes.slice(0, vis).some((p) => p.selection === "consolidated")) {
      jobs.push(loadConsolidatedOutputs());
    }
    await Promise.all(jobs);
    await refreshFleet();
    syncStreamSubscriptions();
    renderSidebar();
    if (layoutMode === "fleet") renderFleetGestaltView();
    else renderDeckGrid();
  } finally {
    pollBusy = false;
  }
}

async function boot(): Promise<void> {
  renderAll();
  try {
    appConfig = await window.swarmDesktop.getConfig();
    compCwd = appConfig.homeDir || ".";
    swarmCwd = compCwd;
  } catch {
    // ignore
  }

  window.swarmDesktop.onStreamDelta((delta) => {
    if (!delta?.jobId) return;
    liveStreams.set(delta.jobId, delta);
    if (layoutMode !== "fleet") {
      renderDeckGrid();
      renderSidebar();
    }
  });

  window.swarmDesktop.onJobStatus((ev) => {
    if (ev?.jobId) {
      void loadThreads().then(() => {
        const vis = visiblePaneCount();
        for (let i = 0; i < vis; i++) {
          if (panes[i].threadId === ev.jobId) void loadPaneDetail(i);
        }
        renderSidebar();
        if (layoutMode !== "fleet") renderDeckGrid();
      });
    }
  });

  await Promise.all([loadThreads(), loadAllLanesRollup(), loadConsolidatedOutputs(), refreshFleet()]);
  renderAll();

  if (pollTimer !== null) window.clearInterval(pollTimer);
  pollTimer = window.setInterval(() => void runPollTick(), 2800);
}

void boot();
