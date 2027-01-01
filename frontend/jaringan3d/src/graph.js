// Turns a SYS-354 `ego` answer (columnar nodes and links) into the typed arrays the engine draws.
// Nodes keep the server's order, which is prefix-stable: the first 300 of n=600 are the n=300 graph.
import { NEWS_ALPHA, KSEI_ALPHA } from './theme.js';

const SCALE = 0.5;

function hash01(id) {
  let h = (Math.imul(id | 0, 2654435761) ^ 0x9e3779b9) >>> 0;
  h ^= h >>> 15;
  h = Math.imul(h, 2246822519) >>> 0;
  h ^= h >>> 13;
  return (h >>> 0) / 4294967295;
}

export function normalize(graph, cap) {
  const cols = (graph && graph.nodes) || {};
  const total = Math.min((cols.id || []).length, cap);
  const ids = new Array(total);
  const index = new Map();
  for (let i = 0; i < total; i++) {
    ids[i] = cols.id[i];
    index.set(cols.id[i], i);
  }
  const lk = (graph && graph.links) || {};
  const la = lk.a || [];
  const pairs = [];
  const kind = [];
  const strength = [];
  for (let k = 0; k < la.length; k++) {
    const a = index.get(la[k]);
    const b = index.get(lk.b[k]);
    if (a === undefined || b === undefined || a === b) continue;
    const kd = lk.kind[k];
    pairs.push(a, b);
    kind.push(kd === 'news' ? 0 : 1);
    if (kd === 'news') {
      const c = lk.n && lk.n[k] != null ? Math.min(1, lk.n[k] / 8) : 0;
      strength.push(NEWS_ALPHA[0] + (NEWS_ALPHA[1] - NEWS_ALPHA[0]) * c);
    } else {
      const s = lk.stake_pct && lk.stake_pct[k] != null ? Math.min(1, lk.stake_pct[k] / 40) : 0;
      strength.push(KSEI_ALPHA[0] + (KSEI_ALPHA[1] - KSEI_ALPHA[0]) * s);
    }
  }
  const degree = new Uint16Array(total);
  for (let k = 0; k < pairs.length; k += 2) {
    degree[pairs[k]]++;
    degree[pairs[k + 1]]++;
  }
  // Start from the server's deterministic x,y (the window layout), scaled to the scene, and a stable depth.
  const pos = new Float32Array(total * 3);
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (let i = 0; i < total; i++) {
    const x = Number(cols.x && cols.x[i]) || 0;
    const y = Number(cols.y && cols.y[i]) || 0;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  const span = Math.max(maxX - minX, maxY - minY, 1e-6);
  const mid = [(minX + maxX) / 2, (minY + maxY) / 2];
  for (let i = 0; i < total; i++) {
    pos[i * 3] = (((Number(cols.x && cols.x[i]) || 0) - mid[0]) / span) * 220 * SCALE * 2;
    pos[i * 3 + 1] = (((Number(cols.y && cols.y[i]) || 0) - mid[1]) / span) * 220 * SCALE * 2;
    pos[i * 3 + 2] = (hash01(ids[i]) - 0.5) * 80;
  }
  const seed = graph && graph.seed != null && index.has(graph.seed) ? index.get(graph.seed) : 0;
  return {
    n: total,
    ids,
    index,
    names: (cols.name || []).slice(0, total),
    types: (cols.type || []).slice(0, total),
    cluster: (cols.cluster || []).slice(0, total),
    pos,
    pairs: Uint32Array.from(pairs),
    kind: Uint8Array.from(kind),
    strength: Float32Array.from(strength),
    degree,
    seed,
    available: (cols.id || []).length,
  };
}

// Indices of the nodes that get an additive halo: the focal node and the biggest hubs.
export function hubs(g) {
  const order = Array.from({ length: g.n }, (_, i) => i).sort((a, b) => g.degree[b] - g.degree[a] || a - b);
  const take = Math.min(10, Math.ceil(g.n * 0.04));
  return order.slice(0, take).filter((i) => g.degree[i] >= 4);
}
