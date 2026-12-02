"""Shared store wiring for workspace persistence use cases."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mediatrix.application.apply_capability_reminders import apply_capability_reminders
from mediatrix.application.compose_payload import compose_payload
from mediatrix.application.load_settings import load_settings
from mediatrix.domain.capability_flags import CapabilityFlags
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.conversation_turn import ConversationTurn
from mediatrix.domain.mediation_message import MediationMessage
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.send_direction import SendDirection
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.openai_compatible import PreparedChatRequest
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.paths import data_dir

SettingsLoader = Callable[[ModelSide], Mapping[str, object]]
ModelCaller = Callable[[PreparedChatRequest], Awaitable[str]]
StreamCaller = Callable[[PreparedChatRequest], Awaitable[Sequence[Any]]]
Clock = Callable[[], datetime]

_session_store: SessionStore | None = None
_history_store: HistoryStore | None = None
_artifact_store: ArtifactStore | None = None
_model_caller: ModelCaller | None = None
_stream_caller: StreamCaller | None = None


def configure_session_store(store: SessionStore | None) -> None:
    global _session_store
    _session_store = store


def get_session_store() -> SessionStore:
    global _session_store
    if _session_store is None:
        _session_store = SessionStore(data_dir() / "session.sqlite3")
    return _session_store


def configure_history_store(store: HistoryStore | None) -> None:
    global _history_store
    _history_store = store


def get_history_store() -> HistoryStore:
    global _history_store
    if _history_store is None:
        _history_store = HistoryStore(data_dir() / "history.sqlite3")
    return _history_store


def configure_artifact_store(store: ArtifactStore | None) -> None:
    global _artifact_store
    _artifact_store = store


def get_artifact_store() -> ArtifactStore:
    global _artifact_store
    if _artifact_store is None:
        _artifact_store = ArtifactStore(data_dir() / "artifacts.sqlite3")
    return _artifact_store


def configure_model_caller(caller: ModelCaller | None) -> None:
    global _model_caller
    _model_caller = caller


def get_model_caller() -> ModelCaller | None:
    return _model_caller


def configure_stream_caller(caller: StreamCaller | None) -> None:
    global _stream_caller
    _stream_caller = caller


def get_stream_caller() -> StreamCaller | None:
    return _stream_caller


def require_model_transport() -> tuple[ModelCaller | None, StreamCaller | None]:
    """Return configured callers; raise if neither is available."""
    model_caller = get_model_caller()
    stream_caller = get_stream_caller()
    if model_caller is None and stream_caller is None:
        raise RuntimeError(
            "No model caller configured. Provide model_caller=... or "
            "stream_caller=... to send_to_a/send_to_b, or call "
            "configure_model_caller()/configure_stream_caller()."
        )
    return model_caller, stream_caller


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def resolve_settings_loader(
    settings_loader: SettingsLoader | None,
    settings_store: SettingsStore | None,
) -> SettingsLoader:
    if settings_loader is not None:
        return settings_loader

    def _load(side: ModelSide) -> Mapping[str, object]:
        return load_settings(side, store=settings_store)

    return _load


def turns_to_messages(turns: Sequence[ConversationTurn]) -> list[dict[str, str]]:
    """Convert target-side history into chat messages (submission/reply pairs)."""
    messages: list[dict[str, str]] = []
    for turn in turns:
        messages.append({"role": "user", "content": turn.submission})
        messages.append({"role": "assistant", "content": turn.reply})
    return messages


def build_prepared_request(
    *,
    settings: Mapping[str, Any],
    composed_user_text: str,
    history: Sequence[ConversationTurn],
    stream: bool = False,
) -> PreparedChatRequest:
    """Assemble a prepared request from fresh target settings and target history."""
    model = settings.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("target settings require a non-empty model")

    system_prompt = str(settings.get("system_prompt", ""))
    flags = CapabilityFlags.from_mapping(
        settings.get("capability_flags")  # type: ignore[arg-type]
    )
    cwd = str(settings.get("cwd", "") or "")
    harness = str(settings.get("harness", "none") or "none")
    write_files = bool(settings.get("write_files"))
    run_commands = bool(settings.get("run_commands"))
    system_content = apply_capability_reminders(
        system_prompt,
        flags,
        cwd=cwd,
        harness=harness,
        write_files=write_files,
        run_commands=run_commands,
        model=str(settings.get("model", "") or ""),
    )

    messages: list[dict[str, str]] = []
    if system_content.strip():
        messages.append({"role": "system", "content": system_content})
    messages.extend(turns_to_messages(history))
    messages.append({"role": "user", "content": composed_user_text})

    generation_parameters = settings.get("generation_parameters") or {}
    if not isinstance(generation_parameters, Mapping):
        raise ValueError("generation_parameters must be a mapping")

    return PreparedChatRequest(
        model=model,
        messages=tuple(messages),
        stream=stream,
        parameters=dict(generation_parameters),
    )


def validate_source_for_direction(
    direction: SendDirection, source: WorkingArtifact
) -> None:
    """Ensure the provided artifact is the opposite panel for this Send."""
    expected = direction.source
    if source.side is not expected:
        raise ValueError(
            f"{direction.value} requires source side {expected.value!r}, "
            f"got {source.side.value!r}"
        )


def compose_user_text(
    source: WorkingArtifact,
    message: MediationMessage | str,
    mode: ComposeMode | str,
) -> str:
    return compose_payload(source, message, mode)


def default_store_paths(root: Path) -> dict[str, Path]:
    """Return default SQLite paths under an app data root."""
    return {
        "settings": root / "settings.sqlite3",
        "session": root / "session.sqlite3",
        "history": root / "history.sqlite3",
        "artifacts": root / "artifacts.sqlite3",
    }
