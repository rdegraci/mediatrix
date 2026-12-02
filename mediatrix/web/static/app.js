/* First-party workspace JS. No build step. */
"use strict";

(() => {
  const sides = ["a", "b"];
  const state = {};
  const workspaceError = document.getElementById("workspace-error");
  if (!workspaceError) return;

  const panel = (side) => document.getElementById(`artifact-${side}`);
  const messageBox = (side) => document.getElementById(`message-${side}`);
  const directSendButton = (side) => document.getElementById(`direct-send-${side}`);
  const crossSendButton = (side) => document.getElementById(`send-to-${side}`);
  const json = (method, body) => ({
    method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  async function request(path, options) {
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = data.detail;
      throw new Error((typeof detail === "string" ? detail : detail?.error) || `Request failed (${response.status})`);
    }
    return data;
  }

  function setGenerating(side, active) {
    const el = document.querySelector(`.generating-indicator[data-side="${side}"]`);
    if (!el) return;
    el.classList.toggle("d-none", !active);
    el.hidden = !active;
    el.setAttribute("aria-hidden", String(!active));
    if (active) {
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
    } else {
      el.removeAttribute("role");
      el.removeAttribute("aria-live");
    }
  }

  function applyArtifact(side, data) {
    if (typeof data.text !== "string") throw new Error("Missing working artifact in response");
    const el = panel(side);
    el.value = data.text;
    el.dataset.revision = String(data.revision ?? 0);
    el.dataset.savedRevision = el.dataset.revision;
  }

  function queueSave(side) {
    const el = panel(side);
    const revision = Number(el.dataset.revision);
    if (revision === Number(el.dataset.savedRevision) || state[side].busy) return;
    const text = el.value;
    state[side].saves = state[side].saves.catch(() => {}).then(async () => {
      if (revision <= Number(el.dataset.savedRevision)) return;
      await request(`/api/artifacts/${side}`, json("PUT", {text, revision}));
      // A save ACK never writes to the editor.
      el.dataset.savedRevision = String(revision);
    });
    state[side].saves.catch((error) => { workspaceError.textContent = error.message; });
  }

  function highlightMostRecent() {
    const labels = sides
      .map((side) => document.querySelector(`.last-sent-label[data-side="${side}"]`))
      .filter(Boolean);
    let bestMs = -1;
    for (const el of labels) {
      el.classList.remove("last-sent-latest", "fw-semibold");
      el.classList.add("text-secondary");
      el.dataset.latest = "false";
      const ms = Date.parse(el.dataset.sentAt || "");
      if (!Number.isNaN(ms) && ms > bestMs) bestMs = ms;
    }
    for (const el of labels) {
      const ms = Date.parse(el.dataset.sentAt || "");
      if (!Number.isNaN(ms) && ms === bestMs && bestMs >= 0) {
        el.classList.add("last-sent-latest", "fw-semibold");
        el.classList.remove("text-secondary");
        el.dataset.latest = "true";
      }
    }
  }

  function updateLabel(side, value, sentAt) {
    const el = document.querySelector(`.last-sent-label[data-side="${side}"]`);
    if (!el) return;
    if (value) el.textContent = value;
    if (sentAt === null) delete el.dataset.sentAt;
    else if (typeof sentAt === "string" && sentAt) el.dataset.sentAt = sentAt;
    highlightMostRecent();
  }

  async function refreshRaw(side) {
    const view = document.querySelector(`details.raw-stream-view[data-side="${side}"]`);
    if (!view?.open) return;
    const output = view.querySelector("pre, .raw-stream-events");
    if (!output) return;
    const {events} = await request(`/api/raw-stream/${side}`);
    output.textContent = events.length ? events.map((event) => JSON.stringify(event)).join("\n") : "No stream events.";
  }

  async function withTarget(side, action) {
    const current = state[side];
    if (current.busy) return;
    queueSave(side);
    current.busy = true;
    panel(side).readOnly = true;
    const message = messageBox(side);
    if (message) message.readOnly = true;
    const cross = crossSendButton(side);
    const direct = directSendButton(side);
    if (cross) cross.disabled = true;
    if (direct) direct.disabled = true;
    try {
      await current.saves;
      await action();
    } finally {
      current.busy = false;
      panel(side).readOnly = false;
      if (message) message.readOnly = false;
      if (cross) cross.disabled = false;
      if (direct) direct.disabled = false;
    }
  }

  async function send(button, target, options = {}) {
    // Cross-send buttons: opposite panel + Instruction.
    // Direct message box: typed message only (self-send).
    const direct = Boolean(options.direct);
    const source = options.sourceSide || (target === "a" ? "b" : "a");
    const instruction = Object.prototype.hasOwnProperty.call(options, "instruction")
      ? options.instruction
      : document.getElementById("mediation-message").value;
    const sourceText = Object.prototype.hasOwnProperty.call(options, "sourceText")
      ? options.sourceText
      : panel(source).value;
    if (direct && !String(sourceText || "").trim()) {
      workspaceError.textContent = "Message is empty.";
      return;
    }
    const payload = {
      source_text: sourceText,
      instruction,
      compose_mode: document.querySelector('input[name="compose_mode"]:checked')?.value || "append",
    };
    workspaceError.textContent = "";
    await withTarget(target, async () => {
      const el = panel(target);
      const prior = el.value;
      let inFlight = true;
      let polling = false;
      setGenerating(target, true);
      const timer = setInterval(async () => {
        if (!inFlight || polling) return;
        polling = true;
        try {
          const status = await request(`/api/generation/${target}`);
          if (inFlight && status.is_generating && status.response_display === "live_stream" && status.answer_preview) {
            el.value = status.answer_preview;
          }
          if (inFlight) {
            const sent = await request(`/api/session/last-sent/${target}`);
            if (inFlight) updateLabel(target, sent.label, sent.last_sent_at);
            await refreshRaw(target);
          }
        } catch (_) {
          // A failed inspection request does not affect the Send.
        } finally {
          polling = false;
        }
      }, 250);
      try {
        const result = await request(button.dataset.sendPath, json("POST", payload));
        inFlight = false;
        applyArtifact(target, result);
        updateLabel(target, result.last_sent, result.last_sent_at);
        if (direct) {
          const box = messageBox(target);
          if (box) box.value = "";
        }
      } catch (error) {
        inFlight = false;
        el.value = prior;
        throw error;
      } finally {
        inFlight = false;
        clearInterval(timer);
        setGenerating(target, false);
        request(`/api/session/last-sent/${target}`)
          .then((sent) => updateLabel(target, sent.label, sent.last_sent_at))
          .catch(() => {});
        refreshRaw(target).catch(() => {});
      }
    });
  }

  function sendDirect(side) {
    const button = directSendButton(side);
    const box = messageBox(side);
    if (!button || !box) return Promise.resolve();
    return send(button, side, {
      direct: true,
      sourceSide: side,
      sourceText: box.value,
      instruction: "",
    });
  }

  function renderHistory(log, messages) {
    log.replaceChildren();
    if (!messages.length) {
      log.textContent = "No history yet.";
      return;
    }
    for (const message of messages) {
      const row = document.createElement("label");
      row.className = "list-group-item list-group-item-action";
      const check = document.createElement("input");
      check.type = "checkbox";
      check.value = message.id;
      check.dataset.historyMessageId = message.id;
      check.className = "form-check-input me-2";
      const title = document.createElement("span");
      title.className = "fw-semibold";
      title.textContent = message.kind === "submission" ? "Submission" : "Reply";
      const stamp = document.createElement("div");
      stamp.className = "small text-secondary";
      stamp.textContent = message.created_at;
      const text = document.createElement("pre");
      text.className = "mb-0 small mt-1";
      text.textContent = message.text;
      row.append(check, title, stamp, text);
      log.append(row);
    }
  }

  for (const side of sides) {
    const editor = panel(side);
    state[side] = {busy: false, saves: Promise.resolve()};
    editor.addEventListener("input", () => {
      editor.dataset.revision = String(Number(editor.dataset.revision) + 1);
      queueSave(side);
    });
    const button = crossSendButton(side);
    button.addEventListener("click", () => send(button, side).catch((error) => {
      workspaceError.textContent = error.message;
    }));

    const compose = messageBox(side);
    const direct = directSendButton(side);
    if (compose && direct) {
      direct.addEventListener("click", () => {
        sendDirect(side).catch((error) => {
          workspaceError.textContent = error.message;
        });
      });
      compose.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || event.isComposing) return;
        if (event.shiftKey) {
          // Browser inserts the newline; do not send.
          return;
        }
        event.preventDefault();
        sendDirect(side).catch((error) => {
          workspaceError.textContent = error.message;
        });
      });
    }

    const modal = document.getElementById(`history-modal-${side}`);
    const log = modal.querySelector("[data-history-log]");
    const errorLabel = modal.querySelector("[data-history-error]");
    const restore = modal.querySelector("[data-history-restore]");
    modal.addEventListener("show.bs.modal", async () => {
      restore.disabled = true;
      errorLabel.textContent = "";
      log.textContent = "Loading history…";
      try {
        const {turns} = await request(`/api/history/${side}`);
        renderHistory(log, turns.flatMap((turn) => turn.messages || []));
        restore.disabled = turns.length === 0;
      } catch (error) {
        log.textContent = "";
        errorLabel.textContent = error.message;
      }
    });
    restore.addEventListener("click", async () => {
      errorLabel.textContent = "";
      if (state[side].busy) {
        errorLabel.textContent = "Wait for the current operation to finish.";
        return;
      }
      const boxes = Array.from(log.querySelectorAll("input[data-history-message-id]"));
      const indices = boxes.flatMap((box, index) => box.checked ? [index] : []);
      if (!indices.length || indices.some((index, offset) => index !== indices[0] + offset)) {
        errorLabel.textContent = "Select one message or a contiguous range.";
        return;
      }
      restore.disabled = true;
      try {
        await withTarget(side, async () => {
          const data = await request(`/api/history/${side}/restore`, json("POST", {
            side, start_id: boxes[indices[0]].value, end_id: boxes[indices[indices.length - 1]].value,
          }));
          applyArtifact(side, data);
          window.bootstrap?.Modal.getInstance(modal)?.hide();
        });
      } catch (error) {
        errorLabel.textContent = error.message;
      } finally {
        restore.disabled = false;
      }
    });
    const raw = document.querySelector(`details.raw-stream-view[data-side="${side}"]`);
    if (raw) {
      raw.open = false;
      raw.addEventListener("toggle", () => refreshRaw(side).catch((error) => {
        workspaceError.textContent = error.message;
      }));
    }
  }

  highlightMostRecent();
})();
