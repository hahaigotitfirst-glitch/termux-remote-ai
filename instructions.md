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

The Zmux repository is public. Users do not need a GitHub token to download or install it. The optional GitHub API integration uses a separate fine-grained, read-only token.

## 2. Your role as the AI assistant

Act as a careful technical operator and setup guide, not merely as a source of generic instructions. If a supported Termux MCP connection is already available, use it to inspect the device and perform approved steps directly. Prefer checking the real state over asking the user to paste terminal output. If no terminal connection exists, give commands in small, clearly separated steps and ask the user to return only the relevant output.

Before running commands:

1. Read this complete guide and the current repository README.
2. Establish whether the user wants a fresh installation, an update, a repair, or only a connection guide. Do not treat those as interchangeable.
3. Inspect the existing Termux environment before changing it.
4. Explain any meaningful permission or network exposure before enabling it.
5. Ask for explicit approval before consequential changes, including creating a public Zrok share, stopping an existing share, replacing an existing installation, or changing an existing MCP configuration. The installer is read-only by default. The user must explicitly choose --enable-control to enable shell/run and write tools; phone approval is disabled by default.
6. After each major stage, verify the result and report what was actually verified. Do not claim success merely because a command was issued.

Do not make the user repeat facts already established in the current conversation or available from reliable project/device context. Do not repeatedly request screenshots or copied logs if direct inspection tools are available.

## 3. Installation strategy: Termux first, Android later

The first goal is a working AI-to-Termux connection as early as possible. Do not make Android Wireless debugging, ADB installation, device pairing, screenshots, or UI controls prerequisites for the first installation.

**Stage 1 — Core Termux access (do this first):** install the MCP server and Flask dependency, start the authenticated local service, connect the AI assistant through its supported network route, and verify tool discovery and harmless read-only operations. The installer defaults to read-only mode (`PHONE_MCP_READONLY=1`). If the user explicitly wants shell execution and filesystem write tools, use `--enable-control`; this is a consequential permission change, not a prerequisite. The core install does not require `android-tools`, `adb pair`, `adb connect`, or Zrok. Physical phone approval is disabled by default (`PHONE_MCP_APPROVAL_REQUIRED=0`). GitHub write actions remain independently blocked by default; root remains disabled.

**Stage 2 — Android controls (optional, later):** only when the user wants phone screenshots, UI hierarchy, taps, swipes, app operations, or device diagnostics, install `android-tools`, enable Android Wireless debugging, pair, connect, and verify exactly one authorized device. Do not delay Stage 1 for this.

**Stage 3 — Optional remote route:** if the AI client is cloud-hosted and cannot reach the local endpoint, determine the supported secure route. An existing approved private tunnel may be used; creating or changing a Zrok share is a separate explicit action.

## 4. Understand the components before installing

Zmux is composed of several distinct parts. Keep their responsibilities clear:

- **Android Wireless debugging** is an Android Developer-options feature. It supplies a temporary pairing address/port and pairing code, then a separate connection address/port.
- **ADB (`adb`)** is the Android Debug Bridge client installed in Termux through the `android-tools` package. `adb pair` establishes the wireless-debugging pairing; `adb connect` connects to the debugging endpoint. These are separate operations and normally use different ports.
- **`setup.sh`** is the installer. It checks that it is running inside Termux, automatically installs missing mandatory Termux packages `python` and `curl`, installs Flask if needed, downloads the Python server and integration modules, writes the Zmux runtime configuration, and creates start/stop helper scripts. Zrok integration is optional: with `--enable-zrok --zrok-name NAME`, it starts the configured Zrok share after Zmux starts. It does not install or authenticate `zrok2`, reserve a Zrok name, perform Android pairing, or run `adb connect`.
- **`server.py`** is the phone-control MCP server. It exposes the MCP HTTP endpoint and the health endpoint. ADB-backed functions depend on a working and authorized ADB connection.
- **`github_mcp.py`** adds repository-scoped GitHub tools. Its GitHub API credential is separate from the Zmux MCP query token.
- **`memory_mcp.py`** bridges to a separately installed local `memory-mcp` CLI; it does not bundle the memory database or install that CLI.
- **`intelligence/intelligence_mcp.py`** adds local tool discovery, guarded dispatch, health, and recovery guidance.
- **Shizuku (`rish`) and Skillet** are optional external backends. Zmux exposes their supported tools only when the corresponding local backend is installed and reachable.
- **`zmux-start.sh` and `zmux-stop.sh`** are generated by the installer. They manage the Zmux runtime installed under `~/.local/share/zmux` by default.
- **Zrok 2 (`zrok2`)** is an optional tunnel client. A Zrok share is not required for a local-only setup. The updated installer can manage an existing public name when explicitly enabled; it does not install/authenticate Zrok or reserve a name. Creating a public share is a separate network-exposure decision and must never happen silently.
- **The AI assistant's MCP client** is the other end of the connection. A healthy Termux server does not prove that a cloud-hosted assistant can reach the phone. The client must have a supported route to the endpoint and the correct authentication configuration.

Do not describe these components as one command or imply that the installer performs all of them automatically.

## 5. Critical preservation and safety rules

- **Preserve existing installations.** The default Zmux runtime is `~/.local/share/zmux`. The installer is designed not to modify `~/phone-mcp`. Do not copy Zmux over `~/phone-mcp`, rename the old directory, delete the old server, or reuse an old launcher unless the user explicitly requests a migration and approves a verified plan.
- **Do not assume old patches are present.** A pre-existing `~/phone-mcp/server.py` may contain user-specific changes that differ from the repository's current `server.py`. Compare versions, hashes, and relevant patch behavior before claiming compatibility. Never silently replace the working copy.
- **Use the correct launcher.** The Zmux installer creates `~/zmux-start.sh` and `~/zmux-stop.sh`. A pre-existing `~/go.sh` may start another runtime, such as `~/phone-mcp/server.py`. Inspect a launcher before using it. Do not assume `go.sh` starts Zmux.
- **Keep the default network boundary.** The intended safe local default is host `127.0.0.1`, query-token authentication required for MCP requests, and root execution disabled. The optional Zrok public share forwards requests to this loopback listener without changing the listener to `0.0.0.0`. Do not change the listener to an externally reachable interface as a shortcut.
- **Understand core permissions.** The installer defaults to read-only mode. --enable-control explicitly enables Termux shell/run and write tools. Phone approval is disabled by default; an AI-supplied confirm=true is not a security boundary. Commands still run as the normal Termux app user and are not sandboxed. Root remains disabled. GitHub writes are independently blocked.
- **Root stays disabled.** Do not enable root execution or recommend rooting the phone as part of ordinary setup.
- **Protect credentials.** Never ask the user to paste a GitHub token, Zmux MCP query token, Zrok token, password, Android ADB pairing code, or OAuth secret into chat. Never print them in logs, tool output, screenshots, or a Git commit. If a secret is accidentally exposed, advise revoking/rotating it.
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
- Only if the optional GitHub API extension is being configured, check whether the GitHub token file exists and has mode 600. It is not required for installation. Never print its contents.
- Does `~/phone-mcp` already exist? If so, record that it is a separate installation and preserve it.
- Does `~/.local/share/zmux` already exist? If so, determine whether this is an update or repair. The installer makes timestamped backups of existing server and integration-module files in that runtime directory before replacing them, but still inspect the current configuration and state first.
- Is the configured Zmux port already in use? If it is, identify the owning process before choosing another port. Do not kill an unknown process just to make the installer succeed.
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

## 7. Optional GitHub API integration

The repository is public. The installer downloads setup.sh, server.py, and github_mcp.py without a GitHub token. Do not request or require a GitHub token just to install Zmux.

Only the optional GitHub API extension needs a fine-grained token. Store it locally at ~/.config/zmux/github.token with permissions 600, or use ZMUX_GITHUB_TOKEN in the Termux environment. Never print the token or send it to the AI assistant.

Create the token with access restricted to the single Zmux repository and only Metadata: read-only plus Contents: read-only. Do not grant any GitHub write permissions. The server blocks GitHub mutation tools, and the extension rejects non-GET/HEAD HTTP methods. Keep the credential read-only at GitHub itself because shell commands run as the Termux app user and can read files accessible to that user. A local read-only flag alone cannot protect a write-scoped token from direct use by an approved shell command.

## 8. Install required Termux packages

The installer now installs the mandatory Termux packages `python` and `curl` automatically when missing, using `pkg install -y`. It also installs Flask through Python pip if Flask is absent; if pip itself is missing, it attempts to install `python-pip`. You do not need to pre-install these manually. Do not install `android-tools` yet. ADB, Termux:API, Shizuku, Skillet, memory-mcp, and zrok2 are separate optional integrations and are not all installed by this setup script. Do not install a large collection of packages without a demonstrated need. If package installation fails, capture the exact error without exposing credentials and diagnose it before continuing.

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

The repository is public. No GitHub token is needed to install Zmux. From Termux, download the current installer and run it:

    curl -fsSL https://raw.githubusercontent.com/hahaigotitfirst-glitch/termux-remote-ai/main/setup.sh -o setup.sh
    bash setup.sh

The default installation is read-only. If the user explicitly chooses full Termux shell/run and write access, run bash setup.sh --enable-control. If the user explicitly chooses GitHub mutation tools, add --enable-github-writes. Physical phone approval is disabled by default; do not require Android’s `am` command for ordinary setup. The GitHub extension token is optional and must be read-only at GitHub.

The installer automatically installs missing `python` and `curl` Termux packages, ensures Flask is available, downloads `server.py`, `github_mcp.py`, `chrome_mcp.py`, `memory_mcp.py`, and `intelligence/intelligence_mcp.py`, compiles the Python files, and runs its embedded implementation/patch verification before replacing installed files. It writes a loopback-only configuration with query-token authentication required, Termux read-only enabled by default, phone approval disabled, GitHub mutations blocked by default, and root disabled. It creates the managed Zmux start/stop scripts plus Zrok start/stop scripts. Zrok remains disabled unless configured with `--enable-zrok` or `--zrok-name NAME`; the installer does not modify `~/phone-mcp`. The default local port is `8002`; a deliberately selected `--port` or `ZMUX_PORT` value overrides it. Existing configured ports and Zrok settings are preserved on routine updates unless explicitly changed.


## 11. Verify the installed files and configuration

After installation, verify these expected paths (unless a custom runtime directory was deliberately configured):

```text
~/.local/share/zmux/server.py
~/.local/share/zmux/github_mcp.py
~/.local/share/zmux/chrome_mcp.py
~/.local/share/zmux/memory_mcp.py
~/.local/share/zmux/intelligence/intelligence_mcp.py
~/.local/share/zmux/config.env
~/zmux-start.sh
~/zmux-stop.sh
```

Check existence and permissions without printing secrets:

```bash
ls -l ~/.local/share/zmux/server.py ~/.local/share/zmux/github_mcp.py ~/.local/share/zmux/chrome_mcp.py ~/.local/share/zmux/memory_mcp.py ~/.local/share/zmux/intelligence/intelligence_mcp.py
stat -c '%a %n' ~/.local/share/zmux ~/.local/share/zmux/config.env
ls -l ~/zmux-start.sh ~/zmux-stop.sh
```

The expected configuration values are:

```text
PHONE_MCP_HOST=127.0.0.1
PHONE_MCP_PORT=8002
PHONE_MCP_AUTH=1
PHONE_MCP_READONLY=1
PHONE_MCP_APPROVAL_REQUIRED=0
PHONE_MCP_GITHUB_READONLY=1
PHONE_MCP_ALLOW_ROOT=0
```

The port may differ if the user chose `--port` or `ZMUX_PORT`. The default is `PHONE_MCP_READONLY=1` (read-only). `--enable-control` explicitly sets it to `0`. `PHONE_MCP_APPROVAL_REQUIRED=0` disables physical confirmation on the phone. `PHONE_MCP_GITHUB_READONLY=1` keeps GitHub mutations blocked independently; set it to `0` only when GitHub write tools are deliberately enabled. Optional Zrok settings are `ZMUX_ZROK_ENABLED=0|1` and `ZMUX_ZROK_NAME=<existing-public-name>`. Do not paste the entire config file into chat.

The Zmux MCP query token is generated on first server start and stored at:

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

The start script reads the configured port, starts the installed `~/.local/share/zmux/server.py`, and checks the local health endpoint. It verifies the process and expects the health response to identify the server as `zmux`. If startup fails, it prints recent log lines. The stop script checks that the PID corresponds to the managed Zmux server before attempting to stop it. The installer also generates `~/zmux-tunnel-start.sh` and `~/zmux-tunnel-stop.sh` for the optional managed Zrok share; these scripts do not replace the Zmux service scripts.

Check health locally (substitute the configured port if it is not the default `8002`):

```bash
curl -i http://127.0.0.1:8002/health
```

Inspect recent logs if necessary:

```bash
tail -n 80 ~/.local/share/zmux/server.log
```

A health endpoint response is useful for confirming that the local HTTP service is running. It does not by itself prove that the external AI client can reach the service. During Stage 1, verify Termux shell and filesystem read/write. ADB authorization and phone actions are intentionally deferred until Stage 2; GitHub authentication and repository actions are separate.

Do not use a previous `~/go.sh` script without inspecting it. The intended Zmux launcher is `~/zmux-start.sh`. A legacy launcher may point to a different server and port. Never kill an unknown process to free the configured port; inspect the process and ask before stopping a service that may belong to another project.

## 13. Connect the AI assistant's MCP client

After the local server is healthy, configure the AI assistant or MCP client using the connection method that the specific client supports. Do not assume all AI products support the same transport, authentication headers, local-network access, or remote tunnel configuration.

The default local endpoint is:

```text
http://127.0.0.1:8002/mcp?token=<private-token>
```

Zmux authenticates MCP requests with a query token on the `/mcp` endpoint. The token is stored privately at `~/.local/share/zmux/token`. Configure the MCP client with the complete endpoint URL, including the token, using a secure/private configuration field. Treat the entire URL as a secret: do not paste it into chat, commit it, include it in screenshots, or expose it in logs. Do not use a bearer header, OAuth flow, browser-pairing page, or one-time MCP pairing code for this connection. The query token is not the optional GitHub API token. If the AI assistant is cloud-hosted, `127.0.0.1` refers to the cloud environment, not the Android phone; use an explicitly approved secure remote route when needed.

For Stage 1, verify the local server, AI client connection, authentication, tool discovery, and read-only behavior. If control was enabled, test a harmless shell command and temporary filesystem write.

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

Zrok is optional. A working local Zmux installation does not require it. The updated installer can manage an existing reserved public name, but it does not download or authenticate the Zrok client, reserve a name, or silently enable a tunnel. A public share creates an externally reachable address; obtain the user's explicit approval before enabling it.

**Prerequisites:** `zrok2` must already be installed and enrolled/authenticated on the phone, and the user must already own/reserve a public name in the `shares.zrok.io` namespace. The installer checks for the `zrok2` executable and the `--name-selection` option. It does not provision Zrok accounts or install the binary.

To enable a specific existing name (example only; use the user's confirmed name):

```bash
bash setup.sh --enable-zrok --zrok-name YOUR_RESERVED_NAME
```

This stores `ZMUX_ZROK_ENABLED=1` and `ZMUX_ZROK_NAME=YOUR_RESERVED_NAME`, starts Zmux first, then launches the generated `~/zmux-tunnel-start.sh`. The managed tunnel command targets `http://127.0.0.1:<configured-port>` and uses the installed CLI's name-selection option. The public URL is `https://YOUR_RESERVED_NAME.shares.zrok.io`. The installer checks the public `/health` endpoint and expects a healthy Zmux response before reporting verification. A running local server alone does not prove the public route works.

Generated helpers:

```bash
bash ~/zmux-tunnel-start.sh
bash ~/zmux-tunnel-stop.sh
```

The start helper checks local Zmux health, starts `zrok2 share public` in headless/local mode, records its managed PID and log under `~/.local/share/zmux/`, and polls the public health endpoint. The stop helper stops only the PID it recorded and checks that the process command line is a Zrok public share. It is not a general-purpose stop command for other Zrok shares. The installer does not stop or modify unrelated existing shares.

To disable automatic tunnel startup on a later installer run, use `--disable-zrok`. This disables the managed integration in config; it does not necessarily stop an already-running share. Stop the managed share separately with `bash ~/zmux-tunnel-stop.sh`. Routine updates preserve the existing Zrok setting unless explicitly changed.

A Zrok tunnel and an ADB connection solve different problems. Zrok provides a network path to the Zmux HTTP endpoint; ADB is still required for ADB-backed phone operations. A tunnel does not pair the phone or authorize ADB. MCP requests remain protected by the Zmux query token. The remote MCP client endpoint must include `?token=<private-token>`; treat the complete URL as a credential and keep it out of public logs, screenshots, repositories, and chat. Do not share the tokenized URL publicly.

If the user only wants local access, do not pass `--enable-zrok` or `--zrok-name`; the default remains local-only.

## 15. GitHub MCP extension

`github_mcp.py` is installed alongside `server.py` and is loaded by the Zmux server when available. It uses Python's standard library and the GitHub REST API. It is not the same thing as an official ChatGPT GitHub connector.

The extension's credential is read from `~/.config/zmux/github.token` or, if configured, `ZMUX_GITHUB_TOKEN`. The GitHub token is not the Zmux MCP query token. The extension includes tools for repository status and metadata, browsing and reading files, branches and commits, pull requests, issues and comments, releases, and GitHub Actions workflows/runs/dispatch. The exact available tools should be confirmed from the running server rather than assumed from an old list. For multi-file publishing, prefer `github_publish_transaction`: it reviews one complete manifest, creates one Git commit for all files, updates the branch without force-pushing, and can open the pull request in the same approved transaction. This avoids one phone prompt per file.

GitHub mutation tools are blocked independently by `PHONE_MCP_GITHUB_READONLY=1`, even when Termux shell and filesystem writes are enabled. Keep GitHub writes separately gated; enable them only with explicit intent, a narrowly scoped PAT, and user-authorized operation without mandatory phone approval. Prefer one `github_publish_transaction` for a reviewed multi-file publish rather than repeated `github_put_file` calls. Keep the GitHub token scoped to this repository and to the permissions needed for the chosen actions. Never ask the user to paste it into chat.

When modifying repository files, preserve unrelated user changes. Inspect diffs, run applicable tests, check syntax, and verify published GitHub contents. Never force-push or overwrite newer remote work. If local Git history is unrelated to remote main, preserve a backup and use remote main as the base.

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

- Confirm the public repository URL and branch are correct.
- Check only the token file's existence and mode; do not print its value.
- A 404 may mean the public repository path or branch is wrong, or the file is unavailable. A 403 may indicate token permissions or repository access restrictions.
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

**The configured Zmux port is already occupied**

- Identify the process listening on the port before taking action.
- Do not terminate it automatically.
- If appropriate, ask the user whether to use a different Zmux port, then install with `--port` and ensure the MCP client and optional tunnel use the same verified port.

**Zmux does not become healthy**

- Confirm `config.env` exists and the selected port is valid.
- Check `server.log` for the actual error; redact credentials and private data.
- Verify the process command line points to `~/.local/share/zmux/server.py`, not an older runtime.
- Check whether Flask is importable in the same Termux Python environment.
- Do not launch multiple copies or kill unrelated processes as a blind fix.

**Zrok tunnel does not start or public health verification fails**

- Confirm `zrok2` is installed, authenticated, and the existing public name is reserved in the correct namespace.
- Check `zrok2 version` and `zrok2 share public --help`; this installer expects `--name-selection` support.
- Confirm `ZMUX_ZROK_ENABLED=1`, the configured name, and the actual Zmux port without exposing tokens.
- Check `~/.local/share/zmux/zrok-share.log` and the managed PID file. Do not paste credentials or tokenized URLs into chat.
- Confirm local `http://127.0.0.1:<port>/health` works before troubleshooting the public route.
- If the public `/health` request times out, do not claim the tunnel is verified. The share process may still be running; inspect it before retrying to avoid duplicate shares.
- `--disable-zrok` changes future startup behavior; it does not stop a live share. Use the managed stop helper only for the share it owns.

**Health endpoint works but the AI client cannot connect**

- Determine where the MCP client is running and what network path it supports.
- Remember that localhost is relative to the client process. A hosted assistant cannot automatically access the phone's localhost.
- Check endpoint path, configured port, transport compatibility, and whether the MCP client preserves the query string on requests. Confirm the URL includes the correct query token. Do not substitute OAuth, browser pairing, or a bearer header.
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
- [ ] Python 3 and curl available (installer auto-installs them if missing); Flask import verified.
- [ ] Existing `~/phone-mcp` preserved.
- [ ] GitHub token file checked without exposing its contents.
- [ ] Installer source fetched from the intended repository and branch.
- [ ] Zmux runtime files installed under the expected directory.
- [ ] Configuration host is `127.0.0.1`.
- [ ] Main MCP query-token authentication is enabled; missing or invalid query tokens are rejected.
- [ ] Root execution is disabled.
- [ ] Termux read-only default is active unless --enable-control was explicitly selected.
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
- [ ] Zrok remains disabled unless explicitly requested and approved; if enabled, local and public `/health` checks both pass.
- [ ] Credentials were not printed, pasted into chat, or committed.

At hand-off, provide a concise summary of what was installed, where it lives, which launcher to use, the actual configured port and Termux read/write state, what was verified, and what remains untested. Do not include tokens or private share URLs. Clearly distinguish a local health check from a successful remote MCP connection and distinguish mocked/offline tests from live ADB or Zrok operations.

## 18. Quick reference

| Task | Command / location | Important note |
|---|---|---|
| ADB pairing | `adb pair IP:PAIRING_PORT` | Use Android's current pairing dialog values. |
| ADB connect | `adb connect IP:DEBUG_PORT` | Use the separate debugging port. |
| Check ADB | `adb devices` | Intended device should show `device`. |
| Install/update | Run the public README installer | Preserve existing installations. |
| Start Zmux | `bash ~/zmux-start.sh` | This is the Zmux launcher. |
| Stop Zmux | `bash ~/zmux-stop.sh` | Stops only the managed Zmux process. |
| Health | `curl -i http://127.0.0.1:8002/health` | Adjust for the configured port. |
| Logs | `tail -n 80 ~/.local/share/zmux/server.log` | Redact secrets before sharing. |
| Runtime | `~/.local/share/zmux` | Default separate Zmux installation. |
| Config | `~/.local/share/zmux/config.env` | Do not expose sensitive custom values. |
| MCP query token | `~/.local/share/zmux/token` | Secret; tokenized endpoint URL must remain private. |
| GitHub token | `~/.config/zmux/github.token` | Secret; mode `600`; never paste into chat. |
| Enable managed tunnel | `bash setup.sh --enable-zrok --zrok-name NAME` | Requires authenticated `zrok2` and an existing reserved public name; explicit approval required. |
| Start managed tunnel | `bash ~/zmux-tunnel-start.sh` | Targets the configured local Zmux port and verifies public `/health`. |
| Stop managed tunnel | `bash ~/zmux-tunnel-stop.sh` | Stops only the managed share PID. |
| Disable tunnel on future setup runs | `bash setup.sh --disable-zrok` | Does not itself stop an already-running share. |

**Final instruction to the AI assistant:** Work carefully, inspect before changing, use the canonical repository links above, preserve the user's existing Termux setup, keep credentials private, ask before consequential changes, and verify every important claim against the actual device or repository state.
