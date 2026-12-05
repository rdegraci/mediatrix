"""Settings page with separate A/B configuration forms."""

from __future__ import annotations

from collections.abc import Mapping
from html import escape
from typing import Any

from mediatrix.application.load_settings import load_settings
from mediatrix.application.reset_settings import reset_settings
from mediatrix.application.save_settings import save_settings
from mediatrix.domain.coding_harness import CodingHarness
from mediatrix.domain.llm_provider import LlmProvider
from mediatrix.domain.model_side import ModelSide


class SettingsPage:
    """Represent the configuration page for models A and B."""

    def load(self) -> dict[str, Mapping[str, object]]:
        """Load both sides through the application layer."""
        return {
            "a": load_settings(ModelSide.A),
            "b": load_settings(ModelSide.B),
        }

    def save_side(self, side: ModelSide, settings: Mapping[str, object]) -> None:
        """Persist one side without modifying the other."""
        save_settings(side, settings)

    def reset_side(self, side: ModelSide) -> None:
        """Reset one side to defaults without modifying the other."""
        reset_settings(side)

    def render(
        self,
        settings: Mapping[str, Mapping[str, object]] | None = None,
        *,
        saved_side: str | None = None,
        reset_side: str | None = None,
        session_reset_side: str | None = None,
        error: str | None = None,
        error_side: str | None = None,
    ) -> str:
        """Render separate A/B forms for all persistent settings fields."""
        payload = settings if settings is not None else self.load()
        a_settings = payload.get("a") or load_settings(ModelSide.A)
        b_settings = payload.get("b") or load_settings(ModelSide.B)
        notices = _render_notices(
            saved_side=saved_side,
            reset_side=reset_side,
            session_reset_side=session_reset_side,
            error=error,
            error_side=error_side,
            side_settings={"a": a_settings, "b": b_settings},
        )
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en" data-bs-theme="dark">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "  <title>Mediatrix Settings</title>\n"
            '  <link rel="stylesheet" href="/vendor/bootstrap/css/bootstrap.min.css">\n'
            '  <link rel="stylesheet" href="/static/app.css">\n'
            "</head>\n"
            '<body class="p-4">\n'
            '  <main class="container">\n'
            '    <div class="d-flex justify-content-between align-items-center mb-4">\n'
            "      <h1>Settings</h1>\n"
            '      <a class="btn btn-outline-secondary" href="/">Back to workspace</a>\n'
            "    </div>\n"
            f"{notices}"
            '    <div class="row g-4">\n'
            f"      {_render_side_form(ModelSide.A, a_settings)}\n"
            f"      {_render_side_form(ModelSide.B, b_settings)}\n"
            "    </div>\n"
            "  </main>\n"
            '  <script src="/vendor/bootstrap/js/bootstrap.min.js"></script>\n'
            "</body>\n"
            "</html>\n"
        )


def _side_title(
    side_key: str | None,
    side_settings: Mapping[str, Mapping[str, object]] | None = None,
) -> str:
    if side_key not in {"a", "b"}:
        return "Settings"
    side = ModelSide.from_value(side_key)
    model = ""
    if side_settings is not None:
        payload = side_settings.get(side_key) or {}
        raw = payload.get("model") if isinstance(payload, Mapping) else ""
        model = raw if isinstance(raw, str) else ""
    return side.heading(model)


def _render_notices(
    *,
    saved_side: str | None,
    reset_side: str | None,
    session_reset_side: str | None = None,
    error: str | None,
    error_side: str | None,
    side_settings: Mapping[str, Mapping[str, object]] | None = None,
) -> str:
    blocks: list[str] = []
    if error:
        label = (
            _side_title(error_side, side_settings)
            if error_side in {"a", "b"}
            else "settings"
        )
        blocks.append(
            '    <div class="alert alert-danger" role="alert">'
            f"Could not save {escape(label)}: {escape(error)}</div>\n"
        )
    if saved_side in {"a", "b"}:
        blocks.append(
            '    <div class="alert alert-success" role="alert">'
            f"Saved {escape(_side_title(saved_side, side_settings))}.</div>\n"
        )
    if session_reset_side in {"a", "b"}:
        blocks.append(
            '    <div class="alert alert-info" role="alert">'
            f"Started a new session for "
            f"{escape(_side_title(session_reset_side, side_settings))} "
            "(history and vendor continuity cleared).</div>\n"
        )
    if reset_side in {"a", "b"}:
        blocks.append(
            '    <div class="alert alert-warning" role="alert">'
            f"Reset {escape(_side_title(reset_side, side_settings))} "
            "to defaults.</div>\n"
        )
    return "".join(blocks)


def _provider_options(selected: object) -> str:
    try:
        current = LlmProvider.from_value(selected or LlmProvider.OPENAI.value)
    except ValueError:
        current = LlmProvider.OPENAI
    options: list[str] = []
    for provider in LlmProvider:
        mark = " selected" if provider is current else ""
        options.append(
            f'<option value="{escape(provider.value)}"{mark}>'
            f"{escape(provider.label)}</option>"
        )
    return "\n              ".join(options)


def _harness_options(selected: object) -> str:
    try:
        current = CodingHarness.from_value(selected or CodingHarness.NONE.value)
    except ValueError:
        current = CodingHarness.NONE
    options: list[str] = []
    for harness in CodingHarness:
        mark = " selected" if harness is current else ""
        options.append(
            f'<option value="{escape(harness.value)}"{mark}>'
            f"{escape(harness.label)}</option>"
        )
    return "\n              ".join(options)


def _render_side_form(side: ModelSide, settings: Mapping[str, Any]) -> str:
    side_key = side.value
    title = side.heading(str(settings.get("model") or ""))
    params = settings.get("generation_parameters", {})
    response_display = str(
        settings.get("response_display", "final_result_only")
    )
    final_selected = (
        " selected" if response_display == "final_result_only" else ""
    )
    live_selected = " selected" if response_display == "live_stream" else ""
    cwd_value = escape(str(settings.get("cwd", "") or ""))
    write_files_checked = " checked" if settings.get("write_files") else ""
    run_commands_checked = " checked" if settings.get("run_commands") else ""

    return f"""
      <section class="col-md-6" data-settings-side="{escape(side_key)}">
        <h2>{escape(title)}</h2>
        <form method="post" action="/api/settings/{escape(side_key)}"
              data-side="{escape(side_key)}" class="vstack gap-3">
          <div>
            <label class="form-label" for="{side_key}-role_label">Role label</label>
            <input class="form-control" id="{side_key}-role_label" name="role_label"
                   value="{escape(str(settings.get('role_label', '')))}" required>
          </div>
          <div>
            <label class="form-label" for="{side_key}-description">Description</label>
            <input class="form-control" id="{side_key}-description" name="description"
                   value="{escape(str(settings.get('description', '')))}">
          </div>
          <div>
            <label class="form-label" for="{side_key}-system_prompt">Standing prompt</label>
            <textarea class="form-control" id="{side_key}-system_prompt"
                      name="system_prompt" rows="6">{escape(str(settings.get('system_prompt', '')))}</textarea>
          </div>
          <div>
            <label class="form-label" for="{side_key}-provider">Provider</label>
            <select class="form-select" id="{side_key}-provider" name="provider">
              {_provider_options(settings.get("provider"))}
            </select>
          </div>
          <div>
            <label class="form-label" for="{side_key}-model">Model</label>
            <input class="form-control" id="{side_key}-model" name="model"
                   value="{escape(str(settings.get('model', '')))}"
                   placeholder="e.g. gpt-6-luna or agent:composer-2">
            <div class="form-text">
              Harness None: HTTP model id for the selected Provider.
              Harness Vendor: CLI name (<code>agent</code>,
              <code>claude</code>, or <code>codex</code>) or
              <code>binary:model</code> (for example
              <code>agent:composer-2</code>). Provider is ignored for Vendor.
            </div>
          </div>
          <div>
            <label class="form-label" for="{side_key}-cwd">Working directory (cwd)</label>
            <input class="form-control" id="{side_key}-cwd" name="cwd"
                   value="{cwd_value}"
                   placeholder="/absolute/path/to/project">
            <div class="form-text">
              Directory this LLM may view. Required for Built-In and Vendor.
              Leave empty to deny disk access for None.
            </div>
          </div>
          <div>
            <label class="form-label" for="{side_key}-harness">Harness</label>
            <select class="form-select" id="{side_key}-harness" name="harness">
              {_harness_options(settings.get("harness"))}
            </select>
            <div class="form-text">
              Built-In: app tool loop under cwd. Vendor: invoke a coding CLI
              (<code>agent</code>/<code>claude</code>/<code>codex</code>) in
              print mode with session resume. None: HTTP chat only. Provider is
              ignored for Vendor.
            </div>
          </div>
          <div class="form-check">
            <input class="form-check-input" type="checkbox" value="1"
                   id="{side_key}-write_files" name="write_files"{write_files_checked}>
            <label class="form-check-label" for="{side_key}-write_files">
              Write Files
            </label>
            <div class="form-text">
              When checked, Built-In harness may use write_file, mkdir, and
              str_replace under cwd.
            </div>
          </div>
          <div class="form-check">
            <input class="form-check-input" type="checkbox" value="1"
                   id="{side_key}-run_commands" name="run_commands"{run_commands_checked}>
            <label class="form-check-label" for="{side_key}-run_commands">
              Run Commands
            </label>
            <div class="form-text">
              When checked, Built-In harness may run allowlisted verification
              commands (pytest, ruff, mypy, and similar) under cwd.
            </div>
          </div>
          <fieldset>
            <legend class="fs-6">Generation parameters</legend>
            <div class="row g-2">
              <div class="col">
                <label class="form-label" for="{side_key}-temperature">Temperature</label>
                <input class="form-control" type="number" step="0.1" min="0" max="2"
                       id="{side_key}-temperature" name="temperature"
                       value="{escape(str(params.get('temperature', 0.7)))}">
              </div>
              <div class="col">
                <label class="form-label" for="{side_key}-max_tokens">Max tokens</label>
                <input class="form-control" type="number" min="1"
                       id="{side_key}-max_tokens" name="max_tokens"
                       value="{escape(str(params.get('max_tokens', 16384)))}">
              </div>
              <div class="col">
                <label class="form-label" for="{side_key}-top_p">Top P</label>
                <input class="form-control" type="number" step="0.01" min="0" max="1"
                       id="{side_key}-top_p" name="top_p"
                       value="{escape(str(params.get('top_p', 1.0)))}">
              </div>
            </div>
          </fieldset>
          <div>
            <label class="form-label" for="{side_key}-response_display">
              Response display preference
            </label>
            <select class="form-select" id="{side_key}-response_display"
                    name="response_display">
              <option value="final_result_only"{final_selected}>Final result only</option>
              <option value="live_stream"{live_selected}>Live stream into panel</option>
            </select>
          </div>
          <div class="d-flex gap-2 flex-wrap">
            <button type="submit" class="btn btn-primary"
                    name="action" value="save">Save {escape(title)}</button>
            <button type="submit" class="btn btn-outline-secondary"
                    formaction="/api/settings/{escape(side_key)}/reset-session"
                    name="action" value="reset_session"
                    title="Clear conversation history and start a fresh Vendor session">
              Reset
            </button>
            <button type="submit" class="btn btn-outline-warning"
                    formaction="/api/settings/{escape(side_key)}/reset"
                    name="action" value="reset">
              Reset {escape(title)} to defaults
            </button>
          </div>
          <div class="form-text">
            <strong>Reset</strong> starts a new session: clears this side’s
            history (Built-In / HTTP) and Vendor continuity id.
            Settings values are unchanged.
          </div>
        </form>
      </section>
    """
