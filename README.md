# Zmux

**A Termux-first MCP bridge, with optional Android controls.**

Zmux starts by connecting an AI assistant to Termux: shell command execution, background jobs, and filesystem read/write. Android phone controls (ADB screenshots, UI inspection, taps, swipes, app operations, and diagnostics) are a later optional stage. Users should not need to pair ADB or install Android tools just to get Termux access working.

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
- Output truncation, audit logging, and confirmation checks for selected destructive operations.

The phone-control baseline reported 57 tools and passed its self-test on an Infinix X6837 running Android 13. The optional GitHub extension adds 21 tools. That is a test environment, not a compatibility guarantee.

## Security status

This snapshot is **not yet certified or ready for distribution**. The core installer defaults to bearer authentication enabled, Termux shell/filesystem read-write enabled, GitHub mutations separately blocked, and root execution disabled. Shell commands run with the Termux app user's permissions; this is not a sandbox. Use `--readonly` for inspection-only mode. Destructive filesystem deletion still requires `confirm=true`.

Never commit `config.env`, tokens, collaboration credentials, logs, screenshots, device-specific state, or tunnel credentials. The `.gitignore` excludes the expected runtime paths, but every commit must still be reviewed before pushing. Keep the listener bound to `127.0.0.1` unless you have deliberately configured and secured a private transport.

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

The installer is intentionally local-only: it does not create a public tunnel and does not touch an existing ~/phone-mcp installation. Because this repository is private, the installer and its source files must be fetched through the authenticated GitHub API.

First save a fine-grained token restricted to this repository at `~/.config/zmux/github.token` with mode `600` (see Optional GitHub integration below). Then bootstrap `setup.sh` without putting the token in shell history or command-line arguments:

    python3 - <<'PYBOOTSTRAP'
    from pathlib import Path
    from urllib.request import Request, urlopen
    import os, stat, subprocess, tempfile
    token_file = Path.home() / ".config/zmux/github.token"
    if not token_file.is_file() or stat.S_IMODE(token_file.stat().st_mode) & 0o077:
        raise SystemExit("Save your GitHub token at ~/.config/zmux/github.token with chmod 600 first")
    token = token_file.read_text().strip()
    request = Request(
        "https://api.github.com/repos/hahaigotitfirst-glitch/termux-remote-ai/contents/setup.sh?ref=main",
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28"},
    )
    with urlopen(request, timeout=30) as response:
        script = response.read(1024 * 1024 + 1)
    if len(script) > 1024 * 1024:
        raise SystemExit("Installer exceeds the 1 MiB safety limit")
    fd, path = tempfile.mkstemp(prefix="zmux-setup-", suffix=".sh")
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(script)
        subprocess.run(["bash", path], check=True)
    finally:
        os.unlink(path)
    PYBOOTSTRAP

The installer itself then retrieves `server.py` and `github_mcp.py` through the authenticated GitHub API using the same token file. Before replacing any installed Zmux runtime files, it runs a Termux-MCP patch integration gate: it parses the downloaded Python sources and verifies the exact 57-tool inventory from the previously verified live runtime, key tool permission classifications, required implementation functions, and behavioral fingerprints for ADB device selection, binary screenshots, UI hierarchy retries, app/device controls, read-only diagnostics, bounded UI actions, destructive confirmations, collaboration authentication, root-disabled defaults, read-only enforcement, and GitHub extension registration. Installation stops before replacing runtime files if a tool, required behavior, or security classification is missing or changed. The patched implementation is shipped in the repository server source; the installer verifies and installs that implementation rather than attempting fragile text edits against an arbitrary upstream version. It installs the runtime under ~/.local/share/zmux, creates ~/zmux-start.sh and ~/zmux-stop.sh, and binds the HTTP server to 127.0.0.1:8001. Bearer authentication is required, Termux read/write is enabled, GitHub write actions remain blocked, and root execution is disabled by default. The Zmux server token is generated on first start at ~/.local/share/zmux/token; keep it private.

Use `--readonly` if you deliberately want inspection-only mode; `--enable-control` remains as a legacy alias for enabling Termux write/run access. Use `--no-start` to install without starting the server, or add `--port 8010` to choose another local port. The installer installs Flask with Termux Python pip if it is missing. Android controls are a later stage: install `android-tools`, then pair/connect ADB only when you are ready to use phone-control tools.

## Optional GitHub integration

The GitHub extension uses only Python's standard library and GitHub's REST API. It does not depend on the built-in ChatGPT GitHub connector. Its credential is read from `~/.config/zmux/github.token` (preferred) or `ZMUX_GITHUB_TOKEN`. The token is never returned by a tool or written to the repository. Keep the file mode at `600`.

For the initial installer download, the fine-grained token only needs **Metadata: read-only** and **Contents: read-only**, scoped to this repository. The optional GitHub extension exposes 21 tools for repository browsing, branches, pull requests, issues, releases, and Actions. Its mutation tools remain blocked by `PHONE_MCP_GITHUB_READONLY=1`, even while Termux shell and filesystem writes are enabled. Do not grant GitHub write permissions just to obtain Termux read/write access; add them only if GitHub write workflows are intentionally enabled later.

The extension does not provide unrestricted account access. The token is restricted to one repository. The current core installation needs only read permissions. If GitHub mutation workflows are enabled in a future stage, grant only the matching repository-scoped write permissions at that time.


### Screenshot implementation note

The integrated 57-tool Termux-MCP server currently captures screenshots with binary `adb exec-out screencap -p` and can optionally optimize large images when FFmpeg or Netpbm tools are installed. A separate earlier Scrcpy-frame screenshot-fast experiment and an AMS/scrcpy bridge (`android_mcp_tools` / `android_mcp_call`) belonged to other project paths, not this 57-tool `server.py`. Their source directories are not present in the current Termux workspace, so neither integration is included in this installer; do not describe either as installed.
