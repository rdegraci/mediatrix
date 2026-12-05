"""FastAPI boundary for workspace pages, persistence, and explicit Send."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from mediatrix.application._settings_support import configure_settings_store
from mediatrix.application._workspace_support import (
    StreamCaller, configure_model_caller, configure_stream_caller,
)
from mediatrix.application.load_history import load_history
from mediatrix.application.load_settings import load_settings
from mediatrix.application.reset_session import reset_session
from mediatrix.application.reset_settings import reset_settings
from mediatrix.application.restore_artifact_from_history import restore_artifact_from_history
from mediatrix.application.save_settings import save_settings
from mediatrix.application.save_working_artifact import load_working_artifact, save_working_artifact
from mediatrix.application.send_to_a import send_to_a
from mediatrix.application.send_to_b import send_to_b
from mediatrix.application.toggle_raw_stream_view import toggle_raw_stream_view
from mediatrix.domain.compose_mode import ComposeMode
from mediatrix.domain.generation_status import DuplicateSubmissionError, get_generation_status
from mediatrix.domain.history_selection import HistorySelection
from mediatrix.domain.model_side import ModelSide
from mediatrix.domain.working_artifact import WorkingArtifact
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.history_store import HistoryStore
from mediatrix.infrastructure.openai_compatible import ModelClientError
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
        self.app = app if app is not None else create_app()


def create_app(
    *,
    data_root: Path | None = None,
    settings_store: SettingsStore | None = None,
    session_store: SessionStore | None = None,
    history_store: HistoryStore | None = None,
    artifact_store: ArtifactStore | None = None,
    stream_caller: StreamCaller | None = None,
) -> FastAPI:
    """Wire the localhost app; a data root makes SQLite state survive restart."""
    if data_root is not None:
        data_root.mkdir(parents=True, exist_ok=True)
        settings_store = settings_store if settings_store is not None else SettingsStore(data_root / "settings.sqlite3")
        session_store = session_store if session_store is not None else SessionStore(data_root / "session.sqlite3")
        history_store = history_store if history_store is not None else HistoryStore(data_root / "history.sqlite3")
        artifact_store = artifact_store if artifact_store is not None else ArtifactStore(data_root / "artifacts.sqlite3")
    if settings_store is not None:
        # SettingsPage also uses the shared settings loader when rendered directly.
        configure_settings_store(settings_store)
    app = FastAPI(title="Mediatrix")
    for directory in ("static", "vendor"):
        if (WEB_ROOT / directory).is_dir():
            app.mount(f"/{directory}", StaticFiles(directory=WEB_ROOT / directory), name=directory)

    @app.get("/", response_class=HTMLResponse)
    def get_workspace() -> HTMLResponse:
        return HTMLResponse(WorkspacePage(
            artifact_store=artifact_store,
            session_store=session_store,
            settings_store=settings_store,
        ).render())

    def _settings_snapshot() -> dict[str, dict[str, Any]]:
        return {
            side.value: dict(load_settings(side, store=settings_store))
            for side in (ModelSide.A, ModelSide.B)
        }

    @app.get("/settings", response_class=HTMLResponse)
    def get_settings_page(
        saved: str | None = None,
        reset: str | None = None,
        session_reset: str | None = None,
    ) -> HTMLResponse:
        # Always load through the same store the form POST writes to.
        return HTMLResponse(
            SettingsPage().render(
                _settings_snapshot(),
                saved_side=saved,
                reset_side=reset,
                session_reset_side=session_reset,
            )
        )

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return _settings_snapshot()

    @app.put("/api/settings")
    async def put_settings(request: Request) -> dict[str, Any]:
        body = await _json_object(request)
        if not body or any(key not in ("a", "b") for key in body):
            raise HTTPException(400, "Supply settings for side 'a' or 'b'")
        if any(not isinstance(value, dict) for value in body.values()):
            raise HTTPException(400, "Side settings must be JSON objects")
        updated: dict[str, Any] = {}
        for key, value in body.items():
            side = _parse_side(key)
            try:
                save_settings(side, value, store=settings_store)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            updated[key] = dict(load_settings(side, store=settings_store))
        return updated

    @app.post("/api/settings/reset/{side}")
    def reset_settings_api(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        reset_settings(model_side, store=settings_store)
        return {model_side.value: dict(load_settings(model_side, store=settings_store))}

    @app.post("/api/settings/{side}", response_model=None)
    async def save_settings_form(side: str, request: Request):
        model_side = _parse_side(side)
        form = await request.form()
        try:
            payload = _settings_from_form(form)
            save_settings(model_side, payload, store=settings_store)
        except (TypeError, ValueError) as exc:
            # Re-render the page with the submitted values so a validation
            # error does not look like a silent reset to defaults.
            snapshot = _settings_snapshot()
            snapshot[model_side.value] = _settings_from_form_lenient(form)
            return HTMLResponse(
                SettingsPage().render(
                    snapshot,
                    error=str(exc) or "Could not save settings.",
                    error_side=model_side.value,
                ),
                status_code=400,
            )
        return RedirectResponse(
            url=f"/settings?saved={model_side.value}",
            status_code=303,
        )

    @app.post("/api/settings/{side}/reset")
    def reset_settings_form(side: str) -> RedirectResponse:
        model_side = _parse_side(side)
        reset_settings(model_side, store=settings_store)
        return RedirectResponse(
            url=f"/settings?reset={model_side.value}",
            status_code=303,
        )

    @app.post("/api/settings/{side}/reset-session")
    def reset_session_form(side: str) -> RedirectResponse:
        model_side = _parse_side(side)
        try:
            reset_session(
                model_side,
                history_store=history_store,
                session_store=session_store,
            )
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        return RedirectResponse(
            url=f"/settings?session_reset={model_side.value}",
            status_code=303,
        )

    @app.post("/api/session/reset/{side}")
    def reset_session_api(side: str) -> dict[str, object]:
        model_side = _parse_side(side)
        try:
            return reset_session(
                model_side,
                history_store=history_store,
                session_store=session_store,
            )
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/generation/{side}")
    def get_generation(side: str) -> dict[str, object]:
        return get_generation_status(_parse_side(side)).to_mapping()

    @app.get("/api/raw-stream/{side}")
    def get_raw_stream(side: str) -> dict[str, Any]:
        status = get_generation_status(_parse_side(side))
        return {"events": status.raw_events}

    @app.put("/api/raw-stream/{side}")
    async def put_raw_stream(side: str, request: Request) -> dict[str, object]:
        model_side = _parse_side(side)
        body = await _json_object(request)
        visible = body.get("visible")
        if not isinstance(visible, bool):
            raise HTTPException(400, "'visible' must be a boolean")
        return toggle_raw_stream_view(model_side, visible).to_mapping()

    @app.get("/api/session/last-sent/{side}")
    def get_last_sent(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        label = LastSentLabel(model_side, store=session_store)
        sent_at = label.sent_at()
        return {
            "side": model_side.value,
            "last_sent_at": sent_at.isoformat() if sent_at else None,
            "label": label.format(sent_at),
            "most_recent": label.is_most_recent(),
        }

    @app.get("/api/artifacts/{side}")
    def get_artifact(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        artifact = load_working_artifact(model_side, store=artifact_store)
        status = get_generation_status(model_side)
        return {**_artifact_payload(artifact),
                "panel_text": status.panel_text if status.is_generating else artifact.text,
                "generation_phase": status.phase.value}

    @app.put("/api/artifacts/{side}")
    async def put_artifact(side: str, request: Request) -> dict[str, Any]:
        model_side = _parse_side(side)
        body = await _json_object(request)
        if get_generation_status(model_side).is_generating:
            raise HTTPException(409, "The target side is generating")
        try:
            artifact = save_working_artifact(
                model_side, body.get("text"), revision=body.get("revision", 0), store=artifact_store,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return _artifact_payload(artifact)

    @app.get("/api/history/{side}")
    def get_history(side: str) -> dict[str, Any]:
        model_side = _parse_side(side)
        turns = load_history(model_side, store=history_store)
        return {"side": model_side.value, "turns": [turn.to_mapping() for turn in turns]}

    @app.post("/api/history/{side}/restore")
    async def post_history_restore(side: str, request: Request) -> dict[str, Any]:
        model_side = _parse_side(side)
        body = await _json_object(request)
        if get_generation_status(model_side).is_generating:
            raise HTTPException(409, "The target side is generating")
        body.setdefault("side", model_side.value)
        try:
            selection = HistorySelection.from_mapping(body)
            artifact = restore_artifact_from_history(
                model_side, selection, history_store=history_store, artifact_store=artifact_store,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return _artifact_payload(artifact)

    async def run_send(body: dict[str, Any], target: ModelSide) -> dict[str, Any]:
        source_text = body.get("source_text", "")
        instruction = body.get("instruction", body.get("message", ""))
        if not isinstance(source_text, str) or not isinstance(instruction, str):
            raise HTTPException(400, "source_text and instruction must be strings")
        try:
            mode = ComposeMode.from_value(body.get("compose_mode", ComposeMode.APPEND.value))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        source_side = ModelSide.B if target is ModelSide.A else ModelSide.A
        send = send_to_a if target is ModelSide.A else send_to_b
        try:
            result = await send(
                WorkingArtifact(source_side, source_text), instruction, mode,
                settings_store=settings_store, session_store=session_store,
                history_store=history_store, artifact_store=artifact_store,
                stream_caller=stream_caller,
            )
        except DuplicateSubmissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            snapshot = get_generation_status(target).to_mapping()
            # Surface actionable config / API errors (missing key, bad params, …).
            if (
                isinstance(exc, (RuntimeError, ValueError, ModelClientError))
                and str(exc).strip()
            ):
                detail_error = str(exc).strip()
            else:
                detail_error = "Model request failed; see the local session log."
            raise HTTPException(502, detail={
                "error": detail_error,
                "side": target.value, "generating": snapshot["is_generating"],
                "phase": snapshot["phase"],
            }) from exc
        sent = get_last_sent(target.value)
        return {**_artifact_payload(result), "last_sent": sent["label"],
                "last_sent_at": sent["last_sent_at"], "generation_phase": "completed",
                "panel_text": result.text}

    @app.post(SendToAButton().path)
    async def post_send_a(request: Request) -> dict[str, Any]:
        return await run_send(await _json_object(request), ModelSide.A)

    @app.post(SendToBButton().path)
    async def post_send_b(request: Request) -> dict[str, Any]:
        return await run_send(await _json_object(request), ModelSide.B)

    @app.post("/api/send/{side}/stream")
    async def post_send_stream(side: str, request: Request) -> StreamingResponse:
        target = _parse_side(side)
        body = await _json_object(request)

        async def events() -> AsyncIterator[str]:
            task = asyncio.create_task(run_send(body, target))
            try:
                while not task.done():
                    done, _ = await asyncio.wait((task,), timeout=0.25)
                    if not done:
                        yield _sse({"event": "progress", "side": side, "phase": "generating"})
                yield _sse({"event": "final", **task.result()})
            except HTTPException as exc:
                yield _sse({"event": "error", "status": exc.status_code, "detail": exc.detail})
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


async def _json_object(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(400, "Valid JSON required") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "JSON object required")
    return body


def _artifact_payload(artifact: WorkingArtifact) -> dict[str, Any]:
    return {"side": artifact.side.value, "text": artifact.text, "revision": artifact.revision}


def _parse_side(side: str) -> ModelSide:
    try:
        return ModelSide.from_value(side)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


def _settings_from_form(form: Any) -> dict[str, Any]:
    def number(name: str, default: float | int) -> float | int:
        raw = form.get(name)
        if raw is None or raw == "":
            return default
        try:
            return int(str(raw)) if name == "max_tokens" else float(str(raw))
        except ValueError as exc:
            raise ValueError(f"Invalid {name}: {raw!r}") from exc

    cwd = str(form.get("cwd", "")).strip()
    harness = str(form.get("harness", "none") or "none")
    write_files = _checkbox_checked(form.get("write_files"))
    run_commands = _checkbox_checked(form.get("run_commands"))
    return {
        "role_label": str(form.get("role_label", "")),
        "description": str(form.get("description", "")),
        "system_prompt": str(form.get("system_prompt", "")),
        "provider": str(form.get("provider", "openai")),
        "model": str(form.get("model", "")),
        "cwd": cwd,
        "harness": harness,
        "write_files": write_files,
        "run_commands": run_commands,
        "generation_parameters": {
            "temperature": number("temperature", 0.7),
            "max_tokens": number("max_tokens", 16384),
            "top_p": number("top_p", 1.0),
        },
        "capability_flags": {
            "has_source_code_access": bool(cwd),
            "can_use_tools": harness
            in {"built_in", "built-in", "builtin", "vendor", "cli"},
        },
        "response_display": str(form.get("response_display", "final_result_only")),
    }


def _checkbox_checked(raw: Any) -> bool:
    """Return True when an HTML checkbox field was submitted as checked."""
    if raw is None or raw is False:
        return False
    if raw is True:
        return True
    text = str(raw).strip().lower()
    return text in {"1", "true", "yes", "on"}


def _settings_from_form_lenient(form: Any) -> dict[str, Any]:
    """Best-effort form snapshot for re-display after a validation error."""
    try:
        return _settings_from_form(form)
    except (TypeError, ValueError):
        cwd = str(form.get("cwd", "") or "").strip()
        harness = str(form.get("harness", "none") or "none")
        write_files = _checkbox_checked(form.get("write_files"))
        run_commands = _checkbox_checked(form.get("run_commands"))
        params: dict[str, float | int] = {
            "temperature": 0.7,
            "max_tokens": 16384,
            "top_p": 1.0,
        }
        for key, cast in (
            ("temperature", float),
            ("max_tokens", int),
            ("top_p", float),
        ):
            raw = form.get(key)
            if raw is None or raw == "":
                continue
            try:
                params[key] = cast(str(raw))
            except ValueError:
                continue
        return {
            "role_label": str(form.get("role_label", "") or ""),
            "description": str(form.get("description", "") or ""),
            "system_prompt": str(form.get("system_prompt", "") or ""),
            "provider": str(form.get("provider", "openai") or "openai"),
            "model": str(form.get("model", "") or ""),
            "cwd": cwd,
            "harness": harness,
            "write_files": write_files,
            "run_commands": run_commands,
            "generation_parameters": params,
            "capability_flags": {
                "has_source_code_access": bool(cwd),
                "can_use_tools": harness
                in {"built_in", "built-in", "builtin", "vendor", "cli"},
            },
            "response_display": str(
                form.get("response_display", "final_result_only")
                or "final_result_only"
            ),
        }


# Import-safe placeholder. Prefer `mediatrix.server:app` or `mediatrix daemon run`
# so settings persist under the per-user data directory.
app = create_app()

__all__ = ["FastApiRoutes", "WEB_ROOT", "app", "configure_model_caller", "configure_stream_caller", "create_app"]
