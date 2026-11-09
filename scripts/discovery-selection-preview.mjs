// Disposable research preview. No worker and no production database or credentials.
import {spawn} from 'node:child_process';
import {mkdirSync,mkdtempSync} from 'node:fs';
import path from 'node:path';
import net from 'node:net';
const root=process.cwd(),base=path.join(root,'artifacts/discovery-selection/runtime');mkdirSync(base,{recursive:true});
const directory=mkdtempSync(path.join(base,'preview-'));
for(const port of [8883,3113])await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve))});
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3113',COOKIE_SECURE:'false',REQUEST_LIMIT_LOGIN_REQUESTS:'600',API_URL:'http://127.0.0.1:8883',NEXT_DIST_DIR:'.next-discovery-selection',NEXT_TELEMETRY_DISABLED:'1',TELEGRAM_REPORT_MENU_ENABLED:'false',DISCOVERY_PROVIDER:'yandex'};
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','TELEGRAM_BOT_TOKEN','TELEGRAM_REPORT_BOT_TOKEN'].includes(key))delete env[key];
const children=[];let stopped=false;
function stop(){if(stopped)return;stopped=true;for(const child of children)if(child.exitCode===null){try{process.kill(-child.pid,'SIGTERM')}catch(error){if(error.code!=='ESRCH')throw error}}}
process.on('SIGINT',stop);process.on('SIGTERM',stop);process.on('exit',stop);
for(const [command,args,cwd] of [[path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8883','--no-access-log'],root],[process.execPath,[path.join(root,'apps/web/node_modules/next/dist/bin/next'),'dev','--webpack','--hostname','127.0.0.1','--port','3113'],path.join(root,'apps/web')]]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit',detached:true});children.push(child);child.on('exit',()=>{if(!stopped)stop()});
}
