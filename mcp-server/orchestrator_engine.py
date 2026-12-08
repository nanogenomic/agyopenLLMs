#!/usr/bin/env python3
"""Recursive Multi-Turn Orchestration & Multi-Card Subtree Manager (`orchestrator_engine.py`).

Separates focused single-agent execution (`mode="single"`) from autonomous
multi-wave orchestration (`mode="orchestrate"`) that spawns focused child
subagents across N GPU cards, reacts to child results, self-heals raw tool-call
leaks, enforces depth & child-count guardrails, and keeps going across turns
until verified completion.
"""
from __future__ import annotations

import re
from collections import deque
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ORCHESTRATOR_ROLES = frozenset({"orchestrator", "coordinator"})
VALID_MODES = frozenset({"auto", "single", "orchestrate", "midthink", "hyperthink", "interleaved"})
HARD_MAX_DEPTH = 3
DEFAULT_MAX_DEPTH = 2
DEFAULT_MAX_CHILDREN = 16
DEFAULT_MAX_WAVES = 6

_TRIVIAL_CHECK_PART_RE = re.compile(
    r"^\s*(?:true|:|exit(?:\s+0)?|echo\b.*|printf\b.*|test\s+1(?:\s*-eq\s*1)?|\[\s*1\s*\]|/(?:usr/)?bin/true)\s*;?\s*$",
    re.I,
)


def is_trivial_done_check(cmd: str) -> bool:
    """Reject placeholder done-check commands (`true`, `echo ok`, `exit 0`) that always pass."""
    s = (cmd or "").strip()
    if not s:
        return True
    parts = [p.strip() for p in re.split(r"&&|;|\n", s) if p.strip()]
    return not parts or all(_TRIVIAL_CHECK_PART_RE.match(p) for p in parts)


def build_ephemeral_goal_gestalt_anchor(
    *,
    objective: str,
    done_check: str = "",
    role: str = "implementer",
    wave_idx: int = 1,
    last_status: str = "",
    blocker: str = "",
) -> str:
    """Compact bottom-of-context sandwich anchor (never mutates messages[0] / top charter)."""
    obj_s = re.sub(r"\s+", " ", str(objective or "")).strip()[:220]
    chk_s = re.sub(r"\s+", " ", str(done_check or "")).strip()[:220]
    lines = [
        f"<live_anchor role=\"{role}\" wave=\"{max(1, int(wave_idx))}\">",
        f"North-Star Objective: {obj_s}",
    ]
    if last_status:
        status_s = re.sub(r"\s+", " ", str(last_status)).strip()[:180]
        lines.append(f"Last Check/State: {status_s}")
    if blocker:
        blocker_s = re.sub(r"\s+", " ", str(blocker)).strip()[:180]
        lines.append(f"Active Blocker: {blocker_s}")
    lines.append(f"Mandatory Done-Check: {chk_s or '(verify real tests/receipts cleanly; do NOT stop on partial completions)'}")
    lines.append(
        "Invariant & Gestalt Check: NEVER declare DONE on partial work; advance true objective & Done-Check cleanly (no polling loops or proxy shortcuts)."
    )
    lines.append("</live_anchor>")
    return "\n".join(lines)

# Matches raw tool-call XML/markup emitted directly as assistant text when a
# local model failed to invoke the native tool-calling schema (e.g. `<tool_call><function=bash>`).
_RAW_TOOL_CALL_LEAK_RE = re.compile(
    r"(?:<\s*tool_call\b|<\s*function\s*=\s*[a-zA-Z0-9_-]+|<\s*parameter\s*=\s*[a-zA-Z0-9_-]+|\"tool_call\"\s*:\s*\{)",
    re.I,
)

TERMINAL_STATUSES = frozenset({"done", "done_empty", "turn_cap", "timeout", "cancelled", "error"})


def resolve_execution_mode(
    role: str,
    mode: str = "auto",
    *,
    depth: int = 0,
    max_depth: int = DEFAULT_MAX_DEPTH,
    read_only: bool = False,
) -> Tuple[str, int, int]:
    """Resolve effective execution mode (`single` vs `orchestrate`) with hard recursion bounds."""
    role_l = (role or "implementer").strip().lower()
    mode_l = (mode or "auto").strip().lower()
    if mode_l not in VALID_MODES:
        mode_l = "auto"

    d = max(0, int(depth))
    md = max(0, min(int(max_depth), HARD_MAX_DEPTH))

    if mode_l == "single":
        return "single", d, md

    if mode_l == "interleaved":
        return ("midthink", d, md)

    if mode_l in ("midthink", "hyperthink"):
        return (mode_l, d, md)

    if mode_l == "orchestrate":
        # Read-only roles cannot orchestrate writable trees unless explicitly writable;
        # and any agent at depth >= max_depth MUST execute as a leaf (`single`) to prevent infinite recursion.
        if d >= md:
            return "single", d, md
        return "orchestrate", d, md

    # mode == "auto"
    if role_l in ORCHESTRATOR_ROLES and not read_only and d < md:
        return "orchestrate", d, md
    return "single", d, md


def compute_in_flight_reservations(jobs_map: Dict[str, Any]) -> Dict[str, int]:
    """Count currently running/queued jobs per card_id and alias to prevent fanout stampedes."""
    counts: Dict[str, int] = {}
    for j in (jobs_map or {}).values():
        if not isinstance(j, dict):
            continue
        if str(j.get("status") or "") not in ("running", "queued"):
            continue
        routing = j.get("routing") or {}
        cid = str(j.get("card_id") or routing.get("card_id") or "").strip()
        alias = str(j.get("model") or routing.get("resolved_alias") or "").strip()
        if cid:
            counts[cid] = counts.get(cid, 0) + 1
        if alias and alias != cid:
            counts[alias] = counts.get(alias, 0) + 1
    return counts


# Matches explicit mid-session raw tool-call leaks even after earlier tools ran
# (e.g. Qwen4 SGLang emitting `<tool_call> <function=bash>` at high turn depth).
_MID_SESSION_TOOL_LEAK_RE = re.compile(
    r"<\s*tool_call\s*>\s*<\s*function\s*=\s*[a-zA-Z0-9_-]+",
    re.I,
)
_FENCED_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")


def detect_raw_tool_call_leak(
    answer: str,
    tool_calls: Sequence[str],
    *,
    allow_mid_session: bool = False,
) -> bool:
    """Return True if the model printed raw `<tool_call>` markup instead of calling tools natively.

    When `allow_mid_session=True`, also catches late-turn leaks (`<tool_call> <function=...>`)
    outside fenced code blocks when no `SUBAGENT_RECEIPT` was produced.
    """
    txt = (answer or "").strip()
    if not txt:
        return False
    if not tool_calls:
        return bool(_RAW_TOOL_CALL_LEAK_RE.search(txt))
    if not allow_mid_session:
        return False
    if "SUBAGENT_RECEIPT" in txt:
        return False
    stripped = _FENCED_CODE_BLOCK_RE.sub("", txt)
    return bool(_MID_SESSION_TOOL_LEAK_RE.search(stripped))


_VERIFIER_THEATER_ROLES = frozenset({"verifier", "auditor"})
_VERIFY_PASS_CLAIM_RE = re.compile(
    r"(?i)(?:\bVERIFY_PASS\b|\ball\s+(?:\d+\s+)?tests?\s+pass(?:ed)?\b|\bpytest\s+passed\b|\b100%\s+pass\b|\brc\s*=\s*0\b|\bexit\s+code\s*0\b)"
)
_STATIC_DISCLAIMER_RE = re.compile(r"(?i)\b(?:STATIC_REVIEW_ONLY|STATIC_REVIEW_PASS|not\s+executed|could\s+not\s+run|static\s+inspection\s+only)\b")


def detect_verifier_theater(
    role: str,
    answer: str,
    tool_calls: Sequence[str],
    *,
    done_check_passed: Optional[bool] = None,
) -> bool:
    """Return True if a verifier/auditor claims runtime VERIFY_PASS with zero bash execution."""
    if (role or "").strip().lower() not in _VERIFIER_THEATER_ROLES:
        return False
    if done_check_passed is True:
        return False
    txt = (answer or "").strip()
    if not txt or _STATIC_DISCLAIMER_RE.search(txt):
        return False
    if not _VERIFY_PASS_CLAIM_RE.search(txt):
        return False
    ran_bash = any(str(t).strip().lower() in ("bash", "run_command", "shell", "exec") for t in (tool_calls or []))
    return not ran_bash


def count_direct_and_descendant_children(
    jobs_map: Dict[str, Any],
    parent_job_id: str,
) -> Tuple[int, List[str]]:
    """Return `(total_descendants, direct_child_ids)` for `parent_job_id`."""
    if not parent_job_id:
        return 0, []
    children_by_parent: Dict[str, List[str]] = {}
    for jid, j in (jobs_map or {}).items():
        if not isinstance(j, dict):
            continue
        p = str(j.get("parent_job_id") or "").strip()
        if p:
            children_by_parent.setdefault(p, []).append(str(jid))

    direct = list(children_by_parent.get(parent_job_id, []))
    visited: Set[str] = set()
    q: deque[str] = deque(direct)
    while q:
        cur = q.popleft()
        if cur in visited:
            continue
        visited.add(cur)
        for nxt in children_by_parent.get(cur, []):
            if nxt not in visited:
                q.append(nxt)
    return len(visited), direct


def check_child_budget(
    jobs_map: Dict[str, Any],
    parent_job_id: Optional[str],
) -> Tuple[bool, str]:
    """Enforce per-orchestrator `max_children` and `depth <= max_depth` safety limits."""
    if not parent_job_id:
        return True, ""
    parent = (jobs_map or {}).get(parent_job_id)
    if not isinstance(parent, dict):
        return True, ""

    p_depth = int(parent.get("depth") or 0)
    p_max_depth = int(parent.get("max_depth") if parent.get("max_depth") is not None else DEFAULT_MAX_DEPTH)
    if p_depth + 1 > p_max_depth:
        return (
            False,
            f"Recursion depth limit reached: parent `{parent_job_id}` is at depth={p_depth} (max_depth={p_max_depth}).",
        )

    p_max_children = int(parent.get("max_children") or DEFAULT_MAX_CHILDREN)
    total_desc, _ = count_direct_and_descendant_children(jobs_map, parent_job_id)
    if total_desc >= p_max_children:
        return (
            False,
            f"Child budget exhausted for `{parent_job_id}`: {total_desc}/{p_max_children} descendant subagents already spawned.",
        )
    return True, ""


def collect_subtree_job_ids(jobs_map: Dict[str, Any], root_job_id: str) -> List[str]:
    """Return `[root_job_id, ...all descendant job_ids]` in BFS order."""
    children_by_parent: Dict[str, List[str]] = {}
    for jid, j in (jobs_map or {}).items():
        if not isinstance(j, dict):
            continue
        p = str(j.get("parent_job_id") or "").strip()
        if p:
            children_by_parent.setdefault(p, []).append(str(jid))

    ordered: List[str] = []
    seen: Set[str] = set()
    q: deque[str] = deque([root_job_id])
    while q:
        cur = q.popleft()
        if cur in seen:
            continue
        seen.add(cur)
        ordered.append(cur)
        for ch in children_by_parent.get(cur, []):
            if ch not in seen:
                q.append(ch)
    return ordered


def build_job_tree(jobs_map: Dict[str, Any], root_job_id: Optional[str] = None, limit: int = 40) -> Dict[str, Any]:
    """Build structured multi-card parent->child->grandchild execution tree + card breakdown."""
    children_by_parent: Dict[str, List[str]] = {}
    all_ids: List[str] = []
    for jid, j in (jobs_map or {}).items():
        if not isinstance(j, dict):
            continue
        all_ids.append(str(jid))
        p = str(j.get("parent_job_id") or "").strip()
        if p and p in jobs_map:
            children_by_parent.setdefault(p, []).append(str(jid))

    def _sort_key(jid: str) -> float:
        return float((jobs_map.get(jid) or {}).get("started_epoch") or 0.0)

    for p in children_by_parent:
        children_by_parent[p].sort(key=_sort_key)

    card_counts: Dict[str, int] = {}
    status_counts: Dict[str, int] = {}

    def _node(jid: str, seen: Set[str]) -> Dict[str, Any]:
        seen.add(jid)
        j = jobs_map.get(jid) or {}
        routing = j.get("routing") or {}
        card = str(j.get("card_id") or routing.get("card_id") or j.get("model") or "unknown")
        st = str(j.get("status") or "unknown")
        card_counts[card] = card_counts.get(card, 0) + 1
        status_counts[st] = status_counts.get(st, 0) + 1
        kids = [_node(ch, seen) for ch in children_by_parent.get(jid, []) if ch not in seen]
        return {
            "job_id": jid,
            "parent_job_id": j.get("parent_job_id"),
            "role": j.get("role"),
            "mode": j.get("mode") or "single",
            "depth": int(j.get("depth") or 0),
            "card_id": card,
            "model": j.get("model"),
            "model_id": j.get("model_id"),
            "effort": j.get("effort"),
            "status": st,
            "elapsed_s": j.get("elapsed_s", 0.0),
            "done_check_passed": j.get("done_check_passed"),
            "output_sha16": j.get("output_sha16"),
            "task_preview": str(j.get("task_preview") or "")[:120],
            "children": kids,
        }

    if root_job_id:
        roots = [root_job_id] if root_job_id in jobs_map else []
    else:
        roots = [
            jid for jid in all_ids
            if not str((jobs_map.get(jid) or {}).get("parent_job_id") or "").strip()
            or str((jobs_map.get(jid) or {}).get("parent_job_id") or "").strip() not in jobs_map
        ]
        roots.sort(key=_sort_key, reverse=True)
        roots = roots[: max(1, int(limit))]

    seen_all: Set[str] = set()
    trees = [_node(r, seen_all) for r in roots if r not in seen_all]
    return {
        "root_job_id": root_job_id,
        "roots_count": len(trees),
        "total_nodes": sum(status_counts.values()),
        "cards_used": card_counts,
        "status_counts": status_counts,
        "trees": trees,
    }


def format_job_tree_markdown(tree_data: Dict[str, Any]) -> str:
    """Render concise ASCII/Markdown tree showing multi-card placement and status."""
    lines = [
        f"Swarm Tree: {tree_data['total_nodes']} jobs across {len(tree_data['cards_used'])} card(s) "
        f"| cards={tree_data['cards_used']} | states={tree_data['status_counts']}",
        "",
    ]

    def _walk(node: Dict[str, Any], prefix: str, is_last: bool, is_root: bool) -> None:
        branch = "" if is_root else ("└── " if is_last else "├── ")
        dc = ""
        if node.get("done_check_passed") is True:
            dc = " dc=PASS"
        elif node.get("done_check_passed") is False:
            dc = " dc=FAIL"
        lines.append(
            f"{prefix}{branch}`{node['job_id']}` [{node['status']}] "
            f"role={node['role']} mode={node['mode']} d={node['depth']} "
            f"card=`{node['card_id']}` ({node['model']}/{node['effort']}) "
            f"{node.get('elapsed_s', 0)}s{dc} — {node.get('task_preview', '')[:70]}"
        )
        next_prefix = "" if is_root else (prefix + ("    " if is_last else "│   "))
        kids = node.get("children") or []
        for idx, ch in enumerate(kids):
            _walk(ch, next_prefix, idx == len(kids) - 1, False)

    for root in tree_data.get("trees") or []:
        _walk(root, "", True, True)
    return "\n".join(lines)


def build_orchestrator_protocol_block(
    *,
    job_id: str,
    parent_lane: str,
    depth: int,
    max_depth: int,
    max_children: int,
    max_waves: int,
    topology: str,
    fleet_budget: Optional[Dict[str, Any]] = None,
    subagent_model: str = "auto",
    subagent_effort: str = "auto",
    subagent_backend: str = "auto",
    cli_bin: str = "$HOME/.local/bin/local-subagent-ctl",
) -> str:
    """Generate concise, actionable multi-wave orchestration instructions for `mode="orchestrate"`."""
    budget = fleet_budget or {}
    cards = budget.get("cards") or []
    if cards:
        card_desc = ", ".join(
            f"{c['card_id']}({c['alias']}: {c['free_slots']}/{c['max_slots']} free, caps={','.join(c['capabilities'][:4])})"
            for c in cards
        )
    else:
        card_desc = "multi-card auto-discovery active"

    sub_policy_line = ""
    if any(str(x or "auto").strip().lower() not in ("", "auto") for x in (subagent_model, subagent_effort, subagent_backend)):
        sub_policy_line = (
            f"Configured child subagent defaults: model=`{subagent_model}`, "
            f"effort=`{subagent_effort}`, backend=`{subagent_backend}` "
            "(automatically inherited by spawned subagents unless you explicitly override them per task).\n"
        )

    return (
        "=== RECURSIVE MULTI-CARD ORCHESTRATION MODE ===\n"
        f"You are running in `mode=orchestrate` (job_id=`{job_id}`, depth={depth}/{max_depth}, "
        f"max_children={max_children}, max_waves={max_waves}, topology=`{topology}`).\n"
        f"Live healthy GPU cards: {card_desc}.\n"
        f"{sub_policy_line}"
        "You MUST NOT try to do all multi-part exploration/implementation/verification solo in one flat turn.\n"
        "Instead, drive a multi-turn, multi-wave workflow and KEEP GOING until the objective is verified:\n"
        "1. INTERLEAVED THINK-WHILE-RUNNING & MIDTHINK DISPATCH (WAVE 1): Do NOT think for 30K tokens before delegating, and do NOT block synchronously when you have independent reasoning or synthesis to do!\n"
        "   - For single-card leaves, fire independent `mode=single` workers FIRST with `wait=false` (<200ms). For hard architecture/verification/long-horizon reasoning, dispatch `mode=interleaved` (`midthink`) or `mode=hyperthink` so engines interleave mid-`<think>` forks with deterministic SymPy/Bash/Python oracles!\n"
        "   - Use `--verify-async` / pipelined cross-card verification so Wave N verification on Card B overlaps Wave N+1 execution on Card A rather than ping-ponging serially.\n"
        "   - Immediately continue reasoning or planning Wave 2 in your NEXT `<think>` turn WHILE those workers execute concurrently (`preserve_thinking=true` keeps ~90%+ KV prefix cache hot).\n"
        "   - Call `local_fleet_wait` ONLY at the join barrier when you actually need child outputs.\n"
        "   - Never stop on partial completions: require non-trivial `done_check` exit 0 before emitting `SUBAGENT_RECEIPT: status=DONE`.\n"
        "   - Use native `local_fleet_spawn` / `local_fleet_fanout(wait=false)` / `local_fleet_wait` / `local_fleet_result` / "
        "`local_fleet_send` / `local_fleet_tree` tools when available; otherwise invoke via bash:\n"
        f"     `{cli_bin} spawn --parent-job-id {job_id}"
        + (f" --parent-lane {parent_lane}" if parent_lane else "")
        + f" --topology {topology} --mode single --role <role> --task \"<scoped task>\" [--done-check \"<cmd>\"] [--verify]`\n"
        f"     `{cli_bin} fanout --parent-job-id {job_id}"
        + (f" --parent-lane {parent_lane}" if parent_lane else "")
        + f" --topology {topology} --concurrency 0 --tasks-json '<json array>'`\n"
        f"     `{cli_bin} wait --job-id <id1> --job-id <id2> --timeout 300` and `{cli_bin} result <id>`\n"
        "2. REACT & KEEP GOING (WAVE 2..K): Read every child's actual output & `done_check` status. "
        "If any child fails, leaves gaps, or unlocks the next dependent stage, reuse its KV-cached session with "
        "`send` (`local-subagent-ctl send <child_id> \"<fix>\"`) or spawn the next focused wave. "
        "Never stop after just spawning children — wait for them, verify their work, and iterate until done.\n"
        "3. CROSS-CARD VERIFY & SYNTHESIZE: Before concluding, verify final claims/files/tests, inspect "
        f"`{cli_bin} tree --job-id {job_id}`, and output one grounded synthesis listing child job_ids, "
        "cards used, verified paths/checks, and end with:\n"
        "SUBAGENT_RECEIPT: status=DONE|BLOCKED|NEEDS_DECISION evidence=<paths/checks/child_ids> next=<none|action>\n"
        "=== END ORCHESTRATION MODE ==="
    )


def build_pending_children_followup_prompt(
    parent_job_id: str,
    child_summaries: Sequence[Dict[str, Any]],
    *,
    objective: str = "",
    done_check: str = "",
    wave_idx: int = 1,
) -> str:
    """Build an automatic continuation turn when an orchestrator paused before finishing child synthesis."""
    lines = [
        f"Your spawned child subagents under `{parent_job_id}` have finished! Review their verified outputs below and KEEP GOING:",
        "",
    ]
    for c in child_summaries[:16]:
        ans_prev = str(c.get("answer") or c.get("error") or "").strip().replace("\n", " ")[:400]
        lines.append(
            f"- `{c['job_id']}` role=`{c.get('role')}` card=`{c.get('card_id') or c.get('model')}` "
            f"status=**{c.get('status')}** dc={c.get('done_check_passed')} sha16=`{c.get('output_sha16') or '-'}`: {ans_prev}"
        )
    lines.extend([
        "",
        "If any child failed or more dependent steps remain, fix or dispatch the next wave now. "
        "Otherwise verify everything is complete and emit your final synthesis ending with: "
        "SUBAGENT_RECEIPT: status=DONE|BLOCKED evidence=<paths/checks/child_ids> next=<none|action>",
    ])
    if objective:
        lines.extend([
            "",
            build_ephemeral_goal_gestalt_anchor(
                objective=objective,
                done_check=done_check,
                role="orchestrator",
                wave_idx=wave_idx,
            ),
        ])
    return "\n".join(lines)
