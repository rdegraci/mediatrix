# Mediatrix

Mediatrix is a local workspace for working with two language models in complementary roles. Edit either model's working artifact, add instructions, and explicitly choose when to send it to the other model. No transfer happens automatically.

This repository currently contains importable scaffolding only. The workspace, model calls, persistence, and HTTP routes are not implemented yet.

## Layout

| Path | Responsibility |
| --- | --- |
| `mediatrix/domain/` | Shared concepts for artifacts, roles, mediation, and history |
| `mediatrix/application/` | Module-level functions for workspace use cases |
| `mediatrix/infrastructure/` | Model clients, stream buffering, and local storage adapters |
| `mediatrix/user_interface/` | Workspace and settings components, plus the FastAPI route boundary |
| `AGENTS.md` | Product requirements and contributor conventions |

## Develop locally

Use Python 3.10 or newer. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead. Run `python -m pytest` once tests are added, and run the project mypy check when configured. Extend the existing stub modules rather than creating a parallel package.

## Run the app once implemented

Once `mediatrix.user_interface.fast_api_routes` exposes the FastAPI `app`, start it with:

```sh
python -m uvicorn mediatrix.user_interface.fast_api_routes:app --host 127.0.0.1
```

Open <http://127.0.0.1:8000/> for the workspace or <http://127.0.0.1:8000/settings> for model settings. The app will serve its own static assets, including vendored Bootstrap; no Node.js, npm, or frontend build step is required.
