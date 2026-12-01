"""Thin FastAPI route boundary for pages and workspace API calls."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from mediatrix.application._workspace_support import (
    configure_artifact_store,
    configure_history_store,
    configure_model_caller,
    configure_session_store,
    configure_stream_caller,
)
from mediatrix.application._settings_support import configure_settings_store
from mediatrix.application.load_history import load_history
from mediatrix.application.load_settings import load_settings
from mediatrix.application.reset_settings import reset_settings
from mediatrix.application.restore_artifact_from_history import (
    restore_artifact_from_history,
)
from mediatrix.application.save_settings import save_settings
from mediatrix.application.save_working_artifact import (
    load_working_artifact,
    save_working_artifact,
)
from mediatrix.application.send_to_a import send_to_a
from mediatrix.application.send_to_b import send_to_b
from mediatrix.application.toggle_raw_stream_view import toggle_raw_stream_view
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.generation_status import (
    DuplicateSubmissionError,
    get_generation_status,
)
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.user_interface.last_sent_label import LastSentLabel
from mediatrix.user_interface.send_to_a_button import SendToAButton
from mediatrix.user_interface.send_to_b_button import SendToBButton
from mediatrix.user_interface.settings_page import SettingsPage
from mediatrix.user_interface.workspace_page import WorkspacePage

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"


class FastApiRoutes:
    """Represent the HTTP route boundary for pages and workspace API calls."""

    def __init__(self, app: FastAPI | None = None) -> None:
        self.app = app or create_app()


def create_app(
    *,
    data_root: Path | None = None,
    settings_store: SettingsStore | None = None,
    session_store: SessionStore | None = None,
    history_store: HistoryStore | None = None,
    artifact_store: ArtifactStore | None = None,
) -> FastAPI:
    """Create the localhost FastAPI application with workspace routes wired.

    When ``data_root`` is provided, SQLite stores are opened under that directory
    so tests and alternative app dirs stay isolated. Route handlers stay thin and
    delegate to application functions.
    """
    _configure_stores(
        data_root=data_root,
        settings_store=settings_store,
        session_store=session_store,
        history_store=history_store,
        artifact_store=artifact_store,
    )

    app = FastAPI(title="Mediatrix")
    settings_page = SettingsPage()
    workspace_page = WorkspacePage()
    send_a = SendToAButton()
    send_b = SendToBButton()

    if WEB_ROOT.is_dir():
        vendor = WEB_ROOT / "vendor"
        static = WEB_ROOT / "static"
        if vendor.is_dir():
            app.mount("/vendor", StaticFiles(directory=str(vendor)), name="vendor")
        if static.is_dir():
            app.mount("/static", StaticFiles(directory=str(static)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def get_workspace() -> HTMLResponse:
        return HTMLResponse(workspace_page.render())

    @app.get("/settings", response_class=HTMLResponse)
    def get_settings_page() -> HTMLResponse:
        return HTMLResponse(settings_page.render())

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return {
            "a": dict(load_settings(ModelSide.A)),
            "b": dict(load_settings(ModelSide.B)),
        }

    @app.put("/api/settings")
    async def put_settings(request: Request) -> dict[str, Any]:
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="JSON object required")
        updated: dict[str, Any] = {}
        for key in ("a", "b"):
            if key not in body:
                continue
            side = ModelSide.from_value(key)
            try:
                save_settings(side, body[key])
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            updated[key] = dict(load_settings(side))
        return updated

    @app.post("/api/settings/reset/{side}")
    def post_settings_reset_api(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        reset_settings(model_side)
        return {model_side.value: dict(load_settings(model_side))}

    @app.post("/api/settings/{side}")
    async def post_settings_form(side: str, request: Request) -> RedirectResponse:
        model_side = _parse_side(side)
        form = await request.form()
        payload = _settings_from_form(form)
        try:
            save_settings(model_side, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return RedirectResponse(url="/settings", status_code=303)

    @app.post("/api/settings/{side}/reset")
    def post_settings_reset(side: str) -> RedirectResponse:
        reset_settings(_parse_side(side))
        return RedirectResponse(url="/settings", status_code=303)

    @app.get("/api/generation/{side}")
    def get_generation(side: str) -> dict[str, Any]:
        status = get_generation_status(_parse_side(side))
        return dict(status.to_mapping())

    @app.put("/api/raw-stream/{side}")
    async def put_raw_stream(side: str, request: Request) -> dict[str, Any]:
        model_side = _parse_side(side)
        body = await request.json()
        if not isinstance(body, dict) or "visible" not in body:
            raise HTTPException(
                status_code=400, detail="JSON object with 'visible' required"
            )
        status = toggle_raw_stream_view(model_side, bool(body["visible"]))
        return dict(status.to_mapping())

    @app.get("/api/artifacts/{side}")
    def get_artifact(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        artifact = load_working_artifact(model_side)
        status = get_generation_status(model_side)
        return {
            "side": model_side.value,
            "text": artifact.text,
            "panel_text": status.panel_text,
            "generation_phase": status.phase.value,
        }

    @app.put("/api/artifacts/{side}")
    async def put_artifact(side: str, request: Request) -> dict[str, Any]:
        model_side = _parse_side(side)
        body = await request.json()
        if not isinstance(body, dict) or "text" not in body:
            raise HTTPException(
                status_code=400, detail="JSON object with 'text' required"
            )
        artifact = save_working_artifact(model_side, str(body["text"]))
        return {"side": artifact.side.value, "text": artifact.text}

    @app.get("/api/history/{side}")
    def get_history(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        turns = load_history(model_side)
        return {
            "side": model_side.value,
            "turns": [turn.to_mapping() for turn in turns],
        }

    @app.post("/api/history/{side}/restore")
    async def post_history_restore(side: str, request: Request) -> dict[str, Any]:
        model_side = _parse_side(side)
        body = await request.json()
        try:
            selection = HistorySelection.from_mapping(body)
            artifact = restore_artifact_from_history(model_side, selection)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"side": artifact.side.value, "text": artifact.text}

    @app.post(send_a.path)
    async def post_send_a(request: Request) -> dict[str, Any]:
        return await _handle_send(request, target=ModelSide.A)

    @app.post(send_b.path)
    async def post_send_b(request: Request) -> dict[str, Any]:
        return await _handle_send(request, target=ModelSide.B)

    @app.post("/api/send/{side}/stream")
    async def post_send_stream(side: str, request: Request) -> StreamingResponse:
        """Stream buffered Send progress as SSE; panel updates only on completion."""
        target = _parse_side(side)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="JSON object required")

        async def event_stream() -> AsyncIterator[bytes]:
            try:
                result = await _run_send(body, target=target)
            except HTTPException as exc:
                payload = {"event": "error", "detail": exc.detail}
                yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                return
            except Exception as exc:  # pragma: no cover - defensive
                payload = {"event": "error", "detail": str(exc)}
                yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                return
            yield (
                "data: "
                + json.dumps({"event": "final", **result})
                + "\n\n"
            ).encode("utf-8")

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    @app.get("/api/session/last-sent/{side}")
    def get_last_sent(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        label = LastSentLabel(model_side)
        sent_at = label.sent_at()
        return {
            "side": model_side.value,
            "last_sent_at": sent_at.isoformat() if sent_at else None,
            "label": label.format(sent_at),
        }

    return app


def _configure_stores(
    *,
    data_root: Path | None,
    settings_store: SettingsStore | None,
    session_store: SessionStore | None,
    history_store: HistoryStore | None,
    artifact_store: ArtifactStore | None,
) -> None:
    if data_root is not None:
        data_root.mkdir(parents=True, exist_ok=True)
        settings_store = settings_store or SettingsStore(data_root / "settings.sqlite3")
        session_store = session_store or SessionStore(data_root / "session.sqlite3")
        history_store = history_store or HistoryStore(data_root / "history.sqlite3")
        artifact_store = artifact_store or ArtifactStore(data_root / "artifacts.sqlite3")
    if settings_store is not None:
        configure_settings_store(settings_store)
    if session_store is not None:
        configure_session_store(session_store)
    if history_store is not None:
        configure_history_store(history_store)
    if artifact_store is not None:
        configure_artifact_store(artifact_store)


async def _handle_send(request: Request, *, target: ModelSide) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON object required")
    return await _run_send(body, target=target)


async def _run_send(body: dict[str, Any], *, target: ModelSide) -> dict[str, Any]:
    try:
        source_text = str(body.get("source_text", ""))
        instruction = str(body.get("instruction", body.get("message", "")))
        compose_mode = ComposeMode.from_value(
            body.get("compose_mode", ComposeMode.APPEND.value)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    source_side = ModelSide.B if target is ModelSide.A else ModelSide.A
    source = WorkingArtifact(side=source_side, text=source_text)
    send = send_to_a if target is ModelSide.A else send_to_b

    try:
        result = await send(source, instruction, compose_mode)
    except DuplicateSubmissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        status = get_generation_status(target)
        raise HTTPException(
            status_code=502,
            detail={
                "error": str(exc),
                "side": target.value,
                "generating": status.is_generating,
                "phase": status.phase.value,
                "panel_text": status.panel_text,
            },
        ) from exc

    label = LastSentLabel(target)
    status = get_generation_status(target)
    sent_at = label.sent_at()
    return {
        "side": result.side.value,
        "text": result.text,
        "last_sent": label.format(),
        "last_sent_at": sent_at.isoformat() if sent_at is not None else None,
        "generation_phase": status.phase.value,
        "panel_text": status.panel_text,
    }


def _parse_side(side: str) -> ModelSide:
    try:
        return ModelSide.from_value(side)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _settings_from_form(form: Any) -> dict[str, Any]:
    def _number(name: str, default: float | int) -> float | int:
        raw = form.get(name)
        if raw is None or raw == "":
            return default
        if name == "max_tokens":
            return int(str(raw))
        return float(str(raw))

    return {
        "role_label": str(form.get("role_label", "")),
        "description": str(form.get("description", "")),
        "system_prompt": str(form.get("system_prompt", "")),
        "model": str(form.get("model", "")),
        "generation_parameters": {
            "temperature": _number("temperature", 0.7),
            "max_tokens": _number("max_tokens", 4096),
            "top_p": _number("top_p", 1.0),
        },
        "capability_flags": {
            "has_source_code_access": form.get("has_source_code_access") is not None,
            "can_use_tools": form.get("can_use_tools") is not None,
        },
        "response_display": str(form.get("response_display", "final_result_only")),
    }


app = create_app()


# Re-export configure helpers for tests that inject controlled model streams.
__all__ = [
    "FastApiRoutes",
    "WEB_ROOT",
    "app",
    "configure_model_caller",
    "configure_stream_caller",
    "create_app",
]
