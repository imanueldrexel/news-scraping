/* SYS-346 (#719, ADR-055): /jaringan, the Canvas 2D explorer of the general entity network.
   Zero-build and dependency-free: it reads /api/jaringan/{slice,path,expand,entities} and draws one <canvas>.
   Colours come from CSS tokens through a 1x1 offscreen canvas (so oklch and dark mode resolve) and are probed
   again when the theme changes. Entity names and headlines are news: they get lang="id" and are never translated. */
(function () {
  "use strict";
  var root = document.getElementById("jaringan");
  var canvas = document.getElementById("jaringan-canvas");
  if (!root || !canvas) { return; }

  var wrap = document.getElementById("jaringan-wrap");
  var ctx = canvas.getContext("2d");
  var T = {};
  try { T = JSON.parse(document.getElementById("jaringan-copy").textContent); } catch (e) { T = {}; }
  var $ = function (id) { return document.getElementById(id); };
  // SYS-360: the controls never submit (a handler here, not an inline attribute, so the policy can name this host only).
  if ($("jaringan-controls")) { $("jaringan-controls").addEventListener("submit", function (e) { e.preventDefault(); }); }
  var fmt = function (s, o) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return k in o ? o[k] : m; }); };

  // SYS-356 (#730): on the 3D page `data-view` is set; this script then draws only what the page hands it
  // (window.Jaringan2D.show) and reports the reader's choices as `jaringan:*` events on #jaringan.
  var VIEW = !!root.dataset.view;
  function external(a) {   // SYS-385: the publisher link leaves the site
    var tpl = document.getElementById("icon-external");
    if (tpl && tpl.content) { a.appendChild(tpl.content.firstElementChild.cloneNode(true)); }
  }
  function emit(name, detail) { root.dispatchEvent(new CustomEvent("jaringan:" + name, { detail: detail })); }

  var S = {
    window: root.dataset.window || "12m", types: { P: true, O: true, L: true }, cluster: "",
    nodes: new Map(), edges: [], clusters: [], legend: null,
    a: null, z: null, path: [], pathNodes: [], selected: null, hover: null, fonts: false,
    v: { x: 0, y: 0, k: 1 }, w: 0, h: 0, dpr: 1, fitted: false, colors: {}, seq: 0
  };

  // ── colours: CSS token -> rgba through a 1x1 canvas ────────────────────────────────────────────────────────
  var probeCtx = (function () {
    var c = document.createElement("canvas");
    c.width = 1; c.height = 1;
    return c.getContext("2d", { willReadFrequently: true });
  })();
  function probe(name, fallback) {
    var raw = getComputedStyle(canvas).getPropertyValue(name).trim();
    if (!raw || !probeCtx) { return fallback; }
    probeCtx.clearRect(0, 0, 1, 1);
    probeCtx.fillStyle = "rgba(0,0,0,0)";
    probeCtx.fillStyle = raw;
    probeCtx.fillRect(0, 0, 1, 1);
    var d = probeCtx.getImageData(0, 0, 1, 1).data;
    return d[3] === 0 ? fallback : "rgba(" + d[0] + "," + d[1] + "," + d[2] + "," + (d[3] / 255).toFixed(3) + ")";
  }
  function paintColors() {
    S.colors = {
      P: probe("--jar-p", "rgb(26,86,153)"), O: probe("--jar-o", "rgb(217,119,54)"), L: probe("--jar-l", "rgb(21,115,71)"),
      edge: probe("--jar-edge", "rgb(92,114,136)"), ink: probe("--jar-ink", "rgb(22,42,61)"),
      bg: probe("--jar-bg", "rgb(255,255,255)"), hull: probe("--jar-hull", "rgb(235,244,251)"),
      path: probe("--jar-path", "rgb(180,35,24)"), mega: probe("--jar-mega", "rgb(71,85,105)")
    };
  }
  function rgba(c, a) { return c.replace(/rgba?\(([^)]+)\)/, function (m, p) { var q = p.split(",").slice(0, 3); return "rgba(" + q.join(",") + "," + a + ")"; }); }
  function kindOf(n) { return n.type === "PERSON" ? "P" : n.type === "ORGANIZATION" ? "O" : "L"; }

  // ── data ───────────────────────────────────────────────────────────────────────────────────────────────────
  function getJSON(url) {
    return fetch(url, { headers: { "Accept": "application/json" }, credentials: "same-origin" }).then(function (r) {
      return r.json().then(function (j) { if (!r.ok) { throw new Error(j && j.error || r.status); } return j; });
    });
  }
  function say(text, bad) {
    var s = $("jaringan-status");
    s.textContent = text || "";
    s.classList.toggle("is-error", !!bad);
  }
  function tag(el, news) { if (news) { el.lang = "id"; } return el; }
  function absorb(data) {
    (data.nodes || []).forEach(function (n) { if (!S.nodes.has(n.id)) { S.nodes.set(n.id, n); } });
    (data.edges || []).forEach(function (e) { S.edges.push(e); });
  }
  function typesParam() { return ["P", "O", "L"].filter(function (k) { return S.types[k]; }).join(","); }

  function loadSlice() {
    var mine = ++S.seq;
    say(T.loading);
    var url = "/api/jaringan/slice?w=" + encodeURIComponent(S.window) + "&types=" + encodeURIComponent(typesParam() || "P,O,L") +
      (S.cluster !== "" ? "&cluster=" + encodeURIComponent(S.cluster) : "");
    return getJSON(url).then(function (d) {
      if (mine !== S.seq) { return; }
      S.nodes = new Map(); S.edges = []; S.clusters = d.clusters || []; S.legend = d.legend;
      absorb(d);
      S.pathNodes = []; S.path = [];
      fillClusters();
      fillLegend(d.legend);
      say(d.available === false ? (d.message || T.unavailable) : d.stats_text, d.available === false);
      S.fitted = false; fit(); draw();
      if (S.a && S.z && !S.autoRun) { S.autoRun = true; findPath(); }
    }).catch(function () { if (mine === S.seq) { say(T.error, true); draw(); } });
  }
  function fillClusters() {
    var sel = $("jaringan-cluster");
    if (sel.dataset.window === S.window && sel.options.length > 1) { return; }
    var keep = S.cluster;
    sel.textContent = "";
    var all = document.createElement("option"); all.value = ""; all.textContent = T.clusterAll; sel.appendChild(all);
    S.clusters.forEach(function (c) {
      var o = document.createElement("option");
      o.value = String(c.id);
      o.textContent = fmt(T.clusterItem, { n: c.id + 1, size: c.size });
      sel.appendChild(o);
    });
    sel.dataset.window = S.window;
    sel.value = keep;
  }
  function fillLegend(legend) {
    var ul = $("jaringan-legend"); ul.textContent = "";
    if (!legend) { return; }
    ["P", "O", "L"].forEach(function (k) {
      var li = document.createElement("li"), sw = document.createElement("span");
      sw.className = "jaringan-sw jaringan-sw-" + k.toLowerCase();
      li.appendChild(sw); li.appendChild(document.createTextNode(legend[k])); ul.appendChild(li);
    });
  }

  // ── view ───────────────────────────────────────────────────────────────────────────────────────────────────
  function fit(ids) {
    if (!S.w || !S.h) { return; }
    var xs = [], ys = [];
    S.nodes.forEach(function (n) { if (!ids || ids.indexOf(n.id) >= 0) { xs.push(n.x); ys.push(n.y); } });
    if (!xs.length) { S.v = { x: 0, y: 0, k: 1 }; return; }
    var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
    var k = Math.min((S.w - 160) / Math.max(x1 - x0, 1), (S.h - 120) / Math.max(y1 - y0, 1), 400);
    S.v = { k: k, x: S.w / 2 - k * (x0 + x1) / 2, y: S.h / 2 - k * (y0 + y1) / 2 };
    S.fitted = true;
  }
  function sx(n) { return n.x * S.v.k + S.v.x; }
  function sy(n) { return n.y * S.v.k + S.v.y; }
  function radius(n) { return Math.max(2.2, Math.min(14, 2 + 1.5 * Math.log2(1 + n.degree) * Math.sqrt(Math.max(S.v.k, 1) / 8))); }
  function zoomAt(f, px, py) {
    var k = Math.max(0.2, Math.min(400, S.v.k * f)), r = k / S.v.k;
    S.v = { k: k, x: px - (px - S.v.x) * r, y: py - (py - S.v.y) * r };
    draw();
  }

  // ── drawing ────────────────────────────────────────────────────────────────────────────────────────────────
  var queued = false;
  function draw() {
    if (queued) { return; }
    queued = true;
    requestAnimationFrame(function () { queued = false; paint(); });
  }
  function paint() {
    if (!S.w || !S.h) { return; }                 // a 0-width canvas is never drawn; the observer redraws at its real width
    var c = S.colors, onPath = new Set(S.path);
    ctx.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
    ctx.clearRect(0, 0, S.w, S.h);
    var pathMode = S.path.length > 1;

    // cluster halos
    var groups = {};
    S.nodes.forEach(function (n) {
      if (n.mega || n.cluster < 0) { return; }
      var g = groups[n.cluster] || (groups[n.cluster] = { x: 0, y: 0, n: 0, pts: [] });
      g.x += n.x; g.y += n.y; g.n += 1; g.pts.push(n);
    });
    ctx.fillStyle = rgba(c.hull, pathMode ? 0.35 : 0.7);
    Object.keys(groups).forEach(function (id) {
      var g = groups[id]; if (g.n < 4) { return; }
      var cx = g.x / g.n, cy = g.y / g.n, r = 0;
      g.pts.forEach(function (p) { r = Math.max(r, Math.hypot(p.x - cx, p.y - cy)); });
      ctx.beginPath(); ctx.arc(cx * S.v.k + S.v.x, cy * S.v.k + S.v.y, r * S.v.k + 10, 0, 6.2832); ctx.fill();
    });

    // edges
    ctx.lineWidth = 1;
    S.edges.forEach(function (e) {
      var a = S.nodes.get(e.a), b = S.nodes.get(e.b);
      if (!a || !b) { return; }
      ctx.strokeStyle = rgba(c.edge, pathMode ? 0.12 : Math.min(0.55, 0.12 + (e.npmi || 0) * 0.5));
      ctx.beginPath(); ctx.moveTo(sx(a), sy(a)); ctx.lineTo(sx(b), sy(b)); ctx.stroke();
    });

    // the hidden path, glowing
    if (pathMode) {
      ctx.save();
      ctx.lineCap = "round"; ctx.lineJoin = "round";
      [[10, 0.18], [5, 0.35], [2.5, 1]].forEach(function (p) {
        ctx.lineWidth = p[0]; ctx.strokeStyle = rgba(c.path, p[1]); ctx.beginPath();
        S.path.forEach(function (id, i) {
          var n = S.nodes.get(id); if (!n) { return; }
          if (i === 0) { ctx.moveTo(sx(n), sy(n)); } else { ctx.lineTo(sx(n), sy(n)); }
        });
        ctx.stroke();
      });
      ctx.restore();
    }

    // nodes
    var order = Array.from(S.nodes.values()).sort(function (p, q) { return p.degree - q.degree; });
    order.forEach(function (n) {
      var r = radius(n), x = sx(n), y = sy(n);
      if (x < -20 || y < -20 || x > S.w + 20 || y > S.h + 20) { return; }
      var dim = pathMode && !onPath.has(n.id);
      ctx.globalAlpha = dim ? 0.25 : 1;
      ctx.fillStyle = c[kindOf(n)];
      ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill();
      if (n.mega) { ctx.lineWidth = 2; ctx.strokeStyle = c.mega; ctx.stroke(); }
      if (onPath.has(n.id) || n.id === S.selected || n.id === S.hover) {
        ctx.lineWidth = 2.5; ctx.strokeStyle = c.ink; ctx.beginPath(); ctx.arc(x, y, r + 3, 0, 6.2832); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    });

    // labels, culled by zoom and degree, never overlapping
    ctx.font = "12px " + (getComputedStyle(canvas).fontFamily || "sans-serif");
    ctx.textBaseline = "middle";
    var minDeg = Math.max(1, Math.round(60 / Math.max(S.v.k, 0.5) * 3));
    var taken = [], force = new Set(S.path.concat([S.a, S.z, S.selected, S.hover]));
    order.slice().reverse().forEach(function (n) {
      var must = force.has(n.id);
      if (!must && (n.degree < minDeg || (pathMode))) { return; }
      var x = sx(n), y = sy(n);
      if (x < 0 || y < 0 || x > S.w || y > S.h || !n.name) { return; }
      var label = n.name.length > 26 ? n.name.slice(0, 25) + "…" : n.name;
      var w = ctx.measureText(label).width, bx = x + radius(n) + 3, by = y - 7;
      var hit = taken.some(function (t) { return bx < t[0] + t[2] && bx + w > t[0] && by < t[1] + t[3] && by + 14 > t[1]; });
      if (hit && !must) { return; }
      taken.push([bx, by, w, 14]);
      ctx.lineWidth = 3; ctx.strokeStyle = rgba(c.bg, 0.9); ctx.strokeText(label, bx, y);
      ctx.fillStyle = c.ink; ctx.fillText(label, bx, y);
    });
  }

  // ── sizing: never draw at width 0 ──────────────────────────────────────────────────────────────────────────
  function resize() {
    var w = Math.floor(wrap.clientWidth);
    if (w <= 0) { return; }
    var h = Math.max(320, Math.min(640, Math.round(w * (w < 560 ? 1.0 : 0.62))));
    S.dpr = window.devicePixelRatio || 1; S.w = w; S.h = h;
    canvas.width = Math.round(w * S.dpr); canvas.height = Math.round(h * S.dpr);
    canvas.style.width = w + "px"; canvas.style.height = h + "px";
    if (!S.fitted) { fit(); }
    draw();
  }

  // ── pointer: pan, pinch, wheel, tap ────────────────────────────────────────────────────────────────────────
  var ptrs = new Map(), last = null, moved = 0, pinch = 0;
  function local(e) { var r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  function nearest(px, py) {
    var best = null, bd = 1e9;
    S.nodes.forEach(function (n) {
      var d = Math.hypot(sx(n) - px, sy(n) - py);
      if (d < Math.max(radius(n) + 6, 12) && d < bd) { best = n; bd = d; }
    });
    return best;
  }
  canvas.addEventListener("pointerdown", function (e) {
    canvas.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, local(e)); moved = 0;
    last = local(e); pinch = ptrs.size === 2 ? dist2() : 0;
  });
  function dist2() { var p = Array.from(ptrs.values()); return Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]); }
  canvas.addEventListener("pointermove", function (e) {
    var p = local(e);
    if (!ptrs.has(e.pointerId)) {
      var h = nearest(p[0], p[1]), id = h ? h.id : null;
      if (id !== S.hover) { S.hover = id; canvas.style.cursor = id ? "pointer" : ""; draw(); }
      return;
    }
    ptrs.set(e.pointerId, p);
    if (ptrs.size === 2) {
      var d = dist2(), arr = Array.from(ptrs.values());
      if (pinch) { zoomAt(d / pinch, (arr[0][0] + arr[1][0]) / 2, (arr[0][1] + arr[1][1]) / 2); }
      pinch = d; moved += 9; return;
    }
    moved += Math.abs(p[0] - last[0]) + Math.abs(p[1] - last[1]);
    S.v.x += p[0] - last[0]; S.v.y += p[1] - last[1]; last = p; draw();
  });
  function release(e, cancelled) {
    var was = ptrs.has(e.pointerId);
    ptrs.delete(e.pointerId); pinch = 0;
    if (was && !cancelled && ptrs.size === 0 && moved < 6) {
      var p = local(e), n = nearest(p[0], p[1]);
      if (n) { choose(n); }
    }
    if (ptrs.size === 1) { last = Array.from(ptrs.values())[0]; }
  }
  canvas.addEventListener("pointerup", function (e) { release(e, false); });
  canvas.addEventListener("pointercancel", function (e) { release(e, true); });
  canvas.addEventListener("wheel", function (e) {
    e.preventDefault();
    var p = local(e); zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, p[0], p[1]);
  }, { passive: false });
  canvas.addEventListener("keydown", function (e) {
    var k = e.key;
    if (k === "+" || k === "=") { zoomAt(1.25, S.w / 2, S.h / 2); } else if (k === "-") { zoomAt(0.8, S.w / 2, S.h / 2); }
    else if (k === "ArrowLeft") { S.v.x += 40; draw(); } else if (k === "ArrowRight") { S.v.x -= 40; draw(); }
    else if (k === "ArrowUp") { S.v.y += 40; draw(); } else if (k === "ArrowDown") { S.v.y -= 40; draw(); }
    else { return; }
    e.preventDefault();
  });
  document.querySelectorAll("[data-zoom]").forEach(function (b) {
    b.addEventListener("click", function () {
      var m = b.dataset.zoom;
      if (m === "fit") { fit(); draw(); } else { zoomAt(m === "in" ? 1.3 : 1 / 1.3, S.w / 2, S.h / 2); }
    });
  });

  // ── A / Z omnibox ──────────────────────────────────────────────────────────────────────────────────────────
  function setPick(side, ent, quiet) {
    S[side] = ent ? ent.id : null;
    var chip = $("jaringan-" + side + "-chip"), input = $("jaringan-" + side);
    chip.hidden = !ent; input.hidden = !!ent; input.value = "";
    if (ent) {
      var nm = chip.querySelector(".jaringan-chip-name"); nm.textContent = ent.name; tag(nm, true);
      if (!S.nodes.has(ent.id) && ent.type) { /* shown once a path reaches it */ }
    }
    closeList(side);
    if (quiet) { draw(); return; }
    if (VIEW) { emit("pick", { side: side, id: S[side], entity: ent || null }); return; }
    syncUrl(); draw();
  }
  function closeList(side) { var ul = $("jaringan-" + side + "-list"); ul.hidden = true; ul.textContent = ""; $("jaringan-" + side).setAttribute("aria-expanded", "false"); }
  function wirePick(side) {
    var input = $("jaringan-" + side), list = $("jaringan-" + side + "-list"), timer = 0, seq = 0, items = [], cur = -1;
    function show(rows) {
      items = rows; cur = -1; list.textContent = "";
      if (!rows.length) {
        var none = document.createElement("li"); none.className = "jaringan-suggest-none"; none.textContent = T.none; list.appendChild(none);
      }
      rows.forEach(function (r, i) {
        var li = document.createElement("li"); li.setAttribute("role", "option"); li.tabIndex = -1;
        var nm = document.createElement("span"); nm.textContent = r.name; tag(nm, true); li.appendChild(nm);
        var kind = document.createElement("small"); kind.textContent = (S.legend && S.legend[r.type === "PERSON" ? "P" : r.type === "ORGANIZATION" ? "O" : "L"]) || ""; li.appendChild(kind);
        li.addEventListener("pointerdown", function (e) { e.preventDefault(); setPick(side, r); });
        list.appendChild(li);
      });
      list.hidden = false; input.setAttribute("aria-expanded", "true");
    }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var q = input.value.trim();
      if (q.length < 2) { closeList(side); return; }
      timer = setTimeout(function () {
        var mine = ++seq;
        getJSON("/api/jaringan/entities?q=" + encodeURIComponent(q)).then(function (rows) { if (mine === seq) { show(rows); } })
          .catch(function () { closeList(side); });
      }, 180);
    });
    input.addEventListener("keydown", function (e) {
      var lis = list.querySelectorAll("[role=option]");
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!lis.length) { return; }
        cur = (cur + (e.key === "ArrowDown" ? 1 : -1) + lis.length) % lis.length;
        lis.forEach(function (li, i) { li.classList.toggle("is-active", i === cur); }); e.preventDefault();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (items[cur >= 0 ? cur : 0]) { setPick(side, items[cur >= 0 ? cur : 0]); } else if (S.a && S.z) { findPath(); }
      } else if (e.key === "Escape") { closeList(side); }
    });
    input.addEventListener("blur", function () { setTimeout(function () { closeList(side); }, 120); });
    document.querySelector("[data-pick-clear=" + side + "]").addEventListener("click", function () {
      setPick(side, null); if (!VIEW) { clearPath(); } input.focus();
    });
  }
  function choose(n) {
    if (VIEW) { emit("choose", { id: n.id }); return; }
    S.selected = n.id;
    if (!S.a) { setPick("a", n); } else if (!S.z && n.id !== S.a) { setPick("z", n); findPath(); }
    $("jaringan-expand").hidden = false;
    draw();
  }

  // ── path + proof drawer ────────────────────────────────────────────────────────────────────────────────────
  // One KSEI row as a sentence, "holder holds x% of issuer", whatever order the path walks the pair in.
  function ownershipLine(o, byId) {
    var p = document.createElement("p"), stake = Number(o.stake_pct).toFixed(2).replace(/\.?0+$/, "");
    if (document.documentElement.lang === "id") { stake = stake.replace(".", ","); }
    fmt(T.holds, { stake: stake }).split(/(\{holder\}|\{issuer\})/).forEach(function (part) {
      var end = part === "{holder}" ? byId[o.holder] : part === "{issuer}" ? byId[o.issuer] : null;
      if (!end) { p.appendChild(document.createTextNode(part)); return; }
      var s = document.createElement("span"); s.textContent = end.name; tag(s, true); p.appendChild(s);
    });
    var kind = { controller: T.kindController, affiliate: T.kindAffiliate, holder: T.kindHolder }[o.holder_kind] || o.holder_kind;
    var meta = document.createElement("small");
    meta.textContent = " \u00b7 " + fmt(T.kseiMeta, { kind: kind, date: o.as_of });
    p.appendChild(meta);
    return p;
  }
  function clearPath() {
    S.path = []; S.pathNodes = [];
    $("jaringan-hops").textContent = ""; $("jaringan-verdict").textContent = ""; $("jaringan-verdict").className = "jaringan-verdict";
    $("jaringan-empty").hidden = false; $("jaringan-expand").hidden = !S.selected; draw();
  }
  function findPath() {
    if (!S.a || !S.z) { return; }
    if (VIEW) { emit("find", { a: S.a, z: S.z }); return; }
    var mine = ++S.seq;
    getJSON("/api/jaringan/path?a=" + S.a + "&z=" + S.z + "&w=" + encodeURIComponent(S.window)).then(function (d) {
      if (mine !== S.seq) { return; }
      var verdict = $("jaringan-verdict"), hops = $("jaringan-hops");
      hops.textContent = "";
      $("jaringan-empty").hidden = true;
      verdict.textContent = d.message || "";
      verdict.className = "jaringan-verdict is-" + d.status;
      if (d.status === "no_clean_path") { S.path = []; $("jaringan-expand").hidden = false; draw(); return; }
      var byId = {};
      d.nodes.forEach(function (n) { byId[n.id] = n; if (!S.nodes.has(n.id)) { S.nodes.set(n.id, n); } });
      S.path = d.nodes.map(function (n) { return n.id; });
      fit(S.path);
      d.hops.forEach(function (h, i) {
        S.edges.push({ a: h.a, b: h.b, npmi: 0.5, n: h.shared });
        var li = document.createElement("li"), head = document.createElement("h3");
        head.appendChild(document.createTextNode(fmt(T.hop, { n: i + 1 }) + ": "));
        [byId[h.a], " \u2014 ", byId[h.b]].forEach(function (part) {
          if (typeof part === "string") { head.appendChild(document.createTextNode(part)); return; }
          var s = document.createElement("span"); s.textContent = part.name; tag(s, true); head.appendChild(s);
        });
        li.appendChild(head);
        var meta = h.ownership ? ownershipLine(h.ownership, byId) : document.createElement("p");
        if (!h.ownership) { meta.textContent = h.label || fmt(T.shared, { n: h.shared }); }
        meta.className = "jaringan-hop-meta"; li.appendChild(meta);
        if (h.kind === "ownership") { li.className = "jaringan-hop-ownership"; }
        var ul = document.createElement("ul"); ul.className = "jaringan-proofs";
        h.headlines.forEach(function (hl) {
          var p = document.createElement("li"), t;
          if (hl.url) { t = document.createElement("a"); t.href = hl.url; t.target = "_blank"; t.rel = "noopener noreferrer"; } else { t = document.createElement("span"); }
          t.textContent = hl.headline; tag(t, true); if (hl.url) { external(t); } p.appendChild(t);
          var src = document.createElement("small"); src.textContent = " " + hl.source; p.appendChild(src);
          if (hl.snippet) {   // the sentence that names both ends: news, so lang="id" whatever the page language
            var snippet = document.createElement("q"); snippet.className = "jaringan-snippet"; snippet.textContent = hl.snippet; tag(snippet, true); p.appendChild(snippet);
          }
          ul.appendChild(p);
        });
        li.appendChild(ul); hops.appendChild(li);
      });
      $("jaringan-expand").hidden = false;
      draw();
    }).catch(function () { say(T.error, true); });
  }
  $("jaringan-find").addEventListener("click", findPath);
  $("jaringan-reset").addEventListener("click", function () {
    if (VIEW) { emit("reset", {}); return; }
    setPick("a", null); setPick("z", null); S.selected = null; clearPath(); S.autoRun = true;
    S.cluster = ""; $("jaringan-cluster").value = ""; loadSlice();
  });
  $("jaringan-expand").addEventListener("click", function () {
    if (VIEW) { emit("expand", {}); return; }
    var id = S.selected || S.z || S.a;
    if (!id) { return; }
    var exclude = Array.from(S.nodes.keys()).join(",");
    getJSON("/api/jaringan/expand?entity_id=" + id + "&w=" + encodeURIComponent(S.window) + "&exclude=" + exclude).then(function (d) {
      absorb(d); draw();
    }).catch(function () { say(T.error, true); });
  });

  // ── controls ───────────────────────────────────────────────────────────────────────────────────────────────
  function syncUrl() {
    if (VIEW) { return; }
    try {
      var u = new URL(location.href);
      u.searchParams.set("w", S.window);
      ["a", "z"].forEach(function (k) { if (S[k]) { u.searchParams.set(k, S[k]); } else { u.searchParams.delete(k); } });
      history.replaceState(null, "", u.pathname + u.search);
    } catch (e) { /* the URL is a convenience */ }
  }
  $("jaringan-window").addEventListener("change", function (e) {
    S.window = e.target.value; S.cluster = "";
    if (VIEW) { emit("window", { window: S.window }); return; }
    $("jaringan-cluster").dataset.window = ""; syncUrl(); clearPath(); loadSlice();
  });
  $("jaringan-cluster").addEventListener("change", function (e) {
    S.cluster = e.target.value;
    if (VIEW) { emit("cluster", { cluster: S.cluster }); return; }
    loadSlice();
  });
  document.querySelectorAll("[data-type]").forEach(function (cb) {
    cb.addEventListener("change", function () {
      S.types[cb.dataset.type] = cb.checked;
      if (VIEW) { emit("types", { types: { P: S.types.P, O: S.types.O, L: S.types.L } }); return; }
      loadSlice();
    });
  });
  wirePick("a"); wirePick("z");

  // ── start ──────────────────────────────────────────────────────────────────────────────────────────────────
  S.a = parseInt(root.dataset.a, 10) || null;
  S.z = parseInt(root.dataset.z, 10) || null;
  paintColors();
  if (typeof ResizeObserver === "function") { new ResizeObserver(resize).observe(wrap); } else { window.addEventListener("resize", resize); }
  var repaint = function () { paintColors(); draw(); };
  new MutationObserver(repaint).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    if (mq.addEventListener) { mq.addEventListener("change", repaint); } else if (mq.addListener) { mq.addListener(repaint); }
  }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { S.fonts = true; paintColors(); draw(); }).catch(function () { S.fonts = true; });
  }
  resize();

  // ── the 3D page's hand-over: one ego graph (columnar, SYS-354), the path and the selection ────────────────────
  function adopt(ego, o) {
    var cols = ego.nodes || {}, links = ego.links || {}, deg = {}, k;
    S.nodes = new Map(); S.edges = [];
    for (k = 0; k < (links.a || []).length; k++) {
      deg[links.a[k]] = (deg[links.a[k]] || 0) + 1; deg[links.b[k]] = (deg[links.b[k]] || 0) + 1;
    }
    var sizes = {};
    (cols.id || []).forEach(function (id, i) {
      var type = cols.type[i] === "issuer" ? "ORGANIZATION" : cols.type[i];
      S.nodes.set(id, { id: id, name: cols.name[i], type: type, degree: deg[id] || 0, x: cols.x[i], y: cols.y[i],
        cluster: cols.cluster[i], mega: false, lang: "id" });
      if (cols.cluster[i] >= 0) { sizes[cols.cluster[i]] = (sizes[cols.cluster[i]] || 0) + 1; }
    });
    for (k = 0; k < (links.a || []).length; k++) {
      S.edges.push({ a: links.a[k], b: links.b[k], npmi: links.npmi && links.npmi[k] != null ? links.npmi[k] : 0.5,
        n: links.n && links.n[k] != null ? links.n[k] : 0 });
    }
    S.clusters = Object.keys(sizes).map(function (id) { return { id: parseInt(id, 10), size: sizes[id] }; })
      .sort(function (p, q) { return q.size - p.size; });
    $("jaringan-cluster").dataset.window = "";
    S.cluster = o && o.cluster != null ? String(o.cluster) : "";
    fillClusters(); fillLegend(ego.legend);
  }
  window.Jaringan2D = {
    // show(ego, { path: [ids], selected: id, status: text, a: id, z: id }) paints the 2D canvas from the 3D page's graph.
    show: function (ego, o) {
      o = o || {};
      adopt(ego, o);
      S.path = (o.path || []).filter(function (id) { return S.nodes.has(id); });
      S.selected = o.selected != null ? o.selected : null;
      S.a = o.a != null ? o.a : S.a; S.z = o.z != null ? o.z : S.z;
      say(o.status || "");
      resize(); S.fitted = false; fit(S.path.length > 1 ? S.path : null); draw();
    },
    // setPick(side, {id, name}|null): fills or clears an A/Z chip without reporting it back as a choice.
    setPick: function (side, ent) {
      setPick(side, ent, true);
    },
    select: function (id) { S.selected = id; draw(); },
    resize: function () { resize(); }
  };
  if (!VIEW) { loadSlice(); }
})();
