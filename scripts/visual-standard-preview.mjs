// Production CSS and real API handlers with an owned synthetic database; no worker or external credentials.
import {spawn,spawnSync} from 'node:child_process';
import {readFileSync,mkdirSync,mkdtempSync,existsSync,cpSync} from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
const root=process.cwd(),audit=process.env.VISUAL_AUDIT_DIRECTORY??'visual-audit-20261109';
if(!['visual-audit-20261109','business-process-review-20261111'].includes(audit))throw Error('Use an owned audit directory');
const manifest=JSON.parse(readFileSync(path.join(root,'artifacts',audit,'candidate.json'),'utf8'));
const candidate=path.resolve(root,manifest.candidate),bundle=path.join(candidate,'apps/web/.next/standalone/apps/web');
if(!candidate.startsWith(path.join(root,'.tools/public-demo/candidate-'))||!existsSync(path.join(bundle,'server.js')))throw Error('An owned production candidate is required');
for(const port of [3131,3132,8891])await new Promise((resolve,reject)=>{const check=net.createServer();check.once('error',reject);check.listen(port,'127.0.0.1',()=>check.close(resolve))});
cpSync(path.join(candidate,'apps/web/public'),path.join(bundle,'public'),{recursive:true});
cpSync(path.join(candidate,'apps/web/.next/static'),path.join(bundle,'.next/static'),{recursive:true});
const runtime=path.join(root,'artifacts',audit,'runtime');mkdirSync(runtime,{recursive:true,mode:0o700});
const directory=mkdtempSync(path.join(runtime,'preview-'));
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'true',WEB_ORIGIN:'http://127.0.0.1:3131',COOKIE_SECURE:'false',PORT:'3132',HOSTNAME:'127.0.0.1',REQUEST_LIMITS_ENABLED:'false',TELEGRAM_REPORT_MENU_ENABLED:'false'};
for(const key of Object.keys(env))if(/^(WB_|OZON_|YANDEX_|TELEGRAM_)/.test(key)||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','TEST_DATABASE_URL'].includes(key))delete env[key];
const fixture=spawnSync(path.join(root,'.venv/bin/python'),['scripts/visual_standard_fixture.py',path.join(directory,'fixture.db')],{cwd:root,env,stdio:'inherit'});
if(fixture.status!==0)process.exit(fixture.status??1);
const children=[];let stopped=false;
const gateway=http.createServer((request,response)=>{
 const api=request.url.startsWith('/api/');
 const upstream=http.request({hostname:'127.0.0.1',port:api?8891:3132,path:api?request.url.slice(4):request.url,method:request.method,headers:request.headers},remote=>{response.writeHead(remote.statusCode,remote.headers);remote.pipe(response)});
 upstream.on('error',()=>{if(!response.headersSent)response.writeHead(502);response.end('Preview unavailable')});request.pipe(upstream);
});
function stop(){if(stopped)return;stopped=true;gateway.close();for(const child of children)if(child.exitCode===null)try{process.kill(-child.pid,'SIGTERM')}catch(error){if(error.code!=='ESRCH')throw error}}
for(const signal of ['SIGINT','SIGTERM','exit'])process.on(signal,stop);
for(const [command,args,cwd] of [[path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8891','--no-access-log'],root],[process.execPath,[path.join(bundle,'server.js')],bundle]]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit',detached:true});children.push(child);child.on('exit',()=>{if(!stopped)stop()});
}
let ready=false;
for(let attempt=0;attempt<200;attempt++){try{if((await fetch('http://127.0.0.1:8891/health')).ok&&(await fetch('http://127.0.0.1:3132/login')).ok){ready=true;break}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}
if(!ready){stop();throw Error('Synthetic preview did not become ready')}
gateway.listen(3131,'127.0.0.1',()=>process.stdout.write('VISUAL_PREVIEW=http://127.0.0.1:3131\n'));
