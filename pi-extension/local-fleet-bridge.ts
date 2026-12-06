// Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
// Portable `pi` extension enabling recursive multi-card orchestration (`local_fleet_*`)
// backed by `local-subagent-ctl` and `fleet_scheduler.py`.
//
// Execution mode behavior:
//   - Leaf workers (`PI_SWARM_WORKER=1` and `PI_SWARM_MODE != "orchestrate"` or `depth >= max_depth`):
//     registers ZERO swarm tools (preserves canonical frozen `<tools>` prefix cache).
//   - Main sessions & `PI_SWARM_MODE=orchestrate` (when `depth < max_depth`):
//     registers non-blocking `local_fleet_spawn`, `local_fleet_fanout`, `local_fleet_wait`,
//     `local_fleet_result`, `local_fleet_send`, `local_fleet_tree`, and `local_fleet_cancel`.

import { execFile } from "node:child_process";
import * as path from "node:path";
import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { Type } from "@sinclair/typebox";

const LOCAL_SUBAGENT_CTL = process.env.LOCAL_SUBAGENT_CTL_BIN || "local-subagent-ctl";

function runFleetCtl(args: string[], timeoutMs = 360_000): Promise<{ ok: boolean; stdout: string; stderr: string; code: number }> {
	return new Promise((resolve) => {
		execFile(
			LOCAL_SUBAGENT_CTL,
			args,
			{ timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024, env: { ...process.env } },
			(err, stdout, stderr) => {
				const code = err && typeof (err as { code?: unknown }).code === "number" ? Number((err as { code: number }).code) : err ? 1 : 0;
				resolve({ ok: !err, stdout: String(stdout || ""), stderr: String(stderr || ""), code });
			},
		);
	});
}

export default function localFleetBridgeExtension(pi: ExtensionAPI) {
	const mode = (process.env.PI_SWARM_MODE || "").trim().toLowerCase();
	const depth = Math.max(0, Number(process.env.PI_SWARM_DEPTH || "0") || 0);
	const maxDepth = Math.max(0, Number(process.env.PI_SWARM_MAX_DEPTH || "2") || 2);
	const isRecursiveOrchestrator = mode === "orchestrate" && depth < maxDepth;

	if (process.env.PI_SWARM_WORKER === "1" && !isRecursiveOrchestrator) {
		return;
	}

	const parentJobId = () => (process.env.PI_SWARM_PARENT_JOB_ID || "").trim();
	const parentLane = () => (process.env.PI_SWARM_PARENT_LANE || process.env.ANTIGRAVITY_CONVERSATION_ID || "").trim();
	const defaultTopology = () => (process.env.PI_SWARM_TOPOLOGY || "multi_card_spread").trim();

	pi.registerTool({
		name: "local_fleet_spawn",
		label: "Local Fleet Spawn (Multi-Card)",
		description:
			"Non-blocking (<200ms) multi-card subagent spawn across all healthy GPU cards (`multi_card_spread`, `qwen4_primary`, `cooperative_dual`). Supports `mode='single'` (leaf) or `mode='orchestrate'` (recursive sub-orchestrator), `files`, `done_check`, and cross-card `verify=true`.",
		parameters: Type.Object({
			task: Type.String(),
			role: Type.Optional(Type.String()),
			mode: Type.Optional(Type.String()),
			topology: Type.Optional(Type.String()),
			model: Type.Optional(Type.String()),
			effort: Type.Optional(Type.String()),
			cwd: Type.Optional(Type.String()),
			files: Type.Optional(Type.Array(Type.String())),
			read_only: Type.Optional(Type.Boolean()),
			verify: Type.Optional(Type.Boolean()),
			done_check: Type.Optional(Type.String()),
			timeout_s: Type.Optional(Type.Number()),
		}),
		async execute(_id, params, _signal, _onUpdate, ctx) {
			const args = [
				"spawn",
				"--task",
				params.task,
				"--role",
				params.role || "implementer",
				"--mode",
				params.mode || "single",
				"--topology",
				params.topology || defaultTopology(),
				"--cwd",
				path.resolve(ctx.cwd, params.cwd || "."),
			];
			if (params.model) args.push("--model", params.model);
			if (params.effort) args.push("--effort", params.effort);
			for (const f of params.files || []) args.push("--file", f);
			if (params.read_only === true) args.push("--read-only");
			else if (params.read_only === false) args.push("--writable");
			if (params.verify) args.push("--verify");
			if (params.done_check) args.push("--done-check", params.done_check);
			if (params.timeout_s) args.push("--timeout", String(Math.max(15, Math.floor(params.timeout_s))));
			if (parentJobId()) args.push("--parent-job-id", parentJobId());
			if (parentLane()) args.push("--parent-lane", parentLane());
			const res = await runFleetCtl(args, 30_000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim() }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_fanout",
		label: "Local Fleet Fan-Out (Multi-Card)",
		description:
			"Spawn a parallel wave (up to 64 focused subagents) proportionally load-balanced across ALL healthy GPU cards. `concurrency=0` auto-sizes to aggregate multi-card free slots.",
		parameters: Type.Object({
			tasks: Type.Array(
				Type.Object({
					task: Type.String(),
					role: Type.Optional(Type.String()),
					mode: Type.Optional(Type.String()),
					model: Type.Optional(Type.String()),
					effort: Type.Optional(Type.String()),
					cwd: Type.Optional(Type.String()),
					files: Type.Optional(Type.Array(Type.String())),
					read_only: Type.Optional(Type.Boolean()),
					verify: Type.Optional(Type.Boolean()),
					done_check: Type.Optional(Type.String()),
					timeout_s: Type.Optional(Type.Number()),
				}),
			),
			concurrency: Type.Optional(Type.Number()),
			topology: Type.Optional(Type.String()),
			verify: Type.Optional(Type.Boolean()),
			wait: Type.Optional(Type.Boolean()),
			timeout_s: Type.Optional(Type.Number()),
		}),
		async execute(_id, params, _signal, _onUpdate, ctx) {
			const normalized = (params.tasks || []).map((t) => ({ ...t, cwd: path.resolve(ctx.cwd, t.cwd || ".") }));
			const args = [
				"fanout",
				"--tasks-json",
				JSON.stringify(normalized),
				"--concurrency",
				String(params.concurrency != null ? Math.floor(params.concurrency) : 0),
				"--topology",
				params.topology || defaultTopology(),
			];
			if (params.verify) args.push("--verify");
			if (params.wait) args.push("--wait");
			if (params.timeout_s) args.push("--timeout", String(Math.max(15, Math.floor(params.timeout_s))));
			if (parentJobId()) args.push("--parent-job-id", parentJobId());
			if (parentLane()) args.push("--parent-lane", parentLane());
			const waitMs = params.wait ? Math.min(900_000, ((params.timeout_s || 600) + 30) * 1000) : 30_000;
			const res = await runFleetCtl(args, waitMs);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim().slice(0, 24_000) }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_wait",
		label: "Local Fleet Wait",
		description: "Wait for child job_ids or batch_id to finish.",
		parameters: Type.Object({
			job_ids: Type.Optional(Type.Array(Type.String())),
			batch_id: Type.Optional(Type.String()),
			timeout_s: Type.Optional(Type.Number()),
		}),
		async execute(_id, params) {
			const args = ["wait"];
			for (const jid of params.job_ids || []) args.push("--job-id", jid);
			if (params.batch_id) args.push("--batch-id", params.batch_id);
			const to = Math.max(10, Math.min(1800, Math.floor(params.timeout_s ?? 300)));
			args.push("--timeout", String(to));
			const res = await runFleetCtl(args, (to + 20) * 1000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim().slice(0, 24_000) }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_result",
		label: "Local Fleet Result",
		description: "Fetch the verified answer, done_check status, and SHA-16 of a child job.",
		parameters: Type.Object({
			job_id: Type.String(),
			max_chars: Type.Optional(Type.Number()),
		}),
		async execute(_id, params) {
			const args = ["result", params.job_id, "--max-chars", String(Math.floor(params.max_chars ?? 12000))];
			const res = await runFleetCtl(args, 30_000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim().slice(0, 24_000) }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_send",
		label: "Local Fleet Send (KV Cached)",
		description: "Send a follow-up turn to a finished child job reusing its persisted session & GPU KV prefix cache.",
		parameters: Type.Object({
			job_id: Type.String(),
			message: Type.String(),
			timeout_s: Type.Optional(Type.Number()),
		}),
		async execute(_id, params) {
			const args = ["send", params.job_id, params.message, "--timeout", String(Math.floor(params.timeout_s ?? 300))];
			const res = await runFleetCtl(args, 30_000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim() }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_tree",
		label: "Local Fleet Tree",
		description: "Inspect the live recursive parent->child->grandchild multi-card execution tree.",
		parameters: Type.Object({
			job_id: Type.Optional(Type.String()),
		}),
		async execute(_id, params) {
			const args = ["tree"];
			const target = (params.job_id || parentJobId()).trim();
			if (target) args.push("--job-id", target);
			const res = await runFleetCtl(args, 20_000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim() }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});

	pi.registerTool({
		name: "local_fleet_cancel",
		label: "Local Fleet Cancel",
		description: "Cancel a running child job (cascading to descendants by default).",
		parameters: Type.Object({
			job_id: Type.String(),
			cascade: Type.Optional(Type.Boolean()),
		}),
		async execute(_id, params) {
			const args = ["cancel", params.job_id];
			if (params.cascade === false) args.push("--no-cascade");
			const res = await runFleetCtl(args, 20_000);
			return {
				content: [{ type: "text", text: (res.stdout || res.stderr || "(no output)").trim() }],
				details: { ok: res.ok, code: res.code },
				isError: !res.ok,
			};
		},
	});
}
