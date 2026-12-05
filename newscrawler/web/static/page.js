// Tanya Berita & Entitas (SYS-101 / SYS-244): client interactions htmx does not cover.
// Zero hardcoded reader text lives here; every label comes from server-rendered DOM attributes
// populated by core/web_copy.py.
(function () {
  "use strict";

  var THEME_KEY = "na-theme";
  var reducedMotion = function () {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  };

  function $(id) { return document.getElementById(id); }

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
      var x = document.createElement("span");
      x.setAttribute("aria-hidden", "true");
      x.textContent = "×";
      btn.appendChild(x);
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

  // Initialise theme button pressed state on load
  var toggle = document.querySelector("[data-theme-toggle]");
  if (toggle) {
    toggle.setAttribute("aria-pressed", currentTheme() === "dark" ? "true" : "false");
  }

  // SYS-282: hovering or focusing a 26-week bar shows its data-readout; leaving the chart restores the peak.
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

  // Keyboard shortcuts: "/" focuses search input; "Escape" blurs active input
  document.addEventListener("keydown", function (event) {
    var tag = (event.target && event.target.tagName) || "";
    var typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (event.target && event.target.isContentEditable);
    if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
      var input = $("query-input") || $("entity-q");
      if (input) {
        event.preventDefault();
        input.focus();
        input.select();
      }
    } else if (event.key === "Escape" && typing) {
      event.target.blur();
    }
  });

  // After a turn is added, move focus to its question so the reader (and a screen reader)
  // lands on the new answer.
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.detail.target.id !== "thread") { return; }
    var headings = event.detail.target.querySelectorAll(".turn-q");
    var last = headings[headings.length - 1];
    if (last) {
      last.focus({ preventScroll: true });
      last.scrollIntoView({ block: "start", behavior: reducedMotion() ? "auto" : "smooth" });
    }
  });
})();
