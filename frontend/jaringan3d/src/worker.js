// Same-origin layout worker (a real file, never a blob). The page posts {type:'init'}, then hands buffers back
// with {type:'recycle'}.
import { createLayout } from './layout-core.js';

let core = null;
let timer = 0;
let settledSent = false;

function pump() {
  timer = 0;
  if (!core || !core.canStep()) {
    if (core && core.settled() && !settledSent) {
      settledSent = true;
      self.postMessage({ type: 'settled' });
    }
    return;
  }
  core.step();
  timer = setTimeout(pump, 0);
}

function wake() {
  if (!timer) timer = setTimeout(pump, 0);
}

self.onmessage = (e) => {
  const m = e.data;
  if (m.type === 'init') {
    clearTimeout(timer);
    timer = 0;
    settledSent = false;
    core = createLayout(m, (msg, transfer) => self.postMessage(msg, transfer));
    self.postMessage({ type: 'ready', n: m.n });
    wake();
  } else if (m.type === 'recycle' && core) {
    core.recycle(m.buf);
    wake();
  } else if (m.type === 'params' && core) {
    settledSent = false;
    core.params(m);
    wake();
  } else if (m.type === 'pin' && core) {
    settledSent = false;
    core.pin(m.i, m.x, m.y, m.z);
    wake();
  } else if (m.type === 'unpin' && core) {
    settledSent = false;
    core.unpin(m.i);
    wake();
  } else if (m.type === 'reheat' && core) {
    settledSent = false;
    core.reheat(m.alpha);
    wake();
  }
};
