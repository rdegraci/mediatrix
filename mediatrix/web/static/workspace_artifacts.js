/* Editable working artifacts: persist A/B independently without Send.
 * Delayed save responses must not replace newer local edits.
 */
"use strict";

(function () {
  function panel(side) {
    return document.querySelector(
      'textarea.artifact-text[data-side="' + side + '"]'
    );
  }

  function readRevision(el) {
    return Number(el.getAttribute("data-revision") || "0");
  }

  function bumpRevision(el) {
    var next = readRevision(el) + 1;
    el.setAttribute("data-revision", String(next));
    return next;
  }

  function applySaveResponse(el, payload) {
    var responseRevision = Number(payload.revision || 0);
    var currentRevision = readRevision(el);
    // Ignore delayed ACKs for older edits — never clobber newer text.
    if (responseRevision < currentRevision) {
      return false;
    }
    if (responseRevision === currentRevision && typeof payload.text === "string") {
      // Matching revision: ACK only. Do not assign payload.text when the
      // textarea already holds the live edit (avoids caret jumps / races).
      el.setAttribute("data-saved-revision", String(responseRevision));
      return true;
    }
    if (responseRevision > currentRevision && typeof payload.text === "string") {
      el.value = payload.text;
      el.setAttribute("data-revision", String(responseRevision));
      el.setAttribute("data-saved-revision", String(responseRevision));
      return true;
    }
    el.setAttribute("data-saved-revision", String(responseRevision));
    return true;
  }

  async function putArtifact(side, text, revision) {
    var response = await fetch("/api/artifacts/" + side, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, revision: revision }),
    });
    if (!response.ok) {
      throw new Error("Failed to save artifact " + side);
    }
    return response.json();
  }

  function wireArtifactPersistence() {
    document.querySelectorAll("textarea.artifact-text").forEach(function (el) {
      var side = el.getAttribute("data-side");
      var timer = null;

      function scheduleSave() {
        var revisionAtEdit = bumpRevision(el);
        var textAtEdit = el.value;
        if (timer !== null) {
          window.clearTimeout(timer);
        }
        timer = window.setTimeout(function () {
          putArtifact(side, textAtEdit, revisionAtEdit)
            .then(function (payload) {
              applySaveResponse(el, payload);
            })
            .catch(function (err) {
              console.error(err);
            });
        }, 200);
      }

      el.addEventListener("input", scheduleSave);
      el.addEventListener("change", scheduleSave);
    });
  }

  document.addEventListener("DOMContentLoaded", wireArtifactPersistence);
})();
