// DOM labels for a few nodes, placed greedily by priority so that no two overlap (the engine reports the
// measured overlaps in stats()). The text is only ever a node name from the graph: the engine owns no page copy.
const H = 16;

function intersects(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

export function createLabels(root) {
  const layer = document.createElement('div');
  layer.setAttribute('aria-hidden', 'true');
  layer.style.cssText = 'position:absolute;inset:0;overflow:hidden;pointer-events:none;';
  root.appendChild(layer);
  const els = [];
  const widths = new Map();
  let ctx = null;

  function width(text) {
    let w = widths.get(text);
    if (w === undefined) {
      if (!ctx) {
        ctx = document.createElement('canvas').getContext('2d');
        ctx.font = '500 12px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
      }
      w = Math.ceil(ctx.measureText(text).width) + 6;
      widths.set(text, w);
    }
    return w;
  }

  function element(k) {
    while (els.length <= k) {
      const el = document.createElement('div');
      el.style.cssText = 'position:absolute;left:0;top:0;white-space:nowrap;font:500 12px/16px system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#e8ecf5;text-shadow:0 0 3px #06080f,0 0 6px #06080f;display:none;will-change:transform;';
      layer.appendChild(el);
      els.push(el);
    }
    return els[k];
  }

  return {
    // cands: [{x, y, r, text, id}] sorted by priority. Returns the placed rectangles.
    place(cands, W, H2, max) {
      const placed = [];
      let used = 0;
      for (const c of cands) {
        if (used >= max) break;
        if (!c.text) continue;
        if (c.x < -20 || c.y < -20 || c.x > W + 20 || c.y > H2 + 20) continue;
        const w = width(c.text);
        const tries = [
          { x: c.x + c.r + 4, y: c.y - H / 2 },
          { x: c.x - c.r - 4 - w, y: c.y - H / 2 },
          { x: c.x - w / 2, y: c.y - c.r - 4 - H },
          { x: c.x - w / 2, y: c.y + c.r + 4 },
        ];
        for (const t of tries) {
          const rect = { x: t.x, y: t.y, w, h: H };
          if (rect.x < 2 || rect.y < 2 || rect.x + w > W - 2 || rect.y + H > H2 - 2) continue;
          if (placed.some((p) => intersects(p, rect))) continue;
          rect.text = c.text;
          rect.id = c.id;
          placed.push(rect);
          used++;
          break;
        }
      }
      for (let k = 0; k < placed.length; k++) {
        const el = element(k);
        const r = placed[k];
        if (el.textContent !== r.text) el.textContent = r.text;
        el.style.transform = 'translate(' + Math.round(r.x) + 'px,' + Math.round(r.y) + 'px)';
        el.style.display = 'block';
      }
      for (let k = placed.length; k < els.length; k++) els[k].style.display = 'none';
      this.rects = placed;
      return placed;
    },
    // Overlapping pairs among the labels that are on screen (measured from the DOM, not assumed).
    collisions() {
      const rects = [];
      for (const el of els) {
        if (el.style.display === 'none') continue;
        const b = el.getBoundingClientRect();
        rects.push({ x: b.left, y: b.top, w: b.width, h: b.height });
      }
      let n = 0;
      for (let i = 0; i < rects.length; i++) {
        for (let j = i + 1; j < rects.length; j++) if (intersects(rects[i], rects[j])) n++;
      }
      return n;
    },
    count() {
      return (this.rects || []).length;
    },
    rects: [],
    destroy() {
      layer.remove();
    },
  };
}
