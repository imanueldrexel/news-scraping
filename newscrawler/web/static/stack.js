// SYS-376: stack the lead stories of a daily edition while scrolling. No library; without it they are a normal list.
(function () {
  var deck = document.querySelector("[data-stack]");
  if (!deck || !window.IntersectionObserver || !window.ResizeObserver) { return; }
  var ok = window.matchMedia("(prefers-reduced-motion: no-preference) and (min-height: 600px)");
  var cards = Array.prototype.filter.call(deck.children, function (el) { return el.matches(".edisi-story-card"); });
  var VEIL = 0.12, SHRINK = 0.05;       // VEIL: check_web_ux.py stack keeps text at 4.5:1 under it, light and dark
  var box = [], done = [], top = 0, bottom = 0, seen = "", near = false, queued = false, released = false;
  var opening = null;                  // SYS-379/401: the arc summary just tapped, and where it was on screen

  function clear() {
    deck.classList.remove("is-stack");
    done = [];
    cards.forEach(function (c) { c.style.transform = ""; c.style.removeProperty("--veil"); });
  }
  // Everything a re-measure depends on; transforms and stacking do not change any of it.
  function state() {
    return [window.innerWidth, window.innerHeight, ok.matches, released, deck.getBoundingClientRect().top + window.scrollY]
      .concat(cards.map(function (c) { return c.offsetHeight; })).join();
  }
  function measure() {                 // positions are read here, never while scrolling
    var held = opening, off = 0;
    opening = null;
    seen = state();
    clear();
    if (released || !ok.matches || cards.length < 2) { return; }
    var jump = document.getElementById("edisi-jump-bar"), nav = document.querySelector(".mobile-nav");
    top = (jump ? parseFloat(window.getComputedStyle(jump).top) + jump.offsetHeight : 0) + 4;
    bottom = (nav && nav.offsetHeight) || 16;
    box = cards.map(function (c) { var r = c.getBoundingClientRect(); return { y: r.top + window.scrollY, h: r.height }; });
    if (held) { off = held.el.getBoundingClientRect().top + window.scrollY - box[held.i].y; }
    box.forEach(function (b, i) {
      // SYS-401: a shorter card would pin lower and carry the summary with it, so a closed one keeps its place,
      // and so does one that is reopened while it still holds that place (#814).
      var pinH = held && held.keep && i === held.i ? Math.max(b.h, window.innerHeight - bottom - held.top + off) : b.h;
      b.pinH = pinH;
      b.pin = Math.min(top, window.innerHeight - bottom - pinH);
    });
    cards.forEach(function (c, i) { c.style.setProperty("--card-h", box[i].pinH + "px"); });
    deck.style.setProperty("--stack-top", top + "px");
    deck.style.setProperty("--stack-bottom", bottom + "px");
    deck.classList.add("is-stack");
    // A taller card pins higher, so scroll back to where its place in the list leaves the summary where it was.
    if (held) { window.scrollTo({ top: box[held.i].y + off - held.top, behavior: "instant" }); settle(held); }
    ask();
  }
  // SYS-400: at the deck's end a card is neither at its place in the list nor pinned; close the gap left over.
  function settle(held) {
    for (var n = 0; n < 3; n++) {
      paint();                         // the scale of a covered card moves the summary too
      var y = box[held.i].y - window.scrollY, at = cards[held.i].getBoundingClientRect().top;
      var pin = box[held.i].pin;
      var gap = held.el.getBoundingClientRect().top - held.top;
      if (at <= y + 1 || at >= pin - 1 || Math.abs(gap) <= 1) { return; }
      window.scrollBy({ top: gap, behavior: "instant" });
    }
  }
  function remeasure() { if (state() !== seen) { measure(); } }
  function paint() {                   // only transform and opacity (--veil) change here
    queued = false;
    if (!deck.classList.contains("is-stack")) { return; }
    var y = window.scrollY;            // read once, before any write
    for (var i = 0; i < cards.length - 1; i++) {
      var pin = box[i].pin;
      var room = Math.min(box[i].h, window.innerHeight - top - bottom);
      var p = Math.max(0, Math.min(1, (pin + box[i].h - (box[i + 1].y - y)) / room));
      if (p === done[i]) { continue; }
      done[i] = p;
      cards[i].style.transform = p ? "scale(" + (1 - SHRINK * p).toFixed(4) + ")" : "";
      cards[i].style.setProperty("--veil", (VEIL * p).toFixed(3));
    }
  }
  function ask() { if (near && !queued) { queued = true; window.requestAnimationFrame(paint); } }
  // SYS-378: the browser scrolls a sticky card by where it is stuck, so a #story-N move goes to its place in the list.
  function land() {
    var i = cards.map(function (c) { return "#" + c.id; }).indexOf(window.location.hash);
    if (i < 0 || !deck.classList.contains("is-stack")) { return; }
    window.scrollTo({ top: box[i].y - top, behavior: "instant" });
  }

  new IntersectionObserver(function (entries) { near = entries[entries.length - 1].isIntersecting; ask(); }).observe(deck);
  var resized = new ResizeObserver(remeasure);      // arc drawer, rotation, font swap above the deck
  cards.concat(deck.parentNode).forEach(function (el) { resized.observe(el); });
  window.addEventListener("scroll", ask, { passive: true });
  window.addEventListener("resize", remeasure);
  ok.addEventListener("change", remeasure);
  deck.addEventListener("focusin", function (e) {   // keyboard reader: a normal list for the rest of this visit
    if (!e.target.matches(":focus-visible")) { return; }
    released = true;
    clear();
    e.target.scrollIntoView({ block: "center", behavior: "instant" });
  });
  deck.addEventListener("click", function (e) {   // before the drawer opens or closes
    var summary = e.target.closest("summary");
    if (!summary || !deck.classList.contains("is-stack")) { return; }
    var i = cards.indexOf(summary.closest(".edisi-story-card"));
    if (i < 0) { return; }
    opening = { el: summary, i: i, keep: summary.parentElement.open || box[i].pinH > box[i].h,
                top: summary.getBoundingClientRect().top };
  });
  window.addEventListener("hashchange", land);
  document.addEventListener("click", function (e) {   // SYS-402: a link to the current #story-N fires no hashchange
    var a = e.target.closest("a[href]");
    if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && a.href === window.location.href) { window.requestAnimationFrame(land); }
  });
  window.addEventListener("load", function () {   // a reload or Back keeps the reader's own position
    var visit = window.performance.getEntriesByType("navigation")[0];
    if (!visit || visit.type === "navigate") { window.requestAnimationFrame(land); }
  });
  measure();
})();
