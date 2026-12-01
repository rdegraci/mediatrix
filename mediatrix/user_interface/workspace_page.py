"""Main workspace page with paired artifact panels and mediation controls."""

from __future__ import annotations

from mediatrix.application._workspace_support import get_artifact_store
from mediatrix.domain.model_side import ModelSide
from mediatrix.infrastructure.artifact_store import ArtifactStore
from mediatrix.user_interface.artifact_panel_a import ArtifactPanelA
from mediatrix.user_interface.artifact_panel_b import ArtifactPanelB
from mediatrix.user_interface.mediation_bar import MediationBar


class WorkspacePage:
    """Represent the main workspace and its mediation controls."""

    def __init__(
        self,
        *,
        panel_a: ArtifactPanelA | None = None,
        panel_b: ArtifactPanelB | None = None,
        mediation_bar: MediationBar | None = None,
        artifact_store: ArtifactStore | None = None,
    ) -> None:
        self.panel_a = panel_a or ArtifactPanelA()
        self.panel_b = panel_b or ArtifactPanelB()
        self.mediation_bar = mediation_bar or MediationBar()
        self._artifact_store = artifact_store

    def _artifact_text(self, side: ModelSide) -> str:
        store = (
            self._artifact_store
            if self._artifact_store is not None
            else get_artifact_store()
        )
        return store.get(side) or ""

    def render(self) -> str:
        """Render the three-row workspace shell with generation UI wired in."""
        text_a = self._artifact_text(ModelSide.A)
        text_b = self._artifact_text(ModelSide.B)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "  <title>Mediatrix</title>\n"
            '  <link rel="stylesheet" href="/vendor/bootstrap/css/bootstrap.min.css">\n'
            '  <link rel="stylesheet" href="/static/app.css">\n'
            "</head>\n"
            '<body class="p-4">\n'
            '  <main class="container-fluid">\n'
            '    <div class="d-flex justify-content-between align-items-center mb-3">\n'
            "      <h1>Mediatrix</h1>\n"
            '      <div class="dropdown">\n'
            '        <button class="btn btn-outline-secondary dropdown-toggle" '
            'type="button" id="gear-menu" data-bs-toggle="dropdown" '
            'aria-expanded="false" aria-label="Settings menu">⚙</button>\n'
            '        <ul class="dropdown-menu dropdown-menu-end" '
            'aria-labelledby="gear-menu">\n'
            '          <li><a class="dropdown-item" href="/settings">'
            "Settings</a></li>\n"
            "        </ul>\n"
            "      </div>\n"
            "    </div>\n"
            '    <div class="row g-3 mb-4" data-row="working-artifacts">\n'
            f'      <div class="col-md-6">{self.panel_a.render(text_a)}</div>\n'
            f'      <div class="col-md-6">{self.panel_b.render(text_b)}</div>\n'
            "    </div>\n"
            f"    {self.mediation_bar.render()}\n"
            "  </main>\n"
            '  <script src="/vendor/bootstrap/js/bootstrap.min.js"></script>\n'
            '  <script src="/static/app.js"></script>\n'
            "</body>\n"
            "</html>\n"
        )
