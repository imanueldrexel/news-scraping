// Jaringan3D: the /jaringan 3D map engine (ADR-057, Cosmograph v2 look).
//   Jaringan3D.mount(element, graph, options) -> handle
// `graph` is a SYS-354 `ego` answer. Events: select, expand, fallback, quality. The engine holds no page copy.
import { WebGLRenderer } from 'three/src/renderers/WebGLRenderer.js';
import { Scene } from 'three/src/scenes/Scene.js';
import { FogExp2 } from 'three/src/scenes/FogExp2.js';
import { PerspectiveCamera } from 'three/src/cameras/PerspectiveCamera.js';
import { BufferGeometry } from 'three/src/core/BufferGeometry.js';
import { BufferAttribute } from 'three/src/core/BufferAttribute.js';
import { ShaderMaterial } from 'three/src/materials/ShaderMaterial.js';
import { Points } from 'three/src/objects/Points.js';
import { LineSegments } from 'three/src/objects/LineSegments.js';
import { Mesh } from 'three/src/objects/Mesh.js';
import { UniformsLib } from 'three/src/renderers/shaders/UniformsLib.js';
import { Vector3 } from 'three/src/math/Vector3.js';
import { ColorManagement } from 'three/src/math/ColorManagement.js';
import { AdditiveBlending, NormalBlending } from 'three/src/constants.js';

import {
  BG_TOP, BG_BOTTOM, FOG_COLOR, FOG_DENSITY, NEWS_COLOR, KSEI_COLOR, PATH_COLOR, HALO_COLOR,
  NODE_MIN_PX, NODE_MAX_PX, HALO_MAX_PX, colorOf, clusterColor, hexToRgb,
} from './theme.js';
import { normalize, hubs } from './graph.js';
import { createQuality, p95, RATIO_STEPS } from './quality.js';
import { createLabels } from './labels.js';
import {
  NODE_VERT, NODE_FRAG, HALO_VERT, HALO_FRAG, LINE_VERT, LINE_FRAG, BG_VERT, BG_FRAG,
} from './shaders.js';

ColorManagement.enabled = false; // the theme hexes are drawn as written, not converted to linear

const SELF_SRC = typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : '';
const FALLBACK_AFTER_MS = 2500;
const TAP_MS = 400;
const TAP_PX = 6;
const FOV = 50;

function defaultWorkerUrl() {
  if (SELF_SRC) return new URL('jaringan3d.worker.js', SELF_SRC).href;
  return 'jaringan3d.worker.js';
}

function rgbArray(hex) {
  return hexToRgb(hex);
}

function uniforms(extra) {
  const u = Object.assign({}, UniformsLib.fog);
  for (const k of Object.keys(extra)) u[k] = { value: extra[k] };
  return u;
}

function material(vertexShader, fragmentShader, extra, opts) {
  return new ShaderMaterial(Object.assign({
    vertexShader, fragmentShader, uniforms: uniforms(extra), fog: true,
  }, opts));
}

function attr(array, itemSize, dynamic) {
  const a = new BufferAttribute(array, itemSize);
  if (dynamic) a.setUsage(35048); // DynamicDrawUsage
  return a;
}

function emitter() {
  const map = new Map();
  return {
    on(type, fn) {
      if (!map.has(type)) map.set(type, new Set());
      map.get(type).add(fn);
      return () => map.get(type).delete(fn);
    },
    emit(type, detail) {
      const set = map.get(type);
      if (set) for (const fn of Array.from(set)) fn(detail);
    },
  };
}

export function mount(element, graph, options = {}) {
  const bus = emitter();
  if (options.on) for (const k of Object.keys(options.on)) bus.on(k, options.on[k]);
  const phone = options.phone !== undefined ? !!options.phone
    : typeof matchMedia === 'function' && matchMedia('(pointer:coarse)').matches;
  const reduced = options.reducedMotion !== undefined ? !!options.reducedMotion
    : typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const workerUrl = options.workerUrl || defaultWorkerUrl();
  const quality = createQuality({ phone });

  let fell = false;
  let dead = false;
  function fallback(reason) {
    if (fell || dead) return;
    fell = true;
    cancelAnimationFrame(raf);
    clearTimeout(lostTimer);
    // Asynchronously, so the caller can attach a handler right after mount().
    Promise.resolve().then(() => bus.emit('fallback', { reason }));
  }

  // WebGL2 is probed first: three.js logs a console error itself when it cannot get a context.
  const canvas = document.createElement('canvas');
  let gl = null;
  try {
    gl = canvas.getContext('webgl2', {
      antialias: !phone, alpha: false, powerPreference: 'high-performance',
      preserveDrawingBuffer: !!options.preserveDrawingBuffer,
    });
  } catch (e) {
    gl = null;
  }
  let raf = 0;
  let lostTimer = 0;
  if (!gl) {
    fallback('no-webgl2');
    return {
      on: bus.on,
      select() {},
      setPath() {},
      update() {},
      setColor() {},
      setPhysics() {},
      reset() {},
      focus() {},
      screenPos() { return null; },
      resize() {},
      destroy() {
        dead = true;
      },
      stats() {
        return {
          nodes: 0, available: 0, links: 0, cap: quality.state().cap, blur: true, pixelRatio: 1, drawCalls: 0,
          floatRenderTargets: 0, labelCollisions: 0, labelsShown: 0, tickP95: 0, ticks: 0, frameP95: 0, yaw: 0,
          pulsePhase: 0, layout: 'none', settled: true, reducedMotion: reduced, fallback: true, webgl: null,
          selected: null,
        };
      },
    };
  }

  const cs = getComputedStyle(element);
  if (cs.position === 'static') element.style.position = 'relative';
  element.style.background = 'linear-gradient(' + BG_TOP + ',' + BG_BOTTOM + ')';
  element.style.touchAction = 'none';
  canvas.style.cssText = 'display:block;width:100%;height:100%;outline:none;';
  canvas.tabIndex = 0;
  element.appendChild(canvas);

  const renderer = new WebGLRenderer({ canvas, context: gl, antialias: !phone, alpha: false });
  const scene = new Scene();
  scene.fog = new FogExp2(FOG_COLOR, FOG_DENSITY);
  const camera = new PerspectiveCamera(FOV, 1, 1, 4000);
  const labels = createLabels(element);

  // ---- scene objects (every one a single draw call) ----
  const sharedPos = { array: new Float32Array(3), attr: null };
  let g = null; // normalized graph
  let posArr = new Float32Array(3);
  let objs = null;
  let hubIdx = [];
  let haloIdx = [];
  let pathIdx = [];
  let selected = -1;
  let nodeSize = null;
  let colorMode = options.colorMode === 'cluster' ? 'cluster' : 'type';
  const colorFor = (i) => rgbArray(colorMode === 'cluster' ? clusterColor(g.cluster[i]) : colorOf(g.types[i]));
  const baseSize = (i) => (i === g.seed ? 9 : 2.6 + Math.sqrt(g.degree[i]) * 0.9);

  const bg = new Mesh(
    (() => {
      const geo = new BufferGeometry();
      geo.setAttribute('position', new BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
      return geo;
    })(),
    new ShaderMaterial({
      vertexShader: BG_VERT, fragmentShader: BG_FRAG, depthTest: false, depthWrite: false,
      uniforms: { uTop: { value: rgbArray(BG_TOP) }, uBottom: { value: rgbArray(BG_BOTTOM) }, uSize: { value: [1, 1] } },
    }),
  );
  bg.frustumCulled = false;
  bg.renderOrder = -10;
  scene.add(bg);

  const nodeMat = material(NODE_VERT, NODE_FRAG, { uScale: 1, uMinPx: NODE_MIN_PX, uMaxPx: NODE_MAX_PX });
  const haloMat = material(HALO_VERT, HALO_FRAG, { uScale: 1, uMinPx: 6, uMaxPx: HALO_MAX_PX },
    { blending: AdditiveBlending, transparent: true, depthWrite: false, depthTest: false });
  const newsMat = material(LINE_VERT, LINE_FRAG, { uColor: rgbArray(NEWS_COLOR) },
    { transparent: true, depthWrite: false, blending: NormalBlending });
  const kseiMat = material(LINE_VERT, LINE_FRAG, { uColor: rgbArray(KSEI_COLOR) },
    { transparent: true, depthWrite: false, blending: NormalBlending });
  const pathMat = material(LINE_VERT, LINE_FRAG, { uColor: rgbArray(PATH_COLOR) },
    { transparent: true, depthWrite: false, depthTest: false });
  const pulseMat = material(HALO_VERT, HALO_FRAG, { uScale: 1, uMinPx: 5, uMaxPx: 22 },
    { blending: AdditiveBlending, transparent: true, depthWrite: false, depthTest: false });

  function disposeObjs() {
    if (!objs) return;
    for (const o of Object.values(objs)) {
      scene.remove(o);
      o.geometry.dispose();
    }
    objs = null;
  }

  function buildObjects() {
    disposeObjs();
    const n = g.n;
    const col = new Float32Array(n * 3);
    nodeSize = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      col.set(colorFor(i), i * 3);
      nodeSize[i] = baseSize(i) * (i === selected ? 1.7 : 1);
    }
    const nodes = new Points(new BufferGeometry(), nodeMat);
    sharedPos.attr = attr(new Float32Array(n * 3), 3, true);
    nodes.geometry.setAttribute('position', sharedPos.attr);
    nodes.geometry.setAttribute('color', attr(col, 3));
    nodes.geometry.setAttribute('size', attr(nodeSize, 1, true));
    nodes.frustumCulled = false;

    const lineObj = (mat, k) => {
      const o = new LineSegments(new BufferGeometry(), mat);
      o.geometry.setAttribute('position', attr(new Float32Array(k * 6), 3, true));
      o.geometry.setAttribute('alpha', attr(new Float32Array(k * 2), 1));
      o.frustumCulled = false;
      return o;
    };
    let nNews = 0;
    let nOwn = 0;
    for (let k = 0; k < g.kind.length; k++) (g.kind[k] === 0 ? nNews++ : nOwn++);
    const news = lineObj(newsMat, nNews);
    const ksei = lineObj(kseiMat, nOwn);
    const newsAlpha = news.geometry.getAttribute('alpha').array;
    const kseiAlpha = ksei.geometry.getAttribute('alpha').array;
    g.newsLinks = new Uint32Array(nNews * 2);
    g.kseiLinks = new Uint32Array(nOwn * 2);
    let a = 0;
    let b = 0;
    for (let k = 0; k < g.kind.length; k++) {
      if (g.kind[k] === 0) {
        g.newsLinks[a * 2] = g.pairs[k * 2];
        g.newsLinks[a * 2 + 1] = g.pairs[k * 2 + 1];
        newsAlpha[a * 2] = newsAlpha[a * 2 + 1] = g.strength[k];
        a++;
      } else {
        g.kseiLinks[b * 2] = g.pairs[k * 2];
        g.kseiLinks[b * 2 + 1] = g.pairs[k * 2 + 1];
        kseiAlpha[b * 2] = kseiAlpha[b * 2 + 1] = g.strength[k];
        b++;
      }
    }
    const halo = new Points(new BufferGeometry(), haloMat);
    const path = new LineSegments(new BufferGeometry(), pathMat);
    const pulses = new Points(new BufferGeometry(), pulseMat);
    for (const o of [halo, path, pulses]) o.frustumCulled = false;
    objs = { nodes, news, ksei, halo, path, pulses };
    for (const o of Object.values(objs)) scene.add(o);
    refreshHalos();
    refreshPath();
    posDirty = true;
  }

  function refreshHalos() {
    const set = new Set([g.seed, ...hubIdx]);
    if (selected >= 0) set.add(selected);
    for (const i of pathIdx) set.add(i);
    haloIdx = Array.from(set).filter((i) => i >= 0 && i < g.n);
    const m = haloIdx.length;
    const geo = objs.halo.geometry;
    geo.setAttribute('position', attr(new Float32Array(m * 3), 3, true));
    const c = new Float32Array(m * 3);
    const s = new Float32Array(m);
    const base = rgbArray(HALO_COLOR);
    for (let k = 0; k < m; k++) {
      c.set(base, k * 3);
      s[k] = nodeSize[haloIdx[k]] * 3.2;
    }
    geo.setAttribute('color', attr(c, 3));
    geo.setAttribute('size', attr(s, 1));
    objs.halo.visible = m > 0;
  }

  function refreshPath() {
    const m = Math.max(0, pathIdx.length - 1);
    const geo = objs.path.geometry;
    geo.setAttribute('position', attr(new Float32Array(m * 6), 3, true));
    const al = new Float32Array(m * 2).fill(0.9);
    geo.setAttribute('alpha', attr(al, 1));
    objs.path.visible = m > 0;
    const P = m > 0 ? Math.min(12, m * 3) : 0;
    const pg = objs.pulses.geometry;
    pg.setAttribute('position', attr(new Float32Array(P * 3), 3, true));
    const c = new Float32Array(P * 3);
    const s = new Float32Array(P).fill(4.5);
    for (let k = 0; k < P; k++) c.set(rgbArray(PATH_COLOR), k * 3);
    pg.setAttribute('color', attr(c, 3));
    pg.setAttribute('size', attr(s, 1));
    objs.pulses.visible = P > 0;
  }

  // ---- layout: a worker, or the static x,y/z of the graph when no worker can run ----
  let worker = null;
  const physics = { gravity: 0, stretch: 0.5, frozen: false };
  let layoutMode = 'worker';
  let settled = false;
  let posDirty = true;
  const tickMs = [];
  let ticks = 0;

  function useStatic() {
    layoutMode = 'static';
    settled = true;
    if (worker) {
      worker.terminate();
      worker = null;
    }
    if (g) {
      posArr.set(g.pos.subarray(0, Math.min(posArr.length, g.pos.length)));
      posDirty = true;
      fitCamera();
    }
  }

  function startWorker(initialPos) {
    if (worker) {
      worker.terminate();
      worker = null;
    }
    settled = false;
    ticks = 0;
    tickMs.length = 0;
    if (g.n === 0) {
      settled = true;
      return;
    }
    try {
      worker = new Worker(workerUrl);
    } catch (e) {
      useStatic();
      return;
    }
    const w = worker;
    w.onerror = () => {
      if (worker !== w) return;
      useStatic();
    };
    w.onmessage = (ev) => {
      if (worker !== w) return;
      const m = ev.data;
      if (m.type === 'pos') {
        if (m.buf.length === posArr.length) posArr.set(m.buf);
        ticks += 1;
        tickMs.push(m.ms);
        if (tickMs.length > 240) tickMs.shift();
        w.postMessage({ type: 'recycle', buf: m.buf }, [m.buf.buffer]);
        posDirty = true;
        if (!interacted && (ticks === 25 || ticks === 90)) fitCamera();
      } else if (m.type === 'settled') {
        settled = true;
        if (!interacted) fitCamera();
        dirty = true;
      }
    };
    w.postMessage({ type: 'init', n: g.n, pos: initialPos, links: g.pairs, alpha: 1 });
    if (physics.gravity !== 0 || physics.stretch !== 0.5 || physics.frozen) w.postMessage(Object.assign({ type: 'params' }, physics));
  }

  // ---- camera ----
  let yaw = 0.6;
  let pitch = 0.35;
  let dist = 420;
  const target = new Vector3();
  let interacted = false;
  let dirty = true;
  const tmp = new Vector3();

  function fitCamera() {
    const n = g ? g.n : 0;
    if (!n) return;
    let cx = 0, cy = 0, cz = 0;
    for (let i = 0; i < n; i++) {
      cx += posArr[i * 3]; cy += posArr[i * 3 + 1]; cz += posArr[i * 3 + 2];
    }
    cx /= n; cy /= n; cz /= n;
    const r = [];
    for (let i = 0; i < n; i++) {
      const dx = posArr[i * 3] - cx, dy = posArr[i * 3 + 1] - cy, dz = posArr[i * 3 + 2] - cz;
      r.push(Math.sqrt(dx * dx + dy * dy + dz * dz));
    }
    r.sort((a, b) => a - b);
    const radius = Math.max(40, r[Math.floor(0.95 * (n - 1))] || 40);
    target.set(cx, cy, cz);
    const aspect = camera.aspect || 1;
    const half = (FOV * Math.PI) / 360;
    const vertical = radius / Math.tan(half);
    const horizontal = radius / (Math.tan(half) * Math.min(aspect, 1.6));
    dist = Math.min(1800, Math.max(vertical, horizontal) * 1.05 + 20);
    dirty = true;
  }

  function placeCamera() {
    const cp = Math.cos(pitch);
    camera.position.set(target.x + dist * cp * Math.sin(yaw), target.y + dist * Math.sin(pitch), target.z + dist * cp * Math.cos(yaw));
    camera.lookAt(target);
    camera.updateMatrixWorld();
    scene.fog.density = Math.min(0.0032, Math.max(0.0008, 0.5 / (dist * 1.6)));
  }

  // ---- size / quality ----
  let width = 1;
  let height = 1;
  let ratio = 1;
  function applySize() {
    width = Math.max(1, element.clientWidth);
    height = Math.max(1, element.clientHeight);
    const base = Math.min(window.devicePixelRatio || 1, 2);
    ratio = Math.max(0.5, base * RATIO_STEPS[quality.state().ratioStep]);
    renderer.setPixelRatio(ratio);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    const scale = (height * ratio) / (2 * Math.tan((FOV * Math.PI) / 360));
    for (const m of [nodeMat, haloMat, pulseMat]) m.uniforms.uScale.value = scale;
    nodeMat.uniforms.uMinPx.value = NODE_MIN_PX * ratio;
    nodeMat.uniforms.uMaxPx.value = NODE_MAX_PX * ratio;
    haloMat.uniforms.uMaxPx.value = HALO_MAX_PX * ratio;
    haloMat.uniforms.uMinPx.value = 6 * ratio;
    pulseMat.uniforms.uMinPx.value = 5 * ratio;
    pulseMat.uniforms.uMaxPx.value = 22 * ratio;
    bg.material.uniforms.uSize.value = [width * ratio, height * ratio];
    dirty = true;
  }

  // options.forceCap is a test hook: the check script settles each frozen graph at its full size.
  const capOf = () => options.forceCap || quality.state().cap;
  let appliedCap = 0;
  let lastQ = null;
  function applyQuality() {
    const q = quality.state();
    element.toggleAttribute('data-lite', !q.blur);
    if (!lastQ || lastQ.ratioStep !== q.ratioStep) applySize();
    const first = !lastQ;
    const changed = !first && (lastQ.blur !== q.blur || lastQ.ratioStep !== q.ratioStep || lastQ.cap !== q.cap);
    lastQ = q;
    const avail = source && source.nodes && source.nodes.id ? source.nodes.id.length : 0;
    if (g && Math.min(avail, capOf()) !== g.n) rebuild();
    if (changed) bus.emit('quality', { blur: q.blur, pixelRatio: ratio, cap: q.cap, p95: q.p95 });
  }

  // ---- graph ----
  let source = graph;
  function rebuild() {
    const cap = capOf();
    const old = g;
    appliedCap = cap;
    g = normalize(source, cap);
    const pos = new Float32Array(g.n * 3);
    pos.set(g.pos);
    if (old) {
      for (let i = 0; i < g.n; i++) {
        const j = old.index.get(g.ids[i]);
        if (j !== undefined) pos.set(posArr.subarray(j * 3, j * 3 + 3), i * 3);
      }
    }
    posArr = new Float32Array(pos);
    hubIdx = hubs(g);
    selected = old && selected >= 0 && old.ids[selected] !== undefined && g.index.has(old.ids[selected]) ? g.index.get(old.ids[selected]) : -1;
    pathIdx = pathIds.map((id) => g.index.get(id)).filter((i) => i !== undefined);
    buildObjects();
    if (layoutMode === 'static') {
      useStatic();
    } else {
      startWorker(pos);
    }
    fitCamera();
  }

  let pathIds = [];

  // ---- per frame ----
  const frameMs = [];
  let lastT = 0;
  let pulsePhase = 0;
  let calls = 0;
  let framesSinceLabels = 99;
  const v = new Vector3();

  function gather(links, out, arr) {
    for (let k = 0; k < links.length; k += 2) {
      const a = links[k] * 3;
      const b = links[k + 1] * 3;
      const o = k * 3;
      out[o] = arr[a]; out[o + 1] = arr[a + 1]; out[o + 2] = arr[a + 2];
      out[o + 3] = arr[b]; out[o + 4] = arr[b + 1]; out[o + 5] = arr[b + 2];
    }
  }

  function uploadPositions() {
    sharedPos.attr.array.set(posArr);
    sharedPos.attr.needsUpdate = true;
    gather(g.newsLinks, objs.news.geometry.getAttribute('position').array, posArr);
    objs.news.geometry.getAttribute('position').needsUpdate = true;
    gather(g.kseiLinks, objs.ksei.geometry.getAttribute('position').array, posArr);
    objs.ksei.geometry.getAttribute('position').needsUpdate = true;
    const hp = objs.halo.geometry.getAttribute('position').array;
    for (let k = 0; k < haloIdx.length; k++) {
      const i = haloIdx[k] * 3;
      hp[k * 3] = posArr[i]; hp[k * 3 + 1] = posArr[i + 1]; hp[k * 3 + 2] = posArr[i + 2];
    }
    objs.halo.geometry.getAttribute('position').needsUpdate = true;
    const pp = objs.path.geometry.getAttribute('position').array;
    for (let k = 0; k + 1 < pathIdx.length; k++) {
      const a = pathIdx[k] * 3;
      const b = pathIdx[k + 1] * 3;
      const o = k * 6;
      pp[o] = posArr[a]; pp[o + 1] = posArr[a + 1]; pp[o + 2] = posArr[a + 2];
      pp[o + 3] = posArr[b]; pp[o + 4] = posArr[b + 1]; pp[o + 5] = posArr[b + 2];
    }
    objs.path.geometry.getAttribute('position').needsUpdate = true;
    posDirty = false;
  }

  function movePulses() {
    const P = objs.pulses.geometry.getAttribute('position').count;
    const segs = pathIdx.length - 1;
    if (P === 0 || segs < 1) return;
    const arr = objs.pulses.geometry.getAttribute('position').array;
    for (let k = 0; k < P; k++) {
      const t = (((k / P) + pulsePhase) % 1) * segs;
      const s = Math.min(segs - 1, Math.floor(t));
      const f = t - s;
      const a = pathIdx[s] * 3;
      const b = pathIdx[s + 1] * 3;
      arr[k * 3] = posArr[a] + (posArr[b] - posArr[a]) * f;
      arr[k * 3 + 1] = posArr[a + 1] + (posArr[b + 1] - posArr[a + 1]) * f;
      arr[k * 3 + 2] = posArr[a + 2] + (posArr[b + 2] - posArr[a + 2]) * f;
    }
    objs.pulses.geometry.getAttribute('position').needsUpdate = true;
  }

  function project(i, out) {
    v.set(posArr[i * 3], posArr[i * 3 + 1], posArr[i * 3 + 2]).project(camera);
    out.x = (v.x * 0.5 + 0.5) * width;
    out.y = (-v.y * 0.5 + 0.5) * height;
    out.z = v.z;
    return out;
  }

  function sizePx(i) {
    tmp.set(posArr[i * 3], posArr[i * 3 + 1], posArr[i * 3 + 2]).applyMatrix4(camera.matrixWorldInverse);
    const scale = height / (2 * Math.tan((FOV * Math.PI) / 360));
    const px = (nodeSize[i] * scale) / Math.max(-tmp.z, 1);
    return Math.min(NODE_MAX_PX, Math.max(NODE_MIN_PX, px));
  }

  function updateLabels() {
    framesSinceLabels = 0;
    const want = [];
    const seen = new Set();
    const add = (i, prio) => {
      if (i < 0 || i >= g.n || seen.has(i)) return;
      seen.add(i);
      want.push({ i, prio });
    };
    add(selected, 0);
    add(g.seed, 1);
    for (const i of pathIdx) add(i, 2);
    for (const i of hubIdx) add(i, 3);
    const rest = Array.from({ length: g.n }, (_, i) => i).sort((a, b) => g.degree[b] - g.degree[a] || a - b).slice(0, 40);
    for (const i of rest) add(i, 4);
    const cands = [];
    const p = { x: 0, y: 0, z: 0 };
    for (const w of want) {
      project(w.i, p);
      if (p.z > 1) continue;
      cands.push({ x: p.x, y: p.y, r: sizePx(w.i) / 2, text: g.names[w.i], id: g.ids[w.i] });
    }
    labels.place(cands, width, height, phone ? 8 : 16);
  }

  function frame(t) {
    raf = requestAnimationFrame(frame);
    if (dead || fell || !g) return;
    if (gl.isContextLost()) return;
    const dt = lastT ? t - lastT : 16.7;
    lastT = t;
    if (!document.hidden && dt < 250 && dt > 0) {
      frameMs.push(dt);
      if (frameMs.length > 240) frameMs.shift();
      if (quality.sample(dt)) applyQuality();
    }
    let moved = false;
    if (!reduced) {
      if (!interacted) {
        yaw += dt * 0.00002; // about 0.02 rad/s
        moved = true;
      }
      if (pathIdx.length > 1) {
        pulsePhase = (pulsePhase + dt * 0.00025) % 1;
        moved = true;
      }
    }
    if (!moved && !dirty && !posDirty) return;
    if (posDirty) uploadPositions();
    if (pathIdx.length > 1) movePulses();
    placeCamera();
    renderer.info.reset();
    renderer.render(scene, camera);
    calls = renderer.info.render.calls;
    dirty = false;
    if (++framesSinceLabels >= 6) updateLabels();
  }

  // ---- pointer ----
  const pointers = new Map();
  let downAt = 0;
  let downXY = null;
  let travel = 0;
  let pinchStart = 0;
  let lastTapId = null;
  let dragNode = -1;
  let dragMoved = false;
  const ndc = new Vector3();

  // Drag a node: it follows the pointer on the plane it already sits in, and the layout pulls its neighbours after it.
  function dragTo(i, clientX, clientY) {
    const r = canvas.getBoundingClientRect();
    v.set(posArr[i * 3], posArr[i * 3 + 1], posArr[i * 3 + 2]).project(camera);
    ndc.set(((clientX - r.left) / width) * 2 - 1, -((clientY - r.top) / height) * 2 + 1, v.z).unproject(camera);
    posArr[i * 3] = ndc.x; posArr[i * 3 + 1] = ndc.y; posArr[i * 3 + 2] = ndc.z;
    if (worker) worker.postMessage({ type: 'pin', i, x: ndc.x, y: ndc.y, z: ndc.z });
    settled = false;
    posDirty = true;
    dirty = true;
  }

  function pick(px, py) {
    let best = -1;
    let bestD = Infinity;
    const p = { x: 0, y: 0, z: 0 };
    for (let i = 0; i < g.n; i++) {
      project(i, p);
      if (p.z > 1) continue;
      const r = Math.max(14, sizePx(i) / 2 + 6);
      const d = Math.hypot(p.x - px, p.y - py);
      if (d <= r && d - p.z * 4 < bestD) {
        best = i;
        bestD = d - p.z * 4;
      }
    }
    return best;
  }

  function nodeInfo(i) {
    return { id: g.ids[i], name: g.names[i], type: g.types[i], index: i, degree: g.degree[i] };
  }

  function setSelected(i) {
    if (selected >= 0) nodeSize[selected] = baseSize(selected);
    selected = i;
    if (i >= 0) nodeSize[i] = baseSize(i) * 1.7;
    const sz = objs.nodes.geometry.getAttribute('size');
    sz.needsUpdate = true;
    refreshHalos();
    posDirty = true;
    dirty = true;
  }

  function onDown(e) {
    canvas.setPointerCapture && canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 1) {
      downAt = performance.now();
      downXY = { x: e.clientX, y: e.clientY };
      travel = 0;
      const r = canvas.getBoundingClientRect();
      dragNode = g && g.n ? pick(e.clientX - r.left, e.clientY - r.top) : -1;
      dragMoved = false;
    } else if (pointers.size === 2) {
      const [a, b] = Array.from(pointers.values());
      pinchStart = Math.hypot(a.x - b.x, a.y - b.y);
    }
  }

  function onMove(e) {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.x;
    const dy = e.clientY - p.y;
    p.x = e.clientX;
    p.y = e.clientY;
    if (pointers.size === 1) {
      travel += Math.abs(dx) + Math.abs(dy);
      if (dragNode >= 0 && travel > TAP_PX) {
        dragMoved = true;
        dragTo(dragNode, e.clientX, e.clientY);
      } else if (travel > TAP_PX) {
        interacted = true;
        yaw -= dx * 0.006;
        pitch = Math.max(-1.4, Math.min(1.4, pitch + dy * 0.006));
        dirty = true;
      }
    } else if (pointers.size === 2) {
      const [a, b] = Array.from(pointers.values());
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinchStart > 0 && d > 0) {
        interacted = true;
        dist = Math.min(2400, Math.max(60, dist * (pinchStart / d)));
        pinchStart = d;
        dirty = true;
      }
    }
  }

  function onUp(e) {
    const had = pointers.delete(e.pointerId);
    if (!had || pointers.size > 0) return;
    if (dragMoved && dragNode >= 0) {
      if (worker) worker.postMessage({ type: 'unpin', i: dragNode });
      dragNode = -1;
      dragMoved = false;
      return;
    }
    dragNode = -1;
    if (travel <= TAP_PX && performance.now() - downAt < TAP_MS && downXY) {
      const r = canvas.getBoundingClientRect();
      const i = pick(e.clientX - r.left, e.clientY - r.top);
      if (i >= 0) {
        const again = i === selected && lastTapId === g.ids[i];
        setSelected(i);
        lastTapId = g.ids[i];
        bus.emit(again ? 'expand' : 'select', nodeInfo(i));
      }
    }
  }

  function onWheel(e) {
    e.preventDefault();
    interacted = true;
    dist = Math.min(2400, Math.max(60, dist * Math.exp(e.deltaY * 0.0012)));
    dirty = true;
  }

  function onDbl(e) {
    const r = canvas.getBoundingClientRect();
    const i = pick(e.clientX - r.left, e.clientY - r.top);
    if (i >= 0) {
      setSelected(i);
      lastTapId = g.ids[i];
      bus.emit('expand', nodeInfo(i));
    }
  }

  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', onUp);
  canvas.addEventListener('wheel', onWheel, { passive: false });
  canvas.addEventListener('dblclick', onDbl);

  // ---- context loss: > 2.5 s without a restore is a fallback ----
  canvas.addEventListener('webglcontextlost', (e) => {
    e.preventDefault();
    clearTimeout(lostTimer);
    lostTimer = setTimeout(() => {
      if (gl.isContextLost()) fallback('context-lost');
    }, FALLBACK_AFTER_MS);
  });
  canvas.addEventListener('webglcontextrestored', () => {
    clearTimeout(lostTimer);
    dirty = true;
    posDirty = true;
  });

  let ro = null;
  if (typeof ResizeObserver === 'function') {
    ro = new ResizeObserver(() => applySize());
    ro.observe(element);
  }

  // ---- start: sizes, graph, shader pre-warm ----
  applySize();
  rebuild();
  applyQuality();
  placeCamera();
  try {
    // Pre-warm every program at mount (even the ones whose object is hidden now), so no frame hitches later.
    const hidden = Object.values(objs).filter((o) => !o.visible);
    for (const o of hidden) o.visible = true;
    renderer.compile(scene, camera);
    for (const o of hidden) o.visible = false;
  } catch (e) {
    // a failed compile surfaces in the render path, not as a throw at the caller
  }
  raf = requestAnimationFrame(frame);

  return handle();

  function handle() {
    return {
      on: bus.on,
      select(id) {
        if (!g || fell) return;
        const i = g.index.get(id);
        if (i !== undefined) setSelected(i);
      },
      setPath(ids) {
        pathIds = Array.isArray(ids) ? ids.slice() : [];
        if (!g || fell) return;
        pathIdx = pathIds.map((id) => g.index.get(id)).filter((i) => i !== undefined);
        refreshHalos();
        refreshPath();
        posDirty = true;
        dirty = true;
      },
      update(next) {
        if (fell || dead) return;
        source = next;
        rebuild();
      },
      // SYS-356: colour by 'type' or by 'cluster'.
      setColor(mode) {
        colorMode = mode === 'cluster' ? 'cluster' : 'type';
        if (!g || fell || !objs) return;
        const col = objs.nodes.geometry.getAttribute('color');
        for (let i = 0; i < g.n; i++) col.array.set(colorFor(i), i * 3);
        col.needsUpdate = true;
        dirty = true;
      },
      // SYS-356: { gravity: 0..1, stretch: 0..1 (0.5 as built), frozen: bool }.
      setPhysics(p) {
        if (fell || dead || !p) return;
        for (const k of ['gravity', 'stretch', 'frozen']) if (p[k] !== undefined) physics[k] = p[k];
        if (worker) worker.postMessage(Object.assign({ type: 'params' }, physics));
      },
      // SYS-356: start the layout again from the graph's own x,y and the default physics.
      reset() {
        if (!g || fell || dead) return;
        physics.gravity = 0; physics.stretch = 0.5; physics.frozen = false;
        interacted = false;
        posArr.set(g.pos);
        if (layoutMode === 'static') useStatic(); else startWorker(new Float32Array(g.pos));
        posDirty = true;
        fitCamera();
      },
      // SYS-356: where a node is on screen now (CSS px inside the element), so a check can tap it.
      screenPos(id) {
        if (!g || fell || dead) return null;
        const i = g.index.get(id);
        if (i === undefined) return null;
        const p = project(i, { x: 0, y: 0, z: 0 });
        return {
          x: p.x, y: p.y, r: sizePx(i) / 2,
          visible: p.z <= 1 && p.x >= 0 && p.y >= 0 && p.x <= width && p.y <= height,
        };
      },
      // SYS-356: bring a node to the middle of the view and a little closer.
      focus(id) {
        if (!g || fell || dead) return;
        const i = g.index.get(id);
        if (i === undefined) return;
        target.set(posArr[i * 3], posArr[i * 3 + 1], posArr[i * 3 + 2]);
        dist = Math.max(120, Math.min(dist, 420));
        interacted = true;
        dirty = true;
      },
      resize() {
        if (!fell) applySize();
      },
      stats() {
        const q = quality.state();
        return {
          nodes: g ? g.n : 0,
          available: g ? g.available : 0,
          links: g ? g.kind.length : 0,
          cap: capOf(),
          blur: q.blur,
          pixelRatio: ratio,
          drawCalls: calls,
          floatRenderTargets: 0, // the engine creates no render target at all (no EffectComposer)
          labelCollisions: fell || !g ? 0 : labels.collisions(),
          labelsShown: fell || !g ? 0 : labels.count(),
          tickP95: p95(tickMs),
          ticks,
          frameP95: p95(frameMs),
          yaw,
          pulsePhase,
          layout: layoutMode,
          settled,
          reducedMotion: reduced,
          fallback: fell,
          webgl: gl ? 'webgl2' : null,
          selected: g && selected >= 0 ? g.ids[selected] : null,
        };
      },
      destroy() {
        dead = true;
        cancelAnimationFrame(raf);
        clearTimeout(lostTimer);
        if (worker) worker.terminate();
        if (ro) ro.disconnect();
        if (gl) {
          disposeObjs();
          renderer.dispose();
          labels.destroy();
          canvas.remove();
        }
      },
    };
  }
}
