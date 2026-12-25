# Initial implementation audit

This audit records the state observed before creating the Zmux workspace. It is not a security certification.

## Snapshot provenance

- Upstream checkout: `~/phone-mcp-src`, based on `jhonneiber/termux-phone-mcp` v2.2.0.
- Live runtime: `~/phone-mcp/server.py`.
- Zmux staging snapshot: copied from the live runtime; the live runtime was not modified.
- Live runtime size at capture: 76,869 bytes.
- Live runtime SHA-256 at capture: `65f6a50e03b589797b077d9829e5e223bcbed737bc26ab39a0f413a651cb85bb`.
- Upstream working checkout contained a separate battery change, `setup.sh`, and two backup files; these were not copied into this staging snapshot.

## Verified behavior

- Live self-test passed.
- Exactly one authorized ADB device was detected.
- ADB screen dimensions were reported as 1080x2460.
- Binary ADB screenshot capture succeeded (299,685 bytes in the observed test).
- UI hierarchy capture succeeded (58,880 characters in the observed test).
- Device model reported as Infinix X6837.
- Live server reported 57 registered tools.

## Observed implementation areas

- ADB helper selects exactly one authorized connected device.
- Android screenshot capture uses `adb exec-out screencap -p`.
- UI inspection and interaction use ADB commands.
- App management and device diagnostics use ADB.
- Battery diagnostics prefer `dumpsys battery`, with Termux:API fallback.
- Shell and background command tools are available without a root parameter.
- `termux_exec` and `termux_background` aliases are present.
- A separate token-authenticated AI collaboration endpoint is present.
- Selected destructive operations require explicit `confirm=true`.

## Security caveats to resolve

- The tested live config had `PHONE_MCP_AUTH=1`, `PHONE_MCP_ALLOW_ROOT=0`, and `PHONE_MCP_READONLY=0`.
- The server code defaults `PHONE_MCP_ALLOW_ROOT` to enabled if no config overrides it.
- `shell` is registered with the default `kind="read"`; `spawn` is `kind="run"`. The read-only dispatcher blocks only `write` and `danger`, so read-only mode does not currently prevent shell/background execution.
- `termux_exec` is also registered with the default `kind="read"`.
- The existing untracked `setup.sh` restarts the live server and writes `PHONE_MCP_READONLY=0`; it is deliberately excluded from this snapshot.
- The main MCP server is a powerful remote-control surface. Authentication alone is not a substitute for network isolation and safe tool classification.

## Next work

1. Review and harden tool classifications and defaults in this repository only.
2. Add a reproducible test suite for ADB selection, authentication, read-only enforcement, destructive confirmations, and collaboration endpoint isolation.
3. Write a new installer in the project repository that uses a separate runtime directory and never overwrites `~/phone-mcp`.
4. Review all tracked files and secrets before publishing to the GitHub repository (currently public).

## First staging hardening pass

- Changed the staging copy's default `PHONE_MCP_READONLY` from `0` to `1`.
- Changed the staging copy's default `PHONE_MCP_ALLOW_ROOT` from `1` to `0`.
- Added `run` to the read-only blocked tool kinds.
- Classified `shell` and `termux_exec` as `run`; `spawn` and `termux_background` were already `run`.
- Updated README security guidance: disabling read-only enables powerful Termux-user shell execution; it is not a sandbox.
- These edits are limited to `~/zmux`; the live runtime and upstream checkout were not edited.

## Installer implementation

- Added `setup.sh` for Termux. It installs the runtime under `~/.local/share/zmux`, separate from both the source workspace and the existing `~/phone-mcp` runtime.
- Default configuration is loopback-only, bearer-authenticated, read-only, and root-disabled.
- `--enable-control` explicitly enables write and shell/run tools; it never enables root.
- Generates dedicated start/stop launchers, performs a health check, and does not create a public tunnel.
- Verified with `bash -n`, Python compilation, four security regression tests, and an isolated install/start/stop smoke test on a non-default port.
- No files in the working `~/phone-mcp` installation were changed.

## Post-review hardening (2026-12-24)

The following changes were made after the initial snapshot and external review:

- Replaced AI-controlled confirm=true checks with a fail-closed Termux:API confirmation dialog. The user must physically approve each shell/run, write, or destructive tool invocation on the phone. A missing dialog binary, timeout, malformed response, oversized operation summary, or rejection blocks execution.
- Removed confirm parameters from destructive tool schemas; the AI cannot self-approve by setting an argument.
- Set the server and installer defaults to read-only. --enable-control is an explicit opt-in.
- Enabled phone approval in installer-managed configuration and added an installer prerequisite check for Termux:API when full control is selected.
- Removed query-string token authentication from the main and collaboration MCP endpoints; use Authorization: Bearer or X-MCP-Token headers.
- Added a read-only HTTP-method guard to the GitHub extension. The GitHub PAT must also be configured as read-only in GitHub.
- Updated public-install documentation so users do not need a GitHub token just to install.

Important limitation: shell commands execute as the same Termux Android app user as the server. Phone approval reduces silent execution risk but is not an OS sandbox and cannot prevent an approved shell command from reading user-accessible credential files, including the GitHub PAT and collaboration endpoint tokens. Keep the GitHub token read-only at GitHub, do not grant it write permissions, and do not approve commands you did not request. This hardening is not a security certification.

## Current repository reconciliation (2026-12-25)

This file is a historical audit of the original staging snapshot. Its earlier notes about bearer authentication, confirm arguments, and the old server defaults describe that snapshot only; they are superseded by the current implementation and must not be used as current setup guidance.

The current Zmux main MCP endpoint requires a private query token at `/mcp?token=...`. Bearer and `X-MCP-Token` headers are not accepted by that endpoint, and the obsolete one-time browser pairing/session-cookie routes are absent. The separate `/collab/mcp` endpoint retains its own per-role credentials and is not the main MCP authentication mechanism. Current installer defaults are loopback-only, query-token authenticated, read-only, approval-disabled, GitHub-write-disabled, and root-disabled.

The repository now includes the optional Memory MCP bridge and native Intelligence Layer, plus the live Shizuku shell and Skillet discovery hooks. The installer deploys the Memory and Intelligence source modules; Shizuku and Skillet remain optional external backends. The managed `~/.local/share/zmux` runtime and legacy `~/phone-mcp` installation were not modified during this repository-only reconciliation.
