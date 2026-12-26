// The force layout, free of Worker globals so Node can test it. Positions travel in exactly three Float32Array
// buffers that are posted to the page and recycled back; no tick allocates one.
import { forceSimulation, forceLink, forceManyBody, forceCenter, forceX, forceY, forceZ } from 'd3-force-3d';

export const BUFFERS = 3;
const TIMES = 120;

export function createLayout(init, post, opts = {}) {
  const n = init.n;
  const nodes = new Array(n);
  for (let i = 0; i < n; i++) {
    nodes[i] = { x: init.pos[i * 3], y: init.pos[i * 3 + 1], z: init.pos[i * 3 + 2] };
  }
  const links = [];
  for (let k = 0; k < init.links.length; k += 2) links.push({ source: init.links[k], target: init.links[k + 1] });

  const sim = forceSimulation(nodes, 3)
    .alphaMin(opts.alphaMin === undefined ? 0.002 : opts.alphaMin)
    .alphaDecay(opts.alphaDecay === undefined ? 0.03 : opts.alphaDecay)
    .velocityDecay(0.4)
    .force('link', forceLink(links).distance(init.linkDistance || 26).strength(0.5))
    .force('charge', forceManyBody().strength(init.charge || -42).theta(0.9).distanceMax(400))
    .force('center', forceCenter(0, 0, 0))
    .force('gx', forceX(0).strength(0))
    .force('gy', forceY(0).strength(0))
    .force('gz', forceZ(0).strength(0))
    .stop();
  const baseDistance = init.linkDistance || 26;
  const baseCharge = init.charge || -42;
  let frozen = false;
  sim.alpha(init.alpha === undefined ? 1 : init.alpha);

  const free = [];
  for (let b = 0; b < BUFFERS; b++) free.push(new Float32Array(n * 3));
  const times = [];
  let ticks = 0;
  let posted = 0;

  function record(ms) {
    times.push(ms);
    if (times.length > TIMES) times.shift();
  }

  return {
    // True while the layout still moves and a buffer is free to carry the next frame.
    canStep() {
      return !frozen && free.length > 0 && sim.alpha() >= sim.alphaMin();
    },
    step(now = () => performance.now()) {
      if (!this.canStep()) return false;
      const t0 = now();
      sim.tick();
      const buf = free.pop();
      for (let i = 0; i < n; i++) {
        const o = nodes[i];
        buf[i * 3] = o.x;
        buf[i * 3 + 1] = o.y;
        buf[i * 3 + 2] = o.z;
      }
      const ms = now() - t0;
      record(ms);
      ticks += 1;
      posted += 1;
      post({ type: 'pos', buf, alpha: sim.alpha(), ms, tick: ticks }, [buf.buffer]);
      return true;
    },
    recycle(buf) {
      if (buf && buf.length === n * 3 && free.length < BUFFERS) free.push(buf);
    },
    reheat(alpha = 0.6) {
      sim.alpha(alpha);
    },
    settled() {
      return !frozen && sim.alpha() < sim.alphaMin();
    },
    // SYS-356: gravity 0..1 pulls every node toward the centre, stretch 0..1 scales the link length and the repulsion
    // (0.5 is the layout as built), frozen stops the ticks. No buffer is allocated.
    params(p = {}) {
      if (p.gravity !== undefined) {
        const g = Math.max(0, Math.min(1, p.gravity)) * 0.15;
        for (const k of ['gx', 'gy', 'gz']) sim.force(k).strength(g);
      }
      if (p.stretch !== undefined) {
        const s = 0.4 + 1.2 * Math.max(0, Math.min(1, p.stretch));
        sim.force('link').distance(baseDistance * s);
        sim.force('charge').strength(baseCharge * s);
      }
      if (p.frozen !== undefined) frozen = !!p.frozen;
      if (!frozen && sim.alpha() < 0.3) sim.alpha(0.3);
    },
    // A dragged node follows the pointer; the links pull its neighbours after it.
    pin(i, x, y, z) {
      const o = nodes[i];
      if (!o) return;
      o.fx = x; o.fy = y; o.fz = z;
      if (sim.alpha() < 0.4) sim.alpha(0.4);
    },
    unpin(i) {
      const o = nodes[i];
      if (!o) return;
      o.fx = null; o.fy = null; o.fz = null;
      if (sim.alpha() < 0.3) sim.alpha(0.3);
    },
    stats() {
      return { ticks, posted, buffers: BUFFERS, free: free.length, alpha: sim.alpha() };
    },
  };
}
