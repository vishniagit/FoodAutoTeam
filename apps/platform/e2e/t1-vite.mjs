import { createServer, preview } from 'vite';
import { existsSync } from 'node:fs';
const root = new URL('../', import.meta.url).pathname;
const base = process.env.TMPDIR;
if (!base?.startsWith('/tmp/codex-T1-')) throw new Error('T1 TMPDIR required');
process.env.P4_CACHE_DIR = base + '/vite-cache';
process.env.P4_API_ORIGIN = process.env.T1_READ_ONLY_STAND === 'true' ? '' : 'http://127.0.0.1:13191';
const isPreview = process.env.T1_PREVIEW === 'true';
const options = { root, server: { host: '127.0.0.1', port: 13190, strictPort: true }, preview: { host: '127.0.0.1', port: 13190, strictPort: true } };
const server = isPreview ? await preview(options) : await createServer(options);
if (!isPreview) await server.listen();
const timer = setInterval(async () => {
  if (existsSync(base + '/stop-vite')) { clearInterval(timer); if (isPreview) await new Promise(resolve => server.httpServer.close(resolve)); else await server.close(); process.exit(0); }
}, 300);
