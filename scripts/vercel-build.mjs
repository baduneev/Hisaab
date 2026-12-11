// Vercel runs this as the site's build ("vercel-build" in package.json).
// It first brings the database up to date with `alembic upgrade head`, so new code never goes
// live against an old schema. A failed migration fails the build, and Vercel keeps the current
// version live.
//
// Production and previews use different databases. Previews run unreleased code, so a preview
// build refuses to start when its settings point at the production database (recognised by the
// fingerprints below), and only then migrates its own preview database.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';

// SHA-256 of the production database's identity, so the repository does not carry its address:
// the Supabase project ref, and user@host:port/database of its direct and pooled URLs.
// After moving production to another database, replace these with the output of
// `node scripts/vercel-build.mjs --fingerprint` run with the new production settings loaded
// (for example from `vercel env pull --environment=production`).
const PRODUCTION_DATABASE = new Set([
  'a6a97e566fbfd0f8214871096b2a33e828f5fb295e6832694bdca86d2802025d',
  'af0ac4ebf1d700cc14816da6152dcc29f24356da8590484b7b51c28684c576bb',
  'ecead59cbc46f2ec9efde1abbf734059a4f8840de4e6f4a5df70afdc39948dfc',
]);

const sha256 = (text) => createHash('sha256').update(text).digest('hex');

export function databaseFingerprints(env) {
  const prints = [];
  if (env.SUPABASE_PROJECT_REF) prints.push(sha256(env.SUPABASE_PROJECT_REF));
  for (const key of ['POSTGRES_URL_NON_POOLING', 'POSTGRES_URL', 'DATABASE_URL']) {
    if (!env[key]) continue;
    try {
      const u = new URL(env[key]);
      prints.push(sha256(`${decodeURIComponent(u.username)}@${u.hostname}:${u.port || 5432}${u.pathname}`));
    } catch { /* not a URL; nothing to compare */ }
  }
  return prints;
}

export const usesProductionDatabase = (env) => databaseFingerprints(env).some((p) => PRODUCTION_DATABASE.has(p));

// npm is npm.cmd on Windows, which needs a shell to start.
const run = (cmd, args, env = process.env) => execFileSync(cmd, args, { stdio: 'inherit', env, shell: process.platform === 'win32' && cmd === 'npm' });

function python() {
  for (const cmd of ['python3', 'python']) {
    try { execFileSync(cmd, ['--version'], { stdio: 'ignore' }); return cmd; } catch { /* try the next one */ }
  }
  throw new Error('No Python found in the build image; cannot run database migrations.');
}

function migrate(url) {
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

function build(env) {
  const stage = env.VERCEL_ENV || 'unset';
  // Migrations need a direct connection; the pooled one can break DDL inside a transaction.
  const url = env.POSTGRES_URL_NON_POOLING || env.DATABASE_URL;
  if (stage === 'production') {
    if (!url) throw new Error('Production build has no POSTGRES_URL_NON_POOLING or DATABASE_URL; refusing to deploy without migrating.');
    migrate(url);
  } else if (stage === 'preview') {
    if (usesProductionDatabase(env)) {
      throw new Error('This preview is set to use the PRODUCTION database. Previews run unreleased code, so they must use the preview database: in Vercel, connect the production database to Production only and the preview database to Preview and Development.');
    }
    if (url) migrate(url);
    else console.log('Preview has no database configured; skipping migrations.');
  } else {
    console.log(`Skipping database migrations (VERCEL_ENV=${stage}).`);
  }
  run('npm', ['run', 'build']);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.includes('--fingerprint')) console.log(databaseFingerprints(process.env).join('\n'));
  else build(process.env);
}
