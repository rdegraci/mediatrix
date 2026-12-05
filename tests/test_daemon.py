import plistlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mediatrix import daemon


def test_require_macos(monkeypatch):
    monkeypatch.setattr(daemon.sys, "platform", "linux")
    with pytest.raises(RuntimeError, match="macOS"):
        daemon.require_macos()


def test_resolve_daemon_command_which_and_fallback(monkeypatch):
    monkeypatch.setattr(daemon.shutil, "which", lambda name: "/usr/bin/mediatrix")
    assert daemon.resolve_daemon_command() == [
        "/usr/bin/mediatrix",
        "daemon",
        "run",
    ]
    monkeypatch.setattr(daemon.shutil, "which", lambda name: None)
    cmd = daemon.resolve_daemon_command()
    assert cmd[0] == daemon.sys.executable
    assert cmd[1:] == ["-m", "mediatrix", "daemon", "run"]


def test_status_not_loaded(monkeypatch):
    monkeypatch.setattr(daemon.sys, "platform", "darwin")

    def fake_launchctl(args):
        result = MagicMock()
        result.returncode = 1
        result.stderr = "missing"
        result.stdout = ""
        return result

    monkeypatch.setattr(daemon, "_launchctl", fake_launchctl)
    assert "not loaded" in daemon.status()


def test_install_writes_plist(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon.sys, "platform", "darwin")
    monkeypatch.setattr(daemon, "ensure_app_dir", lambda: tmp_path)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    plist = tmp_path / "LaunchAgents" / "com.mediatrix.daemon.plist"
    monkeypatch.setattr(daemon, "default_plist_path", lambda: plist)
    monkeypatch.setattr(
        daemon, "resolve_daemon_command", lambda: ["mediatrix", "daemon", "run"]
    )

    calls = []

    def fake_launchctl(args):
        calls.append(args)
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        result.stdout = ""
        return result

    monkeypatch.setattr(daemon, "_launchctl", fake_launchctl)
    path = daemon.install()
    assert Path(path) == plist
    assert plist.is_file()
    body = plist.read_text(encoding="utf-8")
    assert "com.mediatrix.daemon" in body
    assert "daemon" in body
    assert any(call[0] == "bootstrap" or call[0] == "load" for call in calls)


def test_plist_escapes_special_characters(tmp_path):
    log_path = tmp_path / "logs" / "a&b<c>.log"
    raw = daemon._plist_bytes(
        ["/opt/bin/mediatrix & co", "daemon", "run"],
        log_path,
    )
    parsed = plistlib.loads(raw)
    assert parsed["Label"] == "com.mediatrix.daemon"
    assert parsed["ProgramArguments"][0] == "/opt/bin/mediatrix & co"
    assert parsed["StandardOutPath"] == str(log_path)
    text = raw.decode("utf-8")
    assert "&amp;" in text
    assert "&lt;" in text


def test_load_config_defaults_and_override(tmp_path, monkeypatch):
    app = tmp_path / "app"
    app.mkdir(parents=True, exist_ok=True)
    (app / "logs").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(daemon, "ensure_app_dir", lambda: app)
    assert daemon._load_config() == ("127.0.0.1", 4050)
    (app / "config.yaml").write_text(
        "host: 127.0.0.1\nport: 5050\n", encoding="utf-8"
    )
    assert daemon._load_config() == ("127.0.0.1", 5050)


def test_lifecycle_mocked(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon.sys, "platform", "darwin")
    plist = tmp_path / "daemon.plist"
    plist.write_text("stub", encoding="utf-8")
    monkeypatch.setattr(daemon, "default_plist_path", lambda: plist)
    calls: list[list[str]] = []

    def fake_launchctl(args):
        calls.append(list(args))
        result = MagicMock()
        result.returncode = 0
        result.stderr = ""
        result.stdout = "loaded service"
        return result

    monkeypatch.setattr(daemon, "_launchctl", fake_launchctl)
    daemon.start()
    assert calls[0][:2] == ["kickstart", "-k"]
    daemon.stop()
    assert calls[-1][0] == "bootout"
    assert daemon.status() == "loaded service"
    before = len(calls)
    daemon.restart()
    # restart must be a single kickstart -k, not stop+start.
    assert calls[before:] == [["kickstart", "-k", f"gui/{daemon._uid()}/{daemon.LABEL}"]]
    daemon.uninstall()
    assert not plist.exists()


def test_restart_falls_back_to_start_when_unloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(daemon.sys, "platform", "darwin")
    plist = tmp_path / "daemon.plist"
    plist.write_text("stub", encoding="utf-8")
    monkeypatch.setattr(daemon, "default_plist_path", lambda: plist)
    calls: list[list[str]] = []
    bootstrapped = {"ok": False}

    def fake_launchctl(args):
        calls.append(list(args))
        result = MagicMock()
        result.stderr = "No such process"
        result.stdout = ""
        if args[:1] == ["bootstrap"]:
            bootstrapped["ok"] = True
            result.returncode = 0
        elif args[:2] == ["kickstart", "-k"]:
            # Fail until bootstrap has loaded the job.
            result.returncode = 0 if bootstrapped["ok"] else 1
        else:
            result.returncode = 0
        return result

    monkeypatch.setattr(daemon, "_launchctl", fake_launchctl)
    daemon.restart()
    assert calls[0][:2] == ["kickstart", "-k"]
    assert any(c[:1] == ["bootstrap"] for c in calls)
    assert bootstrapped["ok"] is True


def test_cli_daemon_lifecycle_commands(tmp_path, monkeypatch, capsys):
    from mediatrix.cli import main

    monkeypatch.setattr("mediatrix.paths.get_app_dir", lambda: tmp_path)
    monkeypatch.setattr(
        "mediatrix.daemon.install",
        lambda: str(tmp_path / "com.mediatrix.daemon.plist"),
    )
    monkeypatch.setattr("mediatrix.daemon.uninstall", lambda: None)
    monkeypatch.setattr("mediatrix.daemon.start", lambda: None)
    monkeypatch.setattr("mediatrix.daemon.stop", lambda: None)
    monkeypatch.setattr("mediatrix.daemon.restart", lambda: None)
    monkeypatch.setattr("mediatrix.daemon.status", lambda: "running-ok")

    assert main(["daemon", "install"]) == 0
    assert "com.mediatrix.daemon.plist" in capsys.readouterr().out
    assert main(["daemon", "start"]) == 0
    assert main(["daemon", "stop"]) == 0
    assert main(["daemon", "restart"]) == 0
    assert main(["daemon", "status"]) == 0
    assert "running-ok" in capsys.readouterr().out
    assert main(["daemon", "uninstall"]) == 0
