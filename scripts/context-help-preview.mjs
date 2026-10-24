// Synthetic API/database and gateway for browser acceptance. No production data or workers.
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,existsSync,cpSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import http from 'node:http';
import net from 'node:net';
const root=process.cwd(),dist=process.env.HELP_DIST_DIR??'.next-context-help',bundle=path.join(root,'apps/web',dist,'standalone/apps/web');
if(!existsSync(path.join(bundle,'server.js')))throw new Error('Build the production bundle first');
for(const port of [3971,3972,8977])await new Promise((resolve,reject)=>{const server=net.createServer();server.once('error',reject);server.listen(port,'127.0.0.1',()=>server.close(resolve))});
cpSync(path.join(root,'apps/web/public'),path.join(bundle,'public'),{recursive:true});
cpSync(path.join(root,'apps/web',dist,'static'),path.join(bundle,dist,'static'),{recursive:true});
const directory=mkdtempSync(path.join(tmpdir(),'context-help-preview-'));
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3971',COOKIE_SECURE:'false',PORT:'3972',HOSTNAME:'127.0.0.1',REQUEST_LIMIT_LOGIN_REQUESTS:'600'};
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')||['OPENAI_API_KEY','YANDEX_DISCOVERY_API_KEY','MARKETPLACE_REPORTS_DATABASE_URL','DEMO_DATABASE_URL'].includes(key))delete env[key];
const children=[];let stopped=false;
const gateway=http.createServer((request,response)=>{const api=request.url.startsWith('/api/');const upstream=http.request({hostname:'127.0.0.1',port:api?8977:3972,path:api?request.url.slice(4):request.url,method:request.method,headers:request.headers},remote=>{response.writeHead(remote.statusCode,remote.headers);remote.pipe(response)});upstream.on('error',()=>{response.writeHead(502);response.end('Preview unavailable')});request.pipe(upstream)});
function stop(){if(stopped)return;stopped=true;gateway.close();for(const child of children)if(child.exitCode===null)child.kill('SIGTERM')}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
const api=spawn(path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8977','--no-access-log'],{cwd:root,env,stdio:'inherit'});children.push(api);api.on('exit',()=>{if(!stopped)stop()});
let ready=false;for(let i=0;i<150;i++){try{if((await fetch('http://127.0.0.1:8977/health')).ok){ready=true;break}}catch{}await new Promise(resolve=>setTimeout(resolve,100))}
if(!ready){stop();throw new Error('Synthetic API did not start')}
const publish=spawnSync(path.join(root,'.venv/bin/python'),['scripts/knowledge_blocks.py','--tenant','demo'],{cwd:root,env,stdio:'inherit'});
if(publish.status!==0){stop();throw new Error('Synthetic knowledge fixture failed')}
const web=spawn(process.execPath,[path.join(bundle,'server.js')],{cwd:bundle,env,stdio:'inherit'});children.push(web);web.on('exit',()=>{if(!stopped)stop()});
gateway.listen(3971,'127.0.0.1',()=>process.stdout.write('CONTEXT_HELP_PREVIEW=http://127.0.0.1:3971\n'));
