"""Main workspace: paired artifacts, mediation controls, and stream inspection."""

from __future__ import annotations

from mediatrix.application.load_settings import load_settings
from mediatrix.application.save_working_artifact import load_working_artifact
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.infrastructure.session_store import SessionStore
from mediatrix.infrastructure.settings_store import SettingsStore
from mediatrix.user_interface.artifact_panel_a import ArtifactPanelA
from mediatrix.user_interface.artifact_panel_b import ArtifactPanelB
from mediatrix.user_interface.mediation_bar import MediationBar


class WorkspacePage:
    def __init__(self, *, panel_a: ArtifactPanelA | None = None, panel_b: ArtifactPanelB | None = None,
                 mediation_bar: MediationBar | None = None, artifact_store: ArtifactStore | None = None,
                 session_store: SessionStore | None = None,
                 settings_store: SettingsStore | None = None) -> None:
        if panel_a is None:
            a = load_working_artifact(ModelSide.A, store=artifact_store)
            panel_a = ArtifactPanelA(text=a.text, revision=a.revision)
        if panel_b is None:
            b = load_working_artifact(ModelSide.B, store=artifact_store)
            panel_b = ArtifactPanelB(text=b.text, revision=b.revision)
        self.panel_a = panel_a
        self.panel_b = panel_b
        self.mediation_bar = mediation_bar if mediation_bar is not None else MediationBar()
        self._session_store = session_store
        self._settings_store = settings_store

    def render(self, *, text_a: str | None = None, text_b: str | None = None) -> str:
        store = self._session_store
        model_a = _model_for(ModelSide.A, self._settings_store)
        model_b = _model_for(ModelSide.B, self._settings_store)
        return f"""<!DOCTYPE html>
<html lang="en" data-bs-theme="dark">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Mediatrix</title>
  <link rel="stylesheet" href="/vendor/bootstrap/css/bootstrap.min.css">
  <link rel="stylesheet" href="/static/app.css">
  <script defer src="/vendor/bootstrap/js/bootstrap.min.js"></script>
  <script defer src="/static/app.js"></script>
</head>
<body class="p-4">
  <main class="container-fluid">
    <header class="d-flex justify-content-between align-items-center mb-3">
      <h1>Mediatrix</h1>
      <a class="btn btn-outline-secondary" id="gear-menu" href="/settings"
         aria-label="Open settings">⚙ Settings</a>
    </header>
    <div class="row g-3 mb-4" data-row="working-artifacts">
      <div class="col-md-6">{self.panel_a.render(text_a, session_store=store, model=model_a)}</div>
      <div class="col-md-6">{self.panel_b.render(text_b, session_store=store, model=model_b)}</div>
    </div>
    {self.mediation_bar.render()}
    <section class="row g-3 mt-2" data-row="stream-inspection" aria-label="Raw stream inspection">
      <div class="col-md-6">{self.panel_a.render_stream()}</div>
      <div class="col-md-6">{self.panel_b.render_stream()}</div>
    </section>
  </main>
</body>
</html>
"""


def _model_for(side: ModelSide, store: SettingsStore | None) -> str:
    if store is None:
        return ""
    model = load_settings(side, store=store).get("model")
    return model if isinstance(model, str) else ""
