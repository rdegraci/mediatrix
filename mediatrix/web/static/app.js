/* First-party Mediatrix workspace JS. Vendored Bootstrap only — no npm. */
"use strict";

(function () {
  function panel(side) {
    return document.querySelector('textarea.artifact-text[data-side="' + side + '"]');
  }

  function composeMode() {
    var checked = document.querySelector('input[name="compose_mode"]:checked');
    return checked ? checked.value : "append";
  }

  function instructionText() {
    var el = document.getElementById("mediation-message");
    return el ? el.value : "";
  }

  function setGenerating(side, visible) {
    var el = document.querySelector(
      '.generating-indicator[data-side="' + side + '"]'
    );
    if (!el) {
      return;
    }
    if (visible) {
      el.className =
        "generating-indicator d-flex align-items-center gap-2";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      el.removeAttribute("aria-hidden");
      el.innerHTML =
        '<div class="spinner-border spinner-border-sm" aria-hidden="true"></div>' +
        "<span>Generating…</span>";
    } else {
      el.className = "generating-indicator d-none";
      el.setAttribute("aria-hidden", "true");
      el.removeAttribute("role");
      el.removeAttribute("aria-live");
      el.innerHTML = "";
    }
  }

  async function putArtifact(side, text) {
    var response = await fetch("/api/artifacts/" + side, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text }),
    });
    if (!response.ok) {
      throw new Error("Failed to save artifact " + side);
    }
    return response.json();
  }

  async function sendTo(path, sourceSide, targetSide) {
    var source = panel(sourceSide);
    var sourceText = source ? source.value : "";
    setGenerating(targetSide, true);
    try {
      var response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_text: sourceText,
          instruction: instructionText(),
          compose_mode: composeMode(),
        }),
      });
      var payload = await response.json().catch(function () {
        return {};
      });
      if (!response.ok) {
        throw new Error(
          (payload && payload.detail && payload.detail.error) ||
            "Send failed (" + response.status + ")"
        );
      }
      var side = payload.side || targetSide;
      var target = panel(side);
      // Final-result-only: replace panel text only after successful completion.
      if (target && typeof payload.text === "string") {
        target.value = payload.text;
      }
      var label = document.querySelector(
        '.last-sent-label[data-side="' + side + '"]'
      );
      if (label && payload.last_sent) {
        label.textContent = payload.last_sent;
      }
      return payload;
    } finally {
      setGenerating(targetSide, false);
    }
  }

  function selectedHistoryRange(side) {
    var boxes = document.querySelectorAll(
      '[data-history-log="' + side + '"] input[data-history-index]:checked'
    );
    if (!boxes.length) {
      return null;
    }
    var indices = Array.prototype.map.call(boxes, function (box) {
      return Number(box.value);
    });
    indices.sort(function (a, b) {
      return a - b;
    });
    for (var i = 1; i < indices.length; i += 1) {
      if (indices[i] !== indices[i - 1] + 1) {
        throw new Error("Select a single message or a contiguous range");
      }
    }
    return { start_index: indices[0], end_index: indices[indices.length - 1] };
  }

  async function loadHistory(side) {
    var response = await fetch("/api/history/" + side);
    if (!response.ok) {
      throw new Error("Failed to load history");
    }
    return response.json();
  }

  async function restoreHistory(side) {
    var selection = selectedHistoryRange(side);
    if (!selection) {
      throw new Error("Select at least one history turn");
    }
    var response = await fetch("/api/history/" + side + "/restore", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(selection),
    });
    var payload = await response.json().catch(function () {
      return {};
    });
    if (!response.ok) {
      throw new Error(
        (payload && payload.detail) || "Restore failed (" + response.status + ")"
      );
    }
    var target = panel(side);
    if (target && typeof payload.text === "string") {
      target.value = payload.text;
    }
    return payload;
  }

  function wireArtifactPersistence() {
    document.querySelectorAll("textarea.artifact-text").forEach(function (el) {
      el.addEventListener("change", function () {
        putArtifact(el.getAttribute("data-side"), el.value).catch(function (err) {
          console.error(err);
        });
      });
    });
  }

  function wireSendButtons() {
    var sendA = document.getElementById("send-to-a");
    var sendB = document.getElementById("send-to-b");
    if (sendA) {
      sendA.addEventListener("click", function () {
        sendTo(
          sendA.getAttribute("data-send-path"),
          "b",
          sendA.getAttribute("data-target-side") || "a"
        ).catch(function (err) {
          console.error(err);
        });
      });
    }
    if (sendB) {
      sendB.addEventListener("click", function () {
        sendTo(
          sendB.getAttribute("data-send-path"),
          "a",
          sendB.getAttribute("data-target-side") || "b"
        ).catch(function (err) {
          console.error(err);
        });
      });
    }
  }

  function wireHistory() {
    document.querySelectorAll("[data-history-open]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var side = btn.getAttribute("data-history-open");
        loadHistory(side)
          .then(function (payload) {
            var log = document.querySelector(
              '[data-history-log="' + side + '"]'
            );
            if (!log) {
              return;
            }
            if (!payload.turns || !payload.turns.length) {
              log.innerHTML =
                '<div class="list-group-item text-secondary">No history yet.</div>';
              return;
            }
            log.innerHTML = payload.turns
              .map(function (turn, index) {
                return (
                  '<label class="list-group-item list-group-item-action">' +
                  '<input class="form-check-input me-2" type="checkbox" ' +
                  'data-history-index="' +
                  index +
                  '" value="' +
                  index +
                  '">' +
                  '<span class="fw-semibold">Turn ' +
                  (index + 1) +
                  "</span>" +
                  '<pre class="mb-0 small mt-1"></pre></label>'
                );
              })
              .join("");
            Array.prototype.forEach.call(
              log.querySelectorAll("pre"),
              function (pre, index) {
                pre.textContent = payload.turns[index].reply || "";
              }
            );
          })
          .catch(function (err) {
            console.error(err);
          });
      });
    });

    document.querySelectorAll("[data-history-restore]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var side = btn.getAttribute("data-history-restore");
        restoreHistory(side).catch(function (err) {
          console.error(err);
        });
      });
    });
  }

  function wireRawStreamToggle() {
    document.querySelectorAll("details.raw-stream-view").forEach(function (el) {
      el.addEventListener("toggle", function () {
        var side = el.getAttribute("data-side");
        fetch("/api/raw-stream/" + side, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ visible: el.open }),
        }).catch(function (err) {
          console.error(err);
        });
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    wireArtifactPersistence();
    wireSendButtons();
    wireHistory();
    wireRawStreamToggle();
  });
})();
