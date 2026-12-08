// Copyright © 2026 OpenSWARM Contributors. MIT / Apache-2.0.
//
// OhMyPi (`omp`) Verified Auto-Continue Drive Mode + Standing Goals & Mode UX.
// Shares `~/.local/state/agent-drive/leases.json`, `~/.pi/agent/state/goal/mode.json`,
// and `~/.codex/state/dynamic-goal/state.json` with `pi` without shadowing omp's native `/goal`.

import { execFile } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import type { ExtensionAPI, ExtensionCommandContext, ExtensionContext } from "@oh-my-pi/pi-coding-agent";
import {
	deleteLease,
	evaluateBeforeSettle,
	evidenceText,
	findResumableLease,
	formatModeStatusBadge,
	formatStandingGoalsWidget,
	getLease,
	isEditToolName,
	isLocalZeroCostModel,
	isTrivialCheck,
	isVerificationBashCommand,
	liveAnchorSection,
	normalizeDriveMode,
	normalizeReasoningMode,
	readModePrefs,
	runCheck,
	summarizeStandingGoals,
	upsertLease,
	writeModePrefs,
} from "../pi-extension/drive-engine.mjs";

const GOAL_CLI = process.env.DYNAMIC_GOAL_CLI || path.join(os.homedir(), ".claude", "skills", "dynamic-goal", "scripts", "dynamic_goal.py");
const CHECKS_FILE = path.join(os.homedir(), ".pi", "agent", "state", "goal", "done-checks.json");
const SUBAGENT_CTL = process.env.LOCAL_SUBAGENT_CTL_BIN || "local-subagent-ctl";

function readChecksMap(): Record<string, { command: string; set_by: string; set_at: string }> {
	try {
		return JSON.parse(fs.readFileSync(CHECKS_FILE, "utf-8")) || {};
	} catch {
		return {};
	}
}

function getCheck(scope?: string) {
	if (!scope) return null;
	const row = readChecksMap()[scope];
	return row && typeof row.command === "string" && row.command.trim() ? row : null;
}

function setCheck(scope: string, command: string | null, setBy: string): void {
	const all = readChecksMap();
	if (command) all[scope] = { command, set_by: setBy, set_at: new Date().toISOString() };
	else delete all[scope];
	fs.mkdirSync(path.dirname(CHECKS_FILE), { recursive: true });
	const tmp = `${CHECKS_FILE}.${process.pid}.tmp`;
	fs.writeFileSync(tmp, JSON.stringify(all, null, 2), { mode: 0o600 });
	fs.renameSync(tmp, CHECKS_FILE);
}

function runExec(cmd: string, args: string[], cwd: string, envExtra: Record<string, string> = {}, timeoutMs = 25_000): Promise<{ ok: boolean; stdout: string; stderr: string; code: number }> {
	return new Promise((resolve) => {
		execFile(cmd, args, { cwd, env: { ...process.env, ...envExtra }, timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024, encoding: "utf-8" }, (err, stdout, stderr) => {
			const code = err && typeof (err as any).code === "number" ? Number((err as any).code) : err ? 1 : 0;
			resolve({ ok: !err, stdout: String(stdout || ""), stderr: String(stderr || ""), code });
		});
	});
}

function isMainAgent(ctx: ExtensionContext | undefined): boolean {
	const kind = (ctx as any)?.agent?.kind;
	return !kind || kind === "main";
}

function sessionKey(ctx?: ExtensionContext): string {
	return (ctx as any)?.sessionManager?.getSessionId?.() || "default";
}

export default function ompGoalDriveExtension(pi: ExtensionAPI) {
	const T = pi.typebox.Type;
	const prefs = readModePrefs();
	const state = {
		mode: normalizeDriveMode(process.env.OMP_DRIVE_MODE || process.env.PI_DRIVE_MODE, prefs.driveMode) as "strict" | "verify" | "off",
		reasoningMode: normalizeReasoningMode(process.env.OMP_SWARM_TOPOLOGY || process.env.PI_SWARM_TOPOLOGY, prefs.reasoningMode),
		autoResume: true,
		activeScope: undefined as string | undefined,
		nativeGoal: null as any,
		hadUnverifiedEdits: false,
		turnHadToolCall: false,
		lastAssistantText: "",
		forcedCount: 0,
		continuations: 0,
		forcedVerifies: 0,
		consecutiveRepeats: 0,
		lastSignature: "",
		closeoutNudged: false,
		lastVerify: null as { command: string; code: number; seconds: number; tail: string; at: number } | null,
		lastGuardReason: "",
		pendingResumeTimer: null as ReturnType<typeof setTimeout> | null,
	};

	const readGoalSnapshot = async (ctx: ExtensionContext) => {
		const sid = sessionKey(ctx);
		if (fs.existsSync(GOAL_CLI)) {
			const res = await runExec("python3", [GOAL_CLI, ...(state.activeScope ? ["--scope", state.activeScope] : []), "show", "--json", "--cwd", ctx.cwd], ctx.cwd, { DYNAMIC_GOAL_SESSION_ID: `omp:${sid}` });
			if (res.ok) {
				try {
					const parsed = JSON.parse(res.stdout);
					const g = parsed.dynamic_goal ?? null;
					if (g || state.nativeGoal == null) return { goal: g, scope: g?.scope ?? parsed.derived_scope };
				} catch { /* ignore */ }
			}
		}
		if (state.nativeGoal?.objective) return { goal: state.nativeGoal, scope: state.nativeGoal.scope || `omp:${sid}` };
		return null;
	};

	const refreshHud = async (ctx: ExtensionContext | undefined, overrideRead?: { goal: any; scope?: string } | null) => {
		if (!ctx?.hasUI || !isMainAgent(ctx)) return;
		const read = overrideRead !== undefined ? overrideRead : await readGoalSnapshot(ctx);
		const scope = read?.scope || read?.goal?.scope || state.activeScope;
		if (scope) state.activeScope = scope;
		const check = getCheck(scope);
		const summary = summarizeStandingGoals({ cwd: ctx.cwd, activeScope: scope || "" });
		const lease = scope ? getLease(scope) : null;
		const effMode = lease?.mode ? normalizeDriveMode(lease.mode, state.mode) : state.mode;
		const effReason = lease?.reasoning_mode ? normalizeReasoningMode(lease.reasoning_mode, state.reasoningMode) : state.reasoningMode;
		ctx.ui.setStatus("drive-mode", formatModeStatusBadge({ driveMode: effMode, reasoningMode: effReason, goal: read?.goal || null, check, lastVerify: state.lastVerify, continuations: state.continuations, autoResume: lease ? lease.auto_resume !== false : state.autoResume }));
		ctx.ui.setWidget("omp-standing-goals", formatStandingGoalsWidget({ driveMode: effMode, reasoningMode: effReason, goal: read?.goal || null, otherOpenCount: summary.otherOpenCount, check, lastVerify: state.lastVerify, continuations: state.continuations, forcedVerifies: state.forcedVerifies, autoResume: lease ? lease.auto_resume !== false : state.autoResume, lastGuardReason: state.lastGuardReason, harness: "omp" }), { placement: "aboveEditor" });
	};

	pi.registerCommand("mode", {
		description: "Show or switch local reasoning/swarm mode",
		async handler(rawArgs, ctx: ExtensionCommandContext) {
			const next = normalizeReasoningMode(rawArgs.trim(), "");
			if (!next) {
				pi.sendMessage({ customType: "drive-status", content: `engine=${state.reasoningMode} · drive=${state.mode}`, display: true });
				return;
			}
			state.reasoningMode = next;
			process.env.OMP_SWARM_TOPOLOGY = next;
			writeModePrefs({ reasoningMode: next });
			if (state.activeScope) upsertLease(state.activeScope, { reasoning_mode: next });
			await refreshHud(ctx);
		},
	});

	pi.registerCommand("continue", {
		description: "Verify done-check & force immediate end-to-end continuation",
		async handler(rawArgs, ctx: ExtensionCommandContext) {
			const read = await readGoalSnapshot(ctx);
			const scope = read?.scope || state.activeScope;
			const chk = getCheck(scope);
			let vLine = "Verification gate: run end-to-end verification before stopping.";
			if (chk?.command && !isTrivialCheck(chk.command)) {
				const res = await runCheck(chk.command, { cwd: read?.goal?.cwd || ctx.cwd });
				state.lastVerify = { command: chk.command, code: res.code, seconds: res.seconds, tail: res.tail, at: Date.now() };
				vLine = evidenceText(chk.command, res);
			}
			state.forcedCount = 0;
			state.consecutiveRepeats = 0;
			state.closeoutNudged = false;
			await refreshHud(ctx, read);
			pi.sendUserMessage(`[CONTINUE] ${rawArgs.trim() || "Verify end-to-end and advance/complete the objective."}\n\n${vLine}`, ctx.isIdle() ? undefined : { deliverAs: "followUp" });
		},
	});

	pi.registerCommand("drive", {
		description: "Manage Verified Auto-Continue Drive mode and done-check gate",
		async handler(rawArgs, ctx: ExtensionCommandContext) {
			const parts = rawArgs.trim().split(/\s+/);
			const sub = (parts[0] || "status").toLowerCase();
			if (sub === "mode" && parts[1]) {
				const nm = normalizeDriveMode(parts[1], "");
				if (nm) {
					state.mode = nm as any;
					writeModePrefs({ driveMode: nm });
					if (state.activeScope) upsertLease(state.activeScope, { mode: nm, auto_resume: nm === "strict", owner_pid: process.pid, harness: "omp" });
					await refreshHud(ctx);
				}
			} else if (sub === "check" && state.activeScope) {
				const cmd = rawArgs.trim().replace(/^check\s+/i, "").trim().replace(/^["']|["']$/g, "");
				if (cmd && !isTrivialCheck(cmd)) setCheck(state.activeScope, cmd, "user (/drive check)");
				await refreshHud(ctx);
			}
			await refreshHud(ctx);
			pi.sendMessage({ customType: "drive-status", content: `mode=${state.mode} engine=${state.reasoningMode} scope=${state.activeScope || "(none)"}`, display: true });
		},
	});

	pi.registerCommand("goals", {
		description: "List standing goals across sessions and runtimes",
		async handler(_rawArgs, ctx: ExtensionCommandContext) {
			const sum = summarizeStandingGoals({ cwd: ctx.cwd, activeScope: state.activeScope || "" });
			const lines = sum.rows.slice(0, 12).map((r) => `${r.isCurrent ? "*" : "-"} [${r.status}] ${r.scope}: ${r.objective.slice(0, 120)}`);
			pi.sendMessage({ customType: "drive-status", content: lines.join("\n") || "No standing goals found.", display: true });
		},
	});

	pi.registerTool({
		name: "local_swarm_midthink",
		label: "Interleaved Mid-Think Fork",
		description: "Stream reasoning while running Python/SymPy/Bash/Lean4/Cross-Card forks concurrently.",
		parameters: T.Object({ task: T.String(), model: T.Optional(T.String()), wait: T.Optional(T.Boolean()) }),
		async execute(_id, params: any, _sig, _upd, ctx) {
			const args = ["midthink", "--task", params.task, "--cwd", ctx.cwd, "--allow-bash"];
			if (params.model) args.push("--model", params.model);
			if (params.wait) args.push("--wait");
			const res = await runExec(SUBAGENT_CTL, args, ctx.cwd, {}, params.wait ? 620_000 : 30_000);
			return { content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim() }], details: undefined, isError: !res.ok };
		},
	});

	pi.on("goal_updated", async (ev, ctx) => {
		if (!isMainAgent(ctx)) return;
		state.nativeGoal = ev.goal ? { ...ev.goal, objective: (ev.goal as any).objective || (ev.goal as any).title } : null;
		await refreshHud(ctx);
	});

	pi.on("context", async (event, ctx) => {
		if (!isMainAgent(ctx) || !Array.isArray(event.messages) || event.messages.length <= 2) return;
		const read = await readGoalSnapshot(ctx);
		if (!read?.goal?.objective) return;
		const anchor = liveAnchorSection({ goal: read.goal, scope: read.scope || state.activeScope, check: getCheck(read.scope || state.activeScope), runnerStatus: `drive:${state.mode}` });
		if (!anchor) return;
		return { messages: [...event.messages, { role: "custom", customType: "live-goal-gestalt-anchor", content: anchor, display: false, timestamp: Date.now() } as any] };
	});

	pi.on("session_start", async (_ev, ctx) => {
		if (!isMainAgent(ctx)) return;
		const sid = sessionKey(ctx);
		const bootPath = (process.env.OMP_BOOTSTRAP_GOAL_FILE || process.env.PI_BOOTSTRAP_GOAL_FILE || "").trim();
		if (bootPath) {
			delete process.env.OMP_BOOTSTRAP_GOAL_FILE;
			delete process.env.PI_BOOTSTRAP_GOAL_FILE;
			try {
				const st = fs.lstatSync(bootPath);
				if (st.isFile() && !st.isSymbolicLink() && (typeof process.getuid !== "function" || st.uid === process.getuid())) {
					const spec = JSON.parse(fs.readFileSync(bootPath, "utf-8"));
					try { fs.unlinkSync(bootPath); } catch { /* */ }
					if (spec?.objective) {
						state.mode = normalizeDriveMode(spec.drive_mode, "strict") as any;
						const scope = `omp:${sid}`;
						state.activeScope = scope;
						state.nativeGoal = { objective: spec.objective, status: "active", scope, cwd: ctx.cwd };
						if (spec.check && !isTrivialCheck(spec.check)) setCheck(scope, spec.check, "handoff-bootstrap");
						upsertLease(scope, { harness: "omp", session_id: sid, owner_pid: process.pid, cwd: ctx.cwd, mode: state.mode, auto_resume: spec.auto_resume !== false });
					}
				}
			} catch { /* ignore */ }
		} else {
			const cand = findResumableLease({ cwd: ctx.cwd, sessionId: sid, harness: "omp" });
			if (cand) {
				state.mode = "strict";
				state.activeScope = cand.scope;
				upsertLease(cand.scope, { owner_pid: process.pid, session_id: sid });
				const modelStr = ctx.model ? `${ctx.model.provider}/${ctx.model.id}` : "";
				if (isLocalZeroCostModel(modelStr)) {
					state.pendingResumeTimer = setTimeout(() => {
						state.pendingResumeTimer = null;
						if (ctx.isIdle()) pi.sendUserMessage(`[DRIVE AUTO-RESUME] Resuming standing goal (${cand.scope}). Verify state and continue.`);
					}, 3000);
					state.pendingResumeTimer.unref?.();
				}
			}
		}
		await refreshHud(ctx);
	});

	pi.on("turn_end", (event: any, ctx) => {
		if (!isMainAgent(ctx)) return;
		const blocks = Array.isArray(event.message?.content) ? event.message.content : [];
		state.lastAssistantText = blocks.filter((b: any) => b?.type === "text").map((b: any) => b.text).join("\n");
		const calls = blocks.filter((b: any) => b?.type === "toolCall");
		state.turnHadToolCall = calls.length > 0;
		for (const tc of calls) {
			if (isEditToolName(tc.name)) {
				state.hadUnverifiedEdits = true;
				state.closeoutNudged = false;
			}
			if (tc.name === "bash" && isVerificationBashCommand(tc.arguments?.command)) {
				const res = (event.toolResults || []).find((r: any) => r?.toolCallId === tc.id);
				if (!res?.isError) state.hadUnverifiedEdits = false;
			}
		}
		void refreshHud(ctx);
	});

	pi.on("session_stop", async (event, ctx) => {
		if (!isMainAgent(ctx)) return;
		const read = await readGoalSnapshot(ctx);
		const scope = read?.scope || state.activeScope;
		const chk = getCheck(scope);
		const decision = await evaluateBeforeSettle({
			mode: state.mode,
			lease: scope ? getLease(scope) : null,
			goal: read?.goal || null,
			storedCheck: chk,
			lastAssistantText: state.lastAssistantText,
			turnHadToolCall: state.turnHadToolCall,
			hadUnverifiedEdits: state.hadUnverifiedEdits,
			aborted: Boolean(event.signal?.aborted),
			forcedCount: state.forcedCount,
			consecutiveRepeats: state.consecutiveRepeats,
			cwd: ctx.cwd,
			lastVerify: state.lastVerify,
			closeoutNudged: state.closeoutNudged,
		});
		if (decision.continue && decision.prompt) {
			state.forcedCount++;
			state.continuations++;
			if (decision.kind === "done_check_passed_closeout") state.closeoutNudged = true;
			await refreshHud(ctx, read);
			return { continue: true, additionalContext: decision.prompt };
		}
		return undefined;
	});
}
