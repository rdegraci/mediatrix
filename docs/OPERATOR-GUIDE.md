# Operator guide

How to install, run, and maintain **mediatrix**.

## Requirements

- Python 3.10+
- macOS for LaunchAgent daemon commands (Application Support app dir;
  Windows/Linux fallbacks exist for config/logs only)

## Install

Editable install from the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Console command: `mediatrix`  
Python module: `python -m mediatrix`

## Local server

Default bind: `127.0.0.1:4050` (from app-dir `config.yaml`).

```bash
mediatrix daemon run
```

UI: [http://127.0.0.1:4050/](http://127.0.0.1:4050/)

The server prints `Log file: …` when it starts and when it exits (session log
under `<appdir>/logs/`).

Do not bind `0.0.0.0` unless you intentionally override `host` in `config.yaml`
and accept the exposure risk. Non-loopback hosts are refused by default.

## Daemon (macOS LaunchAgent)

```bash
mediatrix daemon install
mediatrix daemon uninstall
mediatrix daemon start
mediatrix daemon stop
mediatrix daemon restart
mediatrix daemon status
mediatrix daemon run
```

| Item | Value |
| --- | --- |
| Label | `com.mediatrix.daemon` |
| Plist | `~/Library/LaunchAgents/com.mediatrix.daemon.plist` |
| Domain | `gui/$(id -u)` |
| Program | `mediatrix daemon run` (falls back to `python -m mediatrix daemon run`) |
| Capture log | `<appdir>/logs/daemon.log` |

`daemon install` / `uninstall` / lifecycle commands refuse clearly on non-macOS.

## App directory

| Platform | Path |
| --- | --- |
| macOS | `~/Library/Application Support/mediatrix/` |
| Windows | `%APPDATA%\mediatrix\` |
| Linux | `${XDG_CONFIG_HOME:-~/.config}/mediatrix/` |

On first run the app creates this directory and seeds:

| Example in package | Live file in app dir | Role |
| --- | --- | --- |
| `dot_env.example` | `.env` | Secrets |
| `config.yaml.example` | `config.yaml` | Tunable knobs (`host` / `port`) |

Existing live files are never overwritten. Use `mediatrix --show-config` to
print the app dir path (no session log for this flag).

## Logs

| Log | Path | Role |
| --- | --- | --- |
| Session | `<appdir>/logs/session-*.log` | Per-process run (CLI and `daemon run`) |
| Daemon capture | `<appdir>/logs/daemon.log` | LaunchAgent stdout/stderr |

The CLI/server prints `Log file: …` when a normal run **starts** and when it
**exits**. LaunchAgent capture does not replace session logs.

## Working directory (cwd)

Each side has a **Working directory (cwd)** field in Settings.

- Empty → that LLM must not assume disk/source visibility
- Set to a path → standing requests remind the model it may read under that directory

Disk access is gated by cwd (the old source-access checkbox is derived from it).

## Harness

Each side has a **Harness** dropdown:

| Value | Behavior |
| --- | --- |
| None | No coding harness tools (HTTP chat Completions / Responses only) |
| Built-In | On Send, runs a multi-round tool loop with budgeted context; tools are sandboxed to that side's cwd |
| Vendor | On Send, invokes a vendor coding CLI in print mode under cwd; Provider is ignored |

Defaults: LLM A → None; LLM B (Developer) → Built-In. Built-In and Vendor require a non-empty cwd or Send fails.

**Vendor Model field:** put the CLI name (`agent`, `claude`, or `codex`), optionally with the CLI’s own model as `binary:model` (for example `agent:composer-2`, `claude:sonnet`). Provider is ignored. Mediatrix stores a per-side resume/chat id so later Sends continue the same CLI session. Write Files / Run Commands do not apply to Vendor (the CLI has its own tools).

| Model value | CLI | Notes |
| --- | --- | --- |
| `agent` / `agent:<model>` | Cursor Agent (`agent`) | print mode (`agent -p`); CLI login / optional `CURSOR_API_KEY` |
| `claude` / `claude:<model>` | Claude Code (`claude`) | print mode with session resume |
| `codex` / `codex:<model>` | OpenAI Codex CLI (`codex`) | `codex exec` with session resume |

Each side also has:

- **Write Files** — when checked, Built-In may use `write_file`, `mkdir`, and `str_replace` under cwd. Defaults: LLM A → off; LLM B → on.
- **Run Commands** — when checked, Built-In may use allowlisted `run_command` under cwd (pytest, ruff, mypy, pyright, tsc, make, `python -m …`, and limited `npm`/`npx`). Defaults: LLM A → off; LLM B → on.

Built-In tools: `echo`, `list_dir`, `read_file` (optional line `offset`/`limit`), `search` (rg then grep); plus `write_file`, `mkdir`, and `str_replace` when Write Files is on; plus `run_command` when Run Commands is on. Prefer `str_replace` for edits and `write_file` for new files. `read_file` / `list_dir` / `search` follow symlinks even when the target is outside cwd; write tools still require the resolved path to stay inside cwd. Tool chatter goes to Raw stream / session logs; the working panel gets the final reply only.

## Model providers

Each side (LLM A / LLM B) has a **Provider** dropdown in Settings. Provider applies when **Harness** is None (HTTP). When Harness is Vendor, Provider is ignored and **Model** names the CLI.

| Provider | Base URL | Wire format | API key env var |
| --- | --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | Responses API (`POST /v1/responses`) | `OPENAI_API_KEY` |
| xAI | `https://api.x.ai/v1` | Chat Completions | `XAI_API_KEY` |
| Anthropic | `https://api.anthropic.com/v1` | Chat Completions (OpenAI-compatible) | `ANTHROPIC_API_KEY` |

**Reset (per side on Settings):** starts a new session without changing settings. Clears that side’s conversation history (so Built-In / HTTP Sends reload from the standing system prompt only) and clears the Vendor resume/chat id (so the next Vendor Send creates a fresh continuity session). Distinct from **Reset … to defaults**, which restores settings fields.

Enter the provider’s model id in **Model** when Harness is None (for example `gpt-6-luna`). Keys live in
the app-dir `.env` (seeded from `dot_env.example`). `API_KEY` is an optional
fallback when a provider-specific key is unset.

## Front-end security policy

- No Node, npm, yarn, pnpm, or JS bundlers
- No CDN-loaded JS/CSS
- Only third-party browser library: Bootstrap **5.3.9** under
  `mediatrix/web/vendor/bootstrap/`
- All other UI is first-party HTML, CSS, and local JS in the repo

## CLI

```bash
mediatrix --help
mediatrix --version
mediatrix --show-config
mediatrix daemon --help
```

## Notes symlink (optional)

If `OBSIDIAN_MAIN_VAULT` is set and that directory exists, the scaffold may create:

`notes` → `$OBSIDIAN_MAIN_VAULT/mediatrix`

`notes` is gitignored.

## Troubleshooting

- Missing config: delete or rename only if you intend to re-seed from examples.
- Check the printed session log path after a failed run.
- Daemon not loading: `mediatrix daemon status` and inspect
  `~/Library/LaunchAgents/com.mediatrix.daemon.plist`.
