// Local synthetic copy only. Never a deployment entrypoint or live write test.
import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {pythonRuntime} from './python-runtime.mjs';
const {python,pythonPath}=pythonRuntime();
const fixture=path.resolve('.tools/ui-fixtures/slimteam-v36-ui.db');
if(!existsSync(fixture))throw new Error('Prepare the isolated UI fixture first.');
const env={...process.env,PYTHONPATH:pythonPath,DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',DATABASE_URL:`sqlite:///${fixture.replaceAll('\\','/')}`,WEB_ORIGIN:'http://127.0.0.1:3001',COOKIE_SECURE:'false',NEXT_TELEMETRY_DISABLED:'1'};
const api=spawn(python,['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8765','--no-proxy-headers','--no-access-log'],{env,stdio:'inherit'});
const web=spawn(process.execPath,[path.resolve('apps/web/node_modules/next/dist/bin/next'),'start','--hostname','127.0.0.1','--port','3001'],{env,cwd:path.resolve('apps/web'),stdio:'inherit'});
let stopping=false;
function stop(){if(stopping)return;stopping=true;api.kill();web.kill();}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
for(const child of [api,web])child.on('exit',stop);
