// Test page for scripts/check_jaringan3d.py (SYS-355 AC4/AC5). It mounts the committed bundle on a frozen graph and
// exposes what the check reads through window.__h. Query: n (graph size), workerUrl, path (1 = highlight a path).
(function () {
  var q = new URLSearchParams(location.search);
  var h = { events: [], ready: false, error: null };
  window.__h = h;
  function record(type) {
    return function (d) { h.events.push({ type: type, detail: d, at: performance.now() }); };
  }
  function count(type) {
    return h.events.filter(function (e) { return e.type === type; }).length;
  }
  h.count = count;
  fetch('/graph/' + (q.get('n') || '150') + '.json').then(function (r) { return r.json(); }).then(function (graph) {
    var opts = {
      preserveDrawingBuffer: true,
      forceCap: q.has('adaptive') ? 0 : graph.nodes.id.length,
      on: { select: record('select'), expand: record('expand'), fallback: record('fallback'), quality: record('quality') },
    };
    if (q.get('workerUrl')) opts.workerUrl = q.get('workerUrl');
    h.graph = graph;
    h.map = Jaringan3D.mount(document.getElementById('map'), graph, opts);
    if (q.get('path') === '1') h.map.setPath(graph.nodes.id.slice(0, 6));
    h.ready = true;
  }).catch(function (e) { h.error = String(e); });

  h.stats = function () { return h.map.stats(); };
  h.canvas = function () { return document.querySelector('#map canvas'); };
  // Share of pixels that differ from the night gradient (#06080f .. #0b101d): 0 means a blank frame.
  h.nonBlank = function () {
    var c = h.canvas();
    if (!c) return 0;
    var t = document.createElement('canvas');
    t.width = c.width; t.height = c.height;
    var x = t.getContext('2d', { willReadFrequently: true });
    x.drawImage(c, 0, 0);
    var d = x.getImageData(0, 0, t.width, t.height).data;
    var lit = 0;
    for (var i = 0; i < d.length; i += 4) {
      if (d[i] > 40 || d[i + 1] > 40 || d[i + 2] > 48) lit++;
    }
    return lit / (d.length / 4);
  };
  h.loseContext = function () {
    var gl = h.canvas().getContext('webgl2');
    var ext = gl.getExtension('WEBGL_lose_context');
    h.lose = ext;
    ext.loseContext();
  };
  h.restoreContext = function () { h.lose.restoreContext(); };
})();
