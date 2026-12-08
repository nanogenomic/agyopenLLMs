#!/usr/bin/env python3
"""Zero-restart drain, hot-swap, LoRA, and runtime plugin control for SGLang (:8014 & :8012).

Uses SGLang's verified OpenAPI endpoints (`pause_generation` with `mode=retract|in_place|abort`,
`continue_generation`, `begin_weight_update`, `update_weights_from_disk`, `end_weight_update`,
`load_lora_adapter`, `unload_lora_adapter`, `flush_cache`) plus the server's local Unix-socket
`hot_plugin_manager` control plane (`/tmp/sglang_hot_plugins_<port>.sock`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.request

PORT_MAP: dict[int, dict[str, str]] = {
    8014: {"name": "qwen4", "model": "qwen4-35b-a3b", "host": os.environ.get("SGLANG_HOST", "127.0.0.1")},
    8012: {"name": "flash-next", "model": "qwen38-flash-next", "host": os.environ.get("SGLANG_HOST", "127.0.0.1")},
}


def _headers(admin_key: str | None = None) -> dict[str, str]:
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    key = admin_key or os.environ.get("SGLANG_ADMIN_API_KEY", "").strip()
    if key:
        h["Authorization"] = f"Bearer {key}"
    return h


def _http_req(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    *,
    admin_key: str | None = None,
    timeout_s: float = 15.0,
) -> tuple[int, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=_headers(admin_key))
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = body
        return exc.code, {"error": f"HTTP {exc.code}", "detail": parsed}
    except Exception as exc:
        return 0, {"error": type(exc).__name__, "detail": str(exc)[:300]}


def parse_live_metrics(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for ln in (text or "").splitlines():
        if ln.startswith("#"):
            continue
        for key, field in (
            ("sglang:num_running_reqs", "running_reqs"),
            ("sglang:num_queue_reqs", "queued_reqs"),
            ("sglang:gen_throughput", "gen_throughput_tok_s"),
            ("sglang:token_usage", "token_usage"),
            ("sglang:spec_accept_length", "spec_accept_length"),
        ):
            if ln.startswith(key + "{") and 'priority=""' in ln:
                m = re.search(r"\s([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)$", ln.strip())
                if m:
                    out[field] = float(m.group(1))
    return out


def fetch_port_status(port: int, *, admin_key: str | None = None, check_plugins: bool = True) -> dict[str, Any]:
    meta = PORT_MAP[port]
    base = f"http://{meta['host']}:{port}"
    hc, _ = _http_req("GET", f"{base}/health", timeout_s=3.0)
    sc, sinfo = _http_req("GET", f"{base}/get_server_info", admin_key=admin_key, timeout_s=3.0)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    metrics: dict[str, float] = {}
    try:
        with opener.open(urllib.request.Request(f"{base}/metrics"), timeout=3.0) as resp:
            metrics = parse_live_metrics(resp.read(262144).decode("utf-8", "replace"))
    except Exception:
        pass
    plugins: Any = None
    if check_plugins:
        plugins = call_plugin_socket(port, {"action": "status"})
    return {
        "port": port,
        "name": meta["name"],
        "healthy": 200 <= hc < 300,
        "model_path": sinfo.get("model_path") if isinstance(sinfo, dict) else None,
        "served_model_name": sinfo.get("served_model_name") if isinstance(sinfo, dict) else None,
        "enable_lora": sinfo.get("enable_lora") if isinstance(sinfo, dict) else None,
        "max_loras_per_batch": sinfo.get("max_loras_per_batch") if isinstance(sinfo, dict) else None,
        "speculative_algorithm": sinfo.get("speculative_algorithm") if isinstance(sinfo, dict) else None,
        "speculative_draft_model_path": sinfo.get("speculative_draft_model_path") if isinstance(sinfo, dict) else None,
        "metrics": metrics,
        "hot_plugins": plugins,
        "server_info_code": sc,
    }


def call_plugin_socket(port: int, cmd_obj: dict[str, Any]) -> dict[str, Any]:
    """Query `/tmp/sglang_hot_plugins_<port>.sock` on Zeta cleanly without exposing shell injection."""
    payload_b64 = __import__("base64").b64encode(json.dumps(cmd_obj).encode("utf-8")).decode("ascii")
    remote_py = (
        "import base64,glob,json,os,re,socket; "
        f"socks=sorted(glob.glob('/tmp/sglang_hot_plugins_{int(port)}*.sock')); "
        "req=base64.b64decode('" + payload_b64 + "'); "
        "out=[]; "
        "\nfor sp in socks:\n"
        "  m=re.search(r'_pid(\\d+)\\.sock$', sp)\n"
        "  if m and not os.path.exists(f'/proc/{m.group(1)}'):\n"
        "    try: os.unlink(sp)\n"
        "    except OSError: pass\n"
        "    continue\n"
        "  try:\n"
        "    s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); s.settimeout(3.0); s.connect(sp); s.sendall(req+b'\\n'); "
        "    buf=b'';\n"
        "    while True:\n"
        "      ch=s.recv(65536)\n"
        "      if not ch: break\n"
        "      buf+=ch\n"
        "      if b'\\n' in buf: break\n"
        "    s.close(); out.append({'socket': sp, 'reply': json.loads(buf.decode('utf-8','replace'))})\n"
        "  except Exception as e:\n"
        "    out.append({'socket': sp, 'error': str(e)})\n"
        "print(json.dumps({'ok': bool(out), 'sockets': out}))"
    )
    try:
        p = subprocess.run(
            ([ "ssh", "-o", "BatchMode=yes", "-o", "ControlMaster=no", os.environ["SGLANG_SSH_HOST"], "python3", "-" ] if os.environ.get("SGLANG_SSH_HOST") else ["python3", "-"]),
            input=remote_py,
            text=True,
            capture_output=True,
            timeout=10,
        )
        if p.returncode == 0 and p.stdout.strip():
            return json.loads(p.stdout.strip())
        return {"ok": False, "error": (p.stderr or p.stdout or f"rc={p.returncode}").strip()[:240]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def drain_port(port: int, *, timeout_s: float = 60.0, pause_mode: str = "retract", admin_key: str | None = None) -> dict[str, Any]:
    meta = PORT_MAP[port]
    base = f"http://{meta['host']}:{port}"
    t0 = time.monotonic()
    last_m: dict[str, float] = {}
    while True:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(urllib.request.Request(f"{base}/metrics"), timeout=3.0) as resp:
                last_m = parse_live_metrics(resp.read(262144).decode("utf-8", "replace"))
        except Exception:
            last_m = {}
        r = int(round(last_m.get("running_reqs", -1)))
        q = int(round(last_m.get("queued_reqs", -1)))
        if r == 0 and q == 0:
            break
        if (time.monotonic() - t0) >= timeout_s:
            return {"ok": False, "drained": False, "elapsed_s": round(time.monotonic() - t0, 2), "metrics": last_m}
        time.sleep(0.5)

    pause_res: Any = None
    if pause_mode != "none":
        code, body = _http_req("POST", f"{base}/pause_generation", {"mode": pause_mode}, admin_key=admin_key, timeout_s=10.0)
        pause_res = {"code": code, "body": body}
        if not (200 <= code < 300):
            return {"ok": False, "drained": True, "pause": pause_res, "metrics": last_m}
    return {"ok": True, "drained": True, "elapsed_s": round(time.monotonic() - t0, 2), "pause": pause_res, "metrics": last_m}


def resume_port(port: int, *, torch_empty_cache: bool = True, admin_key: str | None = None) -> dict[str, Any]:
    meta = PORT_MAP[port]
    base = f"http://{meta['host']}:{port}"
    code, body = _http_req(
        "POST",
        f"{base}/continue_generation",
        {"torch_empty_cache": bool(torch_empty_cache)},
        admin_key=admin_key,
        timeout_s=15.0,
    )
    hcode, hbody = _http_req("GET", f"{base}/health", timeout_s=5.0)
    return {"ok": (200 <= code < 300) and (200 <= hcode < 300), "continue": {"code": code, "body": body}, "health_code": hcode}


def _sanity_generate(port: int) -> dict[str, Any]:
    meta = PORT_MAP[port]
    base = f"http://{meta['host']}:{port}"
    code, body = _http_req(
        "POST",
        f"{base}/v1/chat/completions",
        {
            "model": meta["model"],
            "messages": [{"role": "user", "content": "Reply with one word: READY"}],
            "max_tokens": 12,
            "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout_s=30.0,
    )
    txt = ""
    if isinstance(body, dict):
        txt = str((((body.get("choices") or [{}])[0]).get("message") or {}).get("content") or "")
    return {"ok": (200 <= code < 300) and bool(txt.strip()), "code": code, "text": txt.strip()}


def swap_weights_disk(
    port: int,
    model_path: str,
    *,
    rollback_path: str | None = None,
    selector: str = "target",
    recapture_cuda_graph: bool = False,
    drain_timeout_s: float = 60.0,
    admin_key: str | None = None,
) -> dict[str, Any]:
    meta = PORT_MAP[port]
    base = f"http://{meta['host']}:{port}"
    steps: dict[str, Any] = {}

    dr = drain_port(port, timeout_s=drain_timeout_s, pause_mode="retract", admin_key=admin_key)
    steps["drain_and_pause"] = dr
    if not dr.get("ok"):
        return {"ok": False, "stage": "drain_and_pause", "steps": steps}

    def _apply(target_path: str) -> tuple[bool, dict[str, Any]]:
        tr: dict[str, Any] = {}
        c1, b1 = _http_req("POST", f"{base}/begin_weight_update", {"selector": selector}, admin_key=admin_key, timeout_s=30.0)
        tr["begin"] = {"code": c1, "body": b1}
        c2, b2 = _http_req(
            "POST",
            f"{base}/update_weights_from_disk",
            {
                "model_path": target_path,
                "flush_cache": True,
                "abort_all_requests": False,
                "recapture_cuda_graph": bool(recapture_cuda_graph),
                "keep_pause": False,
            },
            admin_key=admin_key,
            timeout_s=300.0,
        )
        tr["update_disk"] = {"code": c2, "body": b2}
        c3, b3 = _http_req("POST", f"{base}/end_weight_update", {}, admin_key=admin_key, timeout_s=60.0)
        tr["end"] = {"code": c3, "body": b3}
        res = resume_port(port, admin_key=admin_key)
        tr["resume"] = res
        ok = (200 <= c1 < 300) and (200 <= c2 < 300) and (200 <= c3 < 300) and bool(res.get("ok"))
        if ok:
            san = _sanity_generate(port)
            tr["sanity"] = san
            ok = bool(san.get("ok"))
        return ok, tr

    ok, main_tr = _apply(model_path)
    steps["apply"] = main_tr
    if ok:
        return {"ok": True, "port": port, "model_path": model_path, "steps": steps}

    if rollback_path:
        _http_req("POST", f"{base}/pause_generation", {"mode": "retract"}, admin_key=admin_key, timeout_s=10.0)
        rb_ok, rb_tr = _apply(rollback_path)
        steps["rollback"] = {"ok": rb_ok, "trace": rb_tr}
    else:
        resume_port(port, admin_key=admin_key)
    return {"ok": False, "port": port, "model_path": model_path, "steps": steps}


def cmd_status(args: argparse.Namespace) -> int:
    ports = [8014, 8012] if args.port == "all" else [int(args.port)]
    res = [fetch_port_status(p, admin_key=args.admin_key, check_plugins=not args.no_plugins) for p in ports]
    print(json.dumps({"ok": all(r["healthy"] for r in res), "engines": res}, indent=2))
    return 0


def cmd_drain(args: argparse.Namespace) -> int:
    res = drain_port(int(args.port), timeout_s=args.timeout, pause_mode=args.pause_mode, admin_key=args.admin_key)
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 2


def cmd_resume(args: argparse.Namespace) -> int:
    res = resume_port(int(args.port), admin_key=args.admin_key)
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 2


def cmd_swap(args: argparse.Namespace) -> int:
    res = swap_weights_disk(
        int(args.port),
        args.model_path,
        rollback_path=args.rollback_path,
        selector=args.selector,
        recapture_cuda_graph=bool(args.recapture_cuda_graph),
        drain_timeout_s=args.timeout,
        admin_key=args.admin_key,
    )
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 2


def cmd_lora(args: argparse.Namespace) -> int:
    port = int(args.port)
    base = f"http://{PORT_MAP[port]['host']}:{port}"
    st = fetch_port_status(port, admin_key=args.admin_key, check_plugins=False)
    if not st.get("enable_lora"):
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "lora_pool_not_enabled_on_live_engine",
                    "port": port,
                    "enable_lora": st.get("enable_lora"),
                    "hint": "Stage --enable-lora --max-lora-rank 32 --max-loras-per-batch 3 --lora-backend triton at startup once, then /load_lora_adapter hot-swaps zero-restart.",
                },
                indent=2,
            )
        )
        return 2
    if args.lora_cmd == "load":
        code, body = _http_req(
            "POST",
            f"{base}/load_lora_adapter",
            {"lora_name": args.name, "lora_path": args.path, "pinned": bool(args.pinned)},
            admin_key=args.admin_key,
            timeout_s=30.0,
        )
    else:
        code, body = _http_req(
            "POST",
            f"{base}/unload_lora_adapter",
            {"lora_name": args.name},
            admin_key=args.admin_key,
            timeout_s=30.0,
        )
    ok = 200 <= code < 300
    print(json.dumps({"ok": ok, "code": code, "body": body}, indent=2))
    return 0 if ok else 2


def cmd_plugin(args: argparse.Namespace) -> int:
    port = int(args.port)
    if args.plugin_cmd == "list":
        res = call_plugin_socket(port, {"action": "status"})
    elif args.plugin_cmd in ("enable", "disable"):
        res = call_plugin_socket(port, {"action": "set", "name": args.name, "enabled": args.plugin_cmd == "enable"})
    elif args.plugin_cmd == "reload":
        res = call_plugin_socket(port, {"action": "reload", "name": args.name, "ckpt_path": args.ckpt})
    else:
        return 2
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sglang-hotswap-ctl", description="Zero-restart drain, hot-swap & plugin control for SGLang")
    p.add_argument("--admin-key", default=None)
    sub = p.add_subparsers(dest="subcmd", required=True)

    ps = sub.add_parser("status")
    ps.add_argument("--port", default="all", choices=("8014", "8012", "all"))
    ps.add_argument("--no-plugins", action="store_true")
    ps.set_defaults(func=cmd_status)

    pd = sub.add_parser("drain")
    pd.add_argument("--port", required=True, choices=("8014", "8012"))
    pd.add_argument("--timeout", type=float, default=60.0)
    pd.add_argument("--pause-mode", default="retract", choices=("retract", "in_place", "abort", "none"))
    pd.set_defaults(func=cmd_drain)

    pr = sub.add_parser("resume")
    pr.add_argument("--port", required=True, choices=("8014", "8012"))
    pr.set_defaults(func=cmd_resume)

    pw = sub.add_parser("swap-weights")
    pw.add_argument("--port", required=True, choices=("8014", "8012"))
    pw.add_argument("--model-path", required=True)
    pw.add_argument("--rollback-path", default=None)
    pw.add_argument("--selector", default="target", choices=("target", "draft", "all"))
    pw.add_argument("--recapture-cuda-graph", action="store_true")
    pw.add_argument("--timeout", type=float, default=60.0)
    pw.set_defaults(func=cmd_swap)

    pl = sub.add_parser("lora")
    plsub = pl.add_subparsers(dest="lora_cmd", required=True)
    pll = plsub.add_parser("load")
    pll.add_argument("--port", required=True, choices=("8014", "8012"))
    pll.add_argument("--name", required=True)
    pll.add_argument("--path", required=True)
    pll.add_argument("--pinned", action="store_true")
    pll.set_defaults(func=cmd_lora)
    plu = plsub.add_parser("unload")
    plu.add_argument("--port", required=True, choices=("8014", "8012"))
    plu.add_argument("--name", required=True)
    plu.set_defaults(func=cmd_lora)

    pp = sub.add_parser("plugin")
    ppsub = pp.add_subparsers(dest="plugin_cmd", required=True)
    ppl = ppsub.add_parser("list")
    ppl.add_argument("--port", default="8014", choices=("8014", "8012"))
    ppl.set_defaults(func=cmd_plugin)
    for act in ("enable", "disable"):
        ppa = ppsub.add_parser(act)
        ppa.add_argument("name")
        ppa.add_argument("--port", default="8014", choices=("8014", "8012"))
        ppa.set_defaults(func=cmd_plugin)
    ppr = ppsub.add_parser("reload")
    ppr.add_argument("name")
    ppr.add_argument("--ckpt", required=True)
    ppr.add_argument("--port", default="8014", choices=("8014", "8012"))
    ppr.set_defaults(func=cmd_plugin)
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
