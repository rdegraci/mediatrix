# Quick start

Get **mediatrix** running quickly.

Read [OPERATOR-GUIDE.md](OPERATOR-GUIDE.md) for config, logs, daemon, settings,
harness, and day-2 operations.

## 1. Install

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Confirm:

```bash
mediatrix --version
mediatrix --show-config
```

`--show-config` prints the per-user app directory (where `.env`, `config.yaml`,
`logs/`, and `data/` live).

## 2. API keys

First run seeds the app dir with `.env` from `dot_env.example`. Put keys there
for the providers you use in Settings:

```bash
# examples — edit the live file under the app dir, not the repo example
OPENAI_API_KEY=...
XAI_API_KEY=...
# ANTHROPIC_API_KEY=...
```

## 3. Run the local UI

The server starts only via `daemon run` (a bare `mediatrix` does not serve the UI):

```bash
mediatrix daemon run
```

| # | URL | Purpose |
| --- | --- | --- |
| 1 | [http://127.0.0.1:4050/](http://127.0.0.1:4050/) | Workspace |
| 2 | [http://127.0.0.1:4050/settings](http://127.0.0.1:4050/settings) | Model settings |

On start and exit the process prints `Log file: …` pointing at a per-session
log under the app dir `logs/` folder.

## 4. Optional: install as a LaunchAgent (macOS)

```bash
mediatrix daemon install
mediatrix daemon status
```

## 5. Config

First run seeds the app dir with `.env` (from `dot_env.example`) and
`config.yaml` (from `config.yaml.example`, default `host: 127.0.0.1`,
`port: 4050`). Edit those live files — not the examples in the repo.

Workspace state (settings, history, artifacts, last-sent / Vendor session ids)
lives under `<appdir>/data/*.sqlite3`.
