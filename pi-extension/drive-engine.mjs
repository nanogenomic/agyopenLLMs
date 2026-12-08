// Copyright © 2026 OpenSWARM Contributors. MIT / Apache-2.0.
//
// Shared Verified Auto-Continue Drive Engine + Standing Goals & Mode HUD formatters
// for both `pi` (agent_before_settle) and `omp` (session_stop). Pure ESM (Node + Bun).

import { execFile } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

export const DRIVE_STATE_DIR = path.join(os.homedir(), '.local', 'state', 'agent-drive');
export const LEASES_FILE = path.join(DRIVE_STATE_DIR, 'leases.json');
export const MODE_FILE = path.join(os.homedir(), '.pi', 'agent', 'state', 'goal', 'mode.json');
export const DYNAMIC_GOAL_STORE = path.join(os.homedir(), '.codex', 'state', 'dynamic-goal', 'state.json');

export const DRIVE_MODES = new Set(['strict', 'verify', 'off']);
export const REASONING_MODES = new Set([
  'cooperative_dual',
  'midthink',
  'hyperthink',
  'qwen4_primary',
  'multi_card_spread',
]);
export const DEFAULT_LEASE_TTL_MS = 24 * 3600 * 1000;

const TRIVIAL_RE = /^\s*(true|:|exit(\s+0)?|echo\b.*|printf\b.*|test\s+1(\s*-eq\s*1)?|\[\s*1\s*\]|\/bin\/true)\s*;?\s*$/i;

export function isTrivialCheck(cmd) {
  if (typeof cmd !== 'string' || !cmd.trim()) return true;
  return cmd.split(/&&|;|\n/).map((s) => s.trim()).filter(Boolean).every((part) => TRIVIAL_RE.test(part));
}

export function runCheck(command, { cwd, timeoutMs = 600_000 } = {}) {
  return new Promise((resolve) => {
    const t0 = Date.now();
    execFile('bash', ['-c', command], { cwd, timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024, encoding: 'utf-8' },
      (error, stdout, stderr) => {
        const code = error ? (typeof error.code === 'number' ? error.code : 1) : 0;
        const out = `${stdout ?? ''}${stderr ?? ''}`.trim();
        resolve({ code, timedOut: Boolean(error && error.killed), seconds: Math.round((Date.now() - t0) / 1000), tail: out.slice(-1200) });
      });
  });
}

export function evidenceText(command, result) {
  return `done-check \`${command}\` exit=${result.code}${result.timedOut ? ' (timed out)' : ''} in ${result.seconds}s` +
    (result.tail ? `; output tail:\n${result.tail}` : '; no output');
}

export function liveAnchorSection({ goal, scope, check, runnerStatus }) {
  if (!goal || !goal.objective) return '';
  const status = String(goal.status || 'active');
  const objShort = String(goal.objective).replace(/\s+/g, ' ').slice(0, 220);
  const checkCmd = check?.command ? String(check.command).replace(/\s+/g, ' ').slice(0, 220) : '(none set)';
  return [
    `<live_anchor scope="${scope || goal.scope || '?'}" status="${status}" continuation="${runnerStatus || 'idle'}">`,
    `North-Star Goal: ${objShort}`,
    `Done-Check: ${checkCmd}`,
    'Invariant: NEVER stop on partial completion; complete ONLY after verification passes end-to-end.',
    '</live_anchor>',
  ].join('\n');
}

function readJsonSafe(filePath, fallback) {
  try {
    const data = JSON.parse(fs.readFileSync(filePath, 'utf-8'));
    return data && typeof data === 'object' ? data : fallback;
  } catch {
    return fallback;
  }
}

function writeJsonAtomic(filePath, data) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmp = `${filePath}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + '\n', { mode: 0o600 });
  fs.renameSync(tmp, filePath);
}

export function normalizeDriveMode(mode, fallback = 'verify') {
  const m = String(mode || '').trim().toLowerCase();
  return DRIVE_MODES.has(m) ? m : fallback;
}

export function normalizeReasoningMode(mode, fallback = 'cooperative_dual') {
  const m = String(mode || '').trim().toLowerCase().replace(/-/g, '_');
  if (m === 'interleaved') return 'midthink';
  return REASONING_MODES.has(m) ? m : fallback;
}

export function pidAlive(pid) {
  const n = Number(pid);
  if (!Number.isInteger(n) || n <= 0) return false;
  try {
    process.kill(n, 0);
    return true;
  } catch (err) {
    return Boolean(err && err.code === 'EPERM');
  }
}

export function readLeases(file = LEASES_FILE) {
  return readJsonSafe(file, {});
}

export function getLease(scope, file = LEASES_FILE) {
  if (!scope) return null;
  const entry = readLeases(file)[scope];
  return entry && typeof entry === 'object' ? entry : null;
}

export function upsertLease(scope, patch, file = LEASES_FILE) {
  if (!scope) return null;
  const all = readLeases(file);
  const nowIso = new Date().toISOString();
  const prev = all[scope] && typeof all[scope] === 'object' ? all[scope] : {};
  const next = { scope, created_at: prev.created_at || nowIso, ...prev, ...patch, updated_at: nowIso };
  all[scope] = next;
  writeJsonAtomic(file, all);
  return next;
}

export function deleteLease(scope, file = LEASES_FILE) {
  if (!scope) return;
  const all = readLeases(file);
  if (!(scope in all)) return;
  delete all[scope];
  writeJsonAtomic(file, all);
}

export function readModePrefs(file = MODE_FILE) {
  const raw = readJsonSafe(file, {});
  return {
    driveMode: normalizeDriveMode(raw.driveMode, 'verify'),
    reasoningMode: normalizeReasoningMode(raw.reasoningMode, 'cooperative_dual'),
    updatedAt: raw.updatedAt || null,
  };
}

export function writeModePrefs(patch, file = MODE_FILE) {
  const cur = readModePrefs(file);
  const next = {
    driveMode: normalizeDriveMode(patch?.driveMode, cur.driveMode),
    reasoningMode: normalizeReasoningMode(patch?.reasoningMode, cur.reasoningMode),
    updatedAt: new Date().toISOString(),
  };
  writeJsonAtomic(file, next);
  return next;
}

export function isLocalZeroCostModel(providerOrId) {
  const s = String(providerOrId || '').trim();
  if (!s) return false;
  return /(?:^|[/:@_-])(zeta-gpu1|zeta-gpu2|qwen4|flash-next|lfm3|router|cascade|openswarm|hybrid|hybrid-auto|hybrid-fast|hybrid-deep|subq|local|localhost|127\.0\.0\.1)(?:$|[/:@_-])/i.test(s);
}

function samePath(a, b) {
  if (!a || !b) return false;
  return path.resolve(String(a)) === path.resolve(String(b));
}

export function findResumableLease({
  cwd,
  sessionId = '',
  harness = '',
  now = Date.now(),
  file = LEASES_FILE,
  goalStoreFile = DYNAMIC_GOAL_STORE,
} = {}) {
  const all = readLeases(file);
  const store = readJsonSafe(goalStoreFile, { scopes: {} });
  const scopesMap = store && typeof store.scopes === 'object' ? store.scopes : {};
  const candidates = [];

  for (const [scope, lease] of Object.entries(all)) {
    if (!lease || typeof lease !== 'object') continue;
    if (normalizeDriveMode(lease.mode, 'off') !== 'strict') continue;
    if (lease.auto_resume === false) continue;

    const ttlMs = Number(lease.ttl_ms) > 0 ? Number(lease.ttl_ms) : DEFAULT_LEASE_TTL_MS;
    const updatedMs = Date.parse(String(lease.updated_at || lease.created_at || '')) || 0;
    if (!updatedMs || now - updatedMs > ttlMs) continue;
    if (harness && lease.harness && lease.harness !== harness) continue;

    const ownerPid = Number(lease.owner_pid);
    const samePid = ownerPid === process.pid;
    const sameSid = Boolean(sessionId && lease.session_id && lease.session_id === sessionId);
    const ownerDead = !ownerPid || !pidAlive(ownerPid);
    if (!samePid && !sameSid && !ownerDead) continue;

    const rec = scopesMap[scope];
    if (rec && rec.status && rec.status !== 'active' && rec.status !== 'blocked') continue;

    const cwdMatch = cwd && lease.cwd && samePath(cwd, lease.cwd);
    if (!sameSid && !cwdMatch) continue;

    const score = (sameSid ? 4 : 0) + (cwdMatch ? 2 : 0) + (rec?.status === 'active' ? 1 : 0);
    candidates.push({ scope, lease, goal: rec || null, score, updatedMs });
  }

  candidates.sort((a, b) => b.score - a.score || b.updatedMs - a.updatedMs);
  return candidates[0] || null;
}

export function summarizeStandingGoals({ cwd = '', activeScope = '', storeFile = DYNAMIC_GOAL_STORE } = {}) {
  const store = readJsonSafe(storeFile, { scopes: {} });
  const scopes = store && typeof store.scopes === 'object' ? store.scopes : {};
  const rows = [];
  for (const [scope, rec] of Object.entries(scopes)) {
    if (!rec || typeof rec !== 'object' || !rec.objective) continue;
    const status = String(rec.status || 'active');
    rows.push({
      scope,
      status,
      isOpen: status === 'active' || status === 'blocked' || status === 'paused',
      objective: String(rec.objective),
      bead: rec.bead ? String(rec.bead) : '',
      cwd: rec.cwd ? String(rec.cwd) : '',
      updatedAt: String(rec.updated_at || rec.created_at || ''),
      isCurrent: Boolean(activeScope && scope === activeScope),
      sameCwd: Boolean(cwd && rec.cwd && samePath(cwd, rec.cwd)),
    });
  }
  rows.sort((a, b) => {
    if (a.isCurrent !== b.isCurrent) return a.isCurrent ? -1 : 1;
    if (a.isOpen !== b.isOpen) return a.isOpen ? -1 : 1;
    if (a.sameCwd !== b.sameCwd) return a.sameCwd ? -1 : 1;
    return b.updatedAt.localeCompare(a.updatedAt);
  });
  const openRows = rows.filter((r) => r.status === 'active' || r.status === 'blocked');
  return { rows, openRows, otherOpenCount: openRows.filter((r) => !r.isCurrent).length };
}

function stripFenced(text) {
  return String(text || '').replace(/```[\s\S]*?```/g, '\n');
}

const RAW_TOOL_CALL_RE = /(?:<\s*tool_call\b|<\s*function\s*=\s*[a-zA-Z0-9_-]+|<\s*parameter\s*=\s*[a-zA-Z0-9_-]+|"tool_call"\s*:\s*\{)/i;
const REAL_HUMAN_GATE_RE = /(?:\bduo\b|\bsudo\b|\b2fa\b|\bmfa\b|\bpassphrase\b|\bpassword\s+prompt\b|enter\s+password\s+securely|orchee[\s›>]+settings[\s›>]+secrets|missing\s+credentials?|\bapi\s+key\b.*\bmissing\b|\bsend\s+(?:the\s+)?email\s+to\b|\bexternal\s+send\b|\bcharge\s+\$|\bbilling\b|\bconfirm\s+(?:destructive|deletion|rm\s+-rf|force[\s-]push|overwrite)\b|\bonce\s+you(?:'ve|\s+have)\s+(?:swapped|plugged|unplugged|rebooted|connected|clicked|approved)\b)/i;
const MENU_PUNT_RE = /(?:\bwhich\s+of\s+(?:these|those|them)\s+(?:do\s+you\s+want|would\s+you\s+like|should)|\bwhich\s+(?:one|track|option|lane|item|step)s?\s+(?:do\s+you\s+want|would\s+you\s+like|should)\s+(?:me\s+to\s+|us\s+to\s+)?(?:kick\s+off|start|run|execute|do|launch|tackle)\s*(?:first)?\b|\bdo\s+you\s+want\s+(?:me|us)\s+to\s+(?:kick\s+off|start|run|execute|do|launch)\s+(?:all|one|any|which)\s+of\s+(?:these|those)\b|(?:^|\n)\s*1\.\s+[^\n]+(?:\n\s*[2-5]\.\s+[^\n]+){1,4}[\s\S]{0,160}\?\s*(?:\[AWAITING_HUMAN_GATE\])?\s*$)/im;
const PARTIAL_COMPLETION_RE = /(?:\b(?:just\s+)?say\s+the\s+word\b|\blet\s+me\s+know\s+if\s+you\s+(?:want|would\s+like)\b|\bwould\s+you\s+like\s+me\s+to\b|\bnot\s+yet\s+(?:verified|tested|run)\b|\bpartially\s+(?:implemented|complete|done)\b|^\s*(?:next\s+steps|remaining\s+steps|todo)\s*:|\bunless\s+you\s+want\s+to\s+greenlight\b|\bready\s+to\s+kick\s+off\b|\bstanding\s+by(?:\s+for\s+(?:your|the)\s+go-ahead)?\b|\bready\s+to\s+[^.!?\n]{3,140}\b(?:once|whenever|when)\s+you(?:'d|\s+would|\s+want|\s+tell|\s+give|\s+direct|\s+are\s+ready)\b|\b(?:once|whenever)\s+you(?:'d|\s+would)\s+like\s+to\s+(?:launch|direct|run|start|dispatch|proceed|wire|execute|kick\s+off|continue)\b|\b(?:once|when)\s+you\s+(?:tell\s+me|give\s+the\s+(?:go|word|green\s+light)|say\s+(?:go|when))\b|\bwant\s+me\s+to\b|\boption\s+[1a]\b[^.!?\n]{1,90}\bor\b[^.!?\n]{1,40}\boption\s+[2b]\b|\bwhich\s+of\s+(?:these|those|them)\s+(?:do\s+you\s+want|would\s+you\s+like|should))/im;

export function hasValidatedHumanGate(text) {
  const clean = stripFenced(text);
  const window = clean.slice(-1200);
  if (!/\[AWAITING_HUMAN_GATE\]/.test(clean)) return false;
  return REAL_HUMAN_GATE_RE.test(window) && !MENU_PUNT_RE.test(window) && !/\boption\s+[1a]\b[^.!?\n]{1,90}\bor\b[^.!?\n]{1,40}\boption\s+[2b]\b/i.test(window);
}
const VERIFY_CMD_RE = /\b(?:pytest|py_compile|python3?\s+-m\s+(?:pytest|unittest|py_compile)|node\s+test[-_]|bun\s+test|npm\s+test|pnpm\s+test|yarn\s+test|cargo\s+test|go\s+test|tsc\b|mypy\b|ruff\b|flake8\b|make\s+test|bash\s+-n|ml-deep-kernel-scan|git\s+diff\s+--check|done[-_]check)\b/i;
const EDIT_TOOL_NAMES = new Set(['edit', 'write', 'apply_patch', 'edit_file', 'write_file', 'str_replace', 'notebook_edit']);

export const hasRawToolCallLeak = (text) => RAW_TOOL_CALL_RE.test(stripFenced(text));
export const hasPartialCompletionSignal = (text) => Boolean(stripFenced(text).trim()) && PARTIAL_COMPLETION_RE.test(stripFenced(text));
export const isVerificationBashCommand = (cmd) => VERIFY_CMD_RE.test(String(cmd || ''));
export const isEditToolName = (name) => EDIT_TOOL_NAMES.has(String(name || '').trim().toLowerCase());

export async function evaluateBeforeSettle({
  mode = 'verify',
  lease = null,
  goal = null,
  storedCheck = null,
  lastAssistantText = '',
  turnHadToolCall = false,
  hadUnverifiedEdits = false,
  aborted = false,
  parkedOnWait = false,
  forcedCount = 0,
  consecutiveRepeats = 0,
  maxForced = 12,
  passiveMaxForced = 2,
  patience = 6,
  cwd = process.cwd(),
  runCheckFn = runCheck,
  lastVerify = null,
  verifyCooldownMs = 8000,
  closeoutNudged = false,
  now = () => Date.now(),
} = {}) {
  const effMode = normalizeDriveMode(mode || lease?.mode, 'verify');
  const goalStatus = String(goal?.status || '').toLowerCase();

  if (aborted) return { continue: false, kind: 'bypass', reason: 'aborted' };
  if (parkedOnWait) return { continue: false, kind: 'bypass', reason: 'parked on wait_for_change' };
  if (effMode === 'off') return { continue: false, kind: 'bypass', reason: 'drive off' };
  if (['complete', 'canceled', 'superseded', 'paused'].includes(goalStatus)) {
    return { continue: false, kind: 'bypass', reason: `goal ${goalStatus}` };
  }
  if (!hadUnverifiedEdits && /\[DONE_QA\]/.test(String(lastAssistantText || ''))) {
    return { continue: false, kind: 'done_qa_marker', reason: 'explicit [DONE_QA] with zero unverified edits' };
  }
  if (/\[AWAITING_HUMAN_GATE\]/.test(String(lastAssistantText || ''))) {
    if (!hadUnverifiedEdits && hasValidatedHumanGate(lastAssistantText)) {
      return { continue: false, kind: 'awaiting_human_gate', reason: 'validated [AWAITING_HUMAN_GATE] pause' };
    }
    if (forcedCount < maxForced) {
      return {
        continue: true,
        kind: 'fake_human_gate_menu',
        reason: 'unsubstantiated [AWAITING_HUMAN_GATE] or reversible choice menu',
        prompt:
          '[DRIVE ANTI-STOP] Do NOT emit `[AWAITING_HUMAN_GATE]` or a choice menu without real Duo/sudo/2FA/Secret/external-send/billing/hardware evidence (and never while edits are unverified). Execute ALL safe reversible tracks autonomously now.',
      };
    }
  }

  if (hasRawToolCallLeak(lastAssistantText) && forcedCount < maxForced) {
    return {
      continue: true,
      kind: 'tool_call_leak',
      reason: 'raw <tool_call> XML leaked as text',
      prompt: '[DRIVE AUTO-RECOVER] Your previous message printed raw `<tool_call>` markup as text. Execute the tool call directly and continue until verified complete.',
    };
  }

  const hasStandingGoal = Boolean(goal?.objective && goalStatus === 'active');
  const cap = effMode === 'strict' || hasStandingGoal ? maxForced : passiveMaxForced;
  const pat = effMode === 'strict' || hasStandingGoal ? patience : 2;
  if (consecutiveRepeats >= pat) return { continue: false, kind: 'guard_stop', reason: 'repeated identical turns without verified progress' };
  if (forcedCount >= cap) return { continue: false, kind: 'guard_stop', reason: `forced-continuation budget reached (${cap})` };

  if (hasStandingGoal && (effMode === 'strict' || Boolean(storedCheck?.command) || hadUnverifiedEdits || hasPartialCompletionSignal(lastAssistantText))) {
    const anchor = liveAnchorSection({ goal, scope: goal.scope, check: storedCheck, runnerStatus: `drive:${effMode} forced=${forcedCount + 1}/${cap}` });
    if (storedCheck?.command && !isTrivialCheck(storedCheck.command)) {
      const tNow = now();
      const canReuse = !hadUnverifiedEdits && lastVerify && lastVerify.command === storedCheck.command && lastVerify.code === 0 && tNow - Number(lastVerify.at || 0) < verifyCooldownMs;
      const res = canReuse ? { code: 0, timedOut: false, seconds: lastVerify.seconds || 0, tail: lastVerify.tail || '' } : await runCheckFn(storedCheck.command, { cwd: goal.cwd || cwd });
      const ev = evidenceText(storedCheck.command, res);
      if (res.code !== 0) {
        return {
          continue: true,
          kind: 'done_check_failed',
          reason: `done-check exit=${res.code}`,
          verifyResult: res,
          prompt: `[DRIVE VERIFY GATE — DONE-CHECK FAILED] (${ev})\nFix the root cause, re-verify end-to-end, and do NOT stop until exit 0.\n\n${anchor}`,
        };
      }
      if (!closeoutNudged) {
        return {
          continue: true,
          kind: 'done_check_passed_closeout',
          reason: 'done-check passed; closing standing goal cleanly',
          verifyResult: res,
          prompt: `[DRIVE VERIFY GATE — DONE-CHECK PASSED] ${ev}\nCall goal_control/drive_control(action="complete", text="<concise verified evidence>") to close the standing goal.`,
        };
      }
      return { continue: false, kind: 'verified_done', reason: 'done-check passed', verifyResult: res };
    }

    if (hadUnverifiedEdits || hasPartialCompletionSignal(lastAssistantText)) {
      return {
        continue: true,
        kind: 'unverified_work',
        reason: hadUnverifiedEdits ? 'unverified edits before settle' : 'partial completion cue',
        prompt: `[DRIVE VERIFY GATE — UNVERIFIED WORK] Run real tests/compile/runtime checks on your changes before stopping.\n\n${anchor}`,
      };
    }

    if (effMode === 'strict') {
      return {
        continue: true,
        kind: 'goal_open',
        reason: 'strict standing goal still active',
        prompt: `[DRIVE CONTINUE] Standing goal is still active and unverified. Advance next step, verify end-to-end, close with complete/handoff/block, or park.\n\n${anchor}`,
      };
    }
  }

  if (effMode === 'verify' && (hadUnverifiedEdits || (turnHadToolCall && forcedCount === 0 && hasPartialCompletionSignal(lastAssistantText)))) {
    return {
      continue: true,
      kind: 'passive_verify',
      reason: hadUnverifiedEdits ? 'unverified edits without verify run' : 'partial completion cue',
      prompt: '[AUTO-VERIFY] Run a real end-to-end verification check (tests/compile/status) on your changes before stopping.',
    };
  }

  return { continue: false, kind: 'clean_idle', reason: 'settled clean' };
}

function shortReasonLabel(mode) {
  switch (normalizeReasoningMode(mode)) {
    case 'cooperative_dual': return 'coop-dual';
    case 'midthink': return 'midthink';
    case 'hyperthink': return 'hyperthink';
    case 'qwen4_primary': return 'qwen4-1st';
    case 'multi_card_spread': return 'multi-card';
    default: return 'coop-dual';
  }
}

export function formatAgeShort(tsMs, now = Date.now()) {
  if (!tsMs) return '';
  const s = Math.max(0, Math.round((now - tsMs) / 1000));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ago` : `${Math.floor(m / 60)}h ago`;
}

export function formatModeStatusBadge({
  driveMode = 'verify',
  reasoningMode = 'cooperative_dual',
  goal = null,
  check = null,
  lastVerify = null,
  parkedLabel = '',
  continuations = 0,
  autoResume = true,
} = {}) {
  const mode = normalizeDriveMode(driveMode, 'verify');
  const rLabel = shortReasonLabel(reasoningMode);
  const parts = [];
  if (parkedLabel) parts.push(`💤 WAIT(${String(parkedLabel).slice(0, 16)})`);
  if (mode === 'strict') parts.push(`🎯 DRIVE:strict${autoResume ? '+' : ''}`);
  else if (goal?.objective && goal.status === 'active') parts.push(`🎯 GOAL(${goal.status})`);
  else if (mode === 'verify') parts.push('🛡 VERIFY');
  else parts.push('⏸ DRIVE:off');
  parts.push(`🔀 ${rLabel}`);
  if (lastVerify && typeof lastVerify.code === 'number') parts.push(lastVerify.code === 0 ? '✓ verified' : `✗ rc=${lastVerify.code}`);
  else if (check?.command) parts.push('✓ check');
  if (continuations > 0) parts.push(`c:${continuations}`);
  return parts.join(' · ');
}

export function formatStandingGoalsWidget({
  driveMode = 'verify',
  reasoningMode = 'cooperative_dual',
  goal = null,
  otherOpenCount = 0,
  check = null,
  lastVerify = null,
  parkedLabel = '',
  continuations = 0,
  forcedVerifies = 0,
  autoResume = true,
  lastGuardReason = '',
  harness = 'pi',
  now = Date.now(),
} = {}) {
  const mode = normalizeDriveMode(driveMode, 'verify');
  const hasGoal = Boolean(goal?.objective && ['active', 'blocked', 'paused'].includes(String(goal.status || 'active')));
  const hasFail = Boolean(lastVerify && typeof lastVerify.code === 'number' && lastVerify.code !== 0);
  if (mode !== 'strict' && !hasGoal && !parkedLabel && !hasFail && !lastGuardReason) return undefined;

  const rMode = normalizeReasoningMode(reasoningMode);
  const verifyTag = lastVerify && typeof lastVerify.code === 'number'
    ? (lastVerify.code === 0 ? `✓ pass (${formatAgeShort(lastVerify.at, now)})` : `✗ exit=${lastVerify.code} (${formatAgeShort(lastVerify.at, now)})`)
    : (check?.command ? 'armed' : 'guard');
  const modeTitle = mode === 'strict' ? `DRIVE (strict${autoResume ? ' · auto-resume ON' : ''})` : mode === 'verify' ? 'VERIFY' : 'OFF';
  const lines = [`┌─ [${harness}] Mode: ${modeTitle} · Engine: ${rMode} · cont ${continuations} · verify ${verifyTag}  [/drive | /mode | /continue]`];

  if (hasGoal) {
    const objClean = String(goal.objective).replace(/\s+/g, ' ').trim();
    const objClip = objClean.length > 106 ? `${objClean.slice(0, 103)}...` : objClean;
    const beadBit = goal.bead ? ` [bead:${goal.bead}]` : '';
    const extraBit = otherOpenCount > 0 ? ` (+${otherOpenCount} other — /goals)` : '';
    lines.push(`├─ Goal [${goal.status || 'active'}]: ${objClip}${beadBit}${extraBit}`);
  } else if (otherOpenCount > 0) {
    lines.push(`├─ Standing Goals: ${otherOpenCount} open in dynamic-goal store (/goals to inspect or /drive set ...)`);
  }

  if (parkedLabel) lines.push(`└─ Parked: ${parkedLabel} — 0 LLM turns until wake`);
  else if (lastGuardReason) lines.push(`└─ Guard stopped: ${lastGuardReason} (run /continue or /drive resume to keep driving)`);
  else if (check?.command) {
    const chkClean = String(check.command).replace(/\s+/g, ' ').trim();
    const chkClip = chkClean.length > 88 ? `${chkClean.slice(0, 85)}...` : chkClean;
    lines.push(`└─ Gate: ${chkClip} · verify guard ${forcedVerifies > 0 ? `triggered ×${forcedVerifies}` : 'ARMED'}`);
  } else lines.push('└─ Gate: end-to-end verify guard ON (no done-check set — /drive check "<cmd>")');
  return lines;
}
