"""Optional Composio API gateway for Zmux (stdlib only)."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://backend.composio.dev/api/v3"
TIMEOUT = 25
MAX_RESPONSE = 1_000_000
_SLUG = re.compile(r"^[A-Z0-9][A-Z0-9_]{1,127}$")
_CACHE = {}
_CACHE_LOCK = threading.RLock()


def _api_key():
    key = os.environ.get("COMPOSIO_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Composio is not configured: add COMPOSIO_API_KEY to ~/.local/share/zmux/config.env")
    return key


def _accounts():
    raw = os.environ.get("COMPOSIO_CONNECTED_ACCOUNTS", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("COMPOSIO_CONNECTED_ACCOUNTS must be a JSON object mapping toolkit slugs to account IDs") from None
    if not isinstance(data, dict):
        raise RuntimeError("COMPOSIO_CONNECTED_ACCOUNTS must be a JSON object")
    result = {}
    for toolkit, account_id in data.items():
        if not isinstance(toolkit, str) or not re.fullmatch(r"[a-z0-9_-]+", toolkit):
            raise RuntimeError("Invalid toolkit key in COMPOSIO_CONNECTED_ACCOUNTS")
        if not isinstance(account_id, str) or not account_id.strip():
            raise RuntimeError("Invalid connected account ID in COMPOSIO_CONNECTED_ACCOUNTS")
        result[toolkit.lower()] = account_id.strip()
    return result


def _request(method, path, payload=None):
    key = _api_key()
    if not path.startswith("/") or ".." in path.split("/"):
        raise ValueError("Invalid Composio API path")
    body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(API + path, data=body, method=method, headers={
        "Accept": "application/json", "x-api-key": key,
        "User-Agent": "Zmux-Composio-MCP/0.1",
        **({"Content-Type": "application/json"} if body is not None else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise RuntimeError("Composio response exceeded the 1 MB safety limit")
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        # Never echo request headers, API keys, or raw provider response bodies.
        messages = {400: "request rejected", 401: "API key rejected", 403: "access denied",
                    404: "resource not found", 408: "request timed out", 429: "rate limited"}
        raise RuntimeError(f"Composio HTTP {exc.code}: {messages.get(exc.code, 'upstream request failed')}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Composio connection failed: {type(exc.reason).__name__}") from None


def _slug(value):
    value = str(value or "").strip().upper()
    if not _SLUG.fullmatch(value):
        raise ValueError("tool_slug must be a valid Composio tool slug")
    return value


def _tool(tool_slug, refresh=False):
    slug = _slug(tool_slug)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(slug)
        if cached and not refresh and now - cached[0] < 300:
            return cached[1]
    query = urllib.parse.urlencode({"toolkit_versions": "latest"})
    data = _request("GET", "/tools/" + urllib.parse.quote(slug, safe="") + "?" + query)
    if not isinstance(data, dict) or data.get("slug", slug) != slug:
        raise RuntimeError("Composio returned an invalid tool definition")
    with _CACHE_LOCK:
        _CACHE[slug] = (now, data)
    return data


def _readonly_hint(spec):
    annotations = spec.get("annotations") if isinstance(spec.get("annotations"), dict) else {}
    if annotations.get("readOnlyHint") is True or spec.get("read_only") is True or spec.get("is_read_only") is True:
        return True
    tags = spec.get("tags") or []
    if isinstance(tags, list) and any(str(tag).lower() in ("readonlyhint", "read_only", "read-only") for tag in tags):
        return True
    allowed = {x.strip().upper() for x in os.environ.get("COMPOSIO_READONLY_TOOLS", "").split(",") if x.strip()}
    return spec.get("slug", "").upper() in allowed


def _account_for(spec, requested=""):
    toolkit = ((spec.get("toolkit") or {}).get("slug") or "").lower()
    accounts = _accounts()
    configured = accounts.get(toolkit)
    if requested:
        requested = str(requested).strip()
        if requested == configured or requested == toolkit:
            if configured:
                return configured
        raise RuntimeError("Requested account is not configured for this toolkit; update COMPOSIO_CONNECTED_ACCOUNTS")
    if configured:
        return configured
    if spec.get("no_auth") is True:
        return None
    raise RuntimeError("No connected account configured for toolkit '" + (toolkit or "unknown") + "'; add it to COMPOSIO_CONNECTED_ACCOUNTS")


def _execute(tool_slug, arguments, account="", readonly_only=False):
    if not isinstance(arguments, dict):
        raise ValueError("arguments must be a JSON object")
    spec = _tool(tool_slug)
    if spec.get("is_deprecated"):
        raise RuntimeError("This Composio tool is deprecated and cannot be executed by Zmux")
    if readonly_only and not _readonly_hint(spec):
        raise RuntimeError("Composio did not mark this tool read-only. It is blocked in Zmux read-only mode; inspect its schema or explicitly allow it in COMPOSIO_READONLY_TOOLS")
    if not readonly_only and os.environ.get("COMPOSIO_ALLOW_WRITES", "0").strip().lower() not in ("1", "true", "yes"):
        raise RuntimeError("Composio write execution is disabled; set COMPOSIO_ALLOW_WRITES=1 and PHONE_MCP_READONLY=0 to opt in")
    account_id = _account_for(spec, account)
    payload = {"arguments": arguments, "version": spec.get("version") or "00000000_00"}
    if account_id:
        payload["connected_account_id"] = account_id
    result = _request("POST", "/tools/execute/" + urllib.parse.quote(_slug(tool_slug), safe=""), payload)
    if isinstance(result, dict) and result.get("successful") is False:
        raise RuntimeError("Composio tool execution failed")
    return result


def register(tool, text, config=None, tools=None):
    config = config or {}
    tools = tools if isinstance(tools, dict) else {}

    @tool("composio_status", "Show Composio gateway configuration without exposing credentials.")
    def status(args):
        accounts = _accounts()
        return text({"configured": bool(os.environ.get("COMPOSIO_API_KEY", "").strip()),
                     "api_key_present": bool(os.environ.get("COMPOSIO_API_KEY", "").strip()),
                     "connected_toolkits": sorted(accounts),
                     "writes_enabled": os.environ.get("COMPOSIO_ALLOW_WRITES", "0").lower() in ("1", "true", "yes"),
                     "api": "Composio API v3"})

    @tool("composio_search_tools", "Search Composio's live tool catalogue. Optionally filter by toolkit slug (for example github or roblox).", {
        "query": ("string", "Search terms; use a toolkit name or action description"),
        "toolkit": ("string", "Optional toolkit slug filter", ""),
        "limit": ("integer", "Maximum results (1-100)", 20, 1),
    })
    def search_tools(args):
        query = str(args.get("query", "")).strip()
        if not query:
            raise ValueError("query cannot be empty")
        if len(query) > 200:
            raise ValueError("query is too long (maximum 200 characters)")
        params = {"query": query, "toolkit_versions": "latest", "include_deprecated": "false",
                  "limit": str(max(1, min(int(args.get("limit", 20)), 100)))}
        toolkit = str(args.get("toolkit", "")).strip().lower()
        if toolkit:
            if not re.fullmatch(r"[a-z0-9_-]+", toolkit):
                raise ValueError("toolkit must be a lowercase toolkit slug")
            params["toolkit_slug"] = toolkit
        data = _request("GET", "/tools?" + urllib.parse.urlencode(params))
        items = data.get("items", []) if isinstance(data, dict) else []
        compact = []
        for item in items[:100]:
            if not isinstance(item, dict):
                continue
            compact.append({"slug": item.get("slug"), "name": item.get("name"),
                            "description": item.get("description") or item.get("human_description"),
                            "toolkit": (item.get("toolkit") or {}).get("slug"),
                            "version": item.get("version"), "read_only_hint": _readonly_hint(item),
                            "input_parameters": item.get("input_parameters", {})})
        return text({"count": len(compact), "tools": compact,
                     "has_more": bool(data.get("next_cursor")) if isinstance(data, dict) else False})

    @tool("composio_get_tool_schema", "Retrieve the current input/output schema and metadata for a Composio tool slug.", {
        "tool_slug": ("string", "Exact tool slug returned by composio_search_tools")})
    def get_schema(args):
        spec = _tool(args["tool_slug"], refresh=True)
        return text({"slug": spec.get("slug"), "name": spec.get("name"),
                     "description": spec.get("description"), "toolkit": spec.get("toolkit"),
                     "version": spec.get("version"), "input_parameters": spec.get("input_parameters", {}),
                     "output_parameters": spec.get("output_parameters", {}), "tags": spec.get("tags", []),
                     "read_only_hint": _readonly_hint(spec), "no_auth": spec.get("no_auth", False)})

    @tool("composio_execute_read_tool", "Execute a Composio tool only when its metadata marks it read-only or it is explicitly listed in COMPOSIO_READONLY_TOOLS.", {
        "tool_slug": ("string", "Exact tool slug returned by Composio search"),
        "arguments": ("object", "Arguments matching the tool schema"),
        "account": ("string", "Optional configured toolkit slug or connected-account ID", ""),
    }, kind="read")
    def execute_read(args):
        if config.get("readonly", True) and not _readonly_hint(_tool(args["tool_slug"])):
            raise RuntimeError("Blocked by Zmux read-only mode: Composio tool is not verified read-only")
        return text(_execute(args["tool_slug"], args.get("arguments", {}), args.get("account", ""), readonly_only=True))

    @tool("composio_execute_tool", "Execute a Composio tool. Mutating actions require Zmux write mode, COMPOSIO_ALLOW_WRITES=1, and any configured phone approval.", {
        "tool_slug": ("string", "Exact tool slug returned by Composio search"),
        "arguments": ("object", "Arguments matching the tool schema"),
        "account": ("string", "Optional configured toolkit slug or connected-account ID", ""),
    }, kind="write")
    def execute(args):
        return text(_execute(args["tool_slug"], args.get("arguments", {}), args.get("account", ""), readonly_only=False))

    # Tool()'s compact helper supports primitive fields; replace these two schemas
    # with proper JSON Schema objects for the nested arguments object.
    for name in ("composio_execute_read_tool", "composio_execute_tool"):
        item = tools.get(name)
        if item is not None:
            item.schema = {"type": "object", "properties": {
                "tool_slug": {"type": "string", "description": "Exact Composio tool slug"},
                "arguments": {"type": "object", "description": "Arguments matching the tool schema"},
                "account": {"type": "string", "description": "Optional configured toolkit slug or connected-account ID", "default": ""}},
                "required": ["tool_slug", "arguments"]}
