// Isolated API/database and a gateway for a built candidate. No production writes.
import {spawn} from 'node:child_process';
import {mkdtempSync,existsSync} from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
const root=process.cwd(),candidate=path.resolve(process.argv[2]??''),bundle=path.join(candidate,'apps/web/.next/standalone/apps/web');
if(!candidate.startsWith(path.join(root,'.tools/public-demo/candidate-'))||!existsSync(path.join(bundle,'server.js')))throw new Error('A built candidate is required');
for(const port of [3103,3104,8877])await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve))});
const directory=mkdtempSync(path.join(root,'artifacts/test-tmp/calculation-preview-'));
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3103',COOKIE_SECURE:'false',PORT:'3104',HOSTNAME:'127.0.0.1',REQUEST_LIMIT_LOGIN_REQUESTS:'600'};
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')||['OPENAI_API_KEY','YANDEX_DISCOVERY_API_KEY','MARKETPLACE_REPORTS_DATABASE_URL','DEMO_DATABASE_URL'].includes(key))delete env[key];
const children=[];let stopped=false;
const gateway=http.createServer((request,response)=>{const api=request.url.startsWith('/api/');const upstream=http.request({hostname:'127.0.0.1',port:api?8877:3104,path:api?request.url.slice(4):request.url,method:request.method,headers:request.headers},remote=>{response.writeHead(remote.statusCode,remote.headers);remote.pipe(response)});upstream.on('error',()=>{response.writeHead(502);response.end('Preview unavailable')});request.pipe(upstream)});
function stop(){if(stopped)return;stopped=true;gateway.close();for(const child of children)if(child.exitCode===null)child.kill('SIGTERM')}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
const api=spawn(path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8877','--no-access-log'],{cwd:root,env,stdio:'inherit'});children.push(api);api.on('exit',()=>{if(!stopped)stop()});
let ready=false;for(let i=0;i<150;i++){try{if((await fetch('http://127.0.0.1:8877/health')).ok){ready=true;break}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}
if(!ready){stop();throw new Error('Synthetic API did not start')}
const web=spawn(process.execPath,[path.join(bundle,'server.js')],{cwd:bundle,env,stdio:'inherit'});children.push(web);web.on('exit',()=>{if(!stopped)stop()});
gateway.listen(3103,'127.0.0.1',()=>process.stdout.write('CALCULATION_PREVIEW=http://127.0.0.1:3103\n'));
