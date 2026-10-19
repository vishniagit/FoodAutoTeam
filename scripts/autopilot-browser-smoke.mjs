// An isolated production bundle and synthetic database; no worker or business keys.
import {spawn} from 'node:child_process';
import {mkdtempSync,cpSync,existsSync,mkdirSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import net from 'node:net';
import http from 'node:http';
import {pythonRuntime} from './python-runtime.mjs';

const ports={api:18765,web:18081,gateway:18080};
for(const port of Object.values(ports))await new Promise((resolve,reject)=>{
 const server=net.createServer();server.once('error',()=>reject(Error('Synthetic test port is occupied; existing services are never reused.')));
 server.listen(port,'127.0.0.1',()=>server.close(resolve));
});
const root=process.cwd(),source=path.resolve(process.env.SMOKE_WEB_STANDALONE||path.join(root,'apps/web/.next/standalone'));
if(!source.startsWith(root+path.sep))throw Error('Synthetic preview requires a bundle inside this workspace.');
if(!existsSync(path.join(source,'apps/web/server.js')))throw Error('Build the production bundle first.');
const work=mkdtempSync(path.join(tmpdir(),'foodautoteam-autopilot-'));
cpSync(source,path.join(work,'standalone'),{recursive:true});
const bundle=path.join(work,'standalone/apps/web');
const webSource=path.resolve(source,'../..');
cpSync(path.join(webSource,'public'),path.join(bundle,'public'),{recursive:true});
mkdirSync(path.join(bundle,'.next'),{recursive:true});
cpSync(path.join(webSource,'.next/static'),path.join(bundle,'.next/static'),{recursive:true});
const runtime=pythonRuntime(),env={...process.env};
for(const key of Object.keys(env))if(/^(WB_|OZON_|AUTOPILOT_|YANDEX_|OPENAI_)/.test(key)||['DATABASE_URL','DEMO_DATABASE_URL','TEST_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL'].includes(key))delete env[key];
Object.assign(env,{PYTHONPATH:runtime.pythonPath,DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',AUTO_MIGRATE:'true',
 DATABASE_URL:'sqlite:///'+path.join(work,'synthetic.db'),MARKETPLACE_REPORTS_DB:path.join(work,'reports.db'),
 MARKETPLACE_TENANT_ID:'demo',AUTOPILOT_LIVE_WRITES:'false',WEB_ORIGIN:'http://127.0.0.1:'+ports.gateway,
 COOKIE_SECURE:'false',NEXT_TELEMETRY_DISABLED:'1',REQUEST_LIMIT_LOGIN_REQUESTS:'600',PORT:String(ports.web),HOSTNAME:'127.0.0.1'});
const children=[];let stopping=false;
const gateway=http.createServer((request,response)=>{
 const isAPI=(request.url||'').startsWith('/api/');
 const upstream=http.request({hostname:'127.0.0.1',port:isAPI?ports.api:ports.web,
  path:isAPI?request.url.slice(4):request.url,method:request.method,headers:request.headers},result=>{response.writeHead(result.statusCode,result.headers);result.pipe(response)});
 upstream.on('error',()=>{response.writeHead(502);response.end('Synthetic service unavailable')});request.pipe(upstream);
});
function stop(code=0){if(stopping)return;stopping=true;gateway.close();for(const child of children)if(child.exitCode===null)child.kill('SIGTERM');process.exitCode=code;}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
function start(command,args,options){const child=spawn(command,args,{env,stdio:'inherit',windowsHide:true,...options});children.push(child);child.on('error',()=>stop(1));child.on('exit',code=>{if(!stopping)stop(code||1)});return child;}
async function ready(url){for(let attempt=0;attempt<150;attempt++){try{if((await fetch(url)).ok)return}catch{}await new Promise(resolve=>setTimeout(resolve,100))}throw Error('Synthetic service did not start');}
try{
 start(runtime.python,['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port',String(ports.api),'--no-proxy-headers','--no-access-log'],{cwd:root});
 await ready('http://127.0.0.1:'+ports.api+'/health');
 start(process.execPath,[path.join(bundle,'server.js')],{cwd:bundle});
 await ready('http://127.0.0.1:'+ports.web+'/login');
 gateway.listen(ports.gateway,'127.0.0.1');
}catch(error){stop(1);throw error;}
