// Copyright (c) 2026 Contributors. Licensed under the Apache-2.0 License.
// Minimal zero-tool pi worker compatibility hook for local SGLang endpoints
// (maps OpenAI `developer` role -> `system` so Zeta :8012 Flash-Next Jinja template
// accepts requests cleanly when discovered models.json omits supportsDeveloperRole=false).

export default function (pi: any) {
	pi.on("before_provider_request", (event: any) => {
		const payload = event?.payload;
		if (!payload || typeof payload !== "object" || !Array.isArray(payload.messages)) {
			return undefined;
		}
		let changed = false;
		const messages = payload.messages.map((m: any) => {
			if (m && typeof m === "object" && m.role === "developer") {
				changed = true;
				return { ...m, role: "system" };
			}
			return m;
		});
		if (!changed) return undefined;
		return { ...payload, messages };
	});
}
