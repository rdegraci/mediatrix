"""Loopback-only launch entry: python -m mediatrix."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from mediatrix.logging_setup import print_session_log_path, setup_session_logging
from mediatrix.paths import ensure_app_dir


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Run Mediatrix on the loopback interface (no Node tooling)."
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind address (default 127.0.0.1 loopback-only)",
    )
    parser.add_argument("--port", type=int, default=8000, help="TCP port")
    args = parser.parse_args(argv)

    app_dir = ensure_app_dir()
    log_path = setup_session_logging(app_directory=app_dir)
    print_session_log_path(log_path)
    print(f"App directory: {app_dir}", flush=True)
    print(
        f"Serving Mediatrix at http://{args.host}:{args.port}/ "
        "(vendored Bootstrap; no Node/npm)",
        flush=True,
    )

    # Import after app-dir seed so lazy store defaults can use it.
    from mediatrix.application._settings_support import configure_settings_store
    from mediatrix.application._workspace_support import (
        configure_artifact_store,
        configure_history_store,
        configure_session_store,
    )
    from mediatrix.infrastructure.artifact_store import ArtifactStore
    from mediatrix.infrastructure.history_store import HistoryStore
    from mediatrix.infrastructure.session_store import SessionStore
    from mediatrix.infrastructure.settings_store import SettingsStore
    from mediatrix.user_interface.fast_api_routes import create_app

    data = Path(app_dir) / "data"
    data.mkdir(parents=True, exist_ok=True)
    configure_settings_store(SettingsStore(data / "settings.sqlite3"))
    configure_session_store(SessionStore(data / "session.sqlite3"))
    configure_history_store(HistoryStore(data / "history.sqlite3"))
    configure_artifact_store(ArtifactStore(data / "artifacts.sqlite3"))

    app = create_app(data_root=data)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
