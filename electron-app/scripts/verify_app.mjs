#!/usr/bin/env node
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const APP_DIR = path.resolve(__dirname, "..");
const DIST_HTML = path.join(APP_DIR, "renderer", "dist", "index.html");
const DIST_JS = path.join(APP_DIR, "renderer", "dist", "app.js");
const DIST_CSS = path.join(APP_DIR, "renderer", "dist", "styles.css");
const LAUNCHER = process.env.SWARM_APP_BIN || "npx electron .";

const VERIFY_OUT_DIR = process.env.VERIFY_OUT_DIR || "./tmp_verify";
const SCREENSHOT_PATH = path.join(VERIFY_OUT_DIR, "electron_boot.png");
const REPORT_PATH = path.join(VERIFY_OUT_DIR, "verify_report.json");
const REMOTE_REPORT_PATH = path.join(VERIFY_OUT_DIR, "verify_remote_report.json");
const STREAM_TEST_LOG = process.env.STREAM_TEST_LOG || `${process.env.HOME}/.local/state/local-llm-swarm-mcp/logs/verify-stream-test.log`;

console.log("[1/5] Checking syntax & build artifacts...");
execFileSync(process.execPath, ["--check", path.join(APP_DIR, "main.js")], { stdio: "inherit" });
execFileSync(process.execPath, ["--check", path.join(APP_DIR, "preload.js")], { stdio: "inherit" });
execFileSync("bash", ["-n", LAUNCHER], { stdio: "inherit" });

assert.ok(fs.existsSync(DIST_HTML), "Missing renderer/dist/index.html");
assert.ok(fs.existsSync(DIST_JS), "Missing renderer/dist/app.js");
assert.ok(fs.existsSync(DIST_CSS), "Missing renderer/dist/styles.css");

const html = fs.readFileSync(DIST_HTML, "utf8");
assert.match(html, /Content-Security-Policy/, "Missing CSP meta tag");
assert.doesNotMatch(html, /https?:\/\//i, "CSP violation: http(s) URL found in index.html");
assert.match(html, /script-src 'self'/, "Expected strict script-src 'self'");
assert.match(html, /connect-src 'none'/, "Expected strict connect-src 'none'");

console.log("[2/5] Checking main.js security flags...");
const mainSrc = fs.readFileSync(path.join(APP_DIR, "main.js"), "utf8");
assert.match(mainSrc, /contextIsolation:\s*true/);
assert.match(mainSrc, /nodeIntegration:\s*false/);
assert.match(mainSrc, /sandbox:\s*true/);

console.log("[3/6] Running headless Electron Xvfb boot (MCP Stdio + 100ms Stream + Split Deck + Command Palette)...");
fs.mkdirSync(VERIFY_OUT_DIR, { recursive: true });
if (fs.existsSync(SCREENSHOT_PATH)) fs.unlinkSync(SCREENSHOT_PATH);
if (fs.existsSync(REPORT_PATH)) fs.unlinkSync(REPORT_PATH);
if (fs.existsSync(REMOTE_REPORT_PATH)) fs.unlinkSync(REMOTE_REPORT_PATH);

fs.mkdirSync(path.dirname(STREAM_TEST_LOG), { recursive: true });
fs.writeFileSync(
  STREAM_TEST_LOG,
  [
    JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "thinking_delta", delta: "Checking 100ms stream..." } }),
    JSON.stringify({ type: "tool_execution_start", toolName: "read", args: { path: "main.js" } }),
    JSON.stringify({ type: "message_update", assistantMessageEvent: { type: "text_delta", delta: "STREAM_DELTA_OK" }, usage: { output: 42 } }),
  ].join("\n") + "\n",
  "utf8"
);

let out = "";
try {
  out = execFileSync(
    "xvfb-run",
    [
      "-a",
      "-s",
      "-screen 0 1600x1000x24",
      LAUNCHER,
      "--no-sandbox",
      "--disable-gpu",
      `--verify=${REPORT_PATH}`,
      `--screenshot=${SCREENSHOT_PATH}`,
      "--screenshot-delay=3000",
    ],
    { encoding: "utf8", timeout: 45000, env: { ...process.env, LOCAL_SWARM_NO_SANDBOX: "1" } }
  );
  console.log(out.trim());
} finally {
  if (fs.existsSync(STREAM_TEST_LOG)) fs.unlinkSync(STREAM_TEST_LOG);
}

console.log("[4/6] Validating live Electron IPC, 100ms stream-delta & DOM verification report...");
assert.ok(fs.existsSync(REPORT_PATH), "Missing verify_report.json from headless Electron run");
const report = JSON.parse(fs.readFileSync(REPORT_PATH, "utf8"));
console.log("Report summary:", JSON.stringify(report, null, 2));

assert.equal(report.ok, true, "Report ok should be true");
assert.equal(report.cfg.mode, "mcp", "Default mode on Alpha should be mcp");
assert.equal(report.cfg.mcpConnected, true, "MCP stdio client must connect cleanly");
assert.ok(report.enginesCount >= 4, `Expected >=4 engines from local_models, got ${report.enginesCount}`);
assert.ok(report.threadsCount >= 1, `Expected >=1 threads from local_swarm_threads, got ${report.threadsCount}`);
assert.ok(report.agyLanesCount >= 1, `Expected >=1 AGY lanes, got ${report.agyLanesCount}`);
assert.equal(report.apiStateOk, true, "httpGet('/api/state') should succeed");
assert.ok(report.secretNamesCount >= 1, "Expected safe secret name entries");
assert.equal(report.deck4Count, 4, "Deck 4 layout must render 4 panes");
assert.equal(report.split2Count, 2, "Split 2 layout must render 2 panes");
assert.equal(report.paletteVisible, true, "Command Palette must open on click/Ctrl+K");
assert.ok(report.paletteItemsCount >= 5, "Command Palette must list actions & lanes");
assert.equal(report.streamDeltaReceived?.text, "STREAM_DELTA_OK", "100ms stream-delta must push parsed text");
assert.equal(report.streamDeltaReceived?.active_tool, "read", "100ms stream-delta must push active_tool");
assert.equal(report.consoleErrors.length, 0, `Expected 0 console/CSP errors, got: ${JSON.stringify(report.consoleErrors)}`);

console.log("[5/6] Verifying Remote HTTP / SSH-Tunnel mode (--remote http://127.0.0.1:8791)...");
execFileSync(
  "xvfb-run",
  [
    "-a",
    "-s",
    "-screen 0 1440x900x24",
    LAUNCHER,
    "--no-sandbox",
    "--disable-gpu",
    "--remote",
    "http://127.0.0.1:8791",
    `--verify=${REMOTE_REPORT_PATH}`,
    "--screenshot-delay=2200",
  ],
  { encoding: "utf8", timeout: 45000, env: { ...process.env, LOCAL_SWARM_NO_SANDBOX: "1" } }
);
const remoteReport = JSON.parse(fs.readFileSync(REMOTE_REPORT_PATH, "utf8"));
assert.equal(remoteReport.cfg.mode, "remote", "Remote CLI flag must select remote mode");
assert.ok(remoteReport.threadsCount >= 1, "Remote mode must fetch threads from :8791");
assert.ok(remoteReport.enginesCount >= 4, "Remote mode must map engines from /api/state");
assert.equal(remoteReport.consoleErrors.length, 0, "Remote mode must have 0 console/CSP errors");

console.log("[6/6] Validating captured PNG screenshot...");
assert.ok(fs.existsSync(SCREENSHOT_PATH), "Screenshot file missing");
const pngStat = fs.statSync(SCREENSHOT_PATH);
assert.ok(pngStat.size > 10240, `Screenshot too small (${pngStat.size} bytes <= 10KB)`);
const pngHdr = fs.readFileSync(SCREENSHOT_PATH).subarray(0, 8);
assert.equal(pngHdr.toString("hex"), "89504e470d0a1a0a", "Screenshot is not a valid PNG");

console.log(`ALL CHECKS PASSED! Screenshot: ${SCREENSHOT_PATH} (${pngStat.size} bytes)`);
