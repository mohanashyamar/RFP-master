/**
 * Nexus RAG Platform Embeddable Chat Widget (Zero-Dependency, Shadow-DOM, XSS-Safe)
 *
 * Declarative usage:
 *   <script src="https://your-host/widget/rag-widget.js"
 *           data-api-base="https://your-host"
 *           data-api-key="YOUR_ORG_API_KEY"
 *           data-model="rag:your-project"
 *           data-title="Knowledge Assistant"
 *           data-theme="auto"
 *           data-position="bottom-right"></script>
 *
 * Programmatic usage:
 *   window.RagStudioWidget.init({ apiBase, apiKey, model, title, theme, position });
 */
(function (global) {
  "use strict";

  var HOST_ID = "rag-studio-widget-host";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var activeInstance = null;

  function sanitizeColor(value, fallback) {
    var v = typeof value === "string" ? value.trim() : "";
    if (/^#[0-9a-fA-F]{3,8}$/.test(v) || /^rgb\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)$/.test(v)) {
      return v;
    }
    return fallback;
  }

  function normalizeTheme(value) {
    return value === "dark" || value === "light" ? value : "auto";
  }

  function normalizePosition(value) {
    return value === "bottom-left" ? "bottom-left" : "bottom-right";
  }

  function stripTrailingSlash(url) {
    return typeof url === "string" ? url.replace(/\/+$/, "") : "";
  }

  function createSvgIcon(pathDefs, size) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("width", String(size || 20));
    svg.setAttribute("height", String(size || 20));
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    for (var i = 0; i < pathDefs.length; i += 1) {
      var path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", pathDefs[i]);
      svg.appendChild(path);
    }
    return svg;
  }

  function parseSseEvents(buffer) {
    var events = [];
    var normalized = buffer.replace(/\r\n/g, "\n");
    var parts = normalized.split("\n\n");
    var remainder = parts.pop() || "";
    for (var i = 0; i < parts.length; i += 1) {
      var block = parts[i].trim();
      if (!block) continue;
      var lines = block.split("\n");
      var dataLines = [];
      for (var j = 0; j < lines.length; j += 1) {
        if (lines[j].indexOf("data:") === 0) {
          dataLines.push(lines[j].slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      var payload = dataLines.join("\n");
      if (payload === "[DONE]") {
        events.push({ done: true });
      } else {
        try {
          events.push({ done: false, data: JSON.parse(payload) });
        } catch (_err) {
          // Ignore malformed partial JSON frame
        }
      }
    }
    return { events: events, remainder: remainder };
  }

  function buildStyles(accent, position) {
    var sideRule = position === "bottom-left" ? "left: 20px; right: auto;" : "right: 20px; left: auto;";
    return [
      ":host {",
      "  --rag-accent: " + accent + ";",
      "  --rag-bg: #ffffff;",
      "  --rag-surface: #f8fafc;",
      "  --rag-border: #e2e8f0;",
      "  --rag-text: #0f172a;",
      "  --rag-muted: #64748b;",
      "  --rag-user-bg: var(--rag-accent);",
      "  --rag-user-text: #ffffff;",
      "  --rag-bot-bg: #f1f5f9;",
      "  --rag-shadow: 0 18px 45px rgba(15, 23, 42, 0.22);",
      "  position: fixed;",
      "  bottom: 20px;",
      "  " + sideRule,
      "  z-index: 2147483000;",
      "  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;",
      "  color: var(--rag-text);",
      "}",
      ":host([data-theme='dark']) {",
      "  --rag-bg: #0f172a;",
      "  --rag-surface: #1e293b;",
      "  --rag-border: #334155;",
      "  --rag-text: #f8fafc;",
      "  --rag-muted: #94a3b8;",
      "  --rag-bot-bg: #1e293b;",
      "  --rag-shadow: 0 18px 45px rgba(0, 0, 0, 0.55);",
      "}",
      "@media (prefers-color-scheme: dark) {",
      "  :host([data-theme='auto']) {",
      "    --rag-bg: #0f172a;",
      "    --rag-surface: #1e293b;",
      "    --rag-border: #334155;",
      "    --rag-text: #f8fafc;",
      "    --rag-muted: #94a3b8;",
      "    --rag-bot-bg: #1e293b;",
      "    --rag-shadow: 0 18px 45px rgba(0, 0, 0, 0.55);",
      "  }",
      "}",
      "* { box-sizing: border-box; }",
      ".launcher {",
      "  width: 56px; height: 56px; border-radius: 9999px; border: none;",
      "  background: var(--rag-accent); color: #ffffff; cursor: pointer;",
      "  display: inline-flex; align-items: center; justify-content: center;",
      "  box-shadow: var(--rag-shadow); transition: transform 140ms ease, opacity 140ms ease;",
      "}",
      ".launcher:hover { transform: translateY(-2px); }",
      ".launcher:focus-visible, .icon-btn:focus-visible, .send-btn:focus-visible, .cite-chip:focus-visible {",
      "  outline: 2px solid var(--rag-accent); outline-offset: 2px;",
      "}",
      ".drawer {",
      "  position: fixed; bottom: 88px; " + sideRule,
      "  width: 390px; max-width: calc(100vw - 24px); height: 560px; max-height: calc(100vh - 110px);",
      "  background: var(--rag-bg); border: 1px solid var(--rag-border); border-radius: 16px;",
      "  box-shadow: var(--rag-shadow); display: flex; flex-direction: column; overflow: hidden;",
      "  opacity: 0; transform: translateY(12px) scale(0.98); pointer-events: none;",
      "  transition: opacity 160ms ease, transform 160ms ease;",
      "}",
      ".drawer.open { opacity: 1; transform: translateY(0) scale(1); pointer-events: auto; }",
      "@media (max-width: 520px) {",
      "  .drawer { left: 12px; right: 12px; width: auto; bottom: 84px; height: 75vh; }",
      "}",
      ".header {",
      "  padding: 14px 16px; background: var(--rag-surface); border-bottom: 1px solid var(--rag-border);",
      "  display: flex; align-items: center; justify-content: space-between; gap: 8px;",
      "}",
      ".title-wrap { min-width: 0; }",
      ".title { font-size: 14px; font-weight: 600; margin: 0; color: var(--rag-text); }",
      ".subtitle { font-size: 12px; margin: 2px 0 0; color: var(--rag-muted); }",
      ".header-actions { display: flex; align-items: center; gap: 4px; }",
      ".icon-btn {",
      "  background: transparent; border: none; color: var(--rag-muted); cursor: pointer;",
      "  width: 30px; height: 30px; border-radius: 8px; display: inline-flex;",
      "  align-items: center; justify-content: center;",
      "}",
      ".icon-btn:hover { background: var(--rag-border); color: var(--rag-text); }",
      ".messages {",
      "  flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 10px;",
      "}",
      ".msg { max-width: 88%; display: flex; flex-direction: column; gap: 6px; }",
      ".msg.user { align-self: flex-end; }",
      ".msg.assistant { align-self: flex-start; }",
      ".bubble {",
      "  padding: 10px 12px; border-radius: 14px; font-size: 13.5px; line-height: 1.48;",
      "  white-space: pre-wrap; word-break: break-word;",
      "}",
      ".msg.user .bubble { background: var(--rag-user-bg); color: var(--rag-user-text); border-bottom-right-radius: 4px; }",
      ".msg.assistant .bubble { background: var(--rag-bot-bg); color: var(--rag-text); border-bottom-left-radius: 4px; }",
      ".msg.error .bubble { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }",
      ".citations { display: flex; flex-wrap: wrap; gap: 6px; }",
      ".cite-item { display: flex; flex-direction: column; gap: 4px; max-width: 100%; }",
      ".cite-chip {",
      "  background: var(--rag-surface); color: var(--rag-text); border: 1px solid var(--rag-border);",
      "  border-radius: 9999px; padding: 3px 9px; font-size: 11px; cursor: pointer; text-align: left;",
      "}",
      ".cite-chip:hover { border-color: var(--rag-accent); }",
      ".cite-snippet {",
      "  font-size: 11.5px; line-height: 1.4; color: var(--rag-muted); background: var(--rag-surface);",
      "  border: 1px solid var(--rag-border); border-radius: 8px; padding: 7px 9px; white-space: pre-wrap;",
      "}",
      ".composer {",
      "  padding: 10px 12px; border-top: 1px solid var(--rag-border); background: var(--rag-surface);",
      "  display: flex; align-items: flex-end; gap: 8px;",
      "}",
      ".input {",
      "  flex: 1; resize: none; min-height: 38px; max-height: 110px; padding: 8px 10px;",
      "  border-radius: 10px; border: 1px solid var(--rag-border); background: var(--rag-bg);",
      "  color: var(--rag-text); font: inherit; font-size: 13.5px; line-height: 1.35;",
      "}",
      ".input:focus { outline: 2px solid var(--rag-accent); outline-offset: -1px; }",
      ".send-btn {",
      "  border: none; border-radius: 10px; padding: 0 14px; height: 38px; font-size: 13px;",
      "  font-weight: 600; cursor: pointer; background: var(--rag-accent); color: #ffffff;",
      "}",
      ".send-btn.stop { background: #dc2626; }",
      ".send-btn:disabled { opacity: 0.55; cursor: not-allowed; }",
    ].join("\n");
  }

  function createWidget(config) {
    destroyWidget();

    var apiBase = stripTrailingSlash(config.apiBase || (global.location ? global.location.origin : ""));
    var apiKey = typeof config.apiKey === "string" ? config.apiKey.trim() : "";
    var orgId = typeof config.orgId === "string" ? config.orgId.trim() : "";
    var model = (config.model || (config.projectId ? "rag:" + config.projectId : "default")).trim();
    var title = config.title || "Nexus RAG Platform Assistant";
    var subtitle = config.subtitle || "Grounded answers with citations";
    var theme = normalizeTheme(config.theme);
    var accent = sanitizeColor(config.accent, "#2563eb");
    var position = normalizePosition(config.position);
    var welcome = config.welcome || "Ask anything about this knowledge base.";
    var placeholder = config.placeholder || "Ask a question...";

    var host = document.createElement("div");
    host.id = HOST_ID;
    host.setAttribute("data-theme", theme);
    var shadow = host.attachShadow({ mode: "open" });

    var styleEl = document.createElement("style");
    styleEl.textContent = buildStyles(accent, position);
    shadow.appendChild(styleEl);

    var drawerId = "rag-widget-drawer";
    var drawer = document.createElement("section");
    drawer.id = drawerId;
    drawer.className = "drawer";
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-label", title);
    drawer.setAttribute("aria-hidden", "true");

    var header = document.createElement("header");
    header.className = "header";
    var titleWrap = document.createElement("div");
    titleWrap.className = "title-wrap";
    var titleEl = document.createElement("h2");
    titleEl.className = "title";
    titleEl.textContent = title;
    var subtitleEl = document.createElement("p");
    subtitleEl.className = "subtitle";
    subtitleEl.textContent = subtitle;
    titleWrap.appendChild(titleEl);
    titleWrap.appendChild(subtitleEl);

    var actions = document.createElement("div");
    actions.className = "header-actions";

    var clearBtn = document.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "icon-btn";
    clearBtn.setAttribute("aria-label", "Clear conversation");
    clearBtn.title = "Clear conversation";
    clearBtn.appendChild(createSvgIcon(["M3 6h18", "M8 6V4h8v2", "M6 6l1 14h10l1-14"], 16));

    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "icon-btn";
    closeBtn.setAttribute("aria-label", "Close chat");
    closeBtn.title = "Close";
    closeBtn.appendChild(createSvgIcon(["M18 6L6 18", "M6 6l12 12"], 16));

    actions.appendChild(clearBtn);
    actions.appendChild(closeBtn);
    header.appendChild(titleWrap);
    header.appendChild(actions);

    var messagesEl = document.createElement("div");
    messagesEl.className = "messages";
    messagesEl.setAttribute("aria-live", "polite");

    var form = document.createElement("form");
    form.className = "composer";
    var input = document.createElement("textarea");
    input.className = "input";
    input.rows = 1;
    input.placeholder = placeholder;
    input.setAttribute("aria-label", placeholder);

    var actionBtn = document.createElement("button");
    actionBtn.type = "submit";
    actionBtn.className = "send-btn";
    actionBtn.textContent = "Send";

    form.appendChild(input);
    form.appendChild(actionBtn);

    drawer.appendChild(header);
    drawer.appendChild(messagesEl);
    drawer.appendChild(form);

    var launcher = document.createElement("button");
    launcher.type = "button";
    launcher.className = "launcher";
    launcher.setAttribute("aria-label", "Open " + title);
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-controls", drawerId);
    launcher.appendChild(
      createSvgIcon(
        ["M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"],
        22
      )
    );

    shadow.appendChild(drawer);
    shadow.appendChild(launcher);
    document.body.appendChild(host);

    var isOpen = false;
    var controller = null;
    var history = [];

    function scrollToBottom() {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function appendCitations(container, citations) {
      if (!Array.isArray(citations) || !citations.length) return;
      var wrap = document.createElement("div");
      wrap.className = "citations";
      for (var i = 0; i < citations.length; i += 1) {
        (function (cite) {
          var item = document.createElement("div");
          item.className = "cite-item";
          var chip = document.createElement("button");
          chip.type = "button";
          chip.className = "cite-chip";
          chip.setAttribute("aria-expanded", "false");
          var pageSuffix = cite.page !== null && cite.page !== undefined && cite.page !== "" ? " (p. " + String(cite.page) + ")" : "";
          chip.textContent = "[" + String(cite.index || i + 1) + "] " + String(cite.source || "Source") + pageSuffix;

          var snippetEl = null;
          chip.addEventListener("click", function () {
            if (snippetEl) {
              snippetEl.remove();
              snippetEl = null;
              chip.setAttribute("aria-expanded", "false");
              return;
            }
            if (cite.snippet) {
              snippetEl = document.createElement("div");
              snippetEl.className = "cite-snippet";
              snippetEl.textContent = String(cite.snippet);
              item.appendChild(snippetEl);
              chip.setAttribute("aria-expanded", "true");
              scrollToBottom();
            }
          });
          item.appendChild(chip);
          wrap.appendChild(item);
        })(citations[i]);
      }
      container.appendChild(wrap);
    }

    function appendMessage(role, text, isError) {
      var msg = document.createElement("div");
      msg.className = "msg " + role + (isError ? " error" : "");
      var bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.textContent = text;
      msg.appendChild(bubble);
      messagesEl.appendChild(msg);
      scrollToBottom();
      return { root: msg, bubble: bubble };
    }

    function setStreamingState(streaming) {
      if (streaming) {
        actionBtn.textContent = "Stop";
        actionBtn.className = "send-btn stop";
        actionBtn.type = "button";
      } else {
        actionBtn.textContent = "Send";
        actionBtn.className = "send-btn";
        actionBtn.type = "submit";
      }
    }

    function resetConversation() {
      if (controller) {
        controller.abort();
        controller = null;
        setStreamingState(false);
      }
      history = [];
      while (messagesEl.firstChild) {
        messagesEl.removeChild(messagesEl.firstChild);
      }
      if (welcome) {
        appendMessage("assistant", welcome, false);
      }
    }

    function setOpen(nextOpen) {
      isOpen = Boolean(nextOpen);
      drawer.classList.toggle("open", isOpen);
      drawer.setAttribute("aria-hidden", isOpen ? "false" : "true");
      launcher.setAttribute("aria-expanded", isOpen ? "true" : "false");
      if (isOpen) {
        input.focus();
      } else {
        launcher.focus();
      }
    }

    async function sendQuestion(question) {
      appendMessage("user", question, false);
      history.push({ role: "user", content: question });
      var assistantNode = appendMessage("assistant", "...", false);
      var accumulated = "";
      var citations = [];

      controller = new AbortController();
      setStreamingState(true);

      try {
        var headers = { "Content-Type": "application/json" };
        if (apiKey) headers.Authorization = "Bearer " + apiKey;
        if (orgId) headers["X-Org-Id"] = orgId;

        var res = await fetch(apiBase + "/v1/chat/completions", {
          method: "POST",
          headers: headers,
          signal: controller.signal,
          body: JSON.stringify({
            model: model,
            messages: history,
            stream: true,
            rag_options: { include_citations: true },
          }),
        });

        if (!res.ok) {
          var errMsg = "Request failed (" + String(res.status) + ")";
          try {
            var errJson = await res.json();
            if (errJson && errJson.error && errJson.error.message) {
              errMsg = String(errJson.error.message);
            }
          } catch (_e) {
            // Keep HTTP status fallback
          }
          assistantNode.root.className = "msg assistant error";
          assistantNode.bubble.textContent = errMsg;
          return;
        }

        if (res.body && typeof res.body.getReader === "function") {
          var reader = res.body.getReader();
          var decoder = new TextDecoder("utf-8");
          var sseBuffer = "";
          while (true) {
            var step = await reader.read();
            if (step.done) break;
            sseBuffer += decoder.decode(step.value, { stream: true });
            var parsed = parseSseEvents(sseBuffer);
            sseBuffer = parsed.remainder;
            for (var i = 0; i < parsed.events.length; i += 1) {
              var ev = parsed.events[i];
              if (ev.done || !ev.data) continue;
              var choice = Array.isArray(ev.data.choices) ? ev.data.choices[0] : null;
              if (choice && choice.delta && typeof choice.delta.content === "string") {
                accumulated += choice.delta.content;
                assistantNode.bubble.textContent = accumulated;
                scrollToBottom();
              }
              if (Array.isArray(ev.data.citations)) {
                citations = ev.data.citations;
              }
            }
          }
        } else {
          var jsonBody = await res.json();
          var msgChoice = Array.isArray(jsonBody.choices) ? jsonBody.choices[0] : null;
          accumulated = msgChoice && msgChoice.message && msgChoice.message.content ? String(msgChoice.message.content) : "";
          citations = Array.isArray(jsonBody.citations) ? jsonBody.citations : [];
          assistantNode.bubble.textContent = accumulated || "No response received.";
        }

        if (!accumulated) {
          assistantNode.bubble.textContent = "No response received.";
        } else {
          history.push({ role: "assistant", content: accumulated });
        }
        appendCitations(assistantNode.root, citations);
        scrollToBottom();
      } catch (err) {
        if (err && err.name === "AbortError") {
          assistantNode.bubble.textContent = accumulated || "Response stopped.";
        } else {
          assistantNode.root.className = "msg assistant error";
          assistantNode.bubble.textContent = "Unable to reach Nexus RAG Platform API.";
        }
      } finally {
        controller = null;
        setStreamingState(false);
      }
    }

    launcher.addEventListener("click", function () {
      setOpen(!isOpen);
    });
    closeBtn.addEventListener("click", function () {
      setOpen(false);
    });
    clearBtn.addEventListener("click", function () {
      resetConversation();
    });
    actionBtn.addEventListener("click", function () {
      if (controller) {
        controller.abort();
      }
    });
    form.addEventListener("submit", function (evt) {
      evt.preventDefault();
      if (controller) return;
      var q = input.value.trim();
      if (!q) return;
      input.value = "";
      sendQuestion(q);
    });
    input.addEventListener("keydown", function (evt) {
      if (evt.key === "Enter" && !evt.shiftKey) {
        evt.preventDefault();
        form.dispatchEvent(new Event("submit", { cancelable: true }));
      }
    });
    function onKeyDown(evt) {
      if (evt.key === "Escape" && isOpen) {
        setOpen(false);
      }
    }
    document.addEventListener("keydown", onKeyDown);

    resetConversation();

    activeInstance = {
      host: host,
      shadow: shadow,
      open: function () { setOpen(true); },
      close: function () { setOpen(false); },
      clear: resetConversation,
      destroy: function () {
        if (controller) controller.abort();
        document.removeEventListener("keydown", onKeyDown);
        if (host.parentNode) host.parentNode.removeChild(host);
      },
    };
    return activeInstance;
  }

  function destroyWidget() {
    if (activeInstance) {
      activeInstance.destroy();
      activeInstance = null;
    }
  }

  function configFromScript(scriptEl) {
    if (!scriptEl) return null;
    return {
      apiBase: scriptEl.getAttribute("data-api-base") || "",
      apiKey: scriptEl.getAttribute("data-api-key") || "",
      orgId: scriptEl.getAttribute("data-org-id") || "",
      model: scriptEl.getAttribute("data-model") || "",
      projectId: scriptEl.getAttribute("data-project-id") || "",
      title: scriptEl.getAttribute("data-title") || "",
      subtitle: scriptEl.getAttribute("data-subtitle") || "",
      theme: scriptEl.getAttribute("data-theme") || "auto",
      accent: scriptEl.getAttribute("data-accent") || "",
      position: scriptEl.getAttribute("data-position") || "bottom-right",
      welcome: scriptEl.getAttribute("data-welcome") || "",
      placeholder: scriptEl.getAttribute("data-placeholder") || "",
    };
  }

  function autoInit() {
    var scriptEl =
      document.currentScript ||
      document.querySelector('script[data-rag-widget], script[src*="rag-widget.js"]');
    if (!scriptEl) return;
    if (scriptEl.getAttribute("data-auto-init") === "false") return;
    var cfg = configFromScript(scriptEl);
    if (!cfg || (!cfg.apiBase && !cfg.model && !cfg.projectId)) return;
    if (document.body) {
      createWidget(cfg);
    } else {
      document.addEventListener("DOMContentLoaded", function () {
        createWidget(cfg);
      });
    }
  }

  global.RagStudioWidget = {
    init: createWidget,
    destroy: destroyWidget,
    parseSseEvents: parseSseEvents,
  };

  if (typeof document !== "undefined") {
    autoInit();
  }
})(typeof window !== "undefined" ? window : globalThis);
