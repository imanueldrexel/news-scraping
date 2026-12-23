// Adaptive quality from measured frames, never from a device name (ADR-057).
// A window of frame times is judged by its p95: > 24 ms drops the glass blur, > 34 ms also lowers the pixel
// ratio, and good frames step the node cap 300 -> 600 -> 1,000 (phone) / 2,000 (desktop).
export const BLUR_MS = 24;
export const RATIO_MS = 34;
export const WINDOW = 30;
export const RATIO_STEPS = [1, 0.75, 0.5];

export function capsFor(phone) {
  return [300, 600, phone ? 1000 : 2000];
}

export function p95(values) {
  if (!values.length) return 0;
  const s = values.slice().sort((a, b) => a - b);
  return s[Math.max(0, Math.ceil(0.95 * s.length) - 1)];
}

export function createQuality({ phone = false, window: size = WINDOW } = {}) {
  const caps = capsFor(phone);
  const st = { blur: true, ratioStep: 0, capStep: 0 };
  let frames = [];
  let last = 0;

  function judge(p) {
    last = p;
    if (p > RATIO_MS) {
      st.blur = false;
      st.ratioStep = Math.min(st.ratioStep + 1, RATIO_STEPS.length - 1);
      st.capStep = Math.max(0, st.capStep - 1);
    } else if (p > BLUR_MS) {
      st.blur = false;
    } else if (st.capStep < caps.length - 1) {
      st.capStep += 1;
    }
  }

  return {
    // Feed one frame time (ms). Returns true when a full window was judged and the state may have changed.
    sample(ms) {
      frames.push(ms);
      if (frames.length < size) return false;
      judge(p95(frames));
      frames = [];
      return true;
    },
    state() {
      return { blur: st.blur, ratioStep: st.ratioStep, ratio: RATIO_STEPS[st.ratioStep], cap: caps[st.capStep], p95: last };
    },
    caps,
  };
}
