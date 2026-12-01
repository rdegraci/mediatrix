# Quick start

Get **mediatrix** running quickly.

Read [OPERATOR-GUIDE.md](OPERATOR-GUIDE.md) for config, logs, daemon, and day-2 operations.

## 1. Install

```bash
cd mediatrix
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Confirm:

```bash
mediatrix --version
```

## 2. Run the local UI

```bash
mediatrix daemon run
```

Open [http://127.0.0.1:4050/](http://127.0.0.1:4050/).

On start and exit the process prints `Log file: …` pointing at a per-session
log under the app dir `logs/` folder.

## 3. Optional: install as a LaunchAgent (macOS)

```bash
mediatrix daemon install
mediatrix daemon status
```

## 4. Config

First run seeds the app dir with `.env` (from `dot_env.example`) and
`config.yaml` (from `config.yaml.example`, default `host: 127.0.0.1`,
`port: 4050`). Edit those live files — not the examples in the repo.
