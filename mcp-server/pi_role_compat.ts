// Minimal zero-tool pi worker compatibility hook for local OpenAI-compatible SGLang/vLLM endpoints:
//  1. Maps OpenAI `developer` role at index 0 -> `system`.
//  2. Demotes any mid-conversation `system`/`developer` role (index > 0) into `user` `[system-context]`
//     (or drops empty ones) so strict Jinja chat templates never reject with 400 "Unexpected message role."
//  3. Neutralizes orphaned `tool` messages that have no preceding `assistant` `tool_calls`.

function extractText(m: any): string {
	const c = m?.content;
	if (typeof c === "string" && c.trim()) return c.trim();
	if (Array.isArray(c)) {
		const parts = c
			.map((p: any) => (typeof p === "string" ? p : typeof p?.text === "string" ? p.text : ""))
			.filter((s: string) => s.trim().length > 0);
		if (parts.length > 0) return parts.join("\n").trim();
	}
	if (m?.sections && typeof m.sections === "object") {
		const secParts = Object.values(m.sections)
			.map((v: any) => (typeof v === "string" ? v.trim() : ""))
			.filter(Boolean);
		if (secParts.length > 0) return secParts.join("\n\n").trim();
	}
	return "";
}

export default function (pi: any) {
	pi.on("before_provider_request", (event: any) => {
		const payload = event?.payload;
		if (!payload || typeof payload !== "object" || !Array.isArray(payload.messages)) {
			return undefined;
		}
		const src = payload.messages;
		let needsFix = false;
		let sawTools = false;
		for (let i = 0; i < src.length; i++) {
			const m = src[i];
			if (!m || typeof m !== "object") continue;
			const r = String(m.role ?? "");
			if (r === "developer" || (r === "system" && i > 0)) {
				needsFix = true;
				break;
			}
			if (r === "assistant") {
				sawTools = Array.isArray(m.tool_calls) && m.tool_calls.length > 0;
			} else if (r === "tool") {
				if (!sawTools) {
					needsFix = true;
					break;
				}
			} else {
				sawTools = false;
			}
		}
		if (!needsFix) return undefined;

		const messages: any[] = [];
		let activeTools = false;
		for (let i = 0; i < src.length; i++) {
			const m = src[i];
			if (!m || typeof m !== "object") {
				messages.push(m);
				continue;
			}
			const r = String(m.role ?? "");
			if (r === "developer") {
				if (messages.length === 0) {
					messages.push({ ...m, role: "system" });
				} else {
					const txt = extractText(m);
					if (txt) messages.push({ role: "user", content: `[system-context]\n${txt}` });
				}
				activeTools = false;
				continue;
			}
			if (r === "system" && messages.length > 0) {
				const txt = extractText(m);
				if (txt) messages.push({ role: "user", content: `[system-context]\n${txt}` });
				activeTools = false;
				continue;
			}
			if (r === "tool" && !activeTools) {
				const txt = extractText(m);
				if (txt) messages.push({ role: "user", content: `[prior-tool-output]\n${txt}` });
				continue;
			}
			if (r === "assistant") {
				activeTools = Array.isArray(m.tool_calls) && m.tool_calls.length > 0;
			} else if (r !== "tool") {
				activeTools = false;
			}
			messages.push(m);
		}
		return { ...payload, messages };
	});
}
