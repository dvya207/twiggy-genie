import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const raw = (process.env.VITE_API_BASE || '').trim();
if (!raw) {
  console.error(
    'VITE_API_BASE is required for the split Vercel deployment.\n' +
    'Set it in Vercel Project Settings -> Environment Variables to your public HTTPS backend origin, ' +
    'for example https://twiggy-genie-api-delta.vercel.app, then redeploy.'
  );
  process.exit(1);
}

let backend;
try {
  backend = new URL(raw);
} catch {
  console.error(`VITE_API_BASE must be a valid URL, got: ${raw}`);
  process.exit(1);
}
if (backend.protocol !== 'https:') {
  console.error(`VITE_API_BASE must use HTTPS for the Vercel deployment, got: ${raw}`);
  process.exit(1);
}
if (['localhost', '127.0.0.1', '0.0.0.0', '[::1]'].includes(backend.hostname)) {
  console.error(`VITE_API_BASE must be a public backend URL, not localhost, got: ${raw}`);
  process.exit(1);
}
if (backend.pathname !== '/' || backend.search || backend.hash) {
  console.error(`VITE_API_BASE must be an origin without a path, query or hash, got: ${raw}`);
  process.exit(1);
}

process.env.VITE_API_BASE = backend.origin;
const viteBin = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url));
const result = spawnSync(process.execPath, [viteBin, 'build'], { stdio: 'inherit', env: process.env });
process.exit(result.status ?? 1);
