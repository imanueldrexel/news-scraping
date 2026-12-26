import test from 'node:test';
import assert from 'node:assert/strict';
import { createQuality, p95, WINDOW } from '../src/quality.js';

function feed(q, ms, windows = 1) {
  for (let w = 0; w < windows; w++) for (let i = 0; i < WINDOW; i++) q.sample(ms);
  return q.state();
}

test('p95 of a window', () => {
  assert.equal(p95([]), 0);
  assert.equal(p95(Array.from({ length: 100 }, (_, i) => i + 1)), 95);
});

test('20 ms frames: glass blur stays, pixel ratio stays, the cap steps 300 -> 600 -> 2,000 on desktop', () => {
  const q = createQuality({ phone: false });
  assert.deepEqual([q.state().cap, q.state().blur, q.state().ratio], [300, true, 1]);
  assert.deepEqual([feed(q, 20).cap, q.state().blur, q.state().ratio], [600, true, 1]);
  assert.deepEqual([feed(q, 20).cap, q.state().blur, q.state().ratio], [2000, true, 1]);
  assert.equal(feed(q, 20).cap, 2000);
});

test('20 ms frames on a phone reach 1,000 and stop', () => {
  const q = createQuality({ phone: true });
  assert.equal(feed(q, 20, 1).cap, 600);
  assert.equal(feed(q, 20, 1).cap, 1000);
  assert.equal(feed(q, 20, 3).cap, 1000);
});

test('25 ms frames (p95 > 24) drop the glass blur and nothing else', () => {
  const q = createQuality({ phone: false });
  const s = feed(q, 25);
  assert.deepEqual([s.blur, s.ratio, s.cap], [false, 1, 300]);
  assert.equal(feed(q, 25, 3).ratio, 1);
});

test('35 ms frames (p95 > 34) also lower the pixel ratio, step by step, and hold the cap down', () => {
  const q = createQuality({ phone: false });
  feed(q, 20, 2); // cap 2000
  const s1 = feed(q, 35);
  assert.deepEqual([s1.blur, s1.ratio, s1.cap], [false, 0.75, 600]);
  const s2 = feed(q, 35);
  assert.deepEqual([s2.ratio, s2.cap], [0.5, 300]);
  assert.equal(feed(q, 35, 3).ratio, 0.5);
});

test('exactly 24 ms and 34 ms are not over the limits', () => {
  const q = createQuality({ phone: false });
  assert.equal(feed(q, 24).blur, true);
  const r = createQuality({ phone: false });
  const s = feed(r, 34);
  assert.deepEqual([s.blur, s.ratio], [false, 1]);
});
