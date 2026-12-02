# Contributor Guide

## Accepted layer map

| Layer | Package | Accepted stubs |
| --- | --- | --- |
| Infrastructure | `mediatrix/infrastructure/` | `LlmClient`, `LocalModelClient`, `StreamBuffer`, `SessionStore`, `HistoryStore`, `ArtifactStore`, `SettingsStore` |
| Domain | `mediatrix/domain/` | `WorkingArtifact`, `ModelSide`, `ModelRole`, `CapabilityFlags`, `MediationMessage`, `ComposeMode`, `SendDirection`, `ConversationTurn`, `GenerationStatus`, `HistorySelection` |
| Application | `mediatrix/application/` | `compose_payload`, `send_to_a`, `send_to_b`, `buffer_final_result`, `toggle_raw_stream_view`, `load_history`, `restore_artifact_from_history`, `save_working_artifact`, `record_last_sent`, `load_settings`, `save_settings`, `reset_settings`, `apply_capability_reminders` |
| User Interface | `mediatrix/user_interface/` | `WorkspacePage`, `ArtifactPanelA`, `ArtifactPanelB`, `DirectMessageBox`, `LastSentLabel`, `GeneratingIndicator`, `RawStreamView`, `MediationBar`, `PrependAppendToggle`, `SendToAButton`, `SendToBButton`, `HistoryModal`, `SettingsPage`, `FastApiRoutes` |

## Stub paths and ownership

- Use one snake_case Python module per accepted stub in its owning package. For example, `WorkingArtifact` lives in `mediatrix/domain/working_artifact.py`, `SendToAButton` in `mediatrix/user_interface/send_to_a_button.py`, and `FastApiRoutes` in `mediatrix/user_interface/fast_api_routes.py`.
- Each Application module exposes its namesake module-level function, such as `compose_payload` in `mediatrix/application/compose_payload.py`. Do not introduce one-method use-case classes.
- Extend existing stubs in place. Do not create parallel packages or duplicate an existing stub under a new name. Preserve matching files that are already present.
- Keep ownership narrow: change the modules and tests assigned to the current slice. Coordinate cross-layer changes explicitly and avoid unrelated refactors.

## Quality gates

- Add meaningful tests for behavior introduced or changed by a slice; import-only checks do not replace behavior tests.
- Run `python -m pytest` and ensure the suite passes before merging changes with tests. The scaffold alone has no behavior tests.
- Run the project's mypy check and ensure it passes when mypy is configured.

## Product

# Mediatrix
## Goals
- Make the human-in-the-middle multi-LLM pattern fast and sustainable without replacing the human
- Support two concurrent model conversations (LLM A and LLM B) with asymmetric roles
- Let the practitioner extract, lightly edit/annotate, and explicitly transfer artifacts between models
- Keep every hop human-initiated: models propose; the human edits and disposes
- Reduce copy-paste friction while preserving judgment, taste, and final accountability
- Persist standing roles/system context so models stay briefed across long sessions
- Prefer complementary pairings (Architect/Critic ↔ Implementer, Generator ↔ Reviewer, creative ↔ precise, specialist ↔ generalist)
## Non-goals
- Fully autonomous multi-agent orchestration, shared agent memory, or auto-forward between models
- Replacing the human editing step or accepting transfers without an explicit Send
- Node.js, npm, React/Vue/Angular, or any frontend build step
- Cloud multi-tenant SaaS; this is a local localhost app
- More than two primary model panes in MVP
- A general-purpose IDE, debugger, or unrestricted tool runtime beyond optional capability reminders
- Solving every limitation of the pattern automatically (context loss and fatigue still belong to the human)
## Stack
- Python 3 + FastAPI serving localhost
- Static HTML / Jinja2 templates served by FastAPI
- Vendored Bootstrap CSS + Bootstrap JS + local/vanilla JavaScript only
- HTTP clients for cloud LLM APIs and optional local/private model endpoints
- Local persistence for settings, conversation history, and working artifacts (SQLite and/or app-dir files)
- No Node.js / npm / bundler at build or runtime
## Entry points
- `GET /` → three-row workspace (working artifacts, mediation controls)
- `GET /settings` → per-model role, system prompt, model, params, capability flags (gear/menu)
- `POST /api/send/a` and `POST /api/send/b` → compose payload and call the target model
- Streaming/proxy endpoints used by Send (buffer to final result by default)
- `GET /api/history/{side}` → full conversation log for History modal
- `PUT /api/artifacts/{side}` → persist edited working artifact
- `POST /api/history/{side}/restore` → copy selected message or contiguous range into working panel
- `GET|PUT /api/settings` → load/save persistent A/B configs
## UX layout (product rules)
### Row 1 — Working Artifacts
- Two side-by-side fully editable panels: Left = LLM A artifact, Right = LLM B artifact
- User may correct, prune, rewrite, or annotate before any forward
- Above each panel: History control
- Below each panel: Last-sent timestamp (absolute or relative)
- Default: final-result-only — buffer the whole stream; do not put intermediate tokens, CoT, or tool chatter into the working panel
- While generating: show a spinner immediately to the right of the “LLM A” / “LLM B” title; leave prior artifact visible until the stream completes, then replace with the final message only
- Optional secondary Raw stream view (collapsed by default) for inspection
- Final-result-only default can be overridden per model in Settings
### History modal
- Full conversation log for that side; scroll freely
- Select a single message or contiguous range
- Copy selection into that side’s working panel on demand
- Reference/recovery only — never auto-overwrite the panel
### Row 2 — Mediation Controls
- User message / instruction textarea
- Prepend | Append toggle (how user text combines with the source panel)
- Explicit buttons: **Send to A** and **Send to B**
### Send semantics
- **Send to B**: take current (edited) Left panel + user message via Prepend/Append → send to LLM B → reply replaces Right panel and appends to B history
- **Send to A**: symmetric using Right panel as source
- No transfer happens without an explicit Send click
- Standing Settings (role, system prompt, model, params, capability reminders) attach on every Send
- One-off framing still goes in the middle-row message when needed
### Settings (persistent context)
For each of LLM A and LLM B:
- Role label (e.g. “Architect / Critic”, “Developer”)
- Short description (e.g. “Does not have source access”)
- System prompt / standing bidirectional briefing block
- Model selection and generation parameters
- Capability flags, e.g. “Has source-code access”, “Can use tools” — when set, inject standardized reminder text into requests
- Save / Reset to defaults
- Settings reached via gear/menu; must not clutter the primary three-row layout
## Modules / stubs
- Infrastructure: `LlmClient`, `LocalModelClient`, `StreamBuffer`, `SessionStore`, `HistoryStore`, `ArtifactStore`, `SettingsStore`
- Domain: `WorkingArtifact`, `ModelSide`, `ModelRole`, `CapabilityFlags`, `MediationMessage`, `ComposeMode`, `SendDirection`, `ConversationTurn`, `GenerationStatus`, `HistorySelection`
- Application: `compose_payload`, `send_to_a`, `send_to_b`, `buffer_final_result`, `toggle_raw_stream_view`, `load_history`, `restore_artifact_from_history`, `save_working_artifact`, `record_last_sent`,
`load_settings`, `save_settings`, `reset_settings`, `apply_capability_reminders`
- User Interface: `WorkspacePage`, `ArtifactPanelA`, `ArtifactPanelB`, `DirectMessageBox`, `LastSentLabel`, `GeneratingIndicator`, `RawStreamView`, `MediationBar`, `PrependAppendToggle`, `SendToAButton`, `SendToBButton`,
`HistoryModal`, `SettingsPage`
## Constraints
- Application stubs are modules of functions (no one-method use-case classes)
- Human stays the conductor/filter/final arbiter — no auto-mediation
- Panels are the editable sources of truth for the next hop
- History stays out of the main view except via modal
- Primary panels stay final-result-only unless the per-model Settings override says otherwise
- Localhost-only by default; keep deployment self-contained (FastAPI serves all assets)
- Lightweight automation only where it cuts friction; final transfer decisions stay manual
- Support cloud APIs and optional local/private models without requiring Node tooling
## Done criteria
- Settings can configure A and B (role, description, system prompt, model, params, capability flags) and persist across reload
- Capability flags inject the expected reminder text on Send
- Workspace matches the three-row layout: editable A/B panels, Last-sent, History, Prepend/Append, user message, Send to A / Send to B
- Send to B / Send to A follow the documented source→target semantics and update history
- During generation the panel shows a generating indicator and only swaps in the final completed reply by default
- Raw stream view exists but is collapsed by default
- History modal can restore a selected message or contiguous range into the working panel without auto-overwrite
- Standing Settings context is included on every Send; one-off instructions still work from the mediation bar
- App runs as a local FastAPI process with vendored Bootstrap and no Node/npm toolchain
