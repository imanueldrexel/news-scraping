// Cosmograph v2 look (approved prototype): night background with fog, four node colours, two link layers.
export const BG_TOP = '#06080f';
export const BG_BOTTOM = '#0b101d';
export const FOG_COLOR = '#0b101d';
export const FOG_DENSITY = 0.0016;

export const NODE_COLORS = {
  PERSON: '#d8a48f',
  issuer: '#7ca7d9',
  ORGANIZATION: '#72b5a8',
  LOCATION: '#9796b8',
};
export const NODE_COLOR_OTHER = '#8f97ab';

export const NEWS_COLOR = '#50668a';
export const NEWS_ALPHA = [0.12, 0.16];
export const KSEI_COLOR = '#d2a66d';
export const KSEI_ALPHA = [0.38, 0.5];
export const PATH_COLOR = '#f1e9d6';
export const HALO_COLOR = '#ecd6ab';

// A node is never smaller or larger on screen than these (CSS px, before the pixel ratio).
export const NODE_MIN_PX = 3;
export const NODE_MAX_PX = 22;
export const HALO_MAX_PX = 64;

export function colorOf(type) {
  return NODE_COLORS[type] || NODE_COLOR_OTHER;
}

export function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}
