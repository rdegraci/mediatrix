"""Thin FastAPI route boundary for pages and workspace API calls."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from mediatrix.application.load_settings import load_settings
from mediatrix.application.reset_settings import reset_settings
from mediatrix.application.save_settings import save_settings
from mediatrix.application.toggle_raw_stream_view import toggle_raw_stream_view
from mediatrix.domain.generation_status import get_generation_status
from mediatrix.domain.model_side import ModelSide
from mediatrix.user_interface.settings_page import SettingsPage
from mediatrix.user_interface.workspace_page import WorkspacePage


class FastApiRoutes:
    """Represent the HTTP route boundary for pages and workspace API calls."""

    def __init__(self, app: FastAPI | None = None) -> None:
        self.app = app or create_app()


def create_app() -> FastAPI:
    """Create the localhost FastAPI application with settings routes wired."""
    app = FastAPI(title="Mediatrix")
    settings_page = SettingsPage()
    workspace_page = WorkspacePage()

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

    return app


app = create_app()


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
