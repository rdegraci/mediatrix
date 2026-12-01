"""Per-user app directory paths and first-run config seeding."""

from __future__ import annotations

import os
import shutil
import sys
from importlib.resources import as_file, files
from pathlib import Path

APP_NAME = "mediatrix"

_SEED_PAIRS = (("dot_env.example", ".env"), ("config.yaml.example", "config.yaml"))


def get_app_dir() -> Path:
    """Return the per-user app directory for config and local state."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        return (Path(appdata) if appdata else Path.home()) / APP_NAME
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg_config) if xdg_config else Path.home() / ".config") / APP_NAME


def _copy_if_missing(example_name: str, destination: Path) -> None:
    if destination.exists():
        return
    try:
        ref = files("mediatrix").joinpath(example_name)
        with as_file(ref) as path:
            if path.is_file():
                shutil.copyfile(path, destination)
                return
    except (FileNotFoundError, ModuleNotFoundError, TypeError, AttributeError):
        pass
    candidate = Path(__file__).resolve().parent / example_name
    if candidate.is_file():
        shutil.copyfile(candidate, destination)
        return
    raise FileNotFoundError(f"Missing {example_name}; reinstall mediatrix or restore the example file.")


def ensure_app_dir() -> Path:
    """Seed the app directory without overwriting existing user files."""
    path = get_app_dir()
    path.mkdir(parents=True, exist_ok=True)
    (path / "logs").mkdir(parents=True, exist_ok=True)
    for example_name, dest_name in _SEED_PAIRS:
        _copy_if_missing(example_name, path / dest_name)
    return path


def data_dir(app_directory: Path | None = None) -> Path:
    """Return the directory used for SQLite workspace state."""
    root = app_directory if app_directory is not None else ensure_app_dir()
    path = root / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path
