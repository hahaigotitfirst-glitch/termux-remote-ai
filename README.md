# Zmux

**A Termux-first MCP bridge, with optional Android controls.**

Zmux connects an AI assistant to Termux. Read-only access is the default; shell command execution, background jobs, and filesystem read/write are enabled only with the explicit --enable-control option. The main MCP endpoint uses a private query token; phone approval is disabled by default. Android phone controls (ADB screenshots, UI inspection, taps, swipes, app operations, and diagnostics) are a later optional stage. Users should not need to pair ADB or install Android tools just to get Termux access working.

> **Status: experimental.** The installer and regression tests are implemented, but this project is still under active development. Do not expose it to an untrusted network or run it with an unreviewed configuration.

## Current implementation

- Python MCP server using Flask and the Python standard library.
- Android operations routed through an authorized ADB connection; phone operations require exactly one connected authorized device.
- Screenshot capture through binary ADB output.
- UI hierarchy inspection and tap, swipe, scroll, text, and key actions.
- App management, device information, battery diagnostics, and other Android tools.
- Termux shell and background-job tools.
- Query-token authentication on the main `/mcp` endpoint; the token is stored privately in the Zmux runtime directory.
- A separate, token-authenticated AI collaboration endpoint (`/collab/mcp`).
- Optional GitHub REST integration with repository browsing, file reads, branch/commit inspection, pull requests, issues, releases, and GitHub Actions.
- Optional official Chrome DevTools MCP integration: browser navigation, DOM snapshots, screenshots, console/network inspection, form input, and debugging through Zmux.
- Optional Memory MCP bridge, which exposes the locally installed `memory-mcp` tools when that CLI is available.
- Built-in Zmux Intelligence Layer for tool discovery, guarded dispatch, health checks, and recovery guidance.
- Optional Shizuku shell backend (`rish`) and Skillet skill-discovery bridge; both remain unavailable unless their local backends are installed and reachable.
- Output truncation, audit logging, and an optional local-browser approval flow (disabled by default).

The phone-control baseline reports 57 core tools. The optional GitHub extension adds 22 tools, including a batch publishing transaction. When Chrome DevTools MCP is available, Zmux lazily starts the official stdio server and exposes its tools with the `chrome_` prefix; the tested integration adds 38 Chrome tools. Browser debugging is opt-in by availability: Chrome must be running and its Android DevTools socket forwarded to `127.0.0.1:9223`.

## Security status

This project is experimental and is not a security sandbox. The installer defaults to query-token authentication, read-only mode enabled, phone-side approval disabled, GitHub mutations blocked, and root execution disabled. Use the explicit --enable-control option only when you deliberately want shell/run and write tools. Phone approval is disabled by default; enable PHONE_MCP_APPROVAL_REQUIRED=1 only if you explicitly want the extra confirmation gate. Shell commands still run as the Termux app user and can access files available to that user, including the optional GitHub token and AI-collaboration tokens. Phone approval is a user-presence check, not an OS sandbox.

Never commit config files, tokens, collaboration credentials, logs, screenshots, device-specific state, or tunnel credentials. Keep the listener bound to 127.0.0.1 unless you have deliberately configured and secured a private transport.

## Upstream acknowledgement

This repository contains code based on `jhonneiber/termux-phone-mcp` v2.2.0. The upstream project is licensed under MIT; its license is retained in this repository. See [NOTICE](NOTICE).

## Development principles

- Keep the working phone installation separate from this repository.
- Prefer ADB-backed, non-root Android operations.
- Keep the phone-side footprint modest.
- Verify actions by inspecting the resulting device state.
- Document limitations and security boundaries honestly.

## Setup instruction

**Paste this file to your AI assistant** for guided setup: [instructions.md](instructions.md). It prioritizes the fast Termux core connection first, then covers Android ADB controls as a separate optional stage.

## Install on Termux

The repository is public. Users do not need a GitHub token to download or install Zmux.

From Termux, download and run the installer:

    curl -fsSL https://raw.githubusercontent.com/hahaigotitfirst-glitch/termux-remote-ai/main/setup.sh -o setup.sh
    bash setup.sh

The default installation is read-only. After reviewing the security implications, opt into full Termux shell/run and write tools with:

    bash setup.sh --enable-control

Phone-side approval is disabled by default. GitHub mutations are separately disabled by default; add `--enable-github-writes` to enable the GitHub write tools. The installer downloads `server.py`, `github_mcp.py`, `composio_mcp.py`, `chrome_mcp.py`, `memory_mcp.py`, and `intelligence/intelligence_mcp.py`, verifies the implementation before replacing runtime files, installs under ~/.local/share/zmux, creates ~/zmux-start.sh and ~/zmux-stop.sh, binds to 127.0.0.1:8002 by default, requires a query token for the main MCP endpoint, and leaves root disabled. The MCP client endpoint must include `?token=<private-token>`; keep the complete URL secret. The token is stored at `~/.local/share/zmux/token` and must never be pasted into chat or committed. The main MCP endpoint does not use browser pairing, a one-time MCP code, OAuth, or a session cookie. Configure the MCP client with the private query-token URL. The installer also installs the Chrome, Memory, and Intelligence integration modules. Shizuku and Skillet are optional external backends and are not installed automatically.

Use --no-start to install without starting the server, or add --port 8010 to choose another local port. Android controls are optional later: install android-tools, then pair/connect ADB only when you are ready to use phone-control tools.

## Optional GitHub integration

The optional GitHub extension uses only Python's standard library and GitHub's REST API. It does not depend on the built-in ChatGPT GitHub connector. Its credential is read from ~/.config/zmux/github.token (preferred) or ZMUX_GITHUB_TOKEN. Keep the file mode at 600.

The public installer needs no token. For GitHub browsing, use a fine-grained token restricted to this repository with Metadata: read-only and Contents: read-only. If GitHub write tools are deliberately enabled with `--enable-github-writes`, grant only the minimum GitHub permissions needed for the chosen actions (for repository file updates, Contents: read and write; Metadata: read-only). The extension permits only the HTTP methods used by its explicitly defined tools: GET, HEAD, POST, PUT, PATCH, and DELETE. Not every method has a corresponding MCP tool. GitHub mutations remain blocked unless `PHONE_MCP_GITHUB_READONLY=0`; physical phone approval is optional and disabled by default; use `github_publish_transaction` to publish multiple files and optionally open a pull request in one transaction.

Shell commands run with the Termux app user identity and can read any token file that identity can access, including the GitHub PAT and collaboration endpoint tokens. A write-capable GitHub token increases risk: a shell command could use it directly, outside the GitHub MCP tool layer. Keep shell access read-only when possible, restrict the PAT to this repository, and never grant permissions unrelated to the intended GitHub actions.

## Optional Chrome DevTools integration

Install Node.js/npm in Termux and make sure Chrome is open on Android. Forward Chrome's local DevTools socket:

    adb forward tcp:9223 localabstract:chrome_devtools_remote

Restart Zmux, then refresh the MCP tool list. Zmux starts `chrome-devtools-mcp@1.17.0` as a managed stdio child on the first `tools/list` request and exposes its tools as `chrome_list_pages`, `chrome_take_snapshot`, `chrome_navigate_page`, and so on. The process is shut down with Zmux; its logs are written to `~/.local/share/zmux/logs/chrome-devtools-mcp.log`. Usage statistics are disabled and screenshots default to JPEG with mobile-friendly size/quality limits.

The Chrome debugging endpoint remains bound to localhost and must not be exposed through a public tunnel. The bridge can inspect and modify browser content, including authenticated pages; treat its tools as privileged browser access. Keep the ADB forward local and remove it when browser debugging is not needed:

    adb forward --remove tcp:9223

### Screenshot implementation note

The 57-tool Termux-MCP core captures screenshots with binary `adb exec-out screencap -p` and can optionally optimize large images when FFmpeg or Netpbm tools are installed. Chrome DevTools screenshots are a separate browser-page capture path supplied by the official Chrome DevTools MCP server.


## Optional Composio gateway

The optional Composio extension exposes a small, stable MCP surface for live tool discovery, schema lookup, and execution. It does **not** preload hundreds of third-party tools into every MCP listing. Search the live Composio catalogue, inspect a tool's schema, then execute it by its exact slug. The extension uses Python's standard library and Composio REST API v3; it adds no Python SDK or compiled dependency to Termux.

Configure these entries in `~/.local/share/zmux/config.env` (keep the file mode at `600`):

```ini
COMPOSIO_API_KEY=<your Composio project API key>
COMPOSIO_CONNECTED_ACCOUNTS={"github":"<connected-account-id>","roblox":"<connected-account-id>"}
```

Get the project API key from Composio Dashboard → Settings → API Keys. The Composio OAuth connection and the project API key are separate: authorizing GitHub/Roblox does not itself give Zmux the project API key. `COMPOSIO_CONNECTED_ACCOUNTS` maps toolkit slugs to the corresponding connected-account IDs. Add a mapping only after that toolkit's account is Active in Composio. Never put the API key in source control, chat, shell command arguments, or logs.

The MCP surface includes `composio_status`, `composio_search_tools`, `composio_get_tool_schema`, `composio_execute_read_tool`, and `composio_execute_tool`. Read execution is allowed in Zmux read-only mode only when Composio marks the tool read-only (or its exact slug is explicitly listed in `COMPOSIO_READONLY_TOOLS`). Mutating execution is separately gated: Zmux must be in write mode and `COMPOSIO_ALLOW_WRITES=1`; if phone approval is enabled, the normal approval gate also applies. Keep writes disabled unless deliberately needed.

After adding or changing credentials, restart Zmux and refresh the MCP tool list. The gateway reports whether the API key is configured without ever returning its value.
