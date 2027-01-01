// Tanya Berita & Entitas (SYS-101 / SYS-244 / SYS-315): client interactions htmx does not cover.
// Zero hardcoded reader text lives here; every label comes from server-rendered DOM attributes
// populated by core/web_copy.py.
(function () {
  "use strict";

  var THEME_KEY = "na-theme";
  var PINNED_KEY = "na-pinned-entities";
  var MAX_PINS = 8;
  var reducedMotion = function () {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  };

  function $(id) { return document.getElementById(id); }

  // SYS-385: icons are cloned from the <template> elements base.html renders.
  function appendIcon(el, id) {
    var tpl = $(id);
    if (tpl && tpl.content) { el.appendChild(tpl.content.firstElementChild.cloneNode(true)); }
  }

  // SYS-385: the pages say Ctrl K; a Mac has the command key.
  if (/Mac/.test(navigator.platform || "")) {
    document.querySelectorAll(".omni-kbd").forEach(function (kbd) { kbd.textContent = "⌘K"; });
  }

  function currentTheme() {
    var explicit = document.documentElement.dataset.theme;
    if (explicit === "dark" || explicit === "light") { return explicit; }
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(THEME_KEY, theme); } catch (e) { /* storage unavailable */ }
    var btn = document.querySelector("[data-theme-toggle]");
    if (btn) {
      btn.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
    }
  }

  function ask(question) {
    var input = $("query-input");
    if (!input) { return; }
    input.value = question;
    $("search-form").requestSubmit();
  }

  function resetFilter(field) {
    if (field === "topic" && $("filter-topic")) { $("filter-topic").value = ""; }
    if (field === "source" && $("filter-source")) { $("filter-source").value = ""; }
    if (field === "rentang") {
      var allRadio = document.querySelector('input[name="rentang"][value=""]');
      if (allRadio) { allRadio.checked = true; }
      if ($("filter-from")) { $("filter-from").value = ""; }
      if ($("filter-to")) { $("filter-to").value = ""; }
    }
  }

  function renderLiveFilterChips() {
    var list = $("active-filters");
    if (!list) { return; }
    var tpl = list.dataset.removeTemplate || "{label}";
    var chips = [];

    var topic = $("filter-topic");
    if (topic && topic.value) {
      chips.push({ field: "topic", label: topic.options[topic.selectedIndex].textContent.trim() });
    }
    var source = $("filter-source");
    if (source && source.value) {
      chips.push({ field: "source", label: source.options[source.selectedIndex].textContent.trim() });
    }
    var checked = document.querySelector('input[name="rentang"]:checked');
    if (checked && checked.value) {
      if (checked.value === "custom") {
        var from = $("filter-from") ? $("filter-from").value : "";
        var to = $("filter-to") ? $("filter-to").value : "";
        if (from || to) {
          chips.push({ field: "rentang", label: (from && to) ? (from + " – " + to) : (from || to) });
        }
      } else {
        var span = checked.nextElementSibling;
        chips.push({ field: "rentang", label: span ? span.textContent.trim() : checked.value });
      }
    }

    list.innerHTML = "";
    chips.forEach(function (c) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.removeFilter = c.field;
      btn.setAttribute("aria-label", tpl.replace("{label}", c.label));
      btn.textContent = c.label + " ";
      appendIcon(btn, "icon-close");
      li.appendChild(btn);
      list.appendChild(li);
    });
  }

  function copyAnswer(btn) {
    var card = btn.closest(".answer-card");
    if (!card) { return; }
    var body = card.querySelector(".answer-body");
    if (!body) { return; }
    var text = body.innerText.trim();
    if (!text || !navigator.clipboard) { return; }
    navigator.clipboard.writeText(text).then(function () {
      var orig = btn.dataset.copyLabel || btn.textContent;
      btn.textContent = btn.dataset.copiedLabel || orig;
      window.setTimeout(function () { btn.textContent = orig; }, 1800);
    }).catch(function () { /* clipboard denied */ });
  }

  // ── Pinned quick-entities (localStorage, SYS-315) ──────────────────────────
  function loadPins() {
    try {
      var raw = localStorage.getItem(PINNED_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(parsed)) { return []; }
      return parsed.filter(function (p) { return p && p.id && p.name; }).slice(0, MAX_PINS);
    } catch (e) {
      return [];
    }
  }

  function savePins(pins) {
    try { localStorage.setItem(PINNED_KEY, JSON.stringify(pins.slice(0, MAX_PINS))); } catch (e) { /* storage unavailable */ }
  }

  function isPinned(entityId) {
    var key = String(entityId);
    return loadPins().some(function (p) { return String(p.id) === key; });
  }

  function syncInspectorPinButton() {
    document.querySelectorAll("[data-pin-entity]").forEach(function (btn) {
      var pinned = isPinned(btn.dataset.entityId);
      btn.setAttribute("aria-pressed", pinned ? "true" : "false");
      btn.classList.toggle("is-pinned", pinned);
      btn.textContent = pinned ? (btn.dataset.unpinLabel || "") : (btn.dataset.pinLabel || "");
    });
  }

  function buildPinItem(pin, prefix, unpinLabel, itemClass, linkClass, closeOmniOnClick) {
    var item = document.createElement("div");
    item.className = itemClass;
    item.setAttribute("role", "listitem");
    var link = document.createElement("a");
    link.className = linkClass;
    link.href = prefix + encodeURIComponent(pin.id);
    link.setAttribute("hx-get", prefix + encodeURIComponent(pin.id) + "/inspector");
    link.setAttribute("hx-target", "#context-inspector");
    link.setAttribute("hx-swap", "innerHTML");
    if (closeOmniOnClick) {
      link.setAttribute("data-omni-close-on-click", "");
    }
    var nameSpan = document.createElement("span");
    nameSpan.className = "rail-pinned-name";
    nameSpan.textContent = pin.name;
    link.appendChild(nameSpan);
    if (pin.ticker) {
      var tick = document.createElement("span");
      tick.className = "rail-pinned-ticker";
      tick.textContent = pin.ticker;
      link.appendChild(tick);
    }
    var rm = document.createElement("button");
    rm.type = "button";
    rm.className = "rail-unpin-btn";
    rm.dataset.unpinId = String(pin.id);
    rm.setAttribute("aria-label", unpinLabel);
    appendIcon(rm, "icon-close");
    item.appendChild(link);
    item.appendChild(rm);
    if (window.htmx && typeof window.htmx.process === "function") {
      window.htmx.process(item);
    }
    return item;
  }

  function renderPinnedEntities() {
    var pins = loadPins();

    var list = $("pinned-entities");
    if (list) {
      var prefix = list.dataset.inspectorPrefix || "";
      var unpinLabel = list.dataset.unpinLabel || "";
      list.innerHTML = "";
      if (!pins.length) {
        var emptyEl = document.createElement("p");
        emptyEl.className = "rail-pinned-empty";
        emptyEl.textContent = list.dataset.emptyLabel || "";
        list.appendChild(emptyEl);
      } else {
        pins.forEach(function (pin) {
          list.appendChild(buildPinItem(pin, prefix, unpinLabel, "rail-pinned-item", "rail-pinned-link", false));
        });
      }
    }

    document.querySelectorAll("[data-pinned-mirror]").forEach(function (mirror) {
      var prefix = mirror.dataset.inspectorPrefix || "";
      var unpinLabel = mirror.dataset.unpinLabel || "";
      mirror.innerHTML = "";
      mirror.hidden = !pins.length;
      if (!pins.length) { return; }
      var strip = document.createElement("div");
      strip.className = "mobile-pinned-strip";
      strip.setAttribute("role", "list");
      pins.forEach(function (pin) {
        strip.appendChild(buildPinItem(pin, prefix, unpinLabel, "mobile-pinned-chip", "mobile-pinned-link", false));
      });
      mirror.appendChild(strip);
    });

    document.querySelectorAll("[data-omni-pinned]").forEach(function (box) {
      var wrap = box.closest("[data-omni-pinned-wrap]");
      var prefix = box.dataset.inspectorPrefix || "";
      var unpinLabel = box.dataset.unpinLabel || "";
      box.innerHTML = "";
      if (wrap) { wrap.hidden = !pins.length; }
      if (!pins.length) { return; }
      pins.forEach(function (pin) {
        box.appendChild(buildPinItem(pin, prefix, unpinLabel, "rail-pinned-item", "rail-pinned-link", true));
      });
    });
  }

  function togglePin(btn) {
    var id = String(btn.dataset.entityId || "");
    if (!id) { return; }
    var pins = loadPins();
    var idx = pins.findIndex(function (p) { return String(p.id) === id; });
    if (idx >= 0) {
      pins.splice(idx, 1);
    } else {
      pins.unshift({ id: id, name: btn.dataset.entityName || id, ticker: btn.dataset.entityTicker || "" });
    }
    savePins(pins);
    renderPinnedEntities();
    syncInspectorPinButton();
  }

  function removePin(entityId) {
    var key = String(entityId);
    var pins = loadPins().filter(function (p) { return String(p.id) !== key; });
    savePins(pins);
    renderPinnedEntities();
    syncInspectorPinButton();
  }

  // ── Overlay scroll lock & focus restore (SYS-317) ──────────────────────────
  var inspectorTrigger = null;
  var omniTrigger = null;
  var omniEmptyHtml = (function () {
    var box = $("omni-results");
    return box ? box.innerHTML : "";
  })();

  function syncOverlayLock() {
    var modal = $("omni-modal");
    var pane = $("context-inspector");
    var omniOpen = Boolean(modal && !modal.hidden);
    var mobileSheetOpen = Boolean(
      pane && !pane.hidden && window.matchMedia && window.matchMedia("(max-width: 1023px)").matches
    );
    document.body.classList.toggle("is-overlay-open", omniOpen || mobileSheetOpen);
  }

  function restoreFocus(el) {
    if (el && el.isConnected && typeof el.focus === "function") {
      try { el.focus({ preventScroll: true }); } catch (e) { /* element unfocusable */ }
    }
  }

  // ── Context Inspector open/close (SYS-315) ─────────────────────────────────
  function openInspector() {
    var pane = $("context-inspector");
    var wb = $("workbench");
    var backdrop = $("inspector-backdrop");
    if (!pane) { return; }
    if (pane.hidden && document.activeElement && !pane.contains(document.activeElement)) {
      inspectorTrigger = document.activeElement;
    }
    pane.hidden = false;
    pane.scrollTop = 0;
    if (backdrop) { backdrop.hidden = false; }
    if (wb) { wb.classList.add("is-inspector-open"); }
    syncInspectorPinButton();
    syncOverlayLock();
  }

  function closeInspector() {
    var pane = $("context-inspector");
    var wb = $("workbench");
    var backdrop = $("inspector-backdrop");
    if (pane) { pane.hidden = true; }
    if (backdrop) { backdrop.hidden = true; }
    if (wb) { wb.classList.remove("is-inspector-open"); }
    syncOverlayLock();
    var trigger = inspectorTrigger;
    inspectorTrigger = null;
    restoreFocus(trigger);
  }

  // ── Omni-search modal (Cmd+K / Ctrl+K / /, SYS-315) ────────────────────────
  function openOmni() {
    var modal = $("omni-modal");
    if (!modal) { return; }
    if (modal.hidden && document.activeElement && !modal.contains(document.activeElement)) {
      omniTrigger = document.activeElement;
    }
    modal.hidden = false;
    syncOverlayLock();
    var input = $("omni-input");
    var results = $("omni-results");
    if (input && !input.value.trim() && results && omniEmptyHtml && !results.querySelector("[data-omni-quick-hub]")) {
      results.innerHTML = omniEmptyHtml;
    }
    renderPinnedEntities();
    if (input) {
      input.focus();
      input.select();
    }
  }

  function closeOmni() {
    var modal = $("omni-modal");
    if (modal) { modal.hidden = true; }
    syncOverlayLock();
    var trigger = omniTrigger;
    omniTrigger = null;
    restoreFocus(trigger);
  }

  // ── Citation hover highlighting (a.cite -> #src-{turn_id}-{n}, SYS-315) ────
  function setCiteHover(cite, active) {
    if (!cite) { return; }
    var href = cite.getAttribute("href") || "";
    if (href.charAt(0) !== "#") { return; }
    var card = document.getElementById(href.slice(1));
    cite.classList.toggle("is-cite-active", active);
    if (card) {
      card.classList.toggle("is-cite-hover", active);
    }
  }

  document.addEventListener("mouseover", function (event) {
    var cite = event.target.closest && event.target.closest("a.cite");
    if (cite) { setCiteHover(cite, true); }
  });
  document.addEventListener("mouseout", function (event) {
    var cite = event.target.closest && event.target.closest("a.cite");
    if (cite) { setCiteHover(cite, false); }
  });
  document.addEventListener("focusin", function (event) {
    var cite = event.target.closest && event.target.closest("a.cite");
    if (cite) { setCiteHover(cite, true); }
  });
  document.addEventListener("focusout", function (event) {
    var cite = event.target.closest && event.target.closest("a.cite");
    if (cite) { setCiteHover(cite, false); }
  });

  // Initialise theme button pressed state & pinned entities on load
  var toggle = document.querySelector("[data-theme-toggle]");
  if (toggle) {
    toggle.setAttribute("aria-pressed", currentTheme() === "dark" ? "true" : "false");
  }
  renderPinnedEntities();
  syncInspectorPinButton();

  // SYS-282 / SYS-317: hovering, focusing, or tapping a 26-week bar shows its data-readout.
  var weeksReadout = $("weeks-readout");
  var weeksBars = $("weeks-bars");
  if (weeksReadout && weeksBars) {
    var peakReadout = weeksReadout.textContent;
    var showWeek = function (event) {
      var bar = event.target.closest("li[data-readout]");
      if (bar) { weeksReadout.textContent = bar.dataset.readout; }
    };
    var restorePeak = function () { weeksReadout.textContent = peakReadout; };
    weeksBars.addEventListener("mouseover", showWeek);
    weeksBars.addEventListener("focusin", showWeek);
    weeksBars.addEventListener("click", showWeek);
    weeksBars.addEventListener("mouseleave", restorePeak);
    weeksBars.addEventListener("focusout", restorePeak);
  }

  // Live filter chips as reader adjusts inline controls
  var searchForm = $("search-form");
  if (searchForm) {
    searchForm.addEventListener("change", function (event) {
      if (event.target.matches("#filter-topic, #filter-source, [name='rentang'], #filter-from, #filter-to")) {
        renderLiveFilterChips();
      }
    });
  }

  document.addEventListener("click", function (event) {
    // Theme toggle
    var themeBtn = event.target.closest("[data-theme-toggle]");
    if (themeBtn) {
      applyTheme(currentTheme() === "dark" ? "light" : "dark");
      return;
    }

    // Language toggle (SYS-344): rebuild ?lang= from the live location (it follows hx-push-url),
    // and drop htmx's history snapshot so Back never flashes the other language.
    var langBtn = event.target.closest("[data-lang-toggle]");
    if (langBtn) {
      event.preventDefault();
      var target = new URL(window.location.href);
      target.searchParams.set("lang", langBtn.getAttribute("data-lang-next") || "id");
      try { localStorage.removeItem("htmx-history-cache"); } catch (e) { /* storage unavailable */ }
      window.location.assign(target.pathname + target.search + target.hash);
      return;
    }

    // SYS-375: phones fold the filters; style.css shows them while the button says expanded.
    var filterBtn = event.target.closest("[data-filter-toggle]");
    if (filterBtn) {
      filterBtn.setAttribute("aria-expanded", filterBtn.getAttribute("aria-expanded") === "true" ? "false" : "true");
      return;
    }

    // Omni modal triggers & backdrop
    if (event.target.closest("[data-omni-open]")) {
      openOmni();
      return;
    }
    if (event.target.closest("[data-omni-close]")) {
      closeOmni();
      return;
    }
    if (event.target.closest("[data-omni-close-on-click]")) {
      closeOmni();
      return;
    }

    // Inspector close & backdrop
    if (event.target.closest("[data-inspector-close]") || event.target.id === "inspector-backdrop") {
      closeInspector();
      return;
    }

    // Smooth citation jump + pulse highlight on source card
    var cite = event.target.closest("a.cite");
    if (cite) {
      var href = cite.getAttribute("href") || "";
      if (href.charAt(0) === "#") {
        var card = document.getElementById(href.slice(1));
        if (card) {
          event.preventDefault();
          card.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
          card.classList.remove("is-highlighted");
          void card.offsetWidth;
          card.classList.add("is-highlighted");
          window.setTimeout(function () { card.classList.remove("is-highlighted"); }, 1800);
        }
      }
      return;
    }

    var target = event.target.closest("button");
    if (!target) { return; }

    if (target.hasAttribute("data-quick-topic")) {
      var topic = target.dataset.quickTopic || "";
      var group = target.closest("#quick-hits-filters");
      if (group) {
        group.querySelectorAll("[data-quick-topic]").forEach(function (btn) {
          var active = btn === target;
          btn.classList.toggle("is-active", active);
          btn.setAttribute("aria-pressed", active ? "true" : "false");
        });
      }
      var section = $("sekilas-lainnya");
      if (section) {
        section.querySelectorAll(".edisi-quick-item").forEach(function (item) {
          item.hidden = Boolean(topic && item.dataset.topic !== topic);
        });
      }
      return;
    }
    if (target.hasAttribute("data-pin-entity")) {
      togglePin(target);
      return;
    }
    if (target.dataset.unpinId) {
      removePin(target.dataset.unpinId);
      return;
    }
    if (target.hasAttribute("data-copy-answer")) {
      copyAnswer(target);
      return;
    }
    if (target.classList.contains("example")) {
      ask(target.dataset.question);
      return;
    }
    if (target.hasAttribute("data-clear-filters")) {
      ["topic", "source", "rentang"].forEach(resetFilter);
      renderLiveFilterChips();
      ask(target.dataset.question);
      return;
    }
    if (target.dataset.removeFilter) {
      resetFilter(target.dataset.removeFilter);
      renderLiveFilterChips();
      if ($("query-input")) { $("query-input").focus(); }
      return;
    }
    if (target.id === "new-question") {
      $("thread").innerHTML = "";
      var followup = $("followup");
      if (followup) {
        var empty = document.createElement("div");
        empty.id = "followup";
        followup.replaceWith(empty);
      }
      if ($("active-filters")) { $("active-filters").innerHTML = ""; }
      ["topic", "source", "rentang"].forEach(resetFilter);
      var input = $("query-input");
      if (input) {
        input.value = "";
        input.focus();
      }
    }
  });

  // Keyboard shortcuts: Cmd/Ctrl+K or "/" opens omni modal; Enter/Space activates SVG nodes; "Escape" closes modal/inspector or blurs
  document.addEventListener("keydown", function (event) {
    var tag = (event.target && event.target.tagName) || "";
    var typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (event.target && event.target.isContentEditable);

    if ((event.key === "Enter" || event.key === " ") && !typing && event.target && event.target.closest) {
      var svgBtn = event.target.closest('[role="button"][hx-get]');
      if (svgBtn) {
        event.preventDefault();
        inspectorTrigger = svgBtn;
        if (window.htmx && typeof window.htmx.trigger === "function") {
          window.htmx.trigger(svgBtn, "click");
        } else if (typeof svgBtn.click === "function") {
          svgBtn.click();
        }
        return;
      }
    }

    if ((event.metaKey || event.ctrlKey) && event.key && event.key.toLowerCase() === "k") {
      event.preventDefault();
      var modal = $("omni-modal");
      if (modal && !modal.hidden) { closeOmni(); } else { openOmni(); }
      return;
    }

    if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      if ($("omni-modal")) {
        openOmni();
      } else {
        var input = $("query-input") || $("entity-q");
        if (input) {
          input.focus();
          input.select();
        }
      }
      return;
    }

    if (event.key === "Escape") {
      var omni = $("omni-modal");
      if (omni && !omni.hidden) {
        event.preventDefault();
        closeOmni();
        return;
      }
      var insp = $("context-inspector");
      if (insp && !insp.hidden) {
        event.preventDefault();
        closeInspector();
        return;
      }
      if (typing && event.target && typeof event.target.blur === "function") {
        event.target.blur();
      }
    }
  });

  // After HTMX swaps: focus new turn or open context inspector
  document.addEventListener("htmx:afterSwap", function (event) {
    if (!event.detail || !event.detail.target) { return; }
    if (event.detail.target.id === "omni-results") {
      var omniInput = $("omni-input");
      if (omniInput && !omniInput.value.trim() && omniEmptyHtml) {
        event.detail.target.innerHTML = omniEmptyHtml;
        renderPinnedEntities();
      }
      return;
    }
    if (event.detail.target.id === "context-inspector") {
      openInspector();
      var heading = $("inspector-entity-name") || event.detail.target.querySelector("[data-inspector-heading]");
      if (heading) { heading.focus({ preventScroll: true }); }
      return;
    }
    if (event.detail.target.id !== "thread") { return; }
    var headings = event.detail.target.querySelectorAll(".turn-q");
    var last = headings[headings.length - 1];
    if (last) {
      last.focus({ preventScroll: true });
      last.scrollIntoView({ block: "start", behavior: reducedMotion() ? "auto" : "smooth" });
    }
  });
  /* SYS-347: the mobile "More" overflow menu: aria-expanded mirrors <details>; outside tap or Escape closes it. */
  (function () {
    var det = document.querySelector("[data-mobile-more]");
    if (!det) { return; }
    var sum = det.querySelector("summary");
    det.addEventListener("toggle", function () {
      sum.setAttribute("aria-expanded", det.open ? "true" : "false");
    });
    document.addEventListener("click", function (e) {
      if (det.open && !det.contains(e.target)) { det.open = false; }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && det.open) { det.open = false; sum.focus(); }
    });
  })();
})();
