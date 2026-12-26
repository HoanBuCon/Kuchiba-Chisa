// Reproduces prototype/vendor/three/ (gitignored): node docs/design/ui-redesign/prototype/vendor/fetch-three.mjs [scratchDir]
// Packs the pinned official `three` package (MIT) in a scratch folder outside the repo and copies only the build, the
// loaders, their utils and the Draco decoder, so the decoder stays same-origin (Q25 CSP). Production adds `three` in Phase 2.
import { execFileSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const THREE_VERSION = '0.180.0';
const COPY = ['LICENSE', 'build', 'examples/jsm/loaders', 'examples/jsm/utils', 'examples/jsm/libs/draco', 'examples/jsm/libs/meshopt_decoder.module.js'];

const here = dirname(fileURLToPath(import.meta.url));
const target = join(here, 'three');
const scratch = process.argv[2] || mkdtempSync(join(tmpdir(), 'three-pack-'));
mkdirSync(scratch, { recursive: true });

const windows = process.platform === 'win32';
const tgz = execFileSync(windows ? 'npm.cmd' : 'npm', ['pack', `three@${THREE_VERSION}`, '--silent'], { cwd: scratch, encoding: 'utf8', shell: windows })
  .trim().split('\n').pop();
execFileSync('tar', ['-xzf', tgz], { cwd: scratch });

rmSync(target, { recursive: true, force: true });
for (const rel of COPY) {
  const src = join(scratch, 'package', rel);
  if (existsSync(src)) cpSync(src, join(target, rel), { recursive: true });
}
console.log(`three@${THREE_VERSION} -> ${target}`);
