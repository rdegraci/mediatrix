# Operator guide

How to install, run, and maintain **mediatrix**.

## Requirements

- Python 3.10+
- macOS for LaunchAgent daemon commands (Application Support app dir;
  Windows/Linux fallbacks exist for config/logs/data only)

## Install

Editable install from the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Console command: `mediatrix`  
Python module: `python -m mediatrix`

Confirm:

```bash
mediatrix --version
mediatrix --show-config
```

`--show-config` prints the per-user app directory and exits (no session log).

## Local server

The UI is served only by `daemon run` (foreground Uvicorn). A bare
`mediatrix` invocation does not start the server.

Default bind: `127.0.0.1:4050` (from app-dir `config.yaml`).

```bash
mediatrix daemon run
```

| # | URL | Purpose |
| --- | --- | --- |
| 1 | [http://127.0.0.1:4050/](http://127.0.0.1:4050/) | Workspace |
| 2 | [http://127.0.0.1:4050/settings](http://127.0.0.1:4050/settings) | Per-side model settings |

The server prints `Log file: …` to stderr when it starts and when it exits
(session log under `<appdir>/logs/`).

Do not bind `0.0.0.0` unless you intentionally override `host` in `config.yaml`
and accept the exposure risk. Non-loopback hosts are refused by default
(`127.0.0.1`, `localhost`, and `::1` only).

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

| # | Item | Value |
| --- | --- | --- |
| 1 | Label | `com.mediatrix.daemon` |
| 2 | Plist | `~/Library/LaunchAgents/com.mediatrix.daemon.plist` |
| 3 | Domain | `gui/$(id -u)` |
| 4 | Program | `mediatrix daemon run` (falls back to `python -m mediatrix daemon run`) |
| 5 | Capture log | `<appdir>/logs/daemon.log` |

`daemon install` / `uninstall` / lifecycle commands raise clearly on non-macOS.
`daemon run` works wherever Uvicorn can bind loopback.

## App directory

| # | Platform | Path |
| --- | --- | --- |
| 1 | macOS | `~/Library/Application Support/mediatrix/` |
| 2 | Windows | `%APPDATA%\mediatrix\` |
| 3 | Linux | `${XDG_CONFIG_HOME:-~/.config}/mediatrix/` |

On first run (`ensure_app_dir`) the app creates this directory and seeds:

| # | Example in package | Live file in app dir | Role |
| --- | --- | --- | --- |
| 1 | `dot_env.example` | `.env` | Secrets (API keys) |
| 2 | `config.yaml.example` | `config.yaml` | Tunable knobs (`host` / `port`) |

Existing live files are never overwritten. Edit the live files in the app dir —
not the examples in the repo.

### Layout under the app dir

| # | Path | Role |
| --- | --- | --- |
| 1 | `.env` | Provider API keys |
| 2 | `config.yaml` | Bind `host` / `port` (defaults `127.0.0.1` / `4050`) |
| 3 | `logs/` | Session and LaunchAgent capture logs |
| 4 | `data/settings.sqlite3` | Per-side Settings |
| 5 | `data/session.sqlite3` | Last-sent timestamps and Vendor resume/chat ids |
| 6 | `data/history.sqlite3` | Conversation history |
| 7 | `data/artifacts.sqlite3` | Working artifacts |

## Logs

| # | Log | Path | Role |
| --- | --- | --- | --- |
| 1 | Session | `<appdir>/logs/session-<UTC>-<id>.log` | Per-process run (`daemon run` and other CLI actions that set up logging) |
| 2 | Daemon capture | `<appdir>/logs/daemon.log` | LaunchAgent stdout/stderr |

The CLI/server prints `Log file: …` when a normal run **starts** and when it
**exits**. LaunchAgent capture does not replace session logs.

## Settings (persistent A/B context)

Open `/settings` (gear in the workspace). Each side has role label, description,
standing prompt, provider, model, cwd, harness, Write Files, Run Commands,
generation parameters, and response display preference.

Defaults:

| # | Field | LLM A | LLM B |
| --- | --- | --- | --- |
| 1 | Role | Architect / Critic | Developer |
| 2 | Provider | OpenAI | OpenAI |
| 3 | Harness | None | Built-In |
| 4 | Write Files | off | on |
| 5 | Run Commands | off | on |
| 6 | Temperature / max tokens / top_p | `0.7` / `16384` / `1.0` | same |
| 7 | Response display | Final result only | Final result only |

**Reset** (per side): clears that side’s conversation history and Vendor
resume/chat id. Settings values are unchanged. Distinct from **Reset … to
defaults**, which restores settings fields.

## Working directory (cwd)

Each side has a **Working directory (cwd)** field in Settings.

- Empty → that LLM must not assume disk/source visibility
- Set to a path → standing requests remind the model it may read under that directory

Disk access is gated by cwd (`has_source_code_access` is derived from a
non-empty cwd). Built-In and Vendor require a non-empty cwd or Send fails.

## Harness

Each side has a **Harness** dropdown:

| # | Value | Behavior |
| --- | --- | --- |
| 1 | None | HTTP only (Chat Completions / Responses). Provider applies. |
| 2 | Built-In | Multi-round tool loop under that side’s cwd; Provider still used for the model |
| 3 | Vendor | Invokes a coding CLI in print mode under cwd; Provider is ignored |

**Vendor Model field:** put the CLI name (`agent`, `claude`, or `codex`),
optionally with the CLI’s own model as `binary:model` (for example
`agent:composer-2`, `claude:sonnet`). Mediatrix stores a per-side resume/chat
id in `data/session.sqlite3` so later Sends continue the same CLI session.
Write Files / Run Commands do not apply to Vendor.

| # | Model value | CLI | Notes |
| --- | --- | --- | --- |
| 1 | `agent` / `agent:<model>` | Cursor Agent (`agent`) | print mode (`agent -p`); prompt via `--prompt-file`; CLI login / optional `CURSOR_API_KEY` |
| 2 | `claude` / `claude:<model>` | Claude Code (`claude`) | print mode with session resume |
| 3 | `codex` / `codex:<model>` | OpenAI Codex CLI (`codex`) | `codex exec` with session resume |

Binaries are resolved from `PATH`, then `~/.local/bin`, `~/.cursor/bin`,
`/usr/local/bin`, and `/opt/homebrew/bin`.

Each side also has:

- **Write Files** — when checked, Built-In may use `write_file`, `mkdir`, and `str_replace` under cwd.
- **Run Commands** — when checked, Built-In may use allowlisted `run_command` under cwd.

Built-In tools: `echo`, `list_dir`, `read_file` (optional line `offset`/`limit`),
`search` (rg then grep); plus `write_file`, `mkdir`, and `str_replace` when Write
Files is on; plus `run_command` when Run Commands is on. Prefer `str_replace` for
edits and `write_file` for new files. `read_file` / `list_dir` / `search` follow
symlinks even when the target is outside cwd; write tools still require the
resolved path to stay inside cwd. Tool chatter goes to Raw stream / session
logs; the working panel gets the final reply only (unless response display is
Live stream).

### `run_command` allowlist

| # | Form | Allowed |
| --- | --- | --- |
| 1 | Direct | `pytest`, `ruff`, `mypy`, `pyright`, `tsc`, `make` |
| 2 | `python` / `python3 -m` | `pytest`, `ruff`, `mypy`, `pyright`, `unittest` |
| 3 | npm / npx | `npm test`, `npm run <script>`, `npx exec <name>` |

Commands run under cwd with a 60s timeout. Output is truncated in tool results.

## Response display

| # | Preference | Behavior |
| --- | --- | --- |
| 1 | Final result only (default) | Buffer the stream; replace the working panel when complete |
| 2 | Live stream into panel | Stream tokens into the working panel while generating |

## Model providers

Each side has a **Provider** dropdown. Provider applies when **Harness** is None
or Built-In (HTTP). When Harness is Vendor, Provider is ignored and **Model**
names the CLI.

| # | Provider | Base URL | Wire format | API key env var |
| --- | --- | --- | --- |
| 1 | OpenAI | `https://api.openai.com/v1` | Responses API (`POST /v1/responses`) | `OPENAI_API_KEY` |
| 2 | xAI | `https://api.x.ai/v1` | Chat Completions | `XAI_API_KEY` |
| 3 | Anthropic | `https://api.anthropic.com/v1` | Chat Completions (OpenAI-compatible client) | `ANTHROPIC_API_KEY` |

Enter the provider’s model id in **Model** when Harness is None or Built-In
(for example `gpt-6-luna`). Keys live in the app-dir `.env` (seeded from
`dot_env.example`). `API_KEY` is an optional fallback when a provider-specific
key is unset. Keys are loaded with `override=False` (existing process env wins).

## Front-end security policy

- No Node, npm, yarn, pnpm, or JS bundlers at build or runtime for the UI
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

## Troubleshooting

- Missing config: delete or rename live `.env` / `config.yaml` only if you
  intend to re-seed from packaged examples.
- App dir path: `mediatrix --show-config`.
- Check the printed session log path after a failed run.
- Daemon not loading: `mediatrix daemon status` and inspect
  `~/Library/LaunchAgents/com.mediatrix.daemon.plist`.
- Vendor CLI not found: ensure `agent` / `claude` / `codex` is on `PATH` or in
  a checked install dir listed above.
- Built-In / Vendor Send fails with empty cwd: set Working directory in Settings.
