// SYS-355 (#729, ADR-057): the reproducible build of the /jaringan 3D engine. Developer-only; the server and pytest
// never need Node. Run from the repo root:
//   npm --prefix frontend/jaringan3d ci --ignore-scripts
//   npm --prefix frontend/jaringan3d run build      writes the committed outputs
//   npm --prefix frontend/jaringan3d run check      rebuilds into a temp directory, asserts the bytes match the
//                                                   committed files, then runs the Node tests
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const STATIC_REL = 'newscrawler/web/static';
const SRC_REL = 'frontend/jaringan3d';
const OUT_NAMES = ['jaringan3d.js', 'jaringan3d.worker.js', 'jaringan3d.LICENSES.txt'];
const BUILD_JSON = 'jaringan3d.build.json';
const LICENCES = {
  three: 'MIT', 'd3-force-3d': 'MIT', 'd3-binarytree': 'MIT', 'd3-octree': 'MIT',
  'd3-dispatch': 'ISC', 'd3-quadtree': 'ISC', 'd3-timer': 'ISC',
};

const sha = (buf) => createHash('sha256').update(buf).digest('hex');
const lf = (s) => s.replace(/\r\n?/g, '\n');
const readJson = (p) => JSON.parse(fs.readFileSync(p, 'utf8'));

// three.js ships every built-in shader (meshphysical, shadows, ...). The engine writes its own ShaderMaterials, so the
// built-in sources are replaced by empty strings, as in the approved v2 prototype. The colour-space helper that the
// program prefix of every ShaderMaterial calls stays.
const KEEP_SHADERS = /colorspace_pars_fragment\.glsl\.js$/;
const stripShaders = {
  name: 'strip-unused-three-shaders',
  setup(b) {
    b.onLoad({ filter: /three[\\/]src[\\/]renderers[\\/]shaders[\\/](ShaderChunk|ShaderLib)[\\/].*\.glsl\.js$/ }, (args) => (
      KEEP_SHADERS.test(args.path)
        ? { contents: fs.readFileSync(args.path, 'utf8'), loader: 'js' }
        : { contents: 'export default "";', loader: 'js' }
    ));
    // Library code only mentions a URL in warnings and comments; none is fetched, but none belongs in the bundle.
    b.onLoad({ filter: /node_modules[\\/]three[\\/]src[\\/].*\.js$/ }, (args) => {
      const text = fs.readFileSync(args.path, 'utf8')
        .replace(/https?:\/\/(?!www\.w3\.org\/)[^\s'"`)]*/g, '');
      return { contents: text, loader: 'js' };
    });
  },
};

async function bundle(entry, extra) {
  const res = await build({
    absWorkingDir: HERE,
    entryPoints: [entry],
    bundle: true,
    minify: true,
    write: false,
    format: 'iife',
    target: 'es2020',
    legalComments: 'none',
    charset: 'utf8',
    logLevel: 'silent',
    plugins: [stripShaders],
    ...extra,
  });
  return Buffer.from(lf(res.outputFiles[0].text));
}

function licences() {
  const out = [
    'Third-party software bundled into jaringan3d.js and jaringan3d.worker.js (SYS-355, ADR-057).',
    'Each package is listed with its version, its licence and its full licence text from the installed package.',
    '',
  ];
  for (const [name, licence] of Object.entries(LICENCES)) {
    const pkg = readJson(path.join(HERE, 'node_modules', name, 'package.json'));
    if (pkg.license !== licence) throw new Error(`${name}: expected licence ${licence}, found ${pkg.license}`);
    const text = lf(fs.readFileSync(path.join(HERE, 'node_modules', name, 'LICENSE'), 'utf8')).trim();
    out.push(`== ${name} ${pkg.version} (${licence}) ==`, text, '');
  }
  return Buffer.from(out.join('\n'));
}

function sourceFiles() {
  const found = [];
  const walk = (dir) => {
    for (const e of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
      if (e.name === 'node_modules') continue;
      const p = path.join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else found.push(path.relative(ROOT, p).split(path.sep).join('/'));
    }
  };
  walk(HERE);
  return found.filter((f) => f !== `${SRC_REL}/package-lock.json`);
}

function hashes(rels, base) {
  const o = {};
  for (const rel of rels.slice().sort()) o[rel] = sha(fs.readFileSync(path.join(base, rel)));
  return o;
}

async function buildAll(outDir) {
  const pkg = readJson(path.join(HERE, 'package.json'));
  const pins = { three: pkg.dependencies.three, 'd3-force-3d': pkg.dependencies['d3-force-3d'], esbuild: pkg.devDependencies.esbuild };
  for (const [name, v] of Object.entries(pins)) {
    if (!/^\d+\.\d+\.\d+$/.test(v)) throw new Error(`${name} must be an exact pin, found ${v}`);
    const have = readJson(path.join(HERE, 'node_modules', name, 'package.json')).version;
    if (have !== v) throw new Error(`${name}: installed ${have}, pinned ${v}; run npm ci --ignore-scripts`);
  }
  fs.mkdirSync(outDir, { recursive: true });
  const files = {
    'jaringan3d.js': await bundle('src/entry.js', { globalName: 'Jaringan3D' }),
    'jaringan3d.worker.js': await bundle('src/worker.js'),
    'jaringan3d.LICENSES.txt': licences(),
  };
  for (const [name, buf] of Object.entries(files)) fs.writeFileSync(path.join(outDir, name), buf);
  const lock = `${SRC_REL}/package-lock.json`;
  const manifest = {
    schema: 1,
    note: 'Generated by frontend/jaringan3d/build.mjs. Rebuild with: npm --prefix frontend/jaringan3d run build',
    ...pins,
    sources: hashes(sourceFiles(), ROOT),
    lockfile: hashes([lock], ROOT),
    outputs: Object.fromEntries(OUT_NAMES.map((n) => [`${STATIC_REL}/${n}`, sha(files[n])]).sort()),
  };
  const text = JSON.stringify(manifest, null, 2) + '\n';
  fs.writeFileSync(path.join(outDir, BUILD_JSON), text);
  return { files: { ...files, [BUILD_JSON]: Buffer.from(text) } };
}

const args = process.argv.slice(2);
if (args.includes('--check')) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'jaringan3d-check-'));
  let failed = false;
  try {
    const { files } = await buildAll(tmp);
    for (const [name, buf] of Object.entries(files)) {
      const committed = fs.readFileSync(path.join(ROOT, STATIC_REL, name));
      const same = Buffer.compare(buf, committed) === 0;
      console.log(`${same ? 'identical' : 'DIFFERENT'}  ${name}  ${buf.length} bytes  sha256 ${sha(buf)}`);
      if (!same) failed = true;
    }
    console.log(failed ? 'BUILD CHECK: FAIL (rebuild with npm run build)' : 'BUILD CHECK: byte-identical to the committed files');
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  if (failed) process.exit(1);
  const r = spawnSync(process.execPath, ['--test', 'test/*.test.mjs'], { cwd: HERE, stdio: 'inherit' });
  process.exit(r.status === null ? 1 : r.status);
} else {
  const { files } = await buildAll(path.join(ROOT, STATIC_REL));
  for (const [name, buf] of Object.entries(files)) console.log(`wrote ${STATIC_REL}/${name}  ${buf.length} bytes`);
}
