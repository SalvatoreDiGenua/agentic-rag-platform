import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const frontend = fileURLToPath(new URL('../', import.meta.url));
const files = process.argv.slice(2).map((file) => resolve(file));
const result = spawnSync(
  process.execPath,
  [
    'node_modules/prettier/bin/prettier.cjs',
    '--write',
    '--ignore-unknown',
    ...files,
  ],
  { cwd: frontend, stdio: 'inherit' },
);

if (result.error) console.error(result.error.message);
process.exitCode = result.status ?? 1;
