# Zmux setup instructions — paste this entire file to your AI assistant

> **Setup instruction, paste this file to your AI assistant.**
>
> This document is a detailed hand-off prompt. It gives an AI assistant the repository context, installation procedure, security boundaries, verification steps, troubleshooting guidance, and the expected division of work between Termux, Android Wireless debugging, ADB, Zmux, and optional Zrok 2. The assistant should read the whole document before taking action.

## 1. Project identity and canonical links

- **Canonical GitHub repository:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai
- **README and project overview:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/README.md
- **This setup guide:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/instructions.md
- **Installer:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/setup.sh
- **Phone-control MCP server:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/server.py
- **GitHub REST API MCP extension:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/github_mcp.py
- **Initial implementation audit:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/docs/INITIAL-AUDIT.md
- **Upstream project used as a code lineage reference:** https://github.com/jhonneiber/termux-phone-mcp

The Zmux repository may be private. The user must have repository access. Do not assume that an unauthenticated raw GitHub URL can read a private repository. Do not attempt to bypass repository permissions. If the user cannot access the repository, explain that they need to be granted access or use an authorized local checkout.

## 2. Your role as the AI assistant

Act as a careful technical operator and setup guide, not merely as a source of generic instructions. If a supported Termux MCP connection is already available, use it to inspect the device and perform approved steps directly. Prefer checking the real state over asking the user to paste terminal output. If no terminal connection exists, give commands in small, clearly separated steps and ask the user to return only the relevant output.

Before running commands:

1. Read this complete guide and the current repository README.
2. Establish whether the user wants a fresh installation, an update, a repair, or only a connection guide. Do not treat those as interchangeable.
3. Inspect the existing Termux environment before changing it.
4. Explain any meaningful permission or network exposure before enabling it.
5. Ask for explicit approval before consequential changes, including creating a public Zrok share, stopping an existing share, replacing an existing installation, or changing an existing MCP configuration. The user has requested Termux read/write as the core installation mode; explain that shell commands run with normal Termux-user permissions.
6. After each major stage, verify the result and report what was actually verified. Do not claim success merely because a command was issued.

Do not make the user repeat facts already established in the current conversation or available from reliable project/device context. Do not repeatedly request screenshots or copied logs if direct inspection tools are available.

## 3. Installation strategy: Termux first, Android later

The first goal is a working AI-to-Termux connection as early as possible. Do not make Android Wireless debugging, ADB installation, device pairing, screenshots, or UI controls prerequisites for the first installation.

**Stage 1 — Core Termux access (do this first):** install the MCP server and Flask dependency, start the authenticated local service, connect the AI assistant through its supported network route, and verify shell command execution plus filesystem read/write. The core install does not require `android-tools`, `adb pair`, `adb connect`, or a Zrok setup change. The installer defaults to Termux read/write so users can complete the useful connection before configuring phone controls. GitHub write actions remain separately blocked by default; root remains disabled.

**Stage 2 — Android controls (optional, later):** only when the user wants phone screenshots, UI hierarchy, taps, swipes, app operations, or device diagnostics, install `android-tools`, enable Android Wireless debugging, pair, connect, and verify exactly one authorized device. Do not delay Stage 1 for this.

**Stage 3 — Optional remote route:** if the AI client is cloud-hosted and cannot reach the local endpoint, determine the supported secure route. An existing approved private tunnel may be used; creating or changing a Zrok share is a separate explicit action.

## 4. Understand the components before installing

Zmux is composed of several distinct parts. Keep their responsibilities clear:

- **Android Wireless debugging** is an Android Developer-options feature. It supplies a temporary pairing address/port and pairing code, then a separate connection address/port.
- **ADB (`adb`)** is the Android Debug Bridge client installed in Termux through the `android-tools` package. `adb pair` establishes the wireless-debugging pairing; `adb connect` connects to the debugging endpoint. These are separate operations and normally use different ports.
- **`setup.sh`** is the installer. It checks that it is running inside Termux, checks Python, installs Flask if needed, downloads the two Python source files, writes the Zmux runtime configuration, and creates start/stop helper scripts. It does not perform Android pairing, does not run `adb connect`, and does not create a Zrok tunnel.
- **`server.py`** is the phone-control MCP server. It exposes the MCP HTTP endpoint and the health endpoint. ADB-backed functions depend on a working and authorized ADB connection.
- **`github_mcp.py`** adds repository-scoped GitHub tools. Its API credential is separate from the Zmux server's bearer token.
- **`zmux-start.sh` and `zmux-stop.sh`** are generated by the installer. They manage the Zmux runtime installed under `~/.local/share/zmux` by default.
- **Zrok 2 (`zrok2`)** is an optional tunnel client. A Zrok share is not required for a local-only setup. Creating a public share is a separate network-exposure decision and must never happen silently.
- **The AI assistant's MCP client** is the other end of the connection. A healthy Termux server does not prove that a cloud-hosted assistant can reach the phone. The client must have a supported route to the endpoint and the correct authentication configuration.

Do not describe these components as one command or imply that the installer performs all of them automatically.

## 5. Critical preservation and safety rules

- **Preserve existing installations.** The default Zmux runtime is `~/.local/share/zmux`. The installer is designed not to modify `~/phone-mcp`. Do not copy Zmux over `~/phone-mcp`, rename the old directory, delete the old server, or reuse an old launcher unless the user explicitly requests a migration and approves a verified plan.
- **Do not assume old patches are present.** A pre-existing `~/phone-mcp/server.py` may contain user-specific changes that differ from the repository's current `server.py`. Compare versions, hashes, and relevant patch behavior before claiming compatibility. Never silently replace the working copy.
- **Use the correct launcher.** The Zmux installer creates `~/zmux-start.sh` and `~/zmux-stop.sh`. A pre-existing `~/go.sh` may start another runtime, such as `~/phone-mcp/server.py`. Inspect a launcher before using it. Do not assume `go.sh` starts Zmux.
- **Keep the default network boundary.** The intended safe default is host `127.0.0.1`, bearer authentication enabled, and root execution disabled. Do not change the listener to `0.0.0.0` or another externally reachable interface as a shortcut.
- **Understand core permissions.** The installer defaults to Termux read/write and shell/run access so the AI can actually work in Termux. Commands run as the normal Termux app user; they are not a sandbox. Root remains disabled. GitHub write tools are independently blocked by `PHONE_MCP_GITHUB_READONLY=1`. Use `--readonly` for inspection-only mode. Destructive filesystem deletion still requires `confirm=true`.
- **Root stays disabled.** Do not enable root execution or recommend rooting the phone as part of ordinary setup.
- **Protect credentials.** Never ask the user to paste a GitHub token, Zmux bearer token, Zrok token, password, pairing code, or OAuth secret into chat. Never print them in logs, tool output, screenshots, or a Git commit. If a secret is accidentally exposed, advise revoking/rotating it.
- **Keep credential files private.** The GitHub token file should be `~/.config/zmux/github.token` with permissions `600`. Zmux runtime/config directories should remain private to the Termux user. Do not upload tokens, `config.env`, generated server tokens, logs, screenshots, or device-specific state to GitHub.
- **No surprise tunnels.** Do not create, renew, stop, or modify a Zrok share without the user's explicit approval for that specific action. A public share makes a service reachable through an external address. Authentication is still essential, but it does not make public exposure risk-free.
- **No unrelated changes.** Do not alter other Termux services, ADB keys, Android settings, existing Zrok environments, firewall settings, or other MCP installations unless required and approved.
- **Keep the phone lightweight.** Prefer on-demand screenshots and inspection, normal ADB actions, and modest polling. Do not add high-frequency screen streaming or background loops without a clear need and user approval.

## 6. Pre-install inspection checklist

First inspect rather than immediately install. Determine:

- Is the command being run inside the Termux app? The installer checks the Termux `PREFIX` and will stop outside Termux.
- Is Python 3 available (`python3 --version`)?
- Is `curl` available if the user needs the README's HTTP/bootstrap examples?
- Do not require ADB for Stage 1. ADB presence is only relevant if the user is proceeding to the optional Android-controls stage.
- Is the GitHub token file present, readable by the Termux user, and restricted to mode `600`? Check its existence and permissions only; never print its contents.
- Does `~/phone-mcp` already exist? If so, record that it is a separate installation and preserve it.
- Does `~/.local/share/zmux` already exist? If so, determine whether this is an update or repair. The installer makes timestamped backups of existing `server.py` and `github_mcp.py` files in that runtime directory before replacing them, but still inspect the current configuration and state first.
- Is port `8001` already in use? If it is, identify the owning process before choosing another port. Do not kill an unknown process just to make the installer succeed.
- Is an existing Zrok share or other tunnel already in use? Do not change it as part of local installation.

Useful read-only inspection commands:

```bash
printf 'PREFIX=%s\n' "$PREFIX"
python3 --version
command -v curl
ls -ld "$HOME/phone-mcp" "$HOME/.local/share/zmux" 2>/dev/null || true
if [ -f "$HOME/.config/zmux/github.token" ]; then
  stat -c '%a %n' "$HOME/.config/zmux/github.token"
else
  echo 'GitHub token file not found'
fi
```

Do not run `cat` on credential files. Do not paste secrets into environment-variable assignments shown in chat or shell history.

## 7. Prepare GitHub access for the private repository

The installer needs to retrieve repository source files. For a private repository, it uses a fine-grained GitHub personal access token. The preferred local file is:

```text
~/.config/zmux/github.token
```

The token must be stored on the phone, not sent to the AI assistant. If the user already has a valid local token, verify only that the file exists and has restrictive permissions. If permissions are too broad, use:

```bash
chmod 600 ~/.config/zmux/github.token
```

If the token does not exist, explain that the user must create a fine-grained token scoped only to the `hahaigotitfirst-glitch/termux-remote-ai` repository. For the initial installer download, grant only **Metadata: read-only** and **Contents: read-only**. GitHub mutation tools remain blocked by `PHONE_MCP_GITHUB_READONLY=1`; do not grant GitHub write permissions just to enable Termux filesystem writes. If a later GitHub-write stage is intentionally introduced, grant only the matching repository-scoped write permissions then. Do not grant organization-wide or all-repository access. Do not invent a token value or request it in chat.

The installer checks `ZMUX_GITHUB_TOKEN` first, then the local token file. Prefer the file so the token is not exposed in command history. If the file is absent or invalid, stop and resolve authentication locally. Do not switch to an unauthenticated download path and claim that it worked for a private repository.

## 8. Install required Termux packages

Only install packages that are missing. For the first Termux-only stage, the core prerequisites are:

```bash
pkg update
pkg install python curl
```

Do not install `android-tools` yet. The installer checks for Flask and attempts to install it with Python pip if it is missing. Do not separately install a large collection of packages without a demonstrated need. If package installation fails, capture the exact error without exposing credentials and diagnose it before continuing.

## 9. Optional later stage: pair Android Wireless debugging and connect ADB

Skip this entire section during the initial Termux connection. ADB pairing is performed by Android's Wireless debugging feature. It is not performed by `setup.sh`. Only return here after Stage 1 is working and the user wants phone-control tools. First install ADB with `pkg install android-tools`, then use the current Android pairing dialog values.

1. On the Android phone, open Settings and enable Developer options if they are not already enabled. The exact menu labels can vary by Android version and device manufacturer.
2. Open Developer options and enable **Wireless debugging**.
3. Open the Wireless debugging detail page. Use **Pair device with pairing code** if the pairing dialog is available.
4. Android displays a pairing IP address, a pairing port, and a temporary pairing code. Use the exact values shown at that moment:

   ```bash
   adb pair IP_ADDRESS:PAIRING_PORT
   ```

5. Enter the pairing code only into the Termux ADB prompt. Do not send it to the AI assistant or store it in the repository.
6. Return to the main Wireless debugging screen. Find the separate IP address and port shown for the debugging connection. It is not necessarily the same port used for pairing.
7. Connect using those exact displayed values:

   ```bash
   adb connect IP_ADDRESS:DEBUG_PORT
   ```

8. Verify the connection:

   ```bash
   adb devices
   ```

   The intended result is one device entry with state `device`. `unauthorized` means authorization is not complete; `offline` means the connection is not currently usable. If multiple devices appear, identify the intended device before running device-control commands.

The displayed ports may change when Wireless debugging is toggled, the phone reconnects to Wi-Fi, or Android restarts the debugging service. Never guess a port. If pairing fails, reopen the Android pairing dialog and use the current values. Do not repeatedly guess pairing codes or reset ADB keys as a first troubleshooting step.

ADB pairing and connection are distinct from Zrok. ADB connects Termux to the Android device's debugging service; Zrok optionally provides an external route to the Zmux HTTP service.

## 10. Download and run the installer safely

Use the bootstrap procedure documented in the repository README. It reads the local GitHub token file and requests the raw `setup.sh` content through the authenticated GitHub Contents API. It writes the installer to a temporary file, runs it with Bash, and removes the temporary file afterward. Read the current README bootstrap before executing it; do not silently substitute a different URL, repository, branch, or token-handling method.

The installer's basic syntax is:

```bash
bash setup.sh [options]
```

Supported options:

- `--no-start` — install/update the files but do not start the server immediately.
- `--readonly` — use inspection-only mode; disables shell/run and write tools.
- `--enable-control` — legacy alias; enables Termux shell/run and write tools (the default core mode).
- `--port PORT` — select a local HTTP port. The default is `8001`.
- `--help` — show the installer's own help.

For the normal first installation, use the default mode and let the service start. This gives the user Termux shell and filesystem read/write without waiting for ADB setup. Explain that shell tools are not sandboxed; they run with the Termux app user's permissions. Use `--readonly --no-start` only when the user explicitly wants an inspection-only installation.

The installer performs these actions:

1. Verifies it is running inside Termux.
2. Validates the requested port and checks for Python 3.
3. Installs Flask if the Python environment does not already provide it.
4. Creates the runtime directory and private subdirectories under `~/.local/share/zmux` by default.
5. Downloads `server.py` and `github_mcp.py` from the selected repository and branch. It uses the authenticated GitHub API when a token is available; otherwise it attempts raw GitHub downloads, which will not work for a private repository without access.
6. Compiles the downloaded Python files to catch syntax errors before installing them.
7. Backs up existing `server.py` and `github_mcp.py` in the Zmux runtime directory, then installs the new copies with restrictive file permissions.
8. Writes `config.env` with host `127.0.0.1`, the chosen port, bearer authentication enabled, Termux read/write enabled by default, GitHub writes separately blocked, and root execution disabled.
9. Creates `~/zmux-start.sh` and `~/zmux-stop.sh` with restrictive permissions.
10. Runs the Termux-MCP patch integration gate before replacing installed runtime files. The gate checks that the downloaded server includes ADB-backed device access, shell and background-job tools, filesystem operations, MCP dispatch, correct read-only classifications, and GitHub extension registration. It aborts before replacing runtime files if a required capability is missing or has the wrong permission classification.
11. Starts the server unless `--no-start` was supplied.

Important: the patch set is integrated into the repository’s `server.py`, and `setup.sh` validates it before installation. It does not copy arbitrary local changes from another Termux MCP directory. The first-stage Termux shell and filesystem tools work without ADB. The current optional screenshot implementation uses binary ADB `exec-out screencap -p`, with optional FFmpeg/Netpbm optimization when those packages are installed. A separate earlier Scrcpy-frame screenshot-fast experiment and an AMS/scrcpy bridge (`android_mcp_tools` / `android_mcp_call`) belonged to other project paths, not this 57-tool `server.py`. Their source directories are not present in the current Termux workspace, so neither integration is included in this installer; do not claim either is installed. It does not pair ADB, run `adb connect`, configure the AI client's MCP connection, or create a Zrok share. These are separate stages.

## 11. Verify the installed files and configuration

After installation, verify these expected paths (unless a custom runtime directory was deliberately configured):

```text
~/.local/share/zmux/server.py
~/.local/share/zmux/github_mcp.py
~/.local/share/zmux/config.env
~/zmux-start.sh
~/zmux-stop.sh
```

Check existence and permissions without printing secrets:

```bash
ls -l ~/.local/share/zmux/server.py ~/.local/share/zmux/github_mcp.py
stat -c '%a %n' ~/.local/share/zmux ~/.local/share/zmux/config.env
ls -l ~/zmux-start.sh ~/zmux-stop.sh
```

The expected configuration values are:

```text
PHONE_MCP_HOST=127.0.0.1
PHONE_MCP_PORT=8001
PHONE_MCP_AUTH=1
PHONE_MCP_READONLY=0
PHONE_MCP_GITHUB_READONLY=1
PHONE_MCP_ALLOW_ROOT=0
```

The port may differ if the user chose `--port` or `ZMUX_PORT`. The normal core value is `PHONE_MCP_READONLY=0` (Termux read/write). `PHONE_MCP_GITHUB_READONLY=1` keeps GitHub mutations blocked independently. `--readonly` changes the core value to `1`. Do not paste the entire config file into chat if it contains any user-added secret or sensitive value. Inspect only the required keys and redact anything else.

The Zmux server bearer token is generated on first server start and stored at:

```text
~/.local/share/zmux/token
```

Treat this token as a password. Do not display it, commit it, or send it in chat. The GitHub token and Zmux token are two different credentials with different purposes.

## 12. Start, stop, and health-check Zmux

Start the managed Zmux service with:

```bash
bash ~/zmux-start.sh
```

Stop only the managed Zmux service with:

```bash
bash ~/zmux-stop.sh
```

The start script reads the configured port, starts the installed `~/.local/share/zmux/server.py`, and checks the local health endpoint. It verifies the process and expects the health response to identify the server as `zmux`. If startup fails, it prints recent log lines. The stop script checks that the PID corresponds to the managed Zmux server before attempting to stop it.

Check health locally (substitute the configured port if it is not `8001`):

```bash
curl -i http://127.0.0.1:8001/health
```

Inspect recent logs if necessary:

```bash
tail -n 80 ~/.local/share/zmux/server.log
```

A health endpoint response is useful for confirming that the local HTTP service is running. It does not by itself prove that the external AI client can reach the service. During Stage 1, verify Termux shell and filesystem read/write. ADB authorization and phone actions are intentionally deferred until Stage 2; GitHub authentication and repository actions are separate.

Do not use a previous `~/go.sh` script without inspecting it. The intended Zmux launcher is `~/zmux-start.sh`. A legacy launcher may point to a different server and port. Never kill an unknown process to free port `8001`; inspect the process and ask before stopping a service that may belong to another project.

## 13. Connect the AI assistant's MCP client

After the local server is healthy, configure the AI assistant or MCP client using the connection method that the specific client supports. Do not assume all AI products support the same transport, authentication headers, local-network access, or remote tunnel configuration.

The default local endpoint is:

```text
http://127.0.0.1:8001/mcp
```

The MCP endpoint requires bearer authentication. The client must send the Zmux server token in the supported authorization header, normally:

```text
Authorization: Bearer <ZMUX_SERVER_TOKEN>
```

The placeholder above is not a real token. Obtain the token locally from the protected token file only through a secure client-configuration process. Never paste the token into a normal chat message. Avoid putting it in a command-line argument, URL query string, screenshot, shared log, or shell history. If the AI assistant is cloud-hosted, `127.0.0.1` refers to the cloud environment, not the Android phone. A local-only URL will not magically become reachable from a remote service.

For Stage 1, verify the local server, the AI client connection, authentication, tool discovery, a harmless shell command, and a filesystem read/write test in a temporary test directory. Do not start ADB setup until these work. Before declaring the core setup complete, verify all of the following independently:

- The Zmux server process is running.
- The local health endpoint responds.
- The intended MCP client can reach the endpoint using the supported network path.
- Authentication succeeds without exposing the token.
- The client discovers the expected tools.
- Termux shell and filesystem read/write work as requested (or read-only mode is explicitly selected).
- GitHub mutation tools remain blocked unless separately configured.
- Android tools are deferred; ADB pairing is not part of the Stage 1 completion criteria.
- A harmless read-only tool can be called and its result matches the actual device state.
- If phone actions are enabled, obtain approval for a low-impact test and verify the resulting phone state afterward.

If the assistant cannot reach localhost, do not immediately bind the server to all interfaces. First establish whether the MCP client runs locally, remotely, or in a hosted environment and choose a secure supported route.

## 14. Optional Zrok 2 remote access

Zrok is optional. A working local Zmux installation does not require Zrok. Do not create a share just because the user mentions Zrok in a setup checklist; confirm they want remote access and explain the exposure first.

Before any live share operation:

1. Explain that a public share creates an externally reachable address and may generate public network traffic.
2. Obtain explicit approval to create the share now.
3. Confirm the local Zmux server is healthy on the intended port.
4. Check which CLI is actually installed. This environment may use `zrok2`, not `zrok`:

   ```bash
   command -v zrok2
   zrok2 version
   zrok2 share public --help
   ```

5. Confirm the target port from `config.env`. Do not assume it is `8001` if the user configured another port.
6. Use the syntax shown by the installed CLI help. The expected command family is:

   ```bash
   zrok2 share public http://127.0.0.1:8001 --headless
   ```

   Replace the port only with the verified configured port. Do not run the command until the user has approved creating a public share.
7. Capture the share result securely. Do not publish the share URL or credentials in a public repository, issue, screenshot, or unprotected log.
8. Verify the share status using the installed CLI's documented status command. Do not claim the tunnel is live based only on the command being launched.
9. Explain how the user can stop the specific share using the CLI's supported command and the exact share identity. Never stop an unrelated or pre-existing share.

A Zrok tunnel and an ADB connection solve different problems. Zrok can provide a network path to the Zmux HTTP endpoint; ADB is still required for ADB-backed phone operations. A tunnel does not pair the phone, authorize ADB, or bypass the Zmux bearer token. Do not expose the Zmux server without authentication. Do not put the bearer token in the share URL.

If the user only wants local access, skip this entire section's live operations. The installer itself does not create a Zrok share.

## 15. GitHub MCP extension

`github_mcp.py` is installed alongside `server.py` and is loaded by the Zmux server when available. It uses Python's standard library and the GitHub REST API. It is not the same thing as an official ChatGPT GitHub connector.

The extension's credential is read from `~/.config/zmux/github.token` or, if configured, `ZMUX_GITHUB_TOKEN`. The token is not the Zmux bearer token. The extension includes tools for repository status and metadata, browsing and reading files, branches and commits, pull requests, issues and comments, releases, and GitHub Actions workflows/runs/dispatch. The exact available tools should be confirmed from the running server rather than assumed from an old list.

GitHub mutation tools are blocked independently by `PHONE_MCP_GITHUB_READONLY=1`, even when Termux shell and filesystem writes are enabled. Keep GitHub writes separate; do not weaken this setting just to enable Termux access. Keep the GitHub token scoped to this repository and to the permissions needed for the chosen actions. Never ask the user to paste it into chat.

When modifying repository files, preserve unrelated user changes. Inspect diffs, run applicable tests, check syntax, and verify the published GitHub contents. Do not perform force pushes or rewrite history unless the user explicitly asks and approves the exact plan. Prefer the project's established authenticated GitHub API workflow if local Git history is unrelated to the remote branch.

## 16. Troubleshooting guide

**Installer says it is not running inside Termux**

- Confirm the command is being run in the Termux app, not an ordinary Android shell or a remote Linux terminal.
- Check that `PREFIX` ends in `/com.termux/files/usr`.
- Do not bypass the installer's environment check by editing the script unless there is a specific, reviewed reason.

**Python or Flask is missing**

- Check `python3 --version` and `python3 -m pip --version`.
- Install Python using Termux's package manager if needed.
- Let the installer install Flask or install it through the Termux Python environment after explaining the package change.
- Do not mix packages from unrelated Python installations.

**GitHub download returns 404 or 403**

- Confirm the repository is private and the user has access.
- Check only the token file's existence and mode; do not print its value.
- A 404 may mean private repository access is missing, the path/branch is wrong, or the file is unavailable. A 403 may indicate token permissions or repository access restrictions.
- Verify the token is fine-grained and scoped to the correct repository with the required read permission for contents.
- Do not fall back to asking for the token in chat.

**ADB reports no devices**

- Confirm Wireless debugging remains enabled and the phone is on a reachable network.
- Recheck the current connection IP/port shown by Android; do not reuse a stale pairing port as the connection port.
- Run `adb devices` and inspect whether the device is absent, `unauthorized`, or `offline`.
- If the device is unauthorized, complete Android's authorization flow. Do not reset ADB keys or clear debugging authorizations without approval.

**ADB pairing fails**

- Reopen Android's Pair device with pairing code dialog and use its current pairing port and code.
- Keep `adb pair` and `adb connect` as separate commands.
- Do not guess values, repeatedly reuse expired codes, or assume pairing success means the debug connection is active.

**Port 8001 is already occupied**

- Identify the process listening on the port before taking action.
- Do not terminate it automatically.
- If appropriate, ask the user whether to use a different Zmux port, then install with `--port` and ensure the MCP client and optional tunnel use the same verified port.

**Zmux does not become healthy**

- Confirm `config.env` exists and the selected port is valid.
- Check `server.log` for the actual error; redact credentials and private data.
- Verify the process command line points to `~/.local/share/zmux/server.py`, not an older runtime.
- Check whether Flask is importable in the same Termux Python environment.
- Do not launch multiple copies or kill unrelated processes as a blind fix.

**Health endpoint works but the AI client cannot connect**

- Determine where the MCP client is running and what network path it supports.
- Remember that localhost is relative to the client process. A hosted assistant cannot automatically access the phone's localhost.
- Check endpoint path, port, transport compatibility, and bearer authentication configuration without revealing the token.
- Only consider a tunnel after explaining the exposure and receiving explicit approval.

**Phone-control tools appear unavailable**

- Check that ADB is connected and the intended device state is `device`.
- Confirm whether the server is in read-only mode. The default is intentionally read-only.
- Do not enable control merely to make a test pass; explain the permission change and ask first.
- Verify the MCP client has refreshed its discovered tool list after server changes.

**GitHub tools are missing or fail**

- Check server logs for GitHub extension import errors.
- Verify `github_mcp.py` exists in the Zmux runtime and compiled successfully.
- Check GitHub token file existence and mode without reading its contents to chat.
- Confirm repository scope and token permissions for the requested operation.
- Remember that read-only mode blocks GitHub write operations.

## 17. Completion checklist and hand-off report

Do not say “everything is working” until the relevant items below have been tested. Report each item as **verified**, **not tested**, or **blocked**, and briefly state the evidence.

- [ ] Repository access confirmed for the user.
- [ ] Termux environment confirmed.
- [ ] Python 3 and required dependencies available.
- [ ] Existing `~/phone-mcp` preserved.
- [ ] GitHub token file checked without exposing its contents.
- [ ] Installer source fetched from the intended repository and branch.
- [ ] Zmux runtime files installed under the expected directory.
- [ ] Configuration host is `127.0.0.1`.
- [ ] Bearer authentication is enabled.
- [ ] Root execution is disabled.
- [ ] Termux read/write mode matches the requested core setup (default `PHONE_MCP_READONLY=0`).
- [ ] GitHub mutations remain blocked (`PHONE_MCP_GITHUB_READONLY=1`).
- [ ] Start/stop helper scripts exist and have restrictive permissions.
- [ ] Zmux process and local health endpoint verified.
- [ ] Termux shell command execution verified.
- [ ] Filesystem read and write verified in a temporary test location.
- [ ] ADB pairing completed only if proceeding to optional Android controls.
- [ ] ADB connection verified as `device`, only if proceeding to optional Android controls.
- [ ] MCP client connection and tool discovery verified.
- [ ] A harmless Termux shell command and filesystem read/write test verified in a temporary path.
- [ ] Any enabled control action tested only with approval and verified afterward.
- [ ] Zrok remains unused unless explicitly requested and approved.
- [ ] Credentials were not printed, pasted into chat, or committed.

At hand-off, provide a concise summary of what was installed, where it lives, which launcher to use, the actual configured port and Termux read/write state, what was verified, and what remains untested. Do not include tokens or private share URLs. Clearly distinguish a local health check from a successful remote MCP connection and distinguish mocked/offline tests from live ADB or Zrok operations.

## 18. Quick reference

| Task | Command / location | Important note |
|---|---|---|
| ADB pairing | `adb pair IP:PAIRING_PORT` | Use Android's current pairing dialog values. |
| ADB connect | `adb connect IP:DEBUG_PORT` | Use the separate debugging port. |
| Check ADB | `adb devices` | Intended device should show `device`. |
| Install/update | Run the authenticated README bootstrap | Preserve existing installations. |
| Start Zmux | `bash ~/zmux-start.sh` | This is the Zmux launcher. |
| Stop Zmux | `bash ~/zmux-stop.sh` | Stops only the managed Zmux process. |
| Health | `curl -i http://127.0.0.1:8001/health` | Adjust for the configured port. |
| Logs | `tail -n 80 ~/.local/share/zmux/server.log` | Redact secrets before sharing. |
| Runtime | `~/.local/share/zmux` | Default separate Zmux installation. |
| Config | `~/.local/share/zmux/config.env` | Do not expose sensitive custom values. |
| Server token | `~/.local/share/zmux/token` | Secret; never paste into chat. |
| GitHub token | `~/.config/zmux/github.token` | Secret; mode `600`; never paste into chat. |
| Optional tunnel | `zrok2 share public ... --headless` | Public exposure; explicit approval required. |

**Final instruction to the AI assistant:** Work carefully, inspect before changing, use the canonical repository links above, preserve the user's existing Termux setup, keep credentials private, ask before consequential changes, and verify every important claim against the actual device or repository state.
