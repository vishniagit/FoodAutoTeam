// Test a production bundle behind a gateway: every /api request goes to synthetic data.
import {spawn,spawnSync} from 'node:child_process';
import {readFileSync,mkdirSync,mkdtempSync} from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
const root=process.cwd(),report=JSON.parse(readFileSync(path.join(root,'artifacts/pnl-c1-c6-20261108/candidate.json'),'utf8'));
if(!report.build_passed)throw Error('A successfully built P&L candidate is required');
const candidate=path.resolve(root,report.candidate),bundle=path.join(candidate,'apps/web/.next/standalone/apps/web');
if(!candidate.startsWith(path.join(root,'.tools/public-demo/candidate-')))throw Error('Owned candidate required');
for(const port of [3121,3122,8889])await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve))});
const base=path.join(root,'artifacts/pnl-c1-c6-20261108/runtime');mkdirSync(base,{recursive:true});const directory=mkdtempSync(path.join(base,'preview-'));
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3121',COOKIE_SECURE:'false',PORT:'3122',HOSTNAME:'127.0.0.1',REQUEST_LIMIT_LOGIN_REQUESTS:'600',TELEGRAM_REPORT_MENU_ENABLED:'false'};
for(const key of Object.keys(env))if(/^(WB_|OZON_|YANDEX_|TELEGRAM_)/.test(key)||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','TEST_DATABASE_URL'].includes(key))delete env[key];
const fixture=spawnSync(path.join(root,'.venv/bin/python'),['scripts/pnl_tasks_fixture.py',path.join(directory,'fixture.db')],{cwd:root,env,stdio:'inherit'});if(fixture.status!==0)process.exit(fixture.status??1);
const children=[];let stopped=false;
const gateway=http.createServer((request,response)=>{const api=request.url.startsWith('/api/');const upstream=http.request({hostname:'127.0.0.1',port:api?8889:3122,path:api?request.url.slice(4):request.url,method:request.method,headers:request.headers},remote=>{response.writeHead(remote.statusCode,remote.headers);remote.pipe(response)});upstream.on('error',()=>{if(!response.headersSent)response.writeHead(502);response.end('Preview unavailable')});request.pipe(upstream)});
function stop(){if(stopped)return;stopped=true;gateway.close();for(const child of children)if(child.exitCode===null)try{process.kill(-child.pid,'SIGTERM')}catch(e){if(e.code!=='ESRCH')throw e}}
for(const signal of ['SIGINT','SIGTERM','exit'])process.on(signal,stop);
for(const [command,args,cwd] of [[path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8889','--no-access-log'],root],[process.execPath,[path.join(bundle,'server.js')],bundle]]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit',detached:true});children.push(child);child.on('exit',()=>{if(!stopped)stop()});
}
let ready=false;
for(let i=0;i<200;i++){try{if((await fetch('http://127.0.0.1:8889/health')).ok&&(await fetch('http://127.0.0.1:3122/login')).ok){ready=true;break}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}
if(!ready){stop();throw Error('Synthetic preview did not become ready')}
gateway.listen(3121,'127.0.0.1');
