/* SYS-356 (#730, ADR-057): the /jaringan page around the 3D engine (jaringan3d.js) and the 2D canvas (jaringan.js).
   It fetches one ego graph (/api/jaringan/ego), paints it in 3D, or in 2D when 3D cannot run, and keeps the whole
   state in the URL: a (seed), z, w, n, x, l (layer), c (colour), m (2d), hop. A link's proof card is fetched on tap
   (/api/jaringan/proof). Zero-build; entity names and headlines are news: they get lang="id", never translated. */
(function () {
  "use strict";
  var root = document.getElementById("jaringan");
  if (!root || !root.dataset.view) { return; }
  var $ = function (id) { return document.getElementById(id); };
  var T = {};
  try { T = JSON.parse($("jaringan-copy").textContent); } catch (e) { T = {}; }
  var fmt = function (s, o) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return k in o ? o[k] : m; }); };
  var LANG = document.documentElement.lang === "id" ? "id" : "en";
  var ASKED_2D = /(?:^|[?&])m=2d(?:&|$)/.test(location.search);
  var STEPS = [150, 300];
  var KIND_COPY = { controller: "kindController", affiliate: "kindAffiliate", holder: "kindHolder" };

  var P = {
    a: parseInt(root.dataset.a, 10) || null, z: parseInt(root.dataset.z, 10) || null,
    w: root.dataset.window || "12m", n: parseInt(root.dataset.n, 10) || 150,
    x: (root.dataset.x || "").split(",").map(function (v) { return parseInt(v, 10); }).filter(function (v) { return v > 0; }),
    layer: root.dataset.layer || "all", color: root.dataset.color || "type",
    view: root.dataset.view === "2d" || ASKED_2D ? "2d" : "3d", hop: parseInt(root.dataset.hop, 10) || 0,
    types: { P: true, O: true, L: true }, cluster: "", emptyText: ($("jaringan-empty") || {}).textContent || "", ego: null, path: null, sel: null,
    fell: false, map: null, seq: 0, pseq: 0, physics: { gravity: 0, stretch: 0.5, frozen: false }, proofSeq: 0
  };

  // ── helpers ────────────────────────────────────────────────────────────────────────────────────────────────
  function getJSON(url) {
    return fetch(url + (url.indexOf("?") < 0 ? "?" : "&") + "lang=" + LANG, { headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) { throw new Error(j && j.error || r.status); } return j; }); });
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (text != null) { e.textContent = text; }
    return e;
  }
  function news(e, text) { e.textContent = text; e.lang = "id"; return e; }
  function external(a) {   // SYS-385: the publisher link leaves the site
    var tpl = document.getElementById("icon-external");
    if (tpl && tpl.content) { a.appendChild(tpl.content.firstElementChild.cloneNode(true)); }
  }
  function kindOfType(t) { return t === "PERSON" ? "P" : t === "LOCATION" ? "L" : "O"; }
  function say(text) {
    var n = $("jaringan-notice");
    n.textContent = text || "";
    n.hidden = !text;
  }

  // ── URL state ──────────────────────────────────────────────────────────────────────────────────────────────
  function syncUrl() {
    try {
      var u = new URL(location.href), q = u.searchParams;
      var set = function (k, v, keep) { if (keep) { q.set(k, String(v)); } else { q.delete(k); } };
      set("a", P.a, P.a); set("z", P.z, P.z); set("w", P.w, true);
      set("n", P.n, P.n !== 150); set("x", P.x.join(","), P.x.length);
      set("l", P.layer, P.layer !== "all"); set("c", P.color, P.color !== "type");
      set("m", "2d", P.view === "2d");
      set("hop", P.hop, P.path && P.hop > 0);
      history.replaceState(null, "", u.pathname + u.search);
    } catch (e) { /* the address bar is a convenience */ }
  }

  // ── the graph shown: the ego answer + the path, filtered by layer, type and cluster ────────────────────────────
  function withPath(ego, path) {
    if (!path || !path.nodes || !path.nodes.length) { return ego; }
    var cols = {}, links = {};
    Object.keys(ego.nodes).forEach(function (k) { cols[k] = ego.nodes[k].slice(); });
    Object.keys(ego.links).forEach(function (k) { links[k] = ego.links[k].slice(); });
    var have = {};
    cols.id.forEach(function (id) { have[id] = true; });
    path.nodes.forEach(function (n) {
      if (have[n.id]) { return; }
      have[n.id] = true;
      cols.id.push(n.id); cols.name.push(n.name); cols.type.push(n.type); cols.cluster.push(n.cluster == null ? -1 : n.cluster);
      cols.x.push(n.x); cols.y.push(n.y); cols.ring.push(null); cols.parent.push(null);
    });
    var seen = {};
    links.a.forEach(function (a, i) { seen[Math.min(a, links.b[i]) + ":" + Math.max(a, links.b[i])] = true; });
    path.hops.forEach(function (h) {
      var lo = Math.min(h.a, h.b), hi = Math.max(h.a, h.b);
      if (seen[lo + ":" + hi]) { return; }
      seen[lo + ":" + hi] = true;
      var own = h.kind === "ownership" ? h.ownership || {} : null;
      var row = { a: lo, b: hi, kind: own ? "own" : "news", holder: own ? own.holder : null, holder_kind: own ? own.holder_kind : null,
        stake_pct: own ? own.stake_pct : null, as_of: own ? own.as_of : null, n: own ? null : h.shared, outlets: null, npmi: null };
      var back = h.ownership_back;          // SYS-399: the other stake of a mutual holding
      if (back) { row.back_holder_kind = back.holder_kind; row.back_stake_pct = back.stake_pct; row.back_as_of = back.as_of; }
      Object.keys(links).forEach(function (k) { links[k].push(row[k] == null ? null : row[k]); });
    });
    return { nodes: cols, links: links, seed: ego.seed, legend: ego.legend };
  }
  function shown() {
    var src = withPath(P.ego, P.path), nodes = src.nodes, links = src.links;
    var keepLink = function (i) {
      var kd = links.kind[i];
      return P.layer === "all" || (P.layer === "own" ? kd === "own" || kd === "both" : kd === "news" || kd === "both");
    };
    var pathIds = {};
    if (P.path) { P.path.nodes.forEach(function (n) { pathIds[n.id] = true; }); }
    var linked = {}, i;
    for (i = 0; i < links.a.length; i++) { if (keepLink(i)) { linked[links.a[i]] = true; linked[links.b[i]] = true; } }
    var keepNode = function (k) {
      var id = nodes.id[k];
      if (id === src.seed || pathIds[id]) { return true; }
      if (P.layer !== "all" && !linked[id]) { return false; }
      if (!P.types[kindOfType(nodes.type[k])]) { return false; }
      if (P.cluster !== "" && String(nodes.cluster[k]) !== P.cluster) { return false; }
      return true;
    };
    var out = { nodes: {}, links: {}, seed: src.seed, legend: src.legend }, ids = {};
    Object.keys(nodes).forEach(function (c) { out.nodes[c] = []; });
    Object.keys(links).forEach(function (c) { out.links[c] = []; });
    for (i = 0; i < nodes.id.length; i++) {
      if (keepNode(i)) { ids[nodes.id[i]] = true; Object.keys(nodes).forEach(function (c) { out.nodes[c].push(nodes[c][i]); }); }
    }
    for (i = 0; i < links.a.length; i++) {
      if (!keepLink(i) || !ids[links.a[i]] || !ids[links.b[i]]) { continue; }
      Object.keys(links).forEach(function (c) {
        var v = links[c][i];
        if (c === "kind" && P.layer !== "all") { v = P.layer === "own" ? "own" : "news"; }
        out.links[c].push(v);
      });
    }
    return out;
  }
  function pathIdsNow() {
    if (!P.path || !P.path.nodes.length) { return []; }
    var ids = P.path.nodes.map(function (n) { return n.id; });
    if (P.hop > 0 && P.hop <= P.path.hops.length) { var h = P.path.hops[P.hop - 1]; return [h.a, h.b]; }
    return ids;
  }

  // ── paint ──────────────────────────────────────────────────────────────────────────────────────────────────
  function paint() {
    if (!P.ego) { return; }
    var g = shown();
    P.shown = g;
    if (P.view === "3d" && !P.fell) {
      $("jaringan-wrap").hidden = true; $("jaringan3d-stage").hidden = false;
      if (!P.map) { mount(g); } else { P.map.update(g); }
      if (P.map) { P.map.setColor(P.color); P.map.setPath(pathIdsNow()); if (P.sel != null) { P.map.select(P.sel); } }
    } else {
      $("jaringan3d-stage").hidden = true; $("jaringan-wrap").hidden = false;
      if (window.Jaringan2D) {
        window.Jaringan2D.show(g, { path: pathIdsNow(), selected: P.sel, a: P.a, z: P.z, status: summary(g) });
      }
    }
    paintControls(); paintSheet();
  }
  function summary(g) {
    return fmt(T.nodeSummary, { shown: g.nodes.id.length, total: (P.ego.stats && P.ego.stats.nodes) || P.ego.nodes.id.length, links: g.links.a.length });
  }
  function mount(g) {
    if (typeof window.Jaringan3D === "undefined" || !window.Jaringan3D.mount) { fallback("bundle"); return; }
    try {
      P.map = window.Jaringan3D.mount($("jaringan3d-stage"), g, {
        colorMode: P.color,
        on: { select: onSelect, expand: onExpand, fallback: function (d) { fallback(d && d.reason); } }
      });
      applyPhysics();
    } catch (e) { fallback("mount"); }
  }
  function unmount() {
    if (P.map) { try { P.map.destroy(); } catch (e) { /* already gone */ } P.map = null; }
  }
  function fallback(reason) {
    if (P.fell) { return; }
    P.fell = true; P.fellReason = reason; unmount();
    say(T.notice);
    paint();
  }
  function paintControls() {
    document.querySelectorAll("button[data-layer]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.layer === P.layer ? "true" : "false"); });
    document.querySelectorAll("button[data-color]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.color === P.color ? "true" : "false"); });
    $("jaringan-view").setAttribute("aria-pressed", P.view === "2d" ? "true" : "false");
    var cap = P.map ? P.map.stats().cap : 300, total = P.ego ? P.ego.nodes.id.length : 0;
    var done = P.n >= Math.min(cap, 2000) && total < P.n;
    $("jaringan-grow").disabled = !!(P.ego && done);
    $("jaringan-grow").setAttribute("aria-disabled", $("jaringan-grow").disabled ? "true" : "false");
  }

  // ── bottom sheet: heights, link text, hop stepper, proof cards ─────────────────────────────────────────────────
  function setSheet(state) {
    var sheet = $("jaringan-drawer");
    sheet.dataset.sheetState = state;
    sheet.querySelectorAll("[data-sheet]").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.sheet === state ? "true" : "false"); });
  }
  function nameOf(id) {
    var src = P.ego && withPath(P.ego, P.path), k = src ? src.nodes.id.indexOf(id) : -1;
    return k >= 0 ? src.nodes.name[k] : String(id);
  }
  function stakeText(v) {
    var s = Number(v).toFixed(2).replace(/\.?0+$/, "");
    return LANG === "id" ? s.replace(".", ",") : s;
  }
  function kindWord(k) { return T[KIND_COPY[k]] || k; }
  // One KSEI row as a sentence, "holder holds x% of issuer", whatever order the pair was tapped or walked in.
  function ownership(cls, o, nameFor) {
    var p = el("p", cls);
    fmt(T.holds, { stake: stakeText(o.stake_pct) }).split(/(\{holder\}|\{issuer\})/).forEach(function (part) {
      var id = part === "{holder}" ? o.holder : part === "{issuer}" ? o.issuer : null;
      p.appendChild(id == null ? document.createTextNode(part) : news(el("span"), nameFor(id)));
    });
    p.appendChild(el("small", "", " \u00b7 " + fmt(T.kseiMeta, { kind: kindWord(o.holder_kind), date: o.as_of })));
    return p;
  }
  // A heading names the two parties without a direction: only an ownership sentence says who holds whom.
  function pairInto(head, a, b) {
    head.appendChild(news(el("span"), a));
    head.appendChild(document.createTextNode(" \u2014 "));
    head.appendChild(news(el("span"), b));
  }
  function proofCard(d) {
    var card = el("div", "jaringan-card");
    var head = el("h3", "");
    pairInto(head, d.a.name, d.b.name);
    card.appendChild(head);
    if (d.status !== "ok") { card.appendChild(el("p", "jaringan-hop-meta", d.message || T.proofNone)); return card; }
    var nameFor = function (id) { return id === d.a.id ? d.a.name : id === d.b.id ? d.b.name : nameOf(id); };
    (d.ownership || []).forEach(function (o) { card.appendChild(ownership("jaringan-hop-meta jaringan-own", o, nameFor)); });
    if (d.news) {
      var p = el("p", "jaringan-hop-meta", d.news.label);
      p.appendChild(el("small", "jaringan-co", " " + d.news.disclaimer));
      card.appendChild(p);
      var ul = el("ul", "jaringan-proofs");
      (d.news.headlines || []).forEach(function (h) {
        var li = el("li"), t;
        if (h.url) { t = el("a"); t.href = h.url; t.target = "_blank"; t.rel = "noopener noreferrer"; } else { t = el("span"); }
        li.appendChild(news(t, h.headline));
        if (h.url) { external(t); }
        li.appendChild(el("small", "", " " + h.source + (h.date ? " · " + h.date : "")));
        if (h.snippet) { li.appendChild(news(el("q", "jaringan-snippet"), h.snippet)); }
        ul.appendChild(li);
      });
      card.appendChild(ul);
    }
    return card;
  }
  function showProof(a, b, into) {
    var box = into || $("jaringan-proof"), mine = ++P.proofSeq;
    box.textContent = T.proofLoading;
    return getJSON("/api/jaringan/proof?a=" + a + "&b=" + b + "&w=" + encodeURIComponent(P.w)).then(function (d) {
      if (mine !== P.proofSeq) { return; }
      box.textContent = ""; box.appendChild(proofCard(d)); if (!into) { box.dataset.pair = a + "," + b; }
    }).catch(function () { if (mine === P.proofSeq) { box.textContent = T.error; } });
  }
  function paintSheet() {
    var hops = $("jaringan-hops"), box = $("jaringan-proof"), verdict = $("jaringan-verdict");
    hops.textContent = "";
    $("jaringan-empty").hidden = !!P.path || P.sel != null;
    $("jaringan-stepper").hidden = !(P.path && P.path.hops.length);
    verdict.textContent = P.path ? P.path.message || "" : "";
    verdict.className = "jaringan-verdict" + (P.path ? " is-" + P.path.status : "");
    if (P.path && P.path.hops.length) {
      P.path.hops.forEach(function (h, i) {
        var li = el("li", i + 1 === P.hop ? "is-current" : ""), t = el("h3");
        t.appendChild(document.createTextNode(fmt(T.hop, { n: i + 1 }) + ": "));
        pairInto(t, nameOf(h.a), nameOf(h.b));
        li.appendChild(t);
        li.appendChild(h.ownership ? ownership("jaringan-hop-meta", h.ownership, nameOf) : el("p", "jaringan-hop-meta", h.label || fmt(T.shared, { n: h.shared })));
        if (h.kind !== "ownership") { li.appendChild(el("small", "jaringan-co", T.disclaimer)); }
        hops.appendChild(li);
      });
      $("jaringan-hop-label").textContent = P.hop ? fmt(T.hop, { n: P.hop }) + " / " + P.path.hops.length : "0 / " + P.path.hops.length;
      $("jaringan-hop-prev").disabled = P.hop <= 0;
      $("jaringan-hop-next").disabled = P.hop >= P.path.hops.length;
    }
    if (P.shown && P.ego) { $("jaringan-summary").textContent = summary(P.shown); }
    if (P.path && P.hop > 0) {
      var h = P.path.hops[P.hop - 1];
      if (box.dataset.pair !== h.a + "," + h.b) { showProof(h.a, h.b); }
    } else if (P.sel != null) {
      paintNode(box);
    } else { box.textContent = ""; delete box.dataset.pair; }
  }
  function paintNode(box) {
    var src = withPath(P.ego, P.path), k = src.nodes.id.indexOf(P.sel);
    box.textContent = ""; delete box.dataset.pair;
    if (k < 0) { return; }
    var card = el("div", "jaringan-card");
    card.appendChild(news(el("h3"), src.nodes.name[k]));
    // The panel follows the layer pills, like the map: ownership rows and news rows never share a list.
    var l = src.links, mine = [], owns = P.layer !== "news", named = P.layer !== "own";
    var isOwn = function (i) { return l.kind[i] === "own" || l.kind[i] === "both"; };
    var isNews = function (i) { return l.kind[i] === "news" || l.kind[i] === "both"; };
    for (var j = 0; j < l.a.length; j++) {
      if ((l.a[j] === P.sel || l.b[j] === P.sel) && ((owns && isOwn(j)) || (named && isNews(j)))) { mine.push(j); }
    }
    var rank = function (i) { return owns && isOwn(i) ? 0 : 1; };      // ownership rows first, then the strongest news
    mine.sort(function (p, q) { return rank(p) - rank(q) || (l.n[q] || 0) - (l.n[p] || 0) || p - q; });
    mine = mine.slice(0, 30);
    // A pair that holds each other carries the second stake in the back_ columns (SYS-366): `held` = the selected party's own.
    var ownText = function (held) {
      return function (i) {
        var p = (l.holder[i] === P.sel) === held ? "" : "back_";
        return fmt(T.ownLine, { kind: kindWord(l[p + "holder_kind"][i]), stake: stakeText(l[p + "stake_pct"][i]), date: l[p + "as_of"][i] });
      };
    };
    var mutual = function (i) { return !!l.back_stake_pct && l.back_stake_pct[i] != null; };
    var newsText = function (i) { return fmt(T.named, { n: l.n[i], outlets: l.outlets[i] }); };
    var section = function (key, title, rows, text, note) {
      if (!rows.length) { return; }
      var sec = el("section", "jaringan-section"), ul = el("ul", "jaringan-links");
      sec.dataset.section = key;
      sec.appendChild(el("h4", "", title));
      if (note) { sec.appendChild(el("p", "jaringan-hop-meta jaringan-co", note)); }
      rows.forEach(function (i) {
        var other = l.a[i] === P.sel ? l.b[i] : l.a[i], li = el("li"), btn = el("button", "jaringan-link-btn");
        btn.type = "button";
        btn.appendChild(news(el("span"), nameOf(other)));
        btn.appendChild(el("small", "", " " + text(i)));
        btn.addEventListener("click", function () { showProof(P.sel, other, P.linkProof); setSheet("half"); });
        li.appendChild(btn); ul.appendChild(li);
      });
      sec.appendChild(ul);
      card.appendChild(sec);
    };
    var ownRows = owns ? mine.filter(isOwn) : [];
    section("holders", T.secHolders, ownRows.filter(function (i) { return mutual(i) || l.holder[i] !== P.sel; }), ownText(false));
    section("stakes", T.secStakes, ownRows.filter(function (i) { return mutual(i) || l.holder[i] === P.sel; }), ownText(true));
    section("news", T.secNews, named ? mine.filter(isNews) : [], newsText, T.disclaimer);
    box.appendChild(card);
    var linkProof = el("div", "jaringan-linkproof");
    box.appendChild(linkProof);
    P.linkProof = linkProof;
  }

  // ── data ───────────────────────────────────────────────────────────────────────────────────────────────────
  function loadEgo() {
    var mine = ++P.seq;
    var url = "/api/jaringan/ego?w=" + encodeURIComponent(P.w) + "&n=" + P.n + (P.a ? "&a=" + P.a : "") + (P.x.length ? "&x=" + P.x.join(",") : "");
    return getJSON(url).then(function (d) {
      if (mine !== P.seq) { return; }
      P.ego = d;
      if (!P.a && d.seed) { P.a = d.seed; }
      var seedAt = d.nodes.id.indexOf(d.seed);
      if (seedAt >= 0 && window.Jaringan2D) { window.Jaringan2D.setPick("a", { id: d.seed, name: d.nodes.name[seedAt] }); }
      $("jaringan-empty").textContent = d.message || P.emptyText;
      if (d.message && !d.nodes.id.length) { say(d.message); }
      fillClusters(d);
      syncUrl(); paint();
    }).catch(function () { say(T.error); });
  }
  function fillClusters(d) {
    var sel = $("jaringan-cluster"), sizes = {};
    d.nodes.cluster.forEach(function (c) { if (c >= 0) { sizes[c] = (sizes[c] || 0) + 1; } });
    sel.textContent = "";
    var all = el("option", "", T.clusterAll); all.value = ""; sel.appendChild(all);
    Object.keys(sizes).sort(function (p, q) { return sizes[q] - sizes[p]; }).forEach(function (c) {
      var o = el("option", "", fmt(T.clusterItem, { n: parseInt(c, 10) + 1, size: sizes[c] })); o.value = c; sel.appendChild(o);
    });
    sel.value = P.cluster;
  }
  function runPath() {
    if (!P.a || !P.z) { return Promise.resolve(); }
    var mine = ++P.pseq;
    return getJSON("/api/jaringan/path?a=" + P.a + "&z=" + P.z + "&w=" + encodeURIComponent(P.w)).then(function (d) {
      if (mine !== P.pseq) { return; }
      P.path = d.status === "no_clean_path" || !(d.nodes || []).length ? { status: d.status, message: d.message || T.noPath, nodes: [], hops: [] } : d;
      if (P.hop > P.path.hops.length) { P.hop = 0; }
      if (P.hop > 0) { P.sel = P.path.hops[P.hop - 1].b; }
      $("jaringan-proof").textContent = ""; delete $("jaringan-proof").dataset.pair;
      setSheet("half"); syncUrl(); paint();
    }).catch(function () { say(T.error); });
  }
  function clearPath() { P.path = null; P.hop = 0; P.pseq++; }

  // ── engine events ──────────────────────────────────────────────────────────────────────────────────────────
  function onSelect(d) { P.sel = d.id; if (P.map) { P.map.focus(d.id); } if (P.path) { P.hop = 0; } paintSheet(); syncUrl(); setSheet("half"); }
  function onExpand(d) {
    P.sel = d.id;
    if (P.x.indexOf(d.id) < 0) { P.x.push(d.id); P.x = P.x.slice(-8); }
    syncUrl(); loadEgo();
  }
  function grow() {
    var cap = P.map ? P.map.stats().cap : 300;
    var next = P.n < STEPS[0] ? STEPS[0] : P.n < STEPS[1] ? STEPS[1] : Math.min(cap, 2000);
    if (next <= P.n) { return; }
    P.n = next; syncUrl(); loadEgo();
  }
  function stepHop(delta) {
    if (!P.path || !P.path.hops.length) { return; }
    P.hop = Math.max(0, Math.min(P.path.hops.length, P.hop + delta));
    P.sel = P.hop > 0 ? P.path.hops[P.hop - 1].b : null;
    if (P.hop === 0) { $("jaringan-proof").textContent = ""; delete $("jaringan-proof").dataset.pair; }
    if (P.map) { P.map.setPath(pathIdsNow()); if (P.sel != null) { P.map.select(P.sel); P.map.focus(P.sel); } }
    syncUrl(); paint(); setSheet("half");
  }

  // ── wiring ─────────────────────────────────────────────────────────────────────────────────────────────────
  document.querySelectorAll("button[data-layer]").forEach(function (b) {
    b.addEventListener("click", function () { P.layer = b.dataset.layer; syncUrl(); paint(); });
  });
  document.querySelectorAll("button[data-color]").forEach(function (b) {
    b.addEventListener("click", function () { P.color = b.dataset.color; syncUrl(); if (P.map) { P.map.setColor(P.color); } else { paint(); } paintControls(); });
  });
  document.querySelectorAll("[data-sheet]").forEach(function (b) { b.addEventListener("click", function () { setSheet(b.dataset.sheet); }); });
  $("jaringan-grow").addEventListener("click", grow);
  $("jaringan-hop-prev").addEventListener("click", function () { stepHop(-1); });
  $("jaringan-hop-next").addEventListener("click", function () { stepHop(1); });
  $("jaringan-view").addEventListener("click", function () {
    if (P.view === "3d") { P.view = "2d"; unmount(); say(T.notice2d); } else { P.view = "3d"; say(P.fell ? T.notice : ""); }
    syncUrl(); paint();
  });
  function applyPhysics() { if (P.map) { P.map.setPhysics(P.physics); } }
  $("jaringan-gravity").addEventListener("input", function (e) { P.physics.gravity = e.target.value / 100; applyPhysics(); });
  $("jaringan-stretch").addEventListener("input", function (e) { P.physics.stretch = e.target.value / 100; applyPhysics(); });
  $("jaringan-freeze").addEventListener("click", function (e) {
    P.physics.frozen = !P.physics.frozen; e.currentTarget.setAttribute("aria-pressed", P.physics.frozen ? "true" : "false"); applyPhysics();
  });
  $("jaringan-motion-reset").addEventListener("click", function () {
    P.physics = { gravity: 0, stretch: 0.5, frozen: false };
    $("jaringan-gravity").value = 0; $("jaringan-stretch").value = 50; $("jaringan-freeze").setAttribute("aria-pressed", "false");
    if (P.map) { P.map.reset(); }
  });
  $("jaringan-share").addEventListener("click", function () {
    var u = new URL(location.href);
    u.searchParams.set("lang", LANG);
    var text = T.shareText + " " + u.href;
    var WA = "https://wa.me/";
    var wa = WA + "?text=" + encodeURIComponent(text);       // built on tap only
    var win = window.open(wa, "_blank", "noopener");
    if (!win && navigator.share) { navigator.share({ title: T.shareText, url: u.href }).catch(function () { /* cancelled */ }); }
    root.dataset.shared = u.href;
  });

  // events from jaringan.js (the A / Z boxes, the old filters, a tap on the 2D canvas)
  root.addEventListener("jaringan:pick", function (e) {
    var d = e.detail, ent = d.entity;
    clearPath(); P.sel = null;
    if (d.side === "a" && !d.id) { P.a = null; P.x = []; syncUrl(); paint(); return; }   // cleared: the box waits for a name
    if (d.side === "a") { P.a = d.id; P.x = []; P.n = 150; syncUrl(); loadEgo().then(function () { if (P.z) { runPath(); } }); return; }
    P.z = ent ? ent.id : null; syncUrl();
    if (P.a && P.z) { runPath(); } else { paint(); }
  });
  root.addEventListener("jaringan:find", function () { runPath(); });
  root.addEventListener("jaringan:reset", function () {
    clearPath(); P.sel = null; P.z = null; P.a = null; P.x = []; P.n = 150;
    if (window.Jaringan2D) { window.Jaringan2D.setPick("a", null); window.Jaringan2D.setPick("z", null); }
    syncUrl(); loadEgo();
  });
  root.addEventListener("jaringan:window", function (e) { P.w = e.detail.window; clearPath(); P.x = []; syncUrl(); loadEgo().then(function () { if (P.a && P.z) { runPath(); } }); });
  root.addEventListener("jaringan:types", function (e) { P.types = e.detail.types; paint(); });
  root.addEventListener("jaringan:cluster", function (e) { P.cluster = e.detail.cluster; paint(); });
  root.addEventListener("jaringan:choose", function (e) { onSelect({ id: e.detail.id }); });
  root.addEventListener("jaringan:expand", function () { if (P.sel != null) { onExpand({ id: P.sel }); } });

  // ── start ──────────────────────────────────────────────────────────────────────────────────────────────────
  // The engine's own canvas reports a lost context; the page only marks it so the state is visible (the engine decides).
  document.addEventListener("webglcontextlost", function () { root.dataset.context = "lost"; }, true);
  document.addEventListener("webglcontextrestored", function () { root.dataset.context = "restored"; }, true);
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) { root.dataset.reduced = "1"; }
  if (P.view === "3d" && typeof window.Jaringan3D === "undefined") { P.fell = true; P.fellReason = "bundle"; say(T.notice); }
  else if (P.view === "2d") { say(T.notice2d); }
  setSheet("peek");
  // A read-only probe of the page state, for scripts/check_jaringan3d.py and verify_web.py.
  window.JaringanPage = {
    state: function () {
      var g = P.shown || { nodes: { id: [] }, links: { a: [] } };
      return {
        a: P.a, z: P.z, w: P.w, n: P.n, x: P.x.slice(), layer: P.layer, color: P.color, view: P.view, hop: P.hop, fell: P.fell,
        reason: P.fellReason || null, sel: P.sel, nodes: g.nodes.id.slice().sort(function (p, q) { return p - q; }),
        links: g.links.a.length, path: pathIdsNow(), pathStatus: P.path ? P.path.status : null,
        hops: P.path ? P.path.hops.length : 0, sheet: $("jaringan-drawer").dataset.sheetState, seed: P.ego ? P.ego.seed : null,
        ready: !!P.ego
      };
    },
    stats: function () { return P.map ? P.map.stats() : null; },
    screenPos: function (id) { return P.map ? P.map.screenPos(id) : null; }
  };
  loadEgo().then(function () { if (P.a && P.z) { runPath(); } });
})();
