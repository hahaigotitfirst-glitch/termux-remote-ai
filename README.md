# Zmux

**A Termux-first MCP bridge, with optional Android controls.**

Zmux connects an AI assistant to Termux. Read-only access is the default; shell command execution, background jobs, and filesystem read/write are enabled only with the explicit --enable-control option and remain protected by phone-side approval. Android phone controls (ADB screenshots, UI inspection, taps, swipes, app operations, and diagnostics) are a later optional stage. Users should not need to pair ADB or install Android tools just to get Termux access working.

> **Status: experimental.** The installer and regression tests are implemented, but this project is still under active development. Do not expose it to an untrusted network or run it with an unreviewed configuration.

## Current implementation

- Python MCP server using Flask and the Python standard library.
- Android operations routed through an authorized ADB connection; phone operations require exactly one connected authorized device.
- Screenshot capture through binary ADB output.
- UI hierarchy inspection and tap, swipe, scroll, text, and key actions.
- App management, device information, battery diagnostics, and other Android tools.
- Termux shell and background-job tools.
- Bearer-token authentication for the main MCP endpoint.
- A separate, token-authenticated AI collaboration endpoint (`/collab/mcp`).
- Optional GitHub REST integration with repository browsing, file reads, branch/commit inspection, pull requests, issues, releases, and GitHub Actions.
- Output truncation, audit logging, and a one-time local-browser approval page for every shell/run, write, and destructive operation.

The phone-control baseline reported 57 tools and passed its self-test on an Infinix X6837 running Android 13. The optional GitHub extension adds 21 tools. That is a test environment, not a compatibility guarantee.

## Security status

This project is experimental and is not a security sandbox. The installer defaults to bearer authentication enabled, read-only mode enabled, phone-side approval enabled, GitHub mutations blocked, and root execution disabled. Use the explicit --enable-control option only when you deliberately want shell/run and write tools. Every shell/run, write, and destructive operation then requires a separate confirmation in the phone browser through a one-time local approval challenge; an AI-supplied confirm=true cannot approve an action. Shell commands still run as the Termux app user and can access files available to that user, including the optional GitHub token and AI-collaboration tokens. Phone approval is a user-presence check, not an OS sandbox.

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

Phone-side approval remains enabled in either mode. Full-control and GitHub-write modes use Android’s built-in activity manager (`am`) to open a local approval page in the phone browser; no Termux:API companion app is required. Challenges are random, short-lived, single-use, loopback-only, and fail closed if the browser cannot open or no decision is received. GitHub mutations are separately disabled by default. To explicitly enable them while retaining physical phone approval, add `--enable-github-writes`. The installer downloads server.py and github_mcp.py, verifies the exact Termux-MCP patch inventory and security markers before replacing runtime files, installs under ~/.local/share/zmux, creates ~/zmux-start.sh and ~/zmux-stop.sh, binds to 127.0.0.1:8001, requires bearer authentication, requires phone approval, and leaves root disabled. The Zmux server token is generated on first start at ~/.local/share/zmux/token; keep it private.

Use --no-start to install without starting the server, or add --port 8010 to choose another local port. Android controls are optional later: install android-tools, then pair/connect ADB only when you are ready to use phone-control tools.

## Optional GitHub integration

The optional GitHub extension uses only Python's standard library and GitHub's REST API. It does not depend on the built-in ChatGPT GitHub connector. Its credential is read from ~/.config/zmux/github.token (preferred) or ZMUX_GITHUB_TOKEN. Keep the file mode at 600.

The public installer needs no token. For GitHub browsing, use a fine-grained token restricted to this repository with Metadata: read-only and Contents: read-only. If GitHub write tools are deliberately enabled with `--enable-github-writes`, grant only the minimum GitHub permissions needed for the chosen actions (for repository file updates, Contents: read and write; Metadata: read-only). The extension permits only the HTTP methods used by its explicitly defined tools: GET, HEAD, POST, PUT, PATCH, and DELETE. Not every method has a corresponding MCP tool. GitHub mutations remain blocked unless `PHONE_MCP_GITHUB_READONLY=0`; physical phone approval is still required for each write tool.

Shell commands run with the Termux app user identity and can read any token file that identity can access, including the GitHub PAT and collaboration endpoint tokens. A write-capable GitHub token increases risk: an approved shell command could use it directly, outside the GitHub MCP tool-level approval path. Keep shell access read-only when possible, restrict the PAT to this repository, and never grant permissions unrelated to the intended GitHub actions.

### Screenshot implementation note

The integrated 57-tool Termux-MCP server currently captures screenshots with binary `adb exec-out screencap -p` and can optionally optimize large images when FFmpeg or Netpbm tools are installed. A separate earlier Scrcpy-frame screenshot-fast experiment and an AMS/scrcpy bridge (`android_mcp_tools` / `android_mcp_call`) belonged to other project paths, not this 57-tool `server.py`. Their source directories are not present in the current Termux workspace, so neither integration is included in this installer; do not describe either as installed.
