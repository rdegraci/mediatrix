# Mediatrix

Mediatrix is a local workspace for working with two language models in complementary roles. Edit either model's working artifact, add instructions, and explicitly choose when to send it to the other model. No transfer happens automatically.

## Layout

| # | Path | Responsibility |
| --- | --- | --- |
| 1 | `mediatrix/domain/` | Shared concepts for artifacts, roles, mediation, and history |
| 2 | `mediatrix/application/` | Module-level functions for workspace use cases |
| 3 | `mediatrix/infrastructure/` | Model clients, stream buffering, and local storage adapters |
| 4 | `mediatrix/user_interface/` | Workspace and settings components, plus the FastAPI route boundary |
| 5 | `AGENTS.md` | Product requirements and contributor conventions |

## Develop locally

Use Python 3.10 or newer. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead.

```sh
python -m pytest
python -m mypy mediatrix
```

Extend the existing stub modules rather than creating a parallel package. The UI ships vendored Bootstrap under `mediatrix/web/vendor/`; do not introduce Node.js, npm, yarn, or a frontend build step.

## Run (loopback-only default)

Bind to localhost by default. No Node tooling is required.

```sh
python -m mediatrix
```

Or with uvicorn directly:

```sh
python -m uvicorn mediatrix.user_interface.fast_api_routes:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/> for the workspace or <http://127.0.0.1:8000/settings> for model settings.

On first run the process creates the per-user app directory, seeds `.env` and `config.yaml` from the packaged examples when missing (never overwrites existing files), and writes a per-session debug log under `logs/`.
