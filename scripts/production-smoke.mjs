// Local production-bundle smoke only; this is not a deployment entrypoint.
import {spawn} from 'node:child_process';
import path from 'node:path';
import {pythonRuntime} from './python-runtime.mjs';
import {loadDatabaseEnv} from './database-env.mjs';
loadDatabaseEnv();
const {python,pythonPath}=pythonRuntime();
const env={...process.env,PYTHONPATH:pythonPath,DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',DATABASE_URL:process.env.DATABASE_URL || process.env.DEMO_DATABASE_URL || `sqlite:///${path.resolve('slimteam.db').replaceAll('\\','/')}`,WEB_ORIGIN:'http://127.0.0.1:3001',COOKIE_SECURE:'false',NEXT_TELEMETRY_DISABLED:'1'};
const api=spawn(python,['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8765','--no-proxy-headers','--no-access-log'],{env,stdio:'inherit'});
const webEnv={...env};
for(const key of ['DATABASE_URL','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','WB_API_TOKEN','OZON_CLIENT_ID','OZON_API_KEY','OPENAI_API_KEY','YANDEX_API_TOKEN', 'YANDEX_BUSINESS_ID', 'YANDEX_CAMPAIGN_IDS', 'YANDEX_DISCOVERY_API_KEY','YANDEX_DISCOVERY_FOLDER_ID'])delete webEnv[key];
const web=spawn(process.execPath,[path.resolve('apps/web/node_modules/next/dist/bin/next'),'start','--hostname','127.0.0.1','--port','3001'],{env:webEnv,cwd:path.resolve('apps/web'),stdio:'inherit'});
let stopping=false;
function stop(){if(stopping)return;stopping=true;api.kill();web.kill();}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
for(const child of [api,web])child.on('exit',stop);
