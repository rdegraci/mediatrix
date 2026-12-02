"""HTTP app entry used by the daemon.

Delegates to the workspace FastAPI app in user_interface.fast_api_routes.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from mediatrix.paths import data_dir
from mediatrix.user_interface.fast_api_routes import WEB_ROOT
from mediatrix.user_interface.fast_api_routes import create_app as build_workspace_app


def create_app(*, data_root: Path | None = None, **kwargs) -> FastAPI:
    """Build the Mediatrix workspace app.

    When ``data_root`` is omitted, SQLite state is stored under the per-user
    app data directory so daemon runs persist across restarts.
    """
    root = data_dir() if data_root is None else data_root
    return build_workspace_app(data_root=root, **kwargs)


def __getattr__(name: str) -> FastAPI:
    # Lazy `mediatrix.server:app` for uvicorn without opening the user DB on import.
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["WEB_ROOT", "app", "create_app"]
