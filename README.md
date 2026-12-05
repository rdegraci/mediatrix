# Mediatrix

Local FastAPI workspace for mediating between two language models. Edit either model's working artifact, add instructions, and send only when you choose. Nothing transfers automatically.

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Features

- Two side-by-side editable working panels (LLM A and LLM B)
- Explicit **Send to A** / **Send to B** — human-initiated every hop
- Standing per-model settings: role, system prompt, model, params, capability flags
- History modal with restore into a working panel on demand
- Final-result buffering by default, with optional raw stream view
- Cloud APIs and optional local/private model endpoints
- Loopback-only by default (`127.0.0.1:4050`)
- No Node.js, npm, or frontend build step

## Requirements

- Python 3.10 or newer
- macOS for LaunchAgent daemon install/lifecycle (config and logs still work elsewhere)

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

Confirm the CLI:

```bash
mediatrix --version
```

## Usage

Start the local UI:

```bash
mediatrix daemon run
```

Open [http://127.0.0.1:4050/](http://127.0.0.1:4050/) for the workspace, or [http://127.0.0.1:4050/settings](http://127.0.0.1:4050/settings) for model settings.

On first run the process creates the per-user app directory, seeds `.env` and `config.yaml` from packaged examples when missing (never overwrites existing files), and writes a per-session debug log under `logs/`.

Optional macOS LaunchAgent:

```bash
mediatrix daemon install
mediatrix daemon status
```

## Documentation

| # | Doc | Contents |
| --- | --- | --- |
| 1 | [docs/QUICK-START.md](docs/QUICK-START.md) | Short path from install to UI |
| 2 | [docs/OPERATOR-GUIDE.md](docs/OPERATOR-GUIDE.md) | Config, logs, daemon, day-2 ops |
| 3 | [docs/workspace.md](docs/workspace.md) | Workspace layout notes |
| 4 | [AGENTS.md](AGENTS.md) | Product rules and contributor conventions |

## Development

```bash
python -m pytest
python -m mypy mediatrix
```

Extend existing modules in place. UI assets use vendored Bootstrap under `mediatrix/web/vendor/`; do not add a Node toolchain.

### Layout

| # | Path | Responsibility |
| --- | --- | --- |
| 1 | `mediatrix/domain/` | Shared concepts for artifacts, roles, mediation, and history |
| 2 | `mediatrix/application/` | Module-level functions for workspace use cases |
| 3 | `mediatrix/infrastructure/` | Model clients, stream buffering, and local storage |
| 4 | `mediatrix/user_interface/` | Workspace/settings UI and FastAPI routes |
| 5 | `mediatrix/web/` | Templates, static JS/CSS, vendored Bootstrap |

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for the full text.
