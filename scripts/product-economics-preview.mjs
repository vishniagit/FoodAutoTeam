// Isolated finance UI preview. Uses a new fixture database and no sync worker.
import {spawn} from 'node:child_process';
import {mkdtempSync} from 'node:fs';
import path from 'node:path';
const root=process.cwd(),directory=mkdtempSync('/tmp/product-economics-preview-');
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3109',COOKIE_SECURE:'false',REQUEST_LIMIT_LOGIN_REQUESTS:'600',API_URL:'http://127.0.0.1:8879',NEXT_DIST_DIR:'.next-product-economics',NEXT_TELEMETRY_DISABLED:'1'};
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL'].includes(key))delete env[key];
const children=[];let stopped=false;
function stop(){if(stopped)return;stopped=true;for(const child of children)if(child.exitCode===null)child.kill('SIGTERM')}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
for(const [command,args,cwd] of [[path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8879','--no-access-log'],root],[process.execPath,[path.join(root,'apps/web/node_modules/next/dist/bin/next'),'dev','--webpack','--hostname','127.0.0.1','--port','3109'],path.join(root,'apps/web')]]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit'});children.push(child);child.on('exit',()=>{if(!stopped)stop()});
}
process.stdout.write('PRODUCT_ECONOMICS_PREVIEW=http://127.0.0.1:3109\n');
