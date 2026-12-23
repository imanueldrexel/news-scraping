// Hand-written ShaderMaterial sources (no three.js shader chunks: the build strips the built-in ones).
// FogExp2 is read through USE_FOG, which three defines for a material with `fog: true`.
const FOG_PARS = `
#ifdef USE_FOG
uniform vec3 fogColor;
uniform float fogDensity;
#endif
varying float vDepth;
`;

const FOG_APPLY = `
#ifdef USE_FOG
float fogF = 1.0 - exp(-fogDensity * fogDensity * vDepth * vDepth);
col = mix(col, fogColor, clamp(fogF, 0.0, 1.0));
#endif
`;

export const NODE_VERT = `
attribute vec3 color;
attribute float size;
uniform float uScale;
uniform float uMinPx;
uniform float uMaxPx;
varying vec3 vColor;
${FOG_PARS}
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  vDepth = -mv.z;
  gl_PointSize = clamp(size * uScale / max(-mv.z, 1.0), uMinPx, uMaxPx);
  vColor = color;
}`;

export const NODE_FRAG = `
precision highp float;
varying vec3 vColor;
${FOG_PARS}
void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c);
  if (d > 0.5) discard;
  vec3 col = vColor * (1.0 - 0.35 * smoothstep(0.25, 0.5, d));
  ${FOG_APPLY}
  gl_FragColor = vec4(col, 1.0);
}`;

export const HALO_VERT = `
attribute float size;
uniform float uScale;
uniform float uMaxPx;
uniform float uMinPx;
attribute vec3 color;
varying vec3 vColor;
${FOG_PARS}
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  vDepth = -mv.z;
  gl_PointSize = clamp(size * uScale / max(-mv.z, 1.0), uMinPx, uMaxPx);
  vColor = color;
}`;

export const HALO_FRAG = `
precision highp float;
varying vec3 vColor;
${FOG_PARS}
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  if (d > 1.0) discard;
  float a = pow(1.0 - d, 2.4) * 0.55;
  vec3 col = vColor;
  ${FOG_APPLY}
  gl_FragColor = vec4(col * a, 1.0);
}`;

export const LINE_VERT = `
attribute float alpha;
varying float vAlpha;
${FOG_PARS}
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  vDepth = -mv.z;
  vAlpha = alpha;
}`;

export const LINE_FRAG = `
precision highp float;
uniform vec3 uColor;
varying float vAlpha;
${FOG_PARS}
void main() {
  vec3 col = uColor;
  ${FOG_APPLY}
  gl_FragColor = vec4(col, vAlpha);
}`;

export const BG_VERT = `
void main() {
  gl_Position = vec4(position.xy, 0.9999, 1.0);
}`;

export const BG_FRAG = `
precision highp float;
uniform vec3 uTop;
uniform vec3 uBottom;
uniform vec2 uSize;
void main() {
  float t = clamp(gl_FragCoord.y / uSize.y, 0.0, 1.0);
  gl_FragColor = vec4(mix(uBottom, uTop, t), 1.0);
}`;
