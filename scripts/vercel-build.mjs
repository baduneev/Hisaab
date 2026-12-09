// Vercel runs this as the site's build ("vercel-build" in package.json).
// On production builds it first brings the database up to date with `alembic upgrade head`,
// so new code never goes live against an old schema. A failed migration fails the build, and
// Vercel keeps the current version live. Preview builds never touch the database.
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';

// npm is npm.cmd on Windows, which needs a shell to start.
const run = (cmd, args, env = process.env) => execFileSync(cmd, args, { stdio: 'inherit', env, shell: process.platform === 'win32' && cmd === 'npm' });

function python() {
  for (const cmd of ['python3', 'python']) {
    try { execFileSync(cmd, ['--version'], { stdio: 'ignore' }); return cmd; } catch { /* try the next one */ }
  }
  throw new Error('No Python found in the build image; cannot run database migrations.');
}

function migrate() {
  // Migrations need a direct connection; the pooled one can break DDL inside a transaction.
  const url = process.env.POSTGRES_URL_NON_POOLING || process.env.DATABASE_URL;
  if (!url) throw new Error('Production build has no POSTGRES_URL_NON_POOLING or DATABASE_URL; refusing to deploy without migrating.');
  const venv = join(tmpdir(), 'hisaab-migrate');
  const bin = join(venv, process.platform === 'win32' ? 'Scripts' : 'bin');
  if (!existsSync(bin)) run(python(), ['-m', 'venv', venv]);
  const py = join(bin, process.platform === 'win32' ? 'python.exe' : 'python');
  run(py, ['-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', 'requirements.txt']);
  const env = { ...process.env, DATABASE_URL: url };
  console.log('Database migrations: before');
  run(py, ['-m', 'alembic', 'current'], env);
  run(py, ['-m', 'alembic', 'upgrade', 'head'], env);
  console.log('Database migrations: after');
  run(py, ['-m', 'alembic', 'current'], env);
}

if (process.env.VERCEL_ENV === 'production') migrate();
else console.log(`Skipping database migrations (VERCEL_ENV=${process.env.VERCEL_ENV || 'unset'}).`);
run('npm', ['run', 'build']);
