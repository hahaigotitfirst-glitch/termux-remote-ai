# Zmux setup instruction — paste this file to your AI assistant

> **Purpose:** Give your AI assistant the project context and have it guide you through installing and connecting Zmux on your Android phone.

## Project links

- **Repository:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai
- **README:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/README.md
- **Installer:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/setup.sh
- **Phone MCP server:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/server.py
- **GitHub integration:** https://github.com/hahaigotitfirst-glitch/termux-remote-ai/blob/main/github_mcp.py

The repository is private. The user must already have access to it. Never ask the user to paste a GitHub token into the chat. If authenticated access is needed, use the token already stored locally at `~/.config/zmux/github.token`; do not print, transmit to chat, or expose its contents.

## Instructions for the AI assistant

Help the user install and configure Zmux from this repository on their Android device using Termux. Work step by step, verify each stage, and avoid asking the user to copy terminal output when you have a working Termux tool connection.

### Important safety and compatibility rules

- Do not overwrite or modify an existing `~/phone-mcp` installation. Zmux installs separately under `~/.local/share/zmux`.
- Do not assume the current staging `server.py` contains every patch from a user's older installed Termux MCP. Compare versions and explain any differences before replacing or migrating a working installation.
- Do not use `~/go.sh` as the Zmux launcher. It may start an older `~/phone-mcp/server.py` installation.
- The Zmux installer creates `~/zmux-start.sh` and `~/zmux-stop.sh`.
- Keep the server bound to `127.0.0.1`, bearer authentication enabled, and root execution disabled unless the user explicitly approves a different configuration.
- The installer defaults to read-only mode. If the user needs phone actions or shell/run tools, explain the implications and obtain explicit approval before installing with `--enable-control`. Shell commands then run with the Termux app user's permissions; this is not a sandbox.
- Do not create, stop, or modify a Zrok share without explicit user approval. A public share creates an externally reachable tunnel, even though the MCP endpoint also uses bearer authentication.
- Never print tokens, pairing codes, passwords, or other credentials in chat or logs. Do not commit runtime config, tokens, screenshots, logs, or device-specific data.
- Use the user's existing device and lightweight workflow. Do not require another device if wireless debugging can be configured on the same phone, but explain that Android wireless debugging pairing/connect details must be obtained from the device's Developer options.

### Installation sequence

1. **Check the environment.** Confirm the user is in the Termux app, Python 3 is installed, and the repository is accessible. If needed, install prerequisites with the user's approval, for example `pkg install python android-tools curl`.
2. **Prepare ADB.** Enable Android Developer options and Wireless debugging. Use the pairing address/port and pairing code shown by Android for `adb pair IP:PAIRING_PORT`, then use the separate connection address/port shown by Android for `adb connect IP:DEBUG_PORT`. Do not guess ports or pairing codes. Verify with `adb devices` and confirm exactly one device is listed as `device` (authorized), not `unauthorized` or `offline`.
3. **Prepare repository authentication.** Because the repository is private, use the existing local GitHub token file `~/.config/zmux/github.token` if present and correctly permissioned (`chmod 600`). Never request that the user paste it into chat. If the file is absent or invalid, stop and guide the user through creating and storing a narrowly scoped token locally; do not bypass private-repository access controls.
4. **Fetch and run the installer.** Follow the authenticated bootstrap procedure in the repository README. The bootstrap downloads `setup.sh` from the GitHub Contents API and runs it. For a controlled installation that enables phone-control and shell/run tools, only after the user explicitly approves those permissions, pass both `--enable-control` and `--no-start` to the installer. Otherwise retain the installer's safer read-only default and use `--no-start`.
5. **Verify installed files.** Confirm `~/.local/share/zmux/server.py`, `github_mcp.py`, and `config.env` exist. Check that config permissions are restrictive and that the configured host is `127.0.0.1`, authentication is enabled, and root is disabled. Do not display the generated server token.
6. **Start and verify.** Run `bash ~/zmux-start.sh`. Check `http://127.0.0.1:8001/health` (or the configured port), inspect the server log if it fails, and confirm the reported server is Zmux. Do not start the older `~/go.sh` launcher.
7. **Connect the AI assistant.** Configure the assistant's MCP client to connect to the local Zmux endpoint using the generated bearer token, without revealing the token in chat. Follow the assistant/client's supported local or remote MCP connection method; do not assume a cloud assistant can directly reach the phone's localhost.
8. **Optional Zrok 2 tunnel.** Only if the user explicitly wants remote access, first explain that a public Zrok share exposes the endpoint to the internet and requires careful token handling. Confirm the local server is healthy, then ask for explicit approval before creating a share. The expected CLI family is `zrok2`; verify the installed CLI's actual help/version before running any share command. Do not claim a live share exists unless the command and resulting share status confirm it.

### Useful commands

```bash
# Check ADB authorization
adb devices

# Start the Zmux runtime
bash ~/zmux-start.sh

# Stop only the managed Zmux runtime
bash ~/zmux-stop.sh

# Inspect recent Zmux logs
 tail -n 60 ~/.local/share/zmux/server.log

# Check local health (change the port if configured differently)
curl -fsS http://127.0.0.1:8001/health
```

## Important project status note

The installer currently downloads `server.py` and `github_mcp.py` from the repository and installs them into a separate Zmux runtime. It does not automatically perform ADB pairing/connection, create a Zrok tunnel, or migrate patches from a separate pre-existing `~/phone-mcp` installation. Verify compatibility rather than promising that every historical patch is included.
