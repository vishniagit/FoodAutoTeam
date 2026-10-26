// Isolated browser verification with a disposable database and no background workers.
import {spawn} from 'node:child_process';
import {mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import net from 'node:net';
const root=process.cwd();
for(const port of [18812,3112])await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve));});
const directory=mkdtempSync(path.join(tmpdir(),'module-visibility-preview-'));
const env={...process.env};
for(const key of Object.keys(env))if(/^(WB_|OZON_|YANDEX_|OPENAI_|AUTOPILOT_|OIDC_)/.test(key)||['DATABASE_URL','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','MARKETPLACE_TENANT_ID'].includes(key))delete env[key];
Object.assign(env,{PYTHONPATH:root,DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),WEB_ORIGIN:'http://127.0.0.1:3112',API_URL:'http://127.0.0.1:18812',COOKIE_SECURE:'false',NEXT_TELEMETRY_DISABLED:'1',NEXT_DIST_DIR:'.next-module-visibility',REQUEST_LIMIT_LOGIN_REQUESTS:'600'});
const api=spawn(path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','18812','--no-access-log'],{env,cwd:root,stdio:['ignore','ignore','inherit']});
const web=spawn(process.execPath,[path.join(root,'apps/web/node_modules/next/dist/bin/next'),'start','--hostname','127.0.0.1','--port','3112'],{env,cwd:path.join(root,'apps/web'),stdio:'inherit'});
let stopping=false;function stop(){if(stopping)return;stopping=true;api.kill('SIGTERM');web.kill('SIGTERM');}
process.on('SIGINT',stop);process.on('SIGTERM',stop);for(const child of [api,web])child.on('exit',stop);
