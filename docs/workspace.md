# Run the Mediatrix workspace locally

From the project directory, install with `python -m pip install .` and run `python -m mediatrix`. The default bind is loopback (`127.0.0.1`); open `http://127.0.0.1:4050/` with the stock config. Keep the service on loopback: the local workspace is not a multi-user, authenticated server. FastAPI serves the Bootstrap and application assets from the installed package. No Node.js, npm, or frontend build is required.

Use the Settings control (gear) to open Settings. To reset a side via the API, explicitly POST to `/api/settings/reset/a` or `/api/settings/reset/b`. The JSON Send endpoints return a completed result; POST `/api/send/{side}/stream` delivers SSE progress and a terminal `final` or `error` frame without submitting a second request to the model.

## Verification

Install the development extras with `python -m pip install -e '.[dev]'`, then run `python -m pytest` and `python -m mypy`.

**Direct message:** each LLM panel has its own Message box + Send. That sends
only the typed message to that side (no center Instruction, no opposite panel).
Enter sends; Shift+Enter inserts a newline. Artifact panels do not send on Enter.
**Send to A** / **Send to B** still cross-send: B+Instruction → A, A+Instruction → B
(with Prepend/Append).

For a browser smoke check, open DevTools Network and use a delayed model response. Edit both artifacts and the instruction, change Prepend/Append, open History, select a message and explicitly restore it, toggle raw inspection, and visit Settings. None of these actions should POST to a Send endpoint. Now click Send to B: expect exactly one Send POST, a Generating indicator, and the old B artifact until a successful result replaces it. Repeat with Send to A and a controlled model error; the A artifact should remain unchanged and the indicator should clear. Restore and raw inspection should not generate additional model traffic. Confirm Enter in A’s Message box POSTs `/api/send/a` with that message text and empty instruction; Enter in the artifact textarea must not Send.
