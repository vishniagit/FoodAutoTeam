import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import {networkInterfaces} from 'node:os';
import {loadEnvFile} from 'node:process';
import {loadDatabaseEnv} from './database-env.mjs';
loadDatabaseEnv();
const marketplaceEnv = path.resolve('.env.marketplaces');
if (existsSync(marketplaceEnv)) loadEnvFile(marketplaceEnv);
const designEnv = path.resolve('.env.design');
if (existsSync(designEnv)) loadEnvFile(designEnv);
const discoveryEnv = path.resolve('.env.discovery');
if (existsSync(discoveryEnv)) loadEnvFile(discoveryEnv);
import {pythonRuntime} from './python-runtime.mjs';
const {python,pythonPath}=pythonRuntime();
const lan = process.argv.includes('--lan');
const webHost = lan ? '0.0.0.0' : '127.0.0.1';
const origins = new Set(['http://127.0.0.1:3000', 'http://localhost:3000']);
if (lan) {
  for (const addresses of Object.values(networkInterfaces())) {
    for (const address of addresses || []) {
      if (address.family === 'IPv4' && !address.internal) origins.add(`http://${address.address}:3000`);
    }
  }
}
if (process.env.WEB_ORIGIN) {
  for (const origin of process.env.WEB_ORIGIN.split(',')) if (origin.trim()) origins.add(origin.trim());
}
if (!existsSync(python)) throw new Error('Сначала создайте .venv и установите apps/api/requirements.txt (см. README)');
const env = { ...process.env, PYTHONPATH:pythonPath, DEMO_MODE: 'true', DEMO_EXTENDED_DATA: 'true', DATABASE_URL: process.env.DATABASE_URL || process.env.DEMO_DATABASE_URL || `sqlite:///${path.resolve('slimteam.db').replaceAll('\\','/')}`, API_URL: 'http://127.0.0.1:8765', WEB_ORIGIN: [...origins].join(','), COOKIE_SECURE: 'false', NEXT_TELEMETRY_DISABLED: '1' };
const api = spawn(python, ['-m', 'uvicorn', 'apps.api.main:app', '--host', '127.0.0.1', '--port', '8765', '--no-proxy-headers', '--no-access-log'], { stdio: 'inherit', env });
const webEnv = {...env};
for (const key of ['DATABASE_URL', 'DEMO_DATABASE_URL', 'MARKETPLACE_REPORTS_DATABASE_URL', 'WB_API_TOKEN', 'OZON_CLIENT_ID', 'OZON_API_KEY', 'OPENAI_API_KEY', 'YANDEX_API_TOKEN', 'YANDEX_BUSINESS_ID', 'YANDEX_CAMPAIGN_IDS', 'YANDEX_DISCOVERY_API_KEY', 'YANDEX_DISCOVERY_FOLDER_ID']) delete webEnv[key];
// --webpack: Turbopack (Next 16 default) stalls on 'Compiling /login' with this tree (19.10.2026); webpack compiles it in ~30 s.
const web = spawn(process.execPath, [path.resolve('apps/web/node_modules/next/dist/bin/next'), 'dev', '--webpack', '--hostname', webHost], {cwd:path.resolve('apps/web'), stdio:'inherit', env: {...webEnv, WEB_ORIGIN: env.WEB_ORIGIN, NEXT_DIST_DIR: process.env.NEXT_DIST_DIR || '.next-dev'}});
process.stdout.write(`Открыть сайт: ${[...origins].join(', ')}\n`);
let stopping = false;
let worker;
let apiReady = false;
function stop() { if (stopping) return; stopping = true; api.kill(); web.kill(); worker?.kill(); }
process.on('SIGINT', stop); process.on('SIGTERM', stop);
for (const child of [api, web]) child.on('exit', stop);
for(let attempt=0;attempt<60&&!stopping;attempt++) {
  try { const response=await fetch('http://127.0.0.1:8765/health'); if(response.ok){apiReady=true;if(process.env.WORKER_EXTERNAL!=='true'){worker=spawn(python,['-m','apps.worker.main'],{stdio:'inherit',env});worker.on('spawn',()=>process.stdout.write(`Local worker PID=${worker.pid}\n`));worker.on('exit',stop);}break;} } catch {}
  await new Promise(resolve=>setTimeout(resolve,500));
}
if(!apiReady&&!stopping){process.stderr.write('API не готов: планировщик не запущен.\n');stop();process.exitCode=1;}
