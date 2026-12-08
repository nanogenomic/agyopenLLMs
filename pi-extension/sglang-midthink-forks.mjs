import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

export const SUPPORTED_FORK_TYPES = new Set([
  "python",
  "sympy",
  "bash",
  "lean4",
  "verify",
  "subagent",
  "fanout",
]);

const DESTRUCTIVE_BASH_RE = new RegExp(
  [
    String.raw`\brm\b`,
    String.raw`\bmv\b`,
    String.raw`\bcp\b`,
    String.raw`\bchmod\b`,
    String.raw`\bchown\b`,
    String.raw`\bchgrp\b`,
    String.raw`\bkill(?:all)?\b`,
    String.raw`\bpkill\b`,
    String.raw`\bsudo\b`,
    String.raw`\bsu\b`,
    String.raw`\bdd\b`,
    String.raw`\bmkfs\b`,
    String.raw`\bmount\b`,
    String.raw`\bumount\b`,
    String.raw`\breboot\b`,
    String.raw`\bshutdown\b`,
    String.raw`\bsystemctl\b`,
    String.raw`\btee\b`,
    String.raw`\btruncat(?:e)?\b`,
    String.raw`\bgit\s+(?:push|reset|clean|rebase|merge|cherry-pick|am|commit|tag\s+-d|branch\s+-[dD]|checkout\s+--)`,
    String.raw`(?:^|[;&|]\s*)(?:sh|bash|zsh|dash)\b`,
    String.raw`\|\s*(?:sh|bash|zsh|dash|tee)\b`,
    String.raw`(?:^|[^0-9])>{1,2}`,
    String.raw`\bcurl\b[^|;\n]*\s(?:-X|--request)\s+(?!GET\b|HEAD\b)`,
    String.raw`\bcurl\b[^|;\n]*\s(?:-d|--data|-F|--form|-T|--upload-file)\b`,
    String.raw`\bwget\b[^|;\n]*\s(?:-O|--output-document|--post-data)\b`,
  ].join("|"),
  "i",
);

const SAFE_READONLY_START_RE =
  /^\s*(?:python3?|node|pytest|bun|rg|grep|egrep|fgrep|ls|cat|head|tail|wc|sort|uniq|cut|awk|sed\s+-n|find|stat|file|pwd|which|env|echo|printf|jq|yq|git\s+(?:status|diff|log|show|rev-parse|branch|ls-files)|curl\s+-s)/i;

export function isSafeReadOnlyBash(cmd) {
  const s = String(cmd || "").trim();
  if (!s || s.length > 4000) return false;
  if (/[\x00]/.test(s)) return false;
  if (DESTRUCTIVE_BASH_RE.test(s)) return false;
  if (/\$\(|`/.test(s)) return false;
  const segments = s.split(/(?:\s*(?:&&|\|\||;)\s*|\n+)/).map((x) => x.trim()).filter(Boolean);
  if (segments.length === 0) return false;
  for (const seg of segments) {
    if (!SAFE_READONLY_START_RE.test(seg)) return false;
  }
  return true;
}

function parseAttrString(attrRaw) {
  const attrs = {};
  const re = /([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g;
  let m;
  while ((m = re.exec(attrRaw)) !== null) {
    attrs[m[1].toLowerCase()] = m[2] ?? m[3] ?? m[4] ?? "";
  }
  return attrs;
}

export class MidThinkForkParser {
  constructor(opts = {}) {
    this.maxForks = Math.max(1, Number(opts.maxForks ?? 4));
    this.maxBodyChars = Math.max(256, Number(opts.maxBodyChars ?? 12000));
    this.reset();
  }

  reset() {
    this.buffer = "";
    this.emittedCount = 0;
  }

  feed(delta) {
    if (typeof delta !== "string" || !delta) return [];
    if (this.emittedCount >= this.maxForks) return [];
    this.buffer += delta;

    const openIdxCheck = this.buffer.indexOf("<fork");
    if (openIdxCheck === -1) {
      if (this.buffer.length > 16) {
        this.buffer = this.buffer.slice(-16);
      }
      return [];
    }
    if (openIdxCheck > 0) {
      this.buffer = this.buffer.slice(openIdxCheck);
    }

    const directives = [];
    while (this.emittedCount < this.maxForks) {
      const startMatch = /^<fork\b([^>]*)>/i.exec(this.buffer);
      if (!startMatch) {
        const nextIdx = this.buffer.indexOf("<fork", 5);
        if (nextIdx !== -1 && this.buffer.indexOf(">") === -1) {
          this.buffer = this.buffer.slice(nextIdx);
          continue;
        }
        if (this.buffer.length > this.maxBodyChars + 512 && !this.buffer.includes("</fork>")) {
          this.buffer = this.buffer.slice(-256);
        }
        break;
      }

      const openTagEnd = startMatch[0].length;
      const closeIdx = this.buffer.indexOf("</fork>", openTagEnd);
      if (closeIdx === -1) {
        if (this.buffer.length - openTagEnd > this.maxBodyChars) {
          this.buffer = this.buffer.slice(openTagEnd);
          const nxt = this.buffer.indexOf("<fork");
          this.buffer = nxt === -1 ? "" : this.buffer.slice(nxt);
        }
        break;
      }

      const attrs = parseAttrString(startMatch[1] || "");
      const body = this.buffer.slice(openTagEnd, closeIdx).trim();
      this.buffer = this.buffer.slice(closeIdx + "</fork>".length);

      const nextOpen = this.buffer.indexOf("<fork");
      this.buffer = nextOpen === -1 ? "" : this.buffer.slice(nextOpen);

      const forkType = String(attrs.type || "python").trim().toLowerCase();
      if (!SUPPORTED_FORK_TYPES.has(forkType) || !body) continue;

      this.emittedCount += 1;
      const rawTimeout = Number(attrs.timeout);
      const timeoutMs = Number.isFinite(rawTimeout) && rawTimeout > 0
        ? Math.min(30_000, Math.max(1000, rawTimeout <= 120 ? rawTimeout * 1000 : rawTimeout))
        : 15_000;
      const id = String(attrs.id || `fork_${this.emittedCount}`).trim() || `fork_${this.emittedCount}`;
      directives.push({ id, type: forkType, body, timeoutMs, attrs });
    }
    return directives;
  }
}

function truncateText(s, maxChars = 2400) {
  const txt = String(s || "");
  if (txt.length <= maxChars) return txt;
  return `${txt.slice(0, maxChars)}\n... [truncated ${txt.length - maxChars} chars]`;
}

function resolveCtlBinary() {
  const candidates = [
    process.env.OPENSWARM_CTL_BIN,
    process.env.LOCAL_SUBAGENT_CTL_BIN,
    "local-subagent-ctl",
  ].filter(Boolean);
  for (const c of candidates) {
    if (!c.includes("/") || existsSync(c)) return c;
  }
  return "local-subagent-ctl";
}

function resolveAxleBinary() {
  const candidates = [process.env.AXLE_BIN, "axle"].filter(Boolean);
  for (const c of candidates) {
    if (!c.includes("/") || existsSync(c)) return c;
  }
  return null;
}

async function runExec(bin, args, { input = undefined, cwd = process.cwd(), timeoutMs = 15000 } = {}) {
  const t0 = Date.now();
  return new Promise((resolve) => {
    const child = execFile(
      bin,
      args,
      {
        cwd,
        timeout: timeoutMs,
        maxBuffer: 2 * 1024 * 1024,
        env: { ...process.env, PYTHONUNBUFFERED: "1" },
      },
      (error, stdout, stderr) => {
        const ms = Date.now() - t0;
        if (error) {
          resolve({
            ok: false,
            exitCode: typeof error.code === "number" ? error.code : 1,
            timedOut: Boolean(error.killed || error.signal === "SIGTERM"),
            stdout: truncateText(stdout),
            stderr: truncateText(stderr || error.message),
            ms,
          });
        } else {
          resolve({
            ok: true,
            exitCode: 0,
            timedOut: false,
            stdout: truncateText(stdout),
            stderr: truncateText(stderr),
            ms,
          });
        }
      },
    );
    if (input !== undefined && child.stdin) {
      child.stdin.write(input);
      child.stdin.end();
    }
  });
}

export async function executeInlineFork(directive, opts = {}) {
  const t0 = Date.now();
  const id = String(directive?.id || "fork");
  const type = String(directive?.type || "python").toLowerCase();
  const body = String(directive?.body || "");
  const cwd = opts.cwd || process.cwd();
  const timeoutMs = Math.min(30_000, Math.max(1000, Number(directive?.timeoutMs ?? opts.timeoutMs ?? 15_000)));

  if (!SUPPORTED_FORK_TYPES.has(type)) {
    return { id, type, ok: false, blocked: true, error: `Unsupported fork type: ${type}`, ms: Date.now() - t0 };
  }

  if (type === "python" || type === "sympy") {
    const pyBin = process.env.OPENSWARM_PYTHON_BIN || "python3";
    const script = type === "sympy" && !/\bimport\s+sympy\b/.test(body) ? `import sympy as sp\n${body}` : body;
    const res = await runExec(pyBin, ["-I", "-"], { input: script, cwd, timeoutMs });
    return { id, type, ...res };
  }

  if (type === "bash" || type === "verify") {
    if (!isSafeReadOnlyBash(body)) {
      return {
        id,
        type,
        ok: false,
        blocked: true,
        error: "Blocked unsafe or mutating shell command inside mid-<think> fork",
        ms: Date.now() - t0,
      };
    }
    const res = await runExec("/bin/bash", ["-lc", body], { cwd, timeoutMs });
    return { id, type, ...res };
  }

  if (type === "lean4") {
    const axleBin = resolveAxleBinary();
    if (!axleBin) {
      return { id, type, ok: false, error: "axle CLI not found for lean4 fork", ms: Date.now() - t0 };
    }
    const res = await runExec(axleBin, ["check", "-"], { input: body, cwd, timeoutMs });
    return { id, type, ...res };
  }

  if (type === "subagent" || type === "fanout") {
    const ctlBin = resolveCtlBinary();
    const args = [
      "spawn",
      "--role",
      String(directive?.attrs?.role || "explorer"),
      "--model",
      String(directive?.attrs?.model || "qwen4"),
      "--timeout",
      String(Math.max(10, Math.round(timeoutMs / 1000))),
      "--wait",
      "--prompt",
      body,
    ];
    const res = await runExec(ctlBin, args, { cwd, timeoutMs: Math.min(28_000, timeoutMs + 3000) });
    return { id, type, ...res };
  }

  return { id, type, ok: false, error: `Unhandled fork type: ${type}`, ms: Date.now() - t0 };
}

function escapeXmlAttr(v) {
  return String(v ?? "").replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function formatForkResultsBlock(results) {
  const list = Array.isArray(results) ? results : [];
  if (list.length === 0) return "";
  const lines = [`<fork_results count="${list.length}">`];
  for (const r of list) {
    const id = escapeXmlAttr(r?.id || "fork");
    const type = escapeXmlAttr(r?.type || "unknown");
    const ok = Boolean(r?.ok);
    const ms = Number.isFinite(Number(r?.ms)) ? Math.round(Number(r.ms)) : 0;
    const parts = [];
    if (r?.error) parts.push(`error: ${String(r.error).trim()}`);
    if (r?.stdout) parts.push(String(r.stdout).trimEnd());
    if (r?.stderr && !r?.stdout) parts.push(`stderr: ${String(r.stderr).trimEnd()}`);
    const body = truncateText(parts.join("\n") || (ok ? "(no output)" : "(failed)"), 2600);
    lines.push(`<fork_result id="${id}" type="${type}" ok="${ok}" ms="${ms}">`);
    lines.push(body);
    lines.push(`</fork_result>`);
  }
  lines.push(`</fork_results>`);
  lines.push(
    "Use the verified <fork_results> above directly to continue your reasoning or issue the next grounded tool call/answer.",
  );
  return lines.join("\n");
}
