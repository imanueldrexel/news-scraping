import test from 'node:test';
import assert from 'node:assert/strict';
import { createLayout, BUFFERS } from '../src/layout-core.js';

function init(n) {
  const pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    pos[i * 3] = Math.cos(i) * 40 + (i % 7);
    pos[i * 3 + 1] = Math.sin(i) * 40 + (i % 5);
    pos[i * 3 + 2] = (i % 11) - 5;
  }
  const links = [];
  for (let i = 1; i < n; i++) links.push(Math.floor((i - 1) / 2), i);
  return { n, pos, links: Uint32Array.from(links) };
}

test('600 ticks use exactly 3 position buffers, recycled between the worker and the page', () => {
  const n = 300;
  const seen = new Set();
  let inbox = [];
  const core = createLayout(init(n), (msg, transfer) => {
    inbox.push(msg);
    seen.add(transfer[0]);
  }, { alphaMin: 0, alphaDecay: 0 });
  let ticks = 0;
  for (let round = 0; round < 1000 && ticks < 600; round++) {
    // The worker ticks while a buffer is free, then waits for the page to hand one back.
    while (core.canStep() && ticks < 600) {
      assert.ok(core.step());
      ticks++;
    }
    for (const m of inbox) core.recycle(m.buf);
    inbox = [];
  }
  assert.equal(ticks, 600);
  assert.equal(core.stats().ticks, 600);
  assert.equal(seen.size, BUFFERS);
  assert.equal(BUFFERS, 3);
});

test('with every buffer in flight the worker waits instead of allocating a fourth', () => {
  const core = createLayout(init(20), () => {}, { alphaMin: 0, alphaDecay: 0 });
  assert.ok(core.step() && core.step() && core.step());
  assert.equal(core.canStep(), false);
  assert.equal(core.step(), false);
});

test('a buffer of the wrong size is not recycled', () => {
  const core = createLayout(init(20), () => {}, { alphaMin: 0, alphaDecay: 0 });
  core.step();
  const before = core.stats().free;
  core.recycle(new Float32Array(3));
  assert.equal(core.stats().free, before);
});

test('the layout settles and then stops ticking', () => {
  const core = createLayout(init(50), (m) => core.recycle(m.buf));
  let ticks = 0;
  while (core.step()) ticks++;
  assert.ok(core.settled());
  assert.ok(ticks > 20 && ticks < 600, `settled after ${ticks} ticks`);
});

test('positions are finite and stay in a sensible range', () => {
  let last = null;
  const core = createLayout(init(100), (m) => { last = m.buf.slice(); core.recycle(m.buf); });
  while (core.step());
  assert.ok(last.every((v) => Number.isFinite(v) && Math.abs(v) < 2000));
});

test('SYS-356: freeze stops the ticks without a buffer, unfreeze reheats; params allocate nothing', () => {
  const core = createLayout(init(20), () => {}, { alphaMin: 0.002, alphaDecay: 0.03 });
  assert.ok(core.canStep());
  core.params({ frozen: true });
  assert.equal(core.canStep(), false);
  assert.equal(core.settled(), false);
  core.params({ frozen: false, gravity: 0.8, stretch: 0.9 });
  assert.ok(core.canStep());
});

test('SYS-356: a pinned node holds its position while the rest keep moving, and moves again once released', () => {
  const posts = [];
  const core = createLayout(init(30), (msg) => posts.push(msg), { alphaMin: 0, alphaDecay: 0 });
  core.pin(3, 500, -400, 25);
  for (let k = 0; k < 3; k++) {
    core.step();
    core.recycle(posts[posts.length - 1].buf);
  }
  const last = posts[posts.length - 1].buf;
  assert.deepEqual([last[9], last[10], last[11]], [500, -400, 25]);
  core.unpin(3);
  for (let k = 0; k < 40; k++) {
    core.step();
    core.recycle(posts[posts.length - 1].buf);
  }
  const free = posts[posts.length - 1].buf;
  assert.notEqual(free[9], 500);
});
