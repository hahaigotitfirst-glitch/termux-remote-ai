"""Zmux Intelligence Layer: local tool discovery, guarded dispatch and recovery guidance.
Stdlib only. No shell execution, network access, package installs or auth changes.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9_]+")
META_TOOLS = {"zmux_search", "zmux_run", "zmux_health", "zmux_recovery"}
SYNONYMS = {
    "screen": {"screenshot", "display", "capture"},
    "picture": {"screenshot", "camera", "image"},
    "tap": {"ui_tap", "ui_tap_text", "touch"},
    "click": {"ui_tap", "ui_tap_text"},
    "swipe": {"ui_swipe", "ui_scroll"},
    "scroll": {"ui_scroll", "ui_swipe"},
    "keyboard": {"ui_key", "ui_type"},
    "text": {"ui_type", "clipboard"},
    "phone": {"device_info", "battery", "app_current"},
    "internet": {"network"},
    "wifi": {"network", "svc"},
    "files": {"fs_read", "fs_write", "fs_list", "fs_stat"},
    "terminal": {"termux_exec", "shell"},
    "logs": {"logcat", "job_out"},
    "diagnose": {"selftest", "processes", "logcat"},
}


def _tokens(value):
    return set(TOKEN_RE.findall(str(value or "").lower()))


def _score(query_tokens, name, description):
    name_tokens = _tokens(name)
    desc_tokens = _tokens(description)
    score = 0.0
    for token in query_tokens:
        if token in name_tokens:
            score += 5.0
        elif token in desc_tokens:
            score += 1.5
        elif any(token in part or part in token for part in name_tokens if len(token) > 2):
            score += 1.0
    return score


def search_tools(tools, query, limit=8):
    q = _tokens(query)
    if not q:
        return []
    expanded = set(q)
    for token in q:
        expanded.update(SYNONYMS.get(token, ()))
    found = []
    for name, item in tools.items():
        if name in META_TOOLS:
            continue
        score = _score(expanded, name, item.desc)
        if score <= 0:
            continue
        found.append({
            "name": name,
            "description": item.desc,
            "inputSchema": item.schema,
            "kind": item.kind,
            "destructive": bool(item.destructive),
            "score": round(score, 2),
        })
    found.sort(key=lambda x: (-x["score"], x["name"]))
    return found[:max(1, min(int(limit), 25))]


def recovery_plan(error, tool_name=""):
    signal = (str(error or "") + " " + str(tool_name or "")).lower()
    if any(x in signal for x in ("timeout", "timed out", "deadline")):
        category = "timeout_or_unknown_completion"
        steps = [
            "Do not blindly retry: first determine whether the original operation completed.",
            "For background work, inspect job_list, then job_out for its job_id.",
            "For phone/UI actions, inspect screenshot or ui_tree to verify current state.",
            "Retry only if the action is idempotent or its completion state is known.",
        ]
        tools = ["job_list", "job_out", "screenshot", "ui_tree"]
    elif any(x in signal for x in ("connect", "offline", "refused", "unreachable", "session")):
        category = "connection_or_session"
        steps = [
            "Run selftest and inspect the server health endpoint/status.",
            "Check whether the expected Zmux process and port are still present.",
            "Read the recent server log before changing configuration.",
            "Preserve the current pairing/auth configuration; do not rotate credentials as a first response.",
        ]
        tools = ["selftest", "processes", "logcat"]
    elif any(x in signal for x in ("permission", "denied", "readonly", "read-only", "approval")):
        category = "permission_or_policy"
        steps = [
            "Inspect the exact tool's kind, destructive flag and current server policy.",
            "Check Android permission/ADB authorization without changing it.",
            "If physical approval is required, request it through the existing approval flow.",
            "Never bypass read-only mode or physical approval to force success.",
        ]
        tools = ["selftest", "app_info", "help"]
    elif any(x in signal for x in ("file", "path", "no such", "not found", "write", "corrupt")):
        category = "filesystem_or_artifact"
        steps = [
            "Verify the exact path and metadata with fs_stat/fs_list.",
            "Read the affected file and inspect its backup before restoring anything.",
            "Write changes to a separate temporary file, validate it, then replace atomically.",
            "Do not overwrite the only known-good copy.",
        ]
        tools = ["fs_stat", "fs_list", "fs_read"]
    else:
        category = "unclassified"
        steps = [
            "Capture the exact error and identify the failing tool and arguments.",
            "Run selftest, then inspect the recent server log and audit record.",
            "Check the relevant tool schema before correcting arguments.",
            "Make the smallest reversible change and verify the result before proceeding.",
        ]
        tools = ["selftest", "help", "logcat", "processes"]
    return {"category": category, "tool_name": tool_name or None,
            "recommended_diagnostics": tools, "steps": steps,
            "automatic_retry": False, "automatic_restart": False}


def register(tool, text, tools, dispatch, root, config):
    state_dir = Path(root) / "state"
    journal = state_dir / "intelligence.jsonl"

    @tool("zmux_search", "Search the existing Zmux tool catalogue by intent. Returns ranked tools and their exact schemas.",
          {"query": ("string", "What you want to do"),
           "limit": ("integer", "Maximum results (1-25)", 8, 1)})
    def zmux_search(args):
        rows = search_tools(tools, args.get("query", ""), args.get("limit", 8))
        return text(json.dumps({"query": args.get("query", ""), "results": rows},
                               ensure_ascii=False))

    @tool("zmux_run", "Run one discovered existing Zmux tool by name. The original tool's policy, read-only checks and approval flow remain authoritative.",
          {"name": ("string", "Exact tool name returned by zmux_search"),
           "arguments_json": ("string", "JSON object matching that tool's schema", "{}")})
    def zmux_run(args):
        name = str(args.get("name", "")).strip()
        if not name or name in META_TOOLS or name.startswith("zmux_"):
            return {"content": [{"type": "text", "text": "Rejected: choose a non-meta tool returned by zmux_search."}], "isError": True}
        if name not in tools:
            return {"content": [{"type": "text", "text": "Rejected: unknown tool. Search the catalogue first."}], "isError": True}
        raw = args.get("arguments_json", "{}")
        if not isinstance(raw, str) or len(raw) > 16384:
            return {"content": [{"type": "text", "text": "Rejected: arguments_json must be a JSON string under 16 KiB."}], "isError": True}
        try:
            payload = json.loads(raw or "{}")
        except (TypeError, ValueError) as exc:
            return {"content": [{"type": "text", "text": "Invalid JSON arguments: " + str(exc)}], "isError": True}
        if not isinstance(payload, dict):
            return {"content": [{"type": "text", "text": "Rejected: arguments_json must decode to an object."}], "isError": True}
        started = time.monotonic()
        ok, error = False, ""
        try:
            result = dispatch(name, payload)
            ok = not bool(result.get("isError")) if isinstance(result, dict) else True
            return result
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            try:
                state_dir.mkdir(parents=True, exist_ok=True)
                record = {"ts": time.time(), "tool": name, "ok": ok,
                          "duration_ms": round((time.monotonic() - started) * 1000, 1),
                          "error": error[:240]}
                with journal.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                pass

    @tool("zmux_health", "Read-only status of the Zmux intelligence layer and current tool registry.")
    def zmux_health(args):
        return text(json.dumps({
            "ok": True,
            "layer": "zmux-intelligence",
            "registered_tools": len(tools),
            "meta_tools": sorted(META_TOOLS),
            "readonly": bool(config.get("readonly")),
            "approval_required": bool(config.get("approval_required")),
            "journal": str(journal),
            "recovery_policy": "diagnose-first; no blind retries or automatic restarts",
        }, ensure_ascii=False))

    @tool("zmux_recovery", "Generate a safe evidence-first recovery runbook for a Zmux error. Never executes recovery actions automatically.",
          {"error": ("string", "Exact error message or symptom"),
           "tool_name": ("string", "Failing tool name", "")})
    def zmux_recovery(args):
        return text(json.dumps(recovery_plan(args.get("error", ""), args.get("tool_name", "")),
                               ensure_ascii=False))
