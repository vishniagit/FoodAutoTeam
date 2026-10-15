// Fresh synthetic database only. Never starts a worker or opens slimteam.db.
import {spawn} from 'node:child_process';
import {mkdtempSync,existsSync,cpSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import net from 'node:net';
import http from 'node:http';
const apiPort=Number(process.env.SMOKE_API_PORT||8765);
const webPort=apiPort===8765?3001:13001;
if(!Number.isInteger(apiPort)||apiPort<1024||apiPort>65535)throw new Error('Invalid synthetic API port');
import {pythonRuntime} from './python-runtime.mjs';

async function freePort(port){
  await new Promise((resolve,reject)=>{
    const server=net.createServer();
    server.once('error',()=>reject(new Error('Smoke port is occupied; existing servers are never reused.')));
    server.listen(port,'127.0.0.1',()=>server.close(resolve));
  });
}
for(const port of [...new Set([apiPort,webPort,3001])])await freePort(port);
if(!existsSync('apps/web/.next/BUILD_ID'))throw new Error('Build the production bundle before smoke.');
const bundle=path.resolve('apps/web/.next/standalone/apps/web');
if(!existsSync(path.join(bundle,'server.js')))throw new Error('Build the standalone production bundle before smoke.');
cpSync('apps/web/public',path.join(bundle,'public'),{recursive:true});
cpSync('apps/web/.next/static',path.join(bundle,'.next/static'),{recursive:true});
const fixture=path.join(mkdtempSync(path.join(tmpdir(),'slimteam-browser-')),'synthetic.db');
const runtime=process.env.CI?{python:'python',pythonPath:process.cwd()}:pythonRuntime();
const env={...process.env,PYTHONPATH:runtime.pythonPath,DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',
  // Every scenario signs in again; the production limit of 30 sign-ins a minute is for real users.
  REQUEST_LIMIT_LOGIN_REQUESTS:'600',
  DATABASE_URL:`sqlite:///${fixture.replaceAll('\\','/')}`,WEB_ORIGIN:'http://127.0.0.1:3001',COOKIE_SECURE:'false',NEXT_TELEMETRY_DISABLED:'1',PORT:String(webPort),HOSTNAME:'127.0.0.1'};
const children=[];
let stopping=false;
let gateway;
if(webPort!==3001){
  gateway=http.createServer((req,res)=>{
    const isAPI=(req.url||'').startsWith('/api/');
    const upstream=http.request({hostname:'127.0.0.1',port:isAPI?apiPort:webPort,path:isAPI?req.url.slice(4):req.url,method:req.method,headers:req.headers},response=>{res.writeHead(response.statusCode,response.headers);response.pipe(res);});
    upstream.on('error',()=>{res.writeHead(502);res.end('Synthetic service unavailable');});
    req.pipe(upstream);
  });
  gateway.listen(3001,'127.0.0.1');
}
function stop(code=0){
  if(stopping)return;
  stopping=true;
  gateway?.close();
  for(const child of children)if(child.exitCode===null)child.kill();
  process.exitCode=code;
}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
const api=spawn(runtime.python,['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port',String(apiPort),'--no-proxy-headers','--no-access-log'],{env,stdio:'inherit',windowsHide:true});
children.push(api);
api.on('error',()=>stop(1));
api.on('exit',code=>{if(!stopping)stop(code||1);});
let ready=false;
for(let attempt=0;attempt<100;attempt++){
  if(api.exitCode!==null)break;
  try{const response=await fetch(`http://127.0.0.1:${apiPort}/health`);if(response.ok){ready=true;break;}}catch{}
  await new Promise(resolve=>setTimeout(resolve,100));
}
if(!ready){stop(1);throw new Error('Synthetic API did not start.');}
const web=spawn(process.execPath,[path.join(bundle,'server.js')],{env,cwd:bundle,stdio:'inherit',windowsHide:true});
children.push(web);
web.on('error',()=>stop(1));web.on('exit',code=>{if(!stopping)stop(code||1);});
