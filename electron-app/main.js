"use strict";

const { app, BrowserWindow, Notification, ipcMain, shell } = require("electron");
const { spawn, execFile, execFileSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const https = require("node:https");
const os = require("node:os");
const path = require("node:path");

// ---------------------------------------------------------------------------
// Constants & Paths
// ---------------------------------------------------------------------------
const HOME = os.homedir();
const MCP_BIN = process.env.LOCAL_LLM_SWARM_MCP_BIN || path.join(HOME, ".local", "bin", "local-llm-swarm-mcp");
const MCP_STATE_DIR = process.env.LOCAL_LLM_SWARM_MCP_STATE_DIR || path.join(HOME, ".local", "state", "local-llm-swarm-mcp");
const MCP_JOBS_PATH = path.join(MCP_STATE_DIR, "jobs.json");
const MCP_LOGS_DIR = path.join(MCP_STATE_DIR, "logs");
const TELEMETRY_DIR = process.env.LOCAL_SWARM_UI_TELEMETRY_DIR || "/tmp/pi-swarm-telemetry";

const APP_STATE_DIR = path.join(HOME, ".local", "state", "local-swarm-electron");
const HANDOFFS_PATH = path.join(APP_STATE_DIR, "handoffs.json");
const HANDOFF_LOGS_DIR = path.join(APP_STATE_DIR, "logs");
const SETTINGS_PATH = path.join(APP_STATE_DIR, "config.json");

const CODEX_BIN = process.env.CODEX_BIN || (fs.existsSync(path.join(HOME, ".local", "bin", "codex")) ? path.join(HOME, ".local", "bin", "codex") : "codex");
const GROK_BIN = process.env.GROK_BIN || (fs.existsSync(path.join(HOME, ".local", "bin", "grok")) ? path.join(HOME, ".local", "bin", "grok") : "grok");
const SWARM_SECRET_CMD = fs.existsSync(path.join(HOME, ".local", "bin", "secret-cmd")) ? path.join(HOME, ".local", "bin", "secret-cmd") : "secret-cmd";

const DEFAULT_REMOTE_URL = "http://127.0.0.1:8791";
const SAFE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:@-]{0,160}$/;
const SAFE_SECRET_NAME_RE = /^[A-Za-z0-9_.-]{1,80}$/;
const TERMINAL_STATUSES = new Set(["done", "done_empty", "turn_cap", "timeout", "cancelled", "error"]);

const SECRET_REDACT_RULES = [
  [/\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}/gi, "$1 [REDACTED]"],
  [/\b(authorization|x-api-key|x-antigravity-csrf-token|x-auth-token|x-access-token|cookie|set-cookie)\s*[:=]\s*["']?[^\s"'\n,;]{6,}["']?/gi, "$1: [REDACTED]"],
  [/\b(?:sk-(?:[a]nt-|proj-|live-|test-|svcacct-)?[A-Za-z0-9_-]{14,}|gh[pousr]_[A-Za-z0-9]{16,}|github[_]pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{16,}|xox[baprs]-[A-Za-z0-9-]{12,}|AIza[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16}|tskey-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}(?:\.[A-Za-z0-9_-]+)?)\b/g, "[REDACTED_TOKEN]"],
  [/\b([A-Z0-9_]*(?:API_KEY|ACCESS_KEY|SECRET_KEY|AUTH_TOKEN|ACCESS_TOKEN|REFRESH_TOKEN|CSRF_TOKEN|PRIVATE_KEY|PASSWORD|PASSWD|SECRET|TOKEN)[A-Z0-9_]*)\s*([:=])\s*(["']?)(?!\[REDACTED)[^\s"'\n,;]{6,}\3/gi, "$1$2[REDACTED]"],
  [/(https?:\/\/[^/\s:@]{1,64}):([^/\s@]{3,128})@/g, "$1:[REDACTED]@"],
];

function redactSecrets(text) {
  if (text == null) return "";
  let s = String(text);
  if (!s) return "";
  for (const [re, repl] of SECRET_REDACT_RULES) {
    s = s.replace(re, repl);
  }
  return s;
}

function ensureAppDirs() {
  fs.mkdirSync(APP_STATE_DIR, { recursive: true });
  fs.mkdirSync(HANDOFF_LOGS_DIR, { recursive: true });
}

function parseCliArgs(argv) {
  const out = { remoteUrl: null, forceMcp: false, screenshotPath: null, screenshotDelayMs: 2600, verifyPath: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--remote" && argv[i + 1]) {
      out.remoteUrl = argv[++i];
    } else if (a.startsWith("--remote=")) {
      out.remoteUrl = a.slice("--remote=".length);
    } else if (a === "--mcp") {
      out.forceMcp = true;
    } else if (a === "--screenshot" && argv[i + 1]) {
      out.screenshotPath = argv[++i];
    } else if (a.startsWith("--screenshot=")) {
      out.screenshotPath = a.slice("--screenshot=".length);
    } else if (a === "--screenshot-delay" && argv[i + 1]) {
      out.screenshotDelayMs = Math.max(400, Number(argv[++i]) || 2600);
    } else if (a.startsWith("--screenshot-delay=")) {
      out.screenshotDelayMs = Math.max(400, Number(a.slice("--screenshot-delay=".length)) || 2600);
    } else if (a === "--verify" && argv[i + 1]) {
      out.verifyPath = argv[++i];
    } else if (a.startsWith("--verify=")) {
      out.verifyPath = a.slice("--verify=".length);
    }
  }
  return out;
}

const cliArgs = parseCliArgs(process.argv.slice(1));

function normalizeRemoteUrl(raw) {
  const s = String(raw || DEFAULT_REMOTE_URL).trim().replace(/\/+$/, "");
  try {
    const u = new URL(s);
    if (u.protocol !== "http:" && u.protocol !== "https:") return DEFAULT_REMOTE_URL;
    return u.toString().replace(/\/+$/, "");
  } catch {
    return DEFAULT_REMOTE_URL;
  }
}

function loadSavedConfig() {
  try {
    if (fs.existsSync(SETTINGS_PATH)) {
      return JSON.parse(fs.readFileSync(SETTINGS_PATH, "utf8"));
    }
  } catch {
    // ignore
  }
  return {};
}

function saveConfig(cfg) {
  try {
    ensureAppDirs();
    fs.writeFileSync(SETTINGS_PATH, JSON.stringify(cfg, null, 2) + "\n", "utf8");
  } catch {
    // ignore
  }
}

const mcpBinaryExists = fs.existsSync(MCP_BIN);
const savedCfg = loadSavedConfig();
const appConfig = {
  mode: cliArgs.remoteUrl ? "remote" : cliArgs.forceMcp ? "mcp" : (savedCfg.mode === "remote" || !mcpBinaryExists ? "remote" : "mcp"),
  remoteUrl: normalizeRemoteUrl(cliArgs.remoteUrl || savedCfg.remoteUrl || DEFAULT_REMOTE_URL),
  topologyPreset: savedCfg.topologyPreset || "cooperative",
};

let mainWindow = null;
let isQuitting = false;
const activeChildPids = new Map(); // jobId -> { pid, pgid }

// ---------------------------------------------------------------------------
// HTTP Helpers (Remote Mode + Local :8791 Fleet/Tok-s Enrichment)
// ---------------------------------------------------------------------------
function httpRequestJson(fullUrl, options = {}) {
  return new Promise((resolve) => {
    let parsed;
    try {
      parsed = new URL(fullUrl);
    } catch (err) {
      resolve({ ok: false, status: 0, data: null, error: String(err) });
      return;
    }
    const mod = parsed.protocol === "https:" ? https : http;
    const req = mod.request(
      parsed,
      {
        method: options.method || "GET",
        headers: {
          "User-Agent": "local-swarm-electron/1.0",
          ...(options.headers || {}),
        },
        timeout: options.timeoutMs || 3500,
      },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          const raw = Buffer.concat(chunks).toString("utf8");
          try {
            const data = JSON.parse(raw);
            resolve({ ok: res.statusCode >= 200 && res.statusCode < 300, status: res.statusCode || 200, data, error: null });
          } catch (e) {
            resolve({ ok: false, status: res.statusCode || 0, data: null, error: `JSON parse error: ${e.message}` });
          }
        });
      }
    );
    req.on("timeout", () => {
      req.destroy(new Error("Request timed out"));
    });
    req.on("error", (err) => {
      resolve({ ok: false, status: 0, data: null, error: err.message || String(err) });
    });
    if (options.body) req.write(options.body);
    req.end();
  });
}

async function fetchRemoteApi(reqPath) {
  const cleanPath = String(reqPath || "");
  if (!cleanPath.startsWith("/") || cleanPath.includes("://")) {
    return { ok: false, status: 400, data: null, error: "Invalid API path" };
  }
  return httpRequestJson(`${appConfig.remoteUrl}${cleanPath}`, { timeoutMs: 3500 });
}

// ---------------------------------------------------------------------------
// Managed MCP Stdio JSON-RPC Client (auto-restart, clean quit)
// ---------------------------------------------------------------------------
class McpStdioClient {
  constructor(binPath) {
    this.binPath = binPath;
    this.proc = null;
    this.nextId = 1;
    this.pending = new Map();
    this.buf = "";
    this.ready = false;
    this.startingPromise = null;
    this.restartCount = 0;
    this.stopped = false;
  }

  isRunning() {
    return Boolean(this.proc && this.proc.exitCode === null && this.ready);
  }

  async ensureStarted() {
    if (this.stopped) throw new Error("MCP client stopped");
    if (this.isRunning()) return;
    if (this.startingPromise) return this.startingPromise;

    this.startingPromise = this._startInternal().finally(() => {
      this.startingPromise = null;
    });
    return this.startingPromise;
  }

  async _startInternal() {
    if (!fs.existsSync(this.binPath)) {
      throw new Error(`MCP binary not found: ${this.binPath}`);
    }
    this.ready = false;
    this.buf = "";

    const child = spawn(this.binPath, [], {
      stdio: ["pipe", "pipe", "pipe"],
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
    });
    this.proc = child;

    child.stdout.on("data", (chunk) => {
      this.buf += chunk.toString("utf8");
      let nlIdx;
      while ((nlIdx = this.buf.indexOf("\n")) !== -1) {
        const line = this.buf.slice(0, nlIdx).trim();
        this.buf = this.buf.slice(nlIdx + 1);
        if (!line) continue;
        this._handleLine(line);
      }
    });

    child.stderr.on("data", (chunk) => {
      const msg = chunk.toString("utf8").trim();
      if (msg && process.env.ELECTRON_MCP_DEBUG) {
        console.error("[mcp stderr]", redactSecrets(msg));
      }
    });

    child.on("exit", (code, sig) => {
      this.ready = false;
      const err = new Error(`MCP stdio exited (code=${code}, sig=${sig})`);
      for (const [, p] of this.pending) {
        clearTimeout(p.timer);
        p.reject(err);
      }
      this.pending.clear();
      if (this.proc === child) this.proc = null;

      if (!this.stopped && !isQuitting && appConfig.mode === "mcp" && this.restartCount < 6) {
        this.restartCount += 1;
        const delay = Math.min(5000, 400 * Math.pow(1.6, this.restartCount - 1));
        setTimeout(() => {
          if (!this.stopped && !isQuitting && appConfig.mode === "mcp") {
            this.ensureStarted().catch(() => {});
          }
        }, delay);
      }
    });

    const initResp = await this._sendRpc("initialize", {
      protocolVersion: "2024-11-05",
      capabilities: {},
      clientInfo: { name: "local-swarm-electron", version: "1.0.0" },
    }, 15000);
    if (!initResp || initResp.error) {
      throw new Error(initResp?.error?.message || "MCP initialize failed");
    }
    this._sendNotification("notifications/initialized", {});
    this.ready = true;
    this.restartCount = 0;
  }

  _handleLine(line) {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return;
    }
    if (msg && msg.id != null && this.pending.has(msg.id)) {
      const entry = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      clearTimeout(entry.timer);
      if (msg.error) {
        entry.reject(new Error(msg.error.message || JSON.stringify(msg.error)));
      } else {
        entry.resolve(msg.result);
      }
    }
  }

  _sendNotification(method, params) {
    if (!this.proc || !this.proc.stdin || this.proc.stdin.destroyed) return;
    const payload = JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n";
    this.proc.stdin.write(payload);
  }

  _sendRpc(method, params, timeoutMs = 30000) {
    return new Promise((resolve, reject) => {
      if (!this.proc || !this.proc.stdin || this.proc.stdin.destroyed) {
        reject(new Error("MCP stdin not available"));
        return;
      }
      const id = this.nextId++;
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`MCP RPC timeout (${method}, ${timeoutMs}ms)`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n";
      this.proc.stdin.write(payload);
    });
  }

  async callTool(name, args = {}) {
    await this.ensureStarted();
    const timeoutMs = name === "local_subagent_wait" || name === "local_agent_run" || name === "local_agent_fanout" ? 180000 : 30000;
    return this._sendRpc("tools/call", { name, arguments: args || {} }, timeoutMs);
  }

  shutdown() {
    this.stopped = true;
    this.ready = false;
    for (const [, p] of this.pending) {
      clearTimeout(p.timer);
      p.reject(new Error("MCP shutting down"));
    }
    this.pending.clear();
    if (this.proc && this.proc.exitCode === null) {
      try {
        this.proc.kill("SIGTERM");
      } catch {
        // ignore
      }
      const ref = this.proc;
      setTimeout(() => {
        if (ref && ref.exitCode === null) {
          try {
            ref.kill("SIGKILL");
          } catch {
            // ignore
          }
        }
      }, 1200);
    }
    this.proc = null;
  }
}

const mcpClient = new McpStdioClient(MCP_BIN);

// ---------------------------------------------------------------------------
// Per-Lane tok/s & Telemetry Enrichment (from jobs.json + /tmp/pi-swarm-telemetry + /api/state)
// ---------------------------------------------------------------------------
let cachedApiState = { ts: 0, data: null };

async function getLiveApiStateCached(maxAgeMs = 1500) {
  const now = Date.now();
  if (cachedApiState.data && now - cachedApiState.ts < maxAgeMs) {
    return cachedApiState.data;
  }
  const r = await fetchRemoteApi("/api/state");
  if (r.ok && r.data) {
    cachedApiState = { ts: now, data: r.data };
    return r.data;
  }
  return cachedApiState.data;
}

function readJsonSafe(p, fallback = null) {
  try {
    if (fs.existsSync(p)) {
      return JSON.parse(fs.readFileSync(p, "utf8"));
    }
  } catch {
    // ignore
  }
  return fallback;
}

function computeJobTokPerSec(job) {
  if (!job || typeof job !== "object") return null;
  if (typeof job.tok_s === "number" && job.tok_s > 0) return Number(job.tok_s.toFixed(1));
  const usage = job.usage || {};
  const outTok = Number(usage.output || usage.candidates_token_count || usage.completion_tokens || 0);
  const elapsed = Number(job.elapsed_s || 0);
  if (outTok > 0 && elapsed > 0.05) {
    return Number((outTok / elapsed).toFixed(1));
  }
  return null;
}

function readLocalTelemetryTokMap() {
  // Maps cwd / app_conv_id / pid -> { last_tokps, last_think_tokps, sglang_tokps, active_tool }
  const byConv = new Map();
  const byCwd = new Map();
  try {
    if (!fs.existsSync(TELEMETRY_DIR)) return { byConv, byCwd };
    const files = fs.readdirSync(TELEMETRY_DIR).filter((f) => f.endsWith(".json")).slice(0, 120);
    const nowSec = Date.now() / 1000;
    for (const f of files) {
      const obj = readJsonSafe(path.join(TELEMETRY_DIR, f));
      if (!obj || (obj.ts && nowSec - Number(obj.ts) > 120)) continue;
      const tokps = Number(obj.last_tokps || obj.last_think_tokps || obj.sglang_tokps || 0);
      if (obj.app_conv_id && tokps > 0) {
        byConv.set(String(obj.app_conv_id), Math.max(byConv.get(String(obj.app_conv_id)) || 0, tokps));
      }
      if (obj.cwd && tokps > 0) {
        byCwd.set(String(obj.cwd), Math.max(byCwd.get(String(obj.cwd)) || 0, tokps));
      }
    }
  } catch {
    // ignore
  }
  return { byConv, byCwd };
}

// ---------------------------------------------------------------------------
// On-Demand External Handoffs (Codex CLI, Grok CLI, Custom API)
// ---------------------------------------------------------------------------
function readHandoffsStore() {
  ensureAppDirs();
  const d = readJsonSafe(HANDOFFS_PATH, { version: 1, jobs: {} });
  if (!d || typeof d.jobs !== "object") return { version: 1, jobs: {} };
  return d;
}

function writeHandoffsStore(store) {
  ensureAppDirs();
  const tmp = `${HANDOFFS_PATH}.tmp.${process.pid}`;
  fs.writeFileSync(tmp, JSON.stringify(store, null, 2) + "\n", "utf8");
  fs.renameSync(tmp, HANDOFFS_PATH);
}

function mutateHandoffJob(jobId, updater) {
  const store = readHandoffsStore();
  if (!store.jobs[jobId]) return null;
  updater(store.jobs[jobId]);
  writeHandoffsStore(store);
  return store.jobs[jobId];
}

function reconcileHandoffJobs() {
  const store = readHandoffsStore();
  let changed = false;
  const nowSec = Date.now() / 1000;
  for (const job of Object.values(store.jobs)) {
    if (!TERMINAL_STATUSES.has(job.status) && job.pid && !activeChildPids.has(job.job_id)) {
      let alive = false;
      try {
        process.kill(job.pid, 0);
        alive = true;
      } catch {
        alive = false;
      }
      if (!alive) {
        job.status = job.answer ? "done" : "error";
        job.finished_at = job.finished_at || new Date().toISOString();
        if (job.started_epoch) {
          job.elapsed_s = Number(Math.max(0, nowSec - job.started_epoch).toFixed(2));
        }
        changed = true;
      }
    }
  }
  if (changed) writeHandoffsStore(store);
  return Object.values(store.jobs).sort((a, b) => (b.started_epoch || 0) - (a.started_epoch || 0));
}

function handoffToThreadRow(h) {
  const preview = String(h.task_preview || "").trim();
  const shortPrev = preview.length > 52 ? `${preview.slice(0, 52)}…` : preview;
  const title = shortPrev ? `${shortPrev} · ${h.backend}` : `${h.job_id} · ${h.backend}`;
  return {
    id: h.job_id,
    source: "handoff",
    title: redactSecrets(title),
    status: h.status || "running",
    pid_alive: h.status === "running",
    role: h.role || "handoff",
    backend: h.backend,
    model: h.model_id || h.model || h.backend,
    model_alias: h.model || h.backend,
    effort: h.effort || "auto",
    batch_id: null,
    parent_job_id: h.parent_job_id || null,
    elapsed_s: h.elapsed_s || 0,
    exit_code: h.exit_code ?? null,
    output_sha16: h.output_sha16 || null,
    turn_count: h.answer ? 1 : 0,
    tool_calls_count: Array.isArray(h.tool_calls) ? h.tool_calls.length : 0,
    prompt_preview: redactSecrets(preview),
    cwd: h.cwd || HOME,
    tmux_session: h.tmux_session || null,
    agy_lane_id: h.parent_lane || null,
    tok_s: computeJobTokPerSec(h),
    mtime: h.started_epoch || Date.now() / 1000,
    updated_utc: h.finished_at || h.started_at || new Date().toISOString(),
    log_file: h.log_path,
  };
}

function buildHandoffDetail(jobId) {
  const jobs = reconcileHandoffJobs();
  const h = jobs.find((x) => x.job_id === jobId);
  if (!h) {
    return { ok: false, error: `Unknown handoff job_id: ${jobId}`, messages: [] };
  }
  const logPath = h.log_path || path.join(HANDOFF_LOGS_DIR, `${jobId}.log`);
  const parsed = parseLogFileFull(logPath);
  const messages = [];
  if (h.prompt) {
    messages.push({
      index: 1,
      role: "user",
      ts: h.started_at,
      title: "Prompt",
      text: redactSecrets(h.prompt),
    });
  }
  if (parsed.thinking) {
    messages.push({
      index: messages.length + 1,
      role: "thinking",
      ts: h.started_at,
      title: "Thinking",
      text: redactSecrets(parsed.thinking),
      chars: parsed.thinking.length,
    });
  }
  if (parsed.toolCalls.length > 0) {
    messages.push({
      index: messages.length + 1,
      role: "tool",
      is_tool_batch: true,
      tool_count: parsed.toolCalls.length,
      tool_summary: parsed.toolCalls.slice(0, 6).map((t) => t.name).join(", "),
      tool_calls: parsed.toolCalls,
      tool_outputs: [],
      ts: h.started_at,
      title: `${parsed.toolCalls.length} tool call(s)`,
      text: parsed.toolCalls.map((t) => t.name).join(", "),
    });
  }
  const finalText = parsed.text || h.answer || h.error || "";
  if (finalText) {
    messages.push({
      index: messages.length + 1,
      role: h.status === "error" && !parsed.text && !h.answer ? "system" : "assistant",
      is_error: h.status === "error" && !parsed.text && !h.answer,
      ts: h.finished_at || new Date().toISOString(),
      title: h.backend.toUpperCase(),
      agent_label: `${h.role || "handoff"} · ${h.backend}`,
      model: h.model_id || h.model || h.backend,
      text: redactSecrets(finalText),
    });
  }
  let rawTail = "";
  try {
    if (fs.existsSync(logPath)) {
      const stat = fs.statSync(logPath);
      const start = Math.max(0, stat.size - 16384);
      const fd = fs.openSync(logPath, "r");
      const buf = Buffer.alloc(stat.size - start);
      fs.readSync(fd, buf, 0, buf.length, start);
      fs.closeSync(fd);
      rawTail = redactSecrets(buf.toString("utf8"));
    }
  } catch {
    // ignore
  }
  return {
    ok: true,
    source: "handoff",
    id: jobId,
    thread: handoffToThreadRow(h),
    messages,
    raw_log_tail: rawTail,
    meta: {
      backend: h.backend,
      endpoint_url: h.endpoint_url || null,
      secret_name: h.secret_name || null,
      output_sha16: h.output_sha16 || null,
      tok_s: computeJobTokPerSec(h) || parsed.liveTokS || null,
    },
    child_jobs: [],
    updated_utc: new Date().toISOString(),
  };
}

function getSecretNamesSafe() {
  const externalSecrets = [];
  try {
    const out = execFileSync(SWARM_SECRET_CMD, ["list"], { encoding: "utf8", timeout: 2500 });
    for (const line of out.split("\n")) {
      const m = /^\s{2}([A-Za-z0-9_.-]+)\s+[0-9a-f]{8,}\s+\S+\s+\S+\s+(yes|no)/i.exec(line);
      if (m) {
        externalSecrets.push({ name: m[1], allowed: m[2].toLowerCase() === "yes", source: "secret-cmd" });
      }
    }
  } catch {
    // ignore if secret-cmd unavailable
  }

  const candidateEnvNames = [
    "OPENAI_API_KEY",
    "XAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "ORCAROUTER_API_KEY",
    "CUSTOM_AGENT_API_KEY",
  ];
  const envVars = candidateEnvNames.map((name) => ({
    name,
    isSet: Boolean(process.env[name] && String(process.env[name]).trim().length > 0),
    source: "env",
  }));

  return { ok: true, externalSecrets, envVars };
}

function sha16File(p) {
  try {
    if (!fs.existsSync(p)) return null;
    const h = crypto.createHash("sha256");
    h.update(fs.readFileSync(p));
    return h.digest("hex").slice(0, 16);
  } catch {
    return null;
  }
}

function finalizeHandoffJob(jobId, logPath, result) {
  const nowSec = Date.now() / 1000;
  const parsed = parseLogFileFull(logPath);
  const answer = redactSecrets(result.answer || parsed.text || "");
  const outSha = sha16File(logPath);
  const updated = mutateHandoffJob(jobId, (job) => {
    job.status = result.status || (result.exitCode === 0 ? "done" : "error");
    job.exit_code = result.exitCode;
    job.finished_at = new Date().toISOString();
    job.elapsed_s = Number(Math.max(0.01, nowSec - (job.started_epoch || nowSec)).toFixed(2));
    job.answer = answer.slice(0, 32000);
    job.error = result.error ? redactSecrets(result.error) : null;
    job.output_sha16 = outSha;
    job.tool_calls = parsed.toolCalls.map((t) => t.name).slice(0, 50);
    if (result.usage) job.usage = result.usage;
    else if (parsed.usage) job.usage = parsed.usage;
    if (parsed.liveTokS) job.tok_s = parsed.liveTokS;
    else if (job.answer && job.elapsed_s > 0.05) {
      const approxToks = Math.max(1, Math.round(job.answer.length / 4));
      job.tok_s = Number((approxToks / job.elapsed_s).toFixed(1));
    }
  });
  activeChildPids.delete(jobId);
  if (updated) {
    emitJobNotification(updated);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("job-status", { jobId, status: updated.status, tok_s: updated.tok_s || null });
    }
  }
}

async function runExternalHandoff(req) {
  ensureAppDirs();
  const backend = String(req?.backend || "").trim().toLowerCase();
  const prompt = String(req?.prompt || "").trim();
  const cwd = String(req?.cwd || HOME).trim() || HOME;
  const model = String(req?.model || "").trim();
  const effort = String(req?.effort || "auto").trim();
  const role = String(req?.role || "handoff").trim();
  const parentJobId = req?.parentJobId ? String(req.parentJobId).trim() : null;
  const parentLane = req?.parentLane ? String(req.parentLane).trim() : null;
  const openInTmux = Boolean(req?.openInTmux);

  if (!["codex", "grok", "custom-api"].includes(backend)) {
    return { ok: false, error: `Unsupported handoff backend: ${backend}` };
  }
  if (!prompt) {
    return { ok: false, error: "Prompt cannot be empty" };
  }
  const safeCwd = fs.existsSync(cwd) && fs.statSync(cwd).isDirectory() ? cwd : HOME;
  const jobId = `hoff-${backend === "custom-api" ? "api" : backend}-${crypto.randomBytes(4).toString("hex")}`;
  const logPath = path.join(HANDOFF_LOGS_DIR, `${jobId}.log`);
  const startedEpoch = Date.now() / 1000;
  const startedAt = new Date().toISOString();

  let tmuxSession = null;
  if (openInTmux && (backend === "codex" || backend === "grok")) {
    tmuxSession = `${backend}-${jobId.slice(-8)}`;
  }

  const record = {
    job_id: jobId,
    backend,
    role,
    model: model || backend,
    model_id: model || backend,
    effort,
    cwd: safeCwd,
    prompt,
    task_preview: prompt.slice(0, 140),
    parent_job_id: parentJobId,
    parent_lane: parentLane,
    endpoint_url: backend === "custom-api" ? String(req?.endpointUrl || "").trim() : null,
    secret_name: backend === "custom-api" && req?.secretName ? String(req.secretName).trim() : null,
    tmux_session: tmuxSession,
    status: "running",
    started_at: startedAt,
    started_epoch: startedEpoch,
    log_path: logPath,
    pid: null,
    pgid: null,
  };

  const store = readHandoffsStore();
  store.jobs[jobId] = record;
  writeHandoffsStore(store);

  const logFd = fs.openSync(logPath, "a");
  fs.writeSync(logFd, JSON.stringify({ type: "handoff_start", job_id: jobId, backend, model: record.model, cwd: safeCwd, ts: startedAt }) + "\n");

  if (backend === "codex" || backend === "grok") {
    let cmd = backend === "codex" ? CODEX_BIN : GROK_BIN;
    let args = [];
    if (backend === "codex") {
      args = ["exec", "--json", "--cd", safeCwd];
      if (model && model !== "auto") args.push("-m", model);
      args.push(prompt);
    } else {
      args = ["-p", prompt, "--output-format", "stream-json", "--cwd", safeCwd];
      if (model && model !== "auto") args.push("-m", model);
      if (effort && effort !== "auto" && effort !== "off") args.push("--reasoning-effort", effort);
    }

    if (tmuxSession) {
      // Also open a detached tmux session running interactive CLI or tailing log so user can attach
      const interactiveCmd =
        backend === "codex"
          ? `${CODEX_BIN} --cd ${shellQuote(safeCwd)}${model && model !== "auto" ? ` -m ${shellQuote(model)}` : ""} ${shellQuote(prompt)}`
          : `${GROK_BIN} --cwd ${shellQuote(safeCwd)}${model && model !== "auto" ? ` -m ${shellQuote(model)}` : ""} ${shellQuote(prompt)}`;
      try {
        execFileSync("tmux", ["new-session", "-d", "-s", tmuxSession, "-c", safeCwd, interactiveCmd], { timeout: 3000 });
        fs.writeSync(logFd, JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "text_delta", delta: `Launched interactive tmux session \`${tmuxSession}\`.\nAttach with: \`tmux attach -t ${tmuxSession}\`\n` } }) + "\n");
        fs.closeSync(logFd);
        mutateHandoffJob(jobId, (j) => {
          j.status = "running";
        });
        return { ok: true, job_id: jobId, status: "running", tmux_session: tmuxSession, log_path: logPath };
      } catch (err) {
        fs.writeSync(logFd, JSON.stringify({ type: "error", message: `tmux launch failed, falling back to non-interactive CLI: ${err.message}` }) + "\n");
        tmuxSession = null;
        mutateHandoffJob(jobId, (j) => {
          j.tmux_session = null;
        });
      }
    }

    let child;
    try {
      child = spawn(cmd, args, {
        cwd: safeCwd,
        detached: true,
        stdio: ["ignore", logFd, logFd],
        env: { ...process.env },
      });
    } catch (err) {
      fs.closeSync(logFd);
      finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 127, error: err.message });
      return { ok: false, job_id: jobId, error: err.message };
    }
    fs.closeSync(logFd);
    activeChildPids.set(jobId, { pid: child.pid, pgid: child.pid });
    mutateHandoffJob(jobId, (j) => {
      j.pid = child.pid;
      j.pgid = child.pid;
    });
    child.on("error", (err) => {
      finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 127, error: err.message });
    });
    child.on("exit", (code) => {
      finalizeHandoffJob(jobId, logPath, { status: code === 0 ? "done" : "error", exitCode: code ?? 1 });
    });
    return { ok: true, job_id: jobId, status: "running", pid: child.pid, log_path: logPath };
  }

  // custom-api mode: strictly accepts secretName + secretSource ('env' | 'secret-cmd' | 'none'), NEVER raw secrets!
  const endpointUrl = String(req?.endpointUrl || "").trim();
  if (!endpointUrl || (!endpointUrl.startsWith("http://") && !endpointUrl.startsWith("https://"))) {
    fs.closeSync(logFd);
    finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 2, error: "Invalid custom API endpoint URL (must be http:// or https://)" });
    return { ok: false, job_id: jobId, error: "Invalid endpoint URL" };
  }
  const secretName = String(req?.secretName || "").trim();
  const secretSource = String(req?.secretSource || "none").trim();
  if (secretName && !SAFE_SECRET_NAME_RE.test(secretName)) {
    fs.closeSync(logFd);
    finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 2, error: "Invalid secret/env name" });
    return { ok: false, job_id: jobId, error: "Invalid secret/env name" };
  }

  fs.closeSync(logFd);

  // Run custom API streaming fetch in an isolated child Node process so secret-cmd run works without exposing secret to main process memory!
  const workerScript = `
const fs = require("node:fs");
const logPath = process.env.HANDOFF_LOG_PATH;
const endpoint = process.env.HANDOFF_ENDPOINT;
const model = process.env.HANDOFF_MODEL;
const prompt = process.env.HANDOFF_PROMPT;
const systemPrompt = process.env.HANDOFF_SYSTEM || "";
const secretEnvVar = process.env.HANDOFF_SECRET_ENV || "";
const apiKey = secretEnvVar ? (process.env[secretEnvVar] || "") : "";
const headers = { "Content-Type": "application/json" };
if (apiKey) headers["Authorization"] = "Bearer " + apiKey;
const messages = [];
if (systemPrompt) messages.push({ role: "system", content: systemPrompt });
messages.push({ role: "user", content: prompt });
const body = JSON.stringify({ model: model || undefined, messages, stream: true });

(async () => {
  const t0 = Date.now();
  const res = await fetch(endpoint, { method: "POST", headers, body });
  if (!res.ok) {
    const errText = await res.text();
    fs.appendFileSync(logPath, JSON.stringify({ type: "error", message: "HTTP " + res.status + ": " + errText.slice(0, 1000) }) + "\\n");
    process.exit(1);
  }
  const ctype = (res.headers.get("content-type") || "").toLowerCase();
  if (ctype.includes("text/event-stream") && res.body) {
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    let full = "";
    let outToks = 0;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf("\\n")) !== -1) {
        const ln = buf.slice(0, idx).trim();
        buf = buf.slice(idx + 1);
        if (!ln.startsWith("data:")) continue;
        const payload = ln.slice(5).trim();
        if (payload === "[DONE]") continue;
        try {
          const ev = JSON.parse(payload);
          const ch = ev.choices && ev.choices[0];
          const delta = ch && ch.delta ? ch.delta : {};
          if (delta.reasoning_content) {
            fs.appendFileSync(logPath, JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "thinking_delta", delta: delta.reasoning_content } }) + "\\n");
          }
          if (delta.content) {
            full += delta.content;
            outToks += Math.max(1, Math.round(delta.content.length / 4));
            fs.appendFileSync(logPath, JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "text_delta", delta: delta.content }, usage: ev.usage || { output: outToks } }) + "\\n");
          }
          if (ev.usage) {
            fs.appendFileSync(logPath, JSON.stringify({ type: "usage_update", usage: ev.usage, durationMs: Date.now() - t0 }) + "\\n");
          }
        } catch {}
      }
    }
    fs.appendFileSync(logPath, JSON.stringify({ type: "agent_settled", durationMs: Date.now() - t0, outputLength: full.length }) + "\\n");
    process.exit(0);
  } else {
    const raw = await res.text();
    let content = raw;
    let usage = null;
    try {
      const j = JSON.parse(raw);
      content = j.choices?.[0]?.message?.content || j.content?.[0]?.text || j.output_text || j.response || JSON.stringify(j, null, 2);
      usage = j.usage || null;
    } catch {}
    fs.appendFileSync(logPath, JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "text_delta", delta: String(content) }, usage: usage || undefined }) + "\\n");
    fs.appendFileSync(logPath, JSON.stringify({ type: "agent_settled", durationMs: Date.now() - t0, usage }) + "\\n");
    process.exit(0);
  }
})().catch((e) => {
  fs.appendFileSync(logPath, JSON.stringify({ type: "error", message: String(e && e.message || e) }) + "\\n");
  process.exit(1);
});
`;

  const childEnv = {
    ...process.env,
    HANDOFF_LOG_PATH: logPath,
    HANDOFF_ENDPOINT: endpointUrl,
    HANDOFF_MODEL: model || "default",
    HANDOFF_PROMPT: prompt,
    HANDOFF_SYSTEM: role ? `Role: ${role}` : "",
    HANDOFF_SECRET_ENV: secretName || "",
  };

  let spawnCmd = process.execPath;
  let spawnArgs = ["-e", workerScript];
  if (secretName && secretSource === "secret-cmd") {
    // secret-cmd injects the resolved env var (usually uppercase or matching name) into the child process only
    childEnv.HANDOFF_SECRET_ENV = secretName.toUpperCase().replace(/[^A-Z0-9_]/g, "_");
    spawnCmd = SWARM_SECRET_CMD;
    spawnArgs = ["run", secretName, "--", process.execPath, "-e", workerScript];
  }

  let child;
  try {
    child = spawn(spawnCmd, spawnArgs, {
      cwd: safeCwd,
      detached: true,
      stdio: ["ignore", "ignore", logPath ? fs.openSync(logPath, "a") : "ignore"],
      env: { ...childEnv, ELECTRON_RUN_AS_NODE: "1" },
    });
  } catch (err) {
    finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 127, error: err.message });
    return { ok: false, job_id: jobId, error: err.message };
  }

  activeChildPids.set(jobId, { pid: child.pid, pgid: child.pid });
  mutateHandoffJob(jobId, (j) => {
    j.pid = child.pid;
    j.pgid = child.pid;
  });
  child.on("error", (err) => {
    finalizeHandoffJob(jobId, logPath, { status: "error", exitCode: 127, error: err.message });
  });
  child.on("exit", (code) => {
    finalizeHandoffJob(jobId, logPath, { status: code === 0 ? "done" : "error", exitCode: code ?? 1 });
  });
  return { ok: true, job_id: jobId, status: "running", pid: child.pid, log_path: logPath };
}

function shellQuote(s) {
  return "'" + String(s).replace(/'/g, "'\\''") + "'";
}

function cancelHandoffJob(jobId) {
  const procInfo = activeChildPids.get(jobId);
  if (procInfo && procInfo.pid) {
    try {
      process.kill(-procInfo.pgid, "SIGTERM");
    } catch {
      try {
        process.kill(procInfo.pid, "SIGTERM");
      } catch {
        // ignore
      }
    }
    setTimeout(() => {
      try {
        process.kill(-procInfo.pgid, "SIGKILL");
      } catch {
        // ignore
      }
    }, 1000);
    activeChildPids.delete(jobId);
  }
  const updated = mutateHandoffJob(jobId, (j) => {
    if (!TERMINAL_STATUSES.has(j.status)) {
      j.status = "cancelled";
      j.finished_at = new Date().toISOString();
      j.error = "Cancelled by user";
    }
  });
  return { ok: Boolean(updated), job_id: jobId, status: updated?.status || "not_found" };
}

// ---------------------------------------------------------------------------
// Real-Time 100ms Token Streaming Push (fs.watch + incremental byte reader)
// ---------------------------------------------------------------------------
function resolveJobLogPath(jobId) {
  if (!jobId || !SAFE_ID_RE.test(jobId) || jobId.includes("..")) return null;
  const handoffLog = path.join(HANDOFF_LOGS_DIR, `${jobId}.log`);
  if (fs.existsSync(handoffLog)) return handoffLog;
  const mcpLog = path.join(MCP_LOGS_DIR, `${jobId}.log`);
  if (fs.existsSync(mcpLog)) return mcpLog;
  // Also check if jobs.json has a custom log_path
  const jobsData = readJsonSafe(MCP_JOBS_PATH);
  const j = jobsData?.jobs?.[jobId];
  if (j?.log_path && fs.existsSync(j.log_path)) return j.log_path;
  if (jobId.startsWith("hoff-")) return handoffLog;
  return mcpLog;
}

function parseLogLineIntoState(line, state) {
  const trimmed = line.trim();
  if (!trimmed) return false;
  let obj = null;
  if (trimmed.startsWith("{")) {
    try {
      obj = JSON.parse(trimmed);
    } catch {
      obj = null;
    }
  }
  if (!obj || typeof obj !== "object") {
    // Plain text fallback (e.g. agy-sdk or raw CLI output)
    if (!trimmed.startsWith("harness stderr:") && !trimmed.startsWith("Starting Agent") && !trimmed.startsWith("Stopping Agent")) {
      state.text += (state.text ? "\n" : "") + trimmed;
      state.deltaChars += trimmed.length;
    }
    return true;
  }

  const t = obj.type;
  if (t === "message_update") {
    const ae = obj.assistantMessageEvent || {};
    const aet = ae.type;
    if (aet === "thinking_delta" && ae.delta) {
      state.thinking += String(ae.delta);
      state.deltaChars += String(ae.delta).length;
    } else if (aet === "text_delta" && ae.delta) {
      state.text += String(ae.delta);
      state.deltaChars += String(ae.delta).length;
    } else if (aet === "toolcall_start") {
      state.activeTool = ae.name || state.activeTool || "tool_call";
    }
    if (obj.usage && typeof obj.usage === "object") {
      const u = obj.usage;
      const out = Number(u.output || u.completion_tokens || 0);
      const reas = Number(u.reasoning || 0);
      if (out > 0) state.reportedOutputTokens = Math.max(state.reportedOutputTokens, out);
      if (reas > 0) state.reportedReasoningTokens = Math.max(state.reportedReasoningTokens, reas);
      state.usage = u;
    }
    return true;
  }

  if (t === "tool_execution_start") {
    const name = String(obj.toolName || "tool");
    state.activeTool = name;
    state.toolCalls.push({ name, args: obj.args ? JSON.stringify(obj.args).slice(0, 140) : "" });
    return true;
  }

  if (t === "tool_execution_end") {
    state.activeTool = null;
    return true;
  }

  if (t === "message_end" && obj.message && obj.message.role === "assistant") {
    const msg = obj.message;
    if (msg.durationMs && msg.usage) {
      const out = Number(msg.usage.output || 0) + Number(msg.usage.reasoning || 0);
      if (out > 0 && msg.durationMs > 50) {
        state.measuredTokS = Number((out / (msg.durationMs / 1000)).toFixed(1));
      }
      state.usage = msg.usage;
    }
    return true;
  }

  if (t === "usage_update" && obj.usage) {
    state.usage = obj.usage;
    const out = Number(obj.usage.output || obj.usage.completion_tokens || 0);
    if (out > 0 && obj.durationMs > 50) {
      state.measuredTokS = Number((out / (obj.durationMs / 1000)).toFixed(1));
    }
    return true;
  }

  if (t === "agent_settled") {
    state.done = true;
    state.activeTool = null;
    if (obj.usage) state.usage = obj.usage;
    if (obj.durationMs && state.reportedOutputTokens > 0) {
      state.measuredTokS = Number((state.reportedOutputTokens / (obj.durationMs / 1000)).toFixed(1));
    }
    return true;
  }

  // Codex exec --json events
  if (t === "item.completed" && obj.item) {
    const it = obj.item;
    if (it.type === "agent_message" && it.text) {
      state.text += (state.text ? "\n" : "") + String(it.text);
      state.deltaChars += String(it.text).length;
    } else if (it.type === "reasoning" && it.text) {
      state.thinking += (state.thinking ? "\n" : "") + String(it.text);
      state.deltaChars += String(it.text).length;
    } else if (it.type === "command_execution") {
      state.toolCalls.push({ name: "bash", args: String(it.command || "").slice(0, 120) });
      state.activeTool = null;
    }
    return true;
  }
  if (t === "item.started" && obj.item) {
    if (obj.item.type === "command_execution") {
      state.activeTool = `bash: ${String(obj.item.command || "").slice(0, 40)}`;
    }
    return true;
  }
  if (t === "turn.completed" && obj.usage) {
    state.usage = obj.usage;
    const out = Number(obj.usage.output_tokens || 0);
    if (out > 0) state.reportedOutputTokens = Math.max(state.reportedOutputTokens, out);
    return true;
  }

  // Grok stream-json events
  if (t === "assistant" && obj.message && Array.isArray(obj.message.content)) {
    for (const part of obj.message.content) {
      if (part?.type === "text" && part.text) {
        state.text += String(part.text);
        state.deltaChars += String(part.text).length;
      } else if (part?.type === "thinking" && part.thinking) {
        state.thinking += String(part.thinking);
        state.deltaChars += String(part.thinking).length;
      } else if (part?.type === "tool_use") {
        state.activeTool = part.name || "tool";
        state.toolCalls.push({ name: part.name || "tool", args: "" });
      }
    }
    return true;
  }
  if (t === "result") {
    state.done = true;
    state.activeTool = null;
    if (obj.result && !state.text) {
      state.text = String(obj.result);
    }
    return true;
  }
  if (t === "error" && obj.message) {
    state.text += (state.text ? "\n" : "") + `[Error] ${obj.message}`;
    return true;
  }

  return false;
}

function parseLogFileFull(logPath) {
  const state = {
    thinking: "",
    text: "",
    activeTool: null,
    toolCalls: [],
    usage: null,
    reportedOutputTokens: 0,
    reportedReasoningTokens: 0,
    measuredTokS: null,
    liveTokS: null,
    deltaChars: 0,
    done: false,
  };
  try {
    if (!fs.existsSync(logPath)) return state;
    const raw = fs.readFileSync(logPath, "utf8");
    for (const ln of raw.split("\n")) {
      parseLogLineIntoState(ln, state);
    }
    if (state.measuredTokS) state.liveTokS = state.measuredTokS;
  } catch {
    // ignore
  }
  return state;
}

class LogStreamWatcher {
  constructor() {
    this.streams = new Map(); // jobId -> stream entry
    this.tickTimer = null;
  }

  subscribe(jobId) {
    if (!jobId || !SAFE_ID_RE.test(jobId) || jobId.includes("..")) {
      return { ok: false, error: "Invalid jobId" };
    }
    const existing = this.streams.get(jobId);
    if (existing) {
      existing.refCount += 1;
      this._pushDelta(existing, true);
      return { ok: true, jobId, logPath: existing.logPath };
    }
    const logPath = resolveJobLogPath(jobId);
    const entry = {
      jobId,
      logPath,
      offset: 0,
      partialLine: "",
      refCount: 1,
      watcher: null,
      dirWatcher: null,
      dirty: true,
      state: {
        thinking: "",
        text: "",
        activeTool: null,
        toolCalls: [],
        usage: null,
        reportedOutputTokens: 0,
        reportedReasoningTokens: 0,
        measuredTokS: null,
        liveTokS: null,
        deltaChars: 0,
        done: false,
      },
      samples: [], // { ts, chars }
      lastEmitTs: 0,
      lastEmittedTextLen: -1,
      lastEmittedThinkLen: -1,
      lastEmittedTool: null,
    };
    this.streams.set(jobId, entry);
    this._attachWatchers(entry);
    this._readIncremental(entry);
    this._pushDelta(entry, true);
    this._ensureTimer();
    return { ok: true, jobId, logPath };
  }

  unsubscribe(jobId) {
    const entry = this.streams.get(jobId);
    if (!entry) return { ok: true };
    entry.refCount -= 1;
    if (entry.refCount <= 0) {
      this._cleanupEntry(entry);
      this.streams.delete(jobId);
    }
    if (this.streams.size === 0 && this.tickTimer) {
      clearInterval(this.tickTimer);
      this.tickTimer = null;
    }
    return { ok: true };
  }

  _attachWatchers(entry) {
    if (!entry.logPath) return;
    if (fs.existsSync(entry.logPath)) {
      try {
        entry.watcher = fs.watch(entry.logPath, () => {
          entry.dirty = true;
        });
      } catch {
        // fallback to 100ms poll
      }
    } else {
      const dir = path.dirname(entry.logPath);
      const base = path.basename(entry.logPath);
      if (fs.existsSync(dir)) {
        try {
          entry.dirWatcher = fs.watch(dir, (_ev, fname) => {
            if (!fname || fname === base) {
              entry.dirty = true;
              if (fs.existsSync(entry.logPath) && !entry.watcher) {
                if (entry.dirWatcher) {
                  entry.dirWatcher.close();
                  entry.dirWatcher = null;
                }
                this._attachWatchers(entry);
              }
            }
          });
        } catch {
          // ignore
        }
      }
    }
  }

  _readIncremental(entry) {
    if (!entry.logPath || !fs.existsSync(entry.logPath)) return false;
    let stat;
    try {
      stat = fs.statSync(entry.logPath);
    } catch {
      return false;
    }
    if (stat.size < entry.offset) {
      // File truncated/rotated
      entry.offset = 0;
      entry.partialLine = "";
    }
    if (stat.size === entry.offset) return false;

    const toRead = Math.min(stat.size - entry.offset, 512 * 1024);
    if (toRead <= 0) return false;

    let chunkStr = "";
    try {
      const fd = fs.openSync(entry.logPath, "r");
      const buf = Buffer.alloc(toRead);
      const bytesRead = fs.readSync(fd, buf, 0, toRead, entry.offset);
      fs.closeSync(fd);
      entry.offset += bytesRead;
      chunkStr = buf.slice(0, bytesRead).toString("utf8");
    } catch {
      return false;
    }

    const prevDeltaChars = entry.state.deltaChars;
    const combined = entry.partialLine + chunkStr;
    const lines = combined.split("\n");
    entry.partialLine = lines.pop() || "";

    let parsedAny = false;
    for (const ln of lines) {
      if (parseLogLineIntoState(ln, entry.state)) {
        parsedAny = true;
      }
    }

    const newlyAddedChars = entry.state.deltaChars - prevDeltaChars;
    const now = Date.now();
    if (newlyAddedChars > 0) {
      entry.samples.push({ ts: now, chars: newlyAddedChars });
    }
    // Prune rolling 2.5s window for live_tok_s
    entry.samples = entry.samples.filter((s) => now - s.ts <= 2500);
    if (entry.samples.length > 0) {
      const winChars = entry.samples.reduce((acc, s) => acc + s.chars, 0);
      const spanSec = Math.max(0.35, (now - entry.samples[0].ts) / 1000);
      const estTokS = (winChars / 4.0) / spanSec;
      entry.state.liveTokS = Number(estTokS.toFixed(1));
    } else if (entry.state.measuredTokS) {
      entry.state.liveTokS = entry.state.measuredTokS;
    }
    return parsedAny || newlyAddedChars > 0;
  }

  _pushDelta(entry, force = false) {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const st = entry.state;
    const changed =
      force ||
      st.text.length !== entry.lastEmittedTextLen ||
      st.thinking.length !== entry.lastEmittedThinkLen ||
      st.activeTool !== entry.lastEmittedTool ||
      st.done;
    if (!changed) return;

    entry.lastEmittedTextLen = st.text.length;
    entry.lastEmittedThinkLen = st.thinking.length;
    entry.lastEmittedTool = st.activeTool;
    entry.lastEmitTs = Date.now();

    mainWindow.webContents.send("stream-delta", {
      jobId: entry.jobId,
      thinking: redactSecrets(st.thinking.slice(-24000)),
      text: redactSecrets(st.text.slice(-64000)),
      active_tool: st.activeTool,
      tool_calls_count: st.toolCalls.length,
      live_tok_s: st.liveTokS || st.measuredTokS || null,
      done: st.done,
      offset: entry.offset,
      usage: st.usage,
    });
  }

  _ensureTimer() {
    if (this.tickTimer) return;
    this.tickTimer = setInterval(() => {
      if (this.streams.size === 0) {
        clearInterval(this.tickTimer);
        this.tickTimer = null;
        return;
      }
      for (const entry of this.streams.values()) {
        if (entry.logPath && !fs.existsSync(entry.logPath)) {
          const fresh = resolveJobLogPath(entry.jobId);
          if (fresh) entry.logPath = fresh;
        }
        const hadNew = this._readIncremental(entry);
        if (hadNew || entry.dirty) {
          entry.dirty = false;
          this._pushDelta(entry, false);
        }
      }
    }, 100);
  }

  _cleanupEntry(entry) {
    if (entry.watcher) {
      try { entry.watcher.close(); } catch {}
      entry.watcher = null;
    }
    if (entry.dirWatcher) {
      try { entry.dirWatcher.close(); } catch {}
      entry.dirWatcher = null;
    }
  }

  shutdown() {
    if (this.tickTimer) {
      clearInterval(this.tickTimer);
      this.tickTimer = null;
    }
    for (const entry of this.streams.values()) {
      this._cleanupEntry(entry);
    }
    this.streams.clear();
  }
}

const logWatcher = new LogStreamWatcher();

// ---------------------------------------------------------------------------
// Native OS Desktop Notifications for Completed / Errored Workers
// ---------------------------------------------------------------------------
const knownJobStatuses = new Map();
let seededNotifyBaseline = false;
let notifyTimer = null;

function emitJobNotification(job) {
  if (!Notification.isSupported()) return;
  const st = String(job.status || "").toLowerCase();
  if (!TERMINAL_STATUSES.has(st)) return;
  const iconTag = st === "done" || st === "turn_cap" ? "✅" : st === "error" || st === "timeout" ? "❌" : "⏹";
  const title = `${iconTag} ${job.role || "worker"} (${job.backend || "pi"}) ${st.toUpperCase()}`;
  const preview = redactSecrets(String(job.answer || job.error || job.task_preview || job.job_id)).replace(/\s+/g, " ").slice(0, 140);
  const tokStr = job.tok_s ? ` · ${job.tok_s} tok/s` : "";
  const body = `${job.job_id}${tokStr}\n${preview}`;
  try {
    const n = new Notification({ title, body, silent: false });
    n.on("click", () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.focus();
      }
    });
    n.show();
  } catch {
    // ignore headless notification errors
  }
}

function pollMcpJobNotifications() {
  if (appConfig.mode !== "mcp") return;
  const data = readJsonSafe(MCP_JOBS_PATH);
  if (!data || !data.jobs) return;
  const entries = Object.values(data.jobs);
  if (!seededNotifyBaseline) {
    for (const j of entries) {
      knownJobStatuses.set(j.job_id, j.status);
    }
    seededNotifyBaseline = true;
    return;
  }
  for (const j of entries) {
    const prev = knownJobStatuses.get(j.job_id);
    knownJobStatuses.set(j.job_id, j.status);
    if (prev && !TERMINAL_STATUSES.has(prev) && TERMINAL_STATUSES.has(j.status)) {
      const tok = computeJobTokPerSec(j);
      emitJobNotification({ ...j, tok_s: tok });
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send("job-status", { jobId: j.job_id, status: j.status, tok_s: tok });
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Unified Tool Call Router (MCP Stdio OR Remote HTTP Fallback + Enrichment)
// ---------------------------------------------------------------------------
async function handleCallTool(name, args = {}) {
  if (appConfig.mode === "remote") {
    return handleRemoteToolFallback(name, args);
  }
  const res = await mcpClient.callTool(name, args);
  const sc = res?.structuredContent;

  if (name === "local_swarm_threads" && sc && Array.isArray(sc.threads)) {
    const [apiState, jobsSnap] = await Promise.all([
      getLiveApiStateCached(1800),
      Promise.resolve(readJsonSafe(MCP_JOBS_PATH)),
    ]);
    const jobsMap = jobsSnap?.jobs || {};
    const telMap = readLocalTelemetryTokMap();

    // Map agent tok/s from /api/state
    const stateTokByConv = new Map();
    const stateTokByCwd = new Map();
    const stateTokByTmux = new Map();
    for (const a of apiState?.agents || []) {
      const tk = Number(a.last_tokps || a.last_think_tokps || 0);
      if (tk > 0) {
        if (a.app_conv_id) stateTokByConv.set(String(a.app_conv_id), Math.max(stateTokByConv.get(String(a.app_conv_id)) || 0, tk));
        if (a.cwd) stateTokByCwd.set(String(a.cwd), Math.max(stateTokByCwd.get(String(a.cwd)) || 0, tk));
        if (a.tmux_session) stateTokByTmux.set(String(a.tmux_session), Math.max(stateTokByTmux.get(String(a.tmux_session)) || 0, tk));
      }
    }

    for (const t of sc.threads) {
      let tok = null;
      if (t.source === "mcp" && jobsMap[t.id]) {
        tok = computeJobTokPerSec(jobsMap[t.id]);
      }
      if (!tok && t.tmux_session && stateTokByTmux.has(t.tmux_session)) {
        tok = stateTokByTmux.get(t.tmux_session);
      }
      if (!tok && t.agy_lane_id && (stateTokByConv.has(t.agy_lane_id) || telMap.byConv.has(t.agy_lane_id))) {
        tok = stateTokByConv.get(t.agy_lane_id) || telMap.byConv.get(t.agy_lane_id);
      }
      if (!tok && t.cwd && (stateTokByCwd.has(t.cwd) || telMap.byCwd.has(t.cwd))) {
        tok = stateTokByCwd.get(t.cwd) || telMap.byCwd.get(t.cwd);
      }
      if (tok) t.tok_s = Number(Number(tok).toFixed(1));
    }

    for (const l of sc.agy_lanes || []) {
      const tk = stateTokByConv.get(l.id) || telMap.byConv.get(l.id) || null;
      if (tk) l.tok_s = Number(Number(tk).toFixed(1));
    }

    // Merge local handoffs (codex / grok / custom-api)
    const handoffs = reconcileHandoffJobs().map(handoffToThreadRow);
    if (handoffs.length > 0) {
      sc.threads = [...handoffs, ...sc.threads];
      sc.counts = { ...(sc.counts || {}), handoff: handoffs.length };
      sc.total = sc.threads.length;
    }
  } else if (name === "local_swarm_thread_detail" && args?.source === "handoff") {
    const detail = buildHandoffDetail(String(args.thread_id || ""));
    return {
      content: [{ type: "text", text: `Handoff detail ${args.thread_id}` }],
      structuredContent: detail,
      isError: !detail.ok,
    };
  } else if (name === "local_swarm_thread_detail" && sc && sc.ok) {
    const jobsSnap = readJsonSafe(MCP_JOBS_PATH);
    const jobsMap = jobsSnap?.jobs || {};
    if (sc.thread) {
      const j = jobsMap[sc.id];
      if (j) sc.thread.tok_s = computeJobTokPerSec(j);
    }
    if (Array.isArray(sc.local_workers)) {
      for (const w of sc.local_workers) {
        if (w.source === "mcp" && jobsMap[w.id]) {
          w.tok_s = computeJobTokPerSec(jobsMap[w.id]);
        }
      }
    }
  } else if (name === "local_subagent_cancel" && String(args?.job_id || "").startsWith("hoff-")) {
    const resCancel = cancelHandoffJob(String(args.job_id));
    return { content: [{ type: "text", text: `Cancelled ${args.job_id}` }], structuredContent: resCancel, isError: !resCancel.ok };
  }

  return res;
}

async function handleRemoteToolFallback(name, args = {}) {
  if (name === "local_swarm_threads") {
    const src = encodeURIComponent(String(args.source || "all"));
    const lim = encodeURIComponent(String(args.limit || 160));
    const r = await fetchRemoteApi(`/api/threads?source=${src}&limit=${lim}`);
    if (!r.ok || !r.data) {
      return { content: [{ type: "text", text: r.error || "Remote unavailable" }], structuredContent: { ok: false, error: r.error, threads: [] }, isError: true };
    }
    const threads = r.data.threads || [];
    const agyLanes = threads.filter((t) => t.source === "agy").map((a) => ({
      id: a.id,
      title: a.title,
      agent_label: a.agent_label || `Coordinator · ${a.title}`,
      model: a.model || "agy-app",
      status: a.status || "idle",
      turn_count: a.turn_count || 0,
      child_count: a.child_count || 0,
      active_child_count: a.active_child_count || 0,
      swarm_board_count: a.swarm_board_count || 0,
      swarm_last_ts: a.swarm_last_ts || null,
      agy_subagents_total: a.agy_subagents_total || 0,
      agy_subagents_active: a.agy_subagents_active || 0,
      agy_subagents: a.agy_subagents || [],
      mtime: a.mtime || 0,
      updated_utc: a.updated_utc || "",
    }));
    return {
      content: [{ type: "text", text: `${threads.length} remote threads` }],
      structuredContent: { ...r.data, agy_lanes: r.data.agy_lanes || agyLanes },
      isError: false,
    };
  }
  if (name === "local_swarm_thread_detail") {
    const src = encodeURIComponent(String(args.source || "mcp"));
    const tid = encodeURIComponent(String(args.thread_id || ""));
    const lim = encodeURIComponent(String(args.limit || 180));
    const r = await fetchRemoteApi(`/api/threads/${src}/${tid}?limit=${lim}`);
    return {
      content: [{ type: "text", text: r.ok ? "Remote thread detail" : (r.error || "Error") }],
      structuredContent: r.data || { ok: false, error: r.error, messages: [] },
      isError: !r.ok,
    };
  }
  if (name === "local_swarm_lanes_rollup") {
    const src = encodeURIComponent(String(args.source || "all"));
    const lim = encodeURIComponent(String(args.limit || 25));
    const r = await fetchRemoteApi(`/api/lanes-rollup?source=${src}&limit=${lim}`);
    return {
      content: [{ type: "text", text: r.ok ? "Remote lanes roll-up" : (r.error || "Error") }],
      structuredContent: r.data || { ok: false, lanes: [] },
      isError: !r.ok,
    };
  }
  if (name === "local_swarm_outputs") {
    const lane = encodeURIComponent(String(args.lane || "all"));
    const lim = encodeURIComponent(String(args.limit || 100));
    const r = await fetchRemoteApi(`/api/outputs?lane=${lane}&limit=${lim}`);
    return {
      content: [{ type: "text", text: r.ok ? "Remote outputs" : (r.error || "Error") }],
      structuredContent: r.data || { ok: false, outputs: [] },
      isError: !r.ok,
    };
  }
  if (name === "local_models") {
    const r = await fetchRemoteApi("/api/state");
    if (!r.ok || !r.data) {
      return { content: [{ type: "text", text: r.error || "Remote state unavailable" }], structuredContent: null, isError: true };
    }
    const rawEngines = r.data.engines || [];
    const engines = rawEngines.map((e) => {
      const ctxLen = e.context_len || 0;
      const ctxHuman = ctxLen >= 1000000 ? `${(ctxLen / 1048576).toFixed(0)}M` : ctxLen >= 1000 ? `${Math.round(ctxLen / 1024)}K` : "-";
      const kvTot = e.kv_gpu_tokens || 0;
      const kvHost = e.kv_host_tokens || 0;
      const kvSum = kvTot + kvHost;
      const kvHuman = kvSum >= 1000000 ? `${(kvSum / 1000000).toFixed(2)}M` : kvSum > 0 ? `${Math.round(kvSum / 1000)}K` : "";
      const kvPct = kvTot > 0 && e.kv_used_tokens != null ? (Number(e.kv_used_tokens) / kvTot) * 100 : null;
      const alias = e.id.includes("qwen4") ? (e.port === 8015 ? "qwen4-qw" : "qwen4") : e.id.includes("flashnext") ? "flash-next" : e.id.includes("cascade") ? "cascade" : e.id;
      return {
        id: e.id,
        alias,
        pi_provider: e.host?.toLowerCase() || "remote",
        tier: alias === "flash-next" ? "tier3" : alias === "qwen4" ? "tier2" : "tier1",
        role: e.name,
        node: e.host || "Local-Host",
        gpu: e.gpu || "-",
        display_endpoint: e.endpoint || "",
        base_url: "",
        optional: e.port === 8015 || e.id.includes("lfm3"),
        up: Boolean(e.up),
        status: e.up ? "UP" : "DOWN",
        models: e.models || [],
        primary_model: e.model || alias,
        engine: e.engine || "sglang",
        ctx_human: ctxHuman,
        probe_ms: e.latency_ms || 0,
        metrics: {
          gen_throughput_tok_s: e.decode_tokps,
          running_reqs: e.running_reqs,
          queued_reqs: e.queue_reqs,
          cache_hit_rate_pct: e.cache_hit_pct,
          kv_used_tokens: e.kv_used_tokens,
          kv_total_tokens: kvTot,
          kv_total_human: kvHuman,
          kv_usage_pct: kvPct,
          kv_memory_gb: e.kv_gpu_gb,
        },
      };
    });
    const upReq = engines.filter((x) => !x.optional && x.up).length;
    const totReq = engines.filter((x) => !x.optional).length;
    const aggTok = engines.reduce((acc, x) => acc + (Number(x.metrics.gen_throughput_tok_s) || 0), 0);
    const runReqs = engines.reduce((acc, x) => acc + (Number(x.metrics.running_reqs) || 0), 0);
    const qReqs = engines.reduce((acc, x) => acc + (Number(x.metrics.queued_reqs) || 0), 0);
    const snap = {
      timestamp_utc: r.data.updated_utc || new Date().toISOString(),
      probe_wall_ms: 0,
      summary: {
        up_required: upReq,
        total_required: totReq,
        up_total: engines.filter((x) => x.up).length,
        total_endpoints: engines.length,
        aggregate_gen_tok_s: aggTok,
        running_reqs: runReqs,
        queued_reqs: qReqs,
        active_pi_workers: (r.data.agents || []).length,
      },
      engines,
      active_pi_workers: (r.data.agents || []).map((a) => ({
        pid: a.pid,
        ppid: a.ppid,
        elapsed: a.uptime_human || "-",
        cpu_pct: a.cpu_pct || 0,
        rss_mb: Math.round((a.mem_pct || 0) * 50),
        mode: a.kind || "pi",
        provider: a.surface || "remote",
        model: a.upstream || "-",
        parent_badge: a.parent_badge || "-",
        cwd: a.cwd || "-",
        tok_s: a.last_tokps || a.last_think_tokps || null,
      })),
    };
    return { content: [{ type: "text", text: "Remote snapshot" }], structuredContent: snap, isError: false };
  }
  if (name === "local_subagent_status") {
    return { content: [{ type: "text", text: "Remote mode: read-only" }], structuredContent: { jobs: [] }, isError: false };
  }
  return {
    content: [{ type: "text", text: `Remote HTTP mode (${appConfig.remoteUrl}) is read-only for '${name}'. Switch to Local MCP Stdio mode on Local-Host to spawn/steer workers.` }],
    structuredContent: { ok: false, error: `Remote mode is read-only for ${name}` },
    isError: true,
  };
}

// ---------------------------------------------------------------------------
// Safe tmux Launcher
// ---------------------------------------------------------------------------
function openTmuxSession(sessionName) {
  const sess = String(sessionName || "").trim();
  if (!sess || !SAFE_ID_RE.test(sess)) {
    return { ok: false, error: "Invalid tmux session name" };
  }
  const attachCmd = `tmux attach -t ${sess}`;
  if (process.platform === "darwin") {
    try {
      const child = spawn("osascript", ["-e", `tell application "Terminal" to do script ${JSON.stringify(attachCmd)}`], {
        detached: true,
        stdio: "ignore",
      });
      child.unref();
      return { ok: true, launched: true, command: attachCmd };
    } catch {
      return { ok: true, launched: false, command: attachCmd };
    }
  }
  const candidates = [
    ["gnome-terminal", ["--", "tmux", "attach", "-t", sess]],
    ["kitty", ["tmux", "attach", "-t", sess]],
    ["alacritty", ["-e", "tmux", "attach", "-t", sess]],
    ["wezterm", ["start", "--", "tmux", "attach", "-t", sess]],
    ["konsole", ["-e", "tmux", "attach", "-t", sess]],
    ["x-terminal-emulator", ["-e", "tmux", "attach", "-t", sess]],
    ["xterm", ["-e", "tmux", "attach", "-t", sess]],
  ];
  if (process.env.DISPLAY || process.env.WAYLAND_DISPLAY) {
    for (const [bin, args] of candidates) {
      try {
        execFileSync("which", [bin], { stdio: "ignore" });
        const child = spawn(bin, args, { detached: true, stdio: "ignore" });
        child.unref();
        return { ok: true, launched: true, terminal: bin, command: attachCmd };
      } catch {
        // try next
      }
    }
  }
  return { ok: true, launched: false, command: attachCmd };
}

// ---------------------------------------------------------------------------
// Window & Lifecycle
// ---------------------------------------------------------------------------
function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1540,
    height: 960,
    minWidth: 1024,
    minHeight: 680,
    backgroundColor: "#0C0D10",
    title: "AGY Local LLMs — Swarm Command Deck",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://") || url.startsWith("http://")) {
      shell.openExternal(url).catch(() => {});
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith("file://")) {
      event.preventDefault();
    }
  });

  const consoleErrors = [];
  mainWindow.webContents.on("console-message", (_ev, level, message) => {
    if (level >= 3) consoleErrors.push(message);
  });

  mainWindow.loadFile(path.join(__dirname, "renderer", "dist", "index.html"));

  if (cliArgs.verifyPath || cliArgs.screenshotPath) {
    mainWindow.webContents.once("did-finish-load", () => {
      setTimeout(async () => {
        try {
          if (!mainWindow || mainWindow.isDestroyed()) return;
          if (cliArgs.verifyPath) {
            const report = await mainWindow.webContents.executeJavaScript(`(async () => {
              const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
              const cfg = await window.swarmDesktop.getConfig();
              const models = await window.swarmDesktop.callTool("local_models", { include_workers: true, timeout_s: 1.5 });
              const threads = await window.swarmDesktop.callTool("local_swarm_threads", { source: "all", limit: 30, include_tests: false });
              const apiState = await window.swarmDesktop.httpGet("/api/state");
              const secrets = await window.swarmDesktop.getSecretNames();

              // Test Split 2 & Deck 4 rendering
              document.querySelector('[data-set-layout="deck4"]')?.click();
              await sleep(120);
              const deck4Count = document.querySelectorAll(".deck-pane").length;

              document.querySelector('[data-set-layout="split2"]')?.click();
              await sleep(120);
              const split2Count = document.querySelectorAll(".deck-pane").length;

              // Test Command Palette
              document.getElementById("btn-open-palette")?.click();
              await sleep(100);
              const paletteVisible = Boolean(document.querySelector(".palette-card"));
              const paletteItemsCount = document.querySelectorAll(".palette-item").length;
              document.getElementById("palette-backdrop")?.click();
              await sleep(100);

              // Test 100ms stream-delta push on a temporary test log file
              let streamDeltaReceived = null;
              const unsubStream = window.swarmDesktop.onStreamDelta((d) => {
                if (d && d.jobId === "verify-stream-test") streamDeltaReceived = d;
              });
              await window.swarmDesktop.subscribeStream("verify-stream-test");
              await sleep(250);
              await window.swarmDesktop.unsubscribeStream("verify-stream-test");
              unsubStream();

              // Select first AGY thread for nice screenshot in Split 2 mode
              const firstAgy = document.querySelector(".tree-agy-main-btn");
              if (firstAgy) firstAgy.click();
              await sleep(800);

              return {
                ok: true,
                cfg,
                enginesCount: models?.structuredContent?.engines?.length || 0,
                threadsCount: threads?.structuredContent?.threads?.length || 0,
                agyLanesCount: threads?.structuredContent?.agy_lanes?.length || 0,
                apiStateOk: Boolean(apiState?.ok && apiState?.data?.engines),
                secretNamesCount: (secrets?.externalSecrets?.length || 0) + (secrets?.envVars?.length || 0),
                deck4Count,
                split2Count,
                paletteVisible,
                paletteItemsCount,
                streamDeltaReceived,
                fleetBarText: document.getElementById("fleet-bar-slot")?.innerText?.replace(/\\s+/g, " ")?.slice(0, 180) || "",
                sidebarAgyNodes: document.querySelectorAll(".tree-agy-node").length,
              };
            })()`, true);
            report.consoleErrors = consoleErrors;
            fs.mkdirSync(path.dirname(cliArgs.verifyPath), { recursive: true });
            fs.writeFileSync(cliArgs.verifyPath, JSON.stringify(report, null, 2) + "\n", "utf8");
          }
          if (cliArgs.screenshotPath) {
            const img = await mainWindow.webContents.capturePage();
            const outDir = path.dirname(cliArgs.screenshotPath);
            fs.mkdirSync(outDir, { recursive: true });
            fs.writeFileSync(cliArgs.screenshotPath, img.toPNG());
            console.log(`SCREENSHOT_SAVED:${cliArgs.screenshotPath}:${img.getSize().width}x${img.getSize().height}`);
          }
        } catch (err) {
          console.error("VERIFY_ERR:", err);
          process.exitCode = 1;
        } finally {
          app.quit();
        }
      }, cliArgs.screenshotDelayMs);
    });
  }
}

// ---------------------------------------------------------------------------
// IPC Registration
// ---------------------------------------------------------------------------
function registerIpc() {
  ipcMain.handle("app:get-config", () => ({
    mode: appConfig.mode,
    remoteUrl: appConfig.remoteUrl,
    topologyPreset: appConfig.topologyPreset,
    mcpBinAvailable: mcpBinaryExists,
    mcpConnected: mcpClient.isRunning(),
    platform: process.platform,
    stateDir: APP_STATE_DIR,
    homeDir: HOME,
  }));

  ipcMain.handle("app:set-connection-mode", async (_ev, mode, remoteUrl) => {
    const nextMode = mode === "remote" ? "remote" : "mcp";
    if (nextMode === "mcp" && !mcpBinaryExists) {
      return { ok: false, error: `Local MCP binary not found on ${process.platform}: ${MCP_BIN}`, mode: appConfig.mode, remoteUrl: appConfig.remoteUrl };
    }
    appConfig.mode = nextMode;
    if (remoteUrl) appConfig.remoteUrl = normalizeRemoteUrl(remoteUrl);
    saveConfig(appConfig);
    if (nextMode === "mcp") {
      try {
        await mcpClient.ensureStarted();
      } catch (err) {
        return { ok: false, error: err.message, mode: appConfig.mode, remoteUrl: appConfig.remoteUrl };
      }
    }
    return { ok: true, mode: appConfig.mode, remoteUrl: appConfig.remoteUrl, mcpConnected: mcpClient.isRunning() };
  });

  ipcMain.handle("app:set-preset", (_ev, preset) => {
    appConfig.topologyPreset = String(preset || "cooperative");
    saveConfig(appConfig);
    return { ok: true, topologyPreset: appConfig.topologyPreset };
  });

  ipcMain.handle("mcp:call-tool", async (_ev, name, args) => {
    try {
      return await handleCallTool(String(name || ""), args || {});
    } catch (err) {
      return {
        content: [{ type: "text", text: `Error: ${err.message || String(err)}` }],
        structuredContent: { ok: false, error: err.message || String(err) },
        isError: true,
      };
    }
  });

  ipcMain.handle("http:get", async (_ev, reqPath) => fetchRemoteApi(reqPath));
  ipcMain.handle("stream:subscribe", (_ev, jobId) => logWatcher.subscribe(String(jobId || "")));
  ipcMain.handle("stream:unsubscribe", (_ev, jobId) => logWatcher.unsubscribe(String(jobId || "")));

  ipcMain.handle("handoff:run", async (_ev, req) => runExternalHandoff(req));
  ipcMain.handle("handoff:list", () => ({ ok: true, jobs: reconcileHandoffJobs().map(handoffToThreadRow) }));
  ipcMain.handle("handoff:cancel", (_ev, jobId) => cancelHandoffJob(String(jobId || "")));
  ipcMain.handle("handoff:secret-names", () => getSecretNamesSafe());

  ipcMain.handle("tmux:open", (_ev, sessName) => openTmuxSession(sessName));

  ipcMain.handle("app:notify", (_ev, title, body) => {
    if (Notification.isSupported()) {
      try {
        new Notification({ title: String(title || "AGY Local LLMs"), body: redactSecrets(String(body || "")) }).show();
        return { ok: true };
      } catch (err) {
        return { ok: false, error: err.message };
      }
    }
    return { ok: false, error: "Notifications unsupported" };
  });

  ipcMain.handle("app:open-external", (_ev, url) => {
    const s = String(url || "").trim();
    if (s.startsWith("https://") || s.startsWith("http://")) {
      return shell.openExternal(s).then(() => ({ ok: true })).catch((e) => ({ ok: false, error: e.message }));
    }
    return { ok: false, error: "Only http/https URLs are allowed" };
  });
}

app.whenReady().then(() => {
  ensureAppDirs();
  registerIpc();
  if (appConfig.mode === "mcp" && mcpBinaryExists) {
    mcpClient.ensureStarted().catch(() => {});
  }
  notifyTimer = setInterval(pollMcpJobNotifications, 2500);
  createMainWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createMainWindow();
  });
});

app.on("before-quit", () => {
  isQuitting = true;
  if (notifyTimer) {
    clearInterval(notifyTimer);
    notifyTimer = null;
  }
  logWatcher.shutdown();
  mcpClient.shutdown();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
