// Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
/**
 * Immutable-Top / Ephemeral-Bottom `/goal` + `/gestalt` Sandwich Extension (`pi`).
 *
 * Keeps `messages[0]` and Turn-1 epoch charter 100% immutable (preserving 99%+ Radix KV
 * & recurrent Mamba prefix cache hits), supports one-shot `PI_BOOTSTRAP_GOAL_FILE` startup
 * goal arming, rejects trivial placeholder done-checks (`true`, `echo ...`), and injects
 * a compact ephemeral `<live_anchor>` via `pi.on("context")` (never persisted to disk).
 */

import * as fs from "node:fs";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const TRIVIAL_CHECK_RE =
	/^\s*(?:true|:|exit(?:\s+0)?|echo\b.*|printf\b.*|test\s+1(?:\s*-eq\s*1)?|\[\s*1\s*\]|\/(?:usr\/)?bin\/true)\s*;?\s*$/i;

export function isTrivialDoneCheck(cmd: string): boolean {
	const raw = String(cmd || "").trim();
	if (!raw) return true;
	const parts = raw
		.split(/&&|;|\n/)
		.map((s) => s.trim())
		.filter(Boolean);
	return parts.length === 0 || parts.every((p) => TRIVIAL_CHECK_RE.test(p));
}

export interface SandwichGoalSpec {
	objective: string;
	check?: string;
	bead?: string;
	note?: string;
	status?: "active" | "blocked" | "paused" | "complete";
	blocker?: string;
	recentNotes?: string[];
}

export function buildEpochCharter(goal: SandwichGoalSpec): string {
	return [
		`[EPOCH GOAL CHARTER | Do NOT stop on partial completions]`,
		`Objective: ${goal.objective}`,
		goal.bead ? `Task ID: ${goal.bead}` : null,
		goal.check && !isTrivialDoneCheck(goal.check)
			? `Mandatory Done-Check: \`${goal.check}\``
			: "Done-Check: required before completion — provide a non-trivial verification command exiting 0 ONLY when fully done.",
		"Rules: NEVER close or pause on partial progress; verify real outputs cleanly before finishing.",
	]
		.filter(Boolean)
		.join("\n");
}

export function buildEphemeralLiveAnchor(goal: SandwichGoalSpec): string {
	const notes = (goal.recentNotes || []).slice(-2).map((n) => `- ${n.replace(/\s+/g, " ").slice(0, 140)}`);
	return [
		`<live_anchor status="${goal.status || "active"}">`,
		`North-Star Goal: ${goal.objective.replace(/\s+/g, " ").slice(0, 220)}`,
		goal.blocker ? `Blocker: ${goal.blocker.replace(/\s+/g, " ").slice(0, 180)}` : null,
		`Done-Check: ${goal.check ? goal.check.replace(/\s+/g, " ").slice(0, 220) : "(non-trivial check required)"}`,
		...(notes.length ? ["Recent milestones:", ...notes] : []),
		"Invariant: NEVER stop on partial completion; verify Done-Check before declaring done.",
		"</live_anchor>",
	]
		.filter(Boolean)
		.join("\n");
}

export default function goalGestaltSandwichExtension(pi: ExtensionAPI) {
	let activeGoal: SandwichGoalSpec | null = null;
	const emittedCharterBySession = new Map<string, string>();
	const sidOf = (ctx: ExtensionContext) => ctx.sessionManager?.getSessionId?.() || "default";

	pi.on("session_start", async (_event, ctx) => {
		emittedCharterBySession.delete(sidOf(ctx));
		const bootPath = (process.env.PI_BOOTSTRAP_GOAL_FILE || "").trim();
		if (!bootPath) return;
		delete process.env.PI_BOOTSTRAP_GOAL_FILE;
		try {
			const st = fs.lstatSync(bootPath);
			if (!st.isFile() || st.isSymbolicLink()) return;
			const raw = fs.readFileSync(bootPath, "utf8");
			try {
				fs.unlinkSync(bootPath);
			} catch {
				/* one-shot cleanup */
			}
			const parsed = JSON.parse(raw) as Partial<SandwichGoalSpec>;
			const obj = String(parsed.objective || "").trim();
			if (!obj) return;
			const chk = String(parsed.check || "").trim();
			activeGoal = {
				objective: obj,
				check: chk && !isTrivialDoneCheck(chk) ? chk : undefined,
				bead: parsed.bead ? String(parsed.bead) : undefined,
				recentNotes: parsed.note ? [String(parsed.note)] : [],
				status: "active",
			};
		} catch {
			/* ignore invalid bootstrap */
		}
	});

	pi.on("before_agent_start", async (_event, ctx) => {
		if (!activeGoal?.objective) return;
		const key = `${activeGoal.objective}\n${activeGoal.check || ""}`;
		const sid = sidOf(ctx);
		if (emittedCharterBySession.get(sid) === key) return;
		emittedCharterBySession.set(sid, key);
		return {
			message: {
				customType: "session-goal",
				content: `<session_goal_charter>\n${buildEpochCharter(activeGoal)}\n</session_goal_charter>`,
				display: false,
			},
		};
	});

	pi.on("context", async (event) => {
		if (!activeGoal?.objective || activeGoal.status === "complete") return;
		if (!Array.isArray(event.messages) || event.messages.length <= 2) return;
		return {
			messages: [
				...event.messages,
				{
					role: "custom",
					customType: "live-goal-gestalt-anchor",
					content: buildEphemeralLiveAnchor(activeGoal),
					display: false,
					timestamp: Date.now(),
				} as any,
			],
		};
	});

	pi.on("session_compact", (_event, ctx) => {
		emittedCharterBySession.delete(sidOf(ctx));
	});
}
