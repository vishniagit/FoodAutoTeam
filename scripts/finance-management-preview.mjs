// Dedicated fixture and copied web source. No worker, live database or delivery.
import {spawn,spawnSync} from 'node:child_process';
import {cpSync,mkdirSync,mkdtempSync,symlinkSync} from 'node:fs';
import path from 'node:path';
import net from 'node:net';

const root=process.cwd(),base=path.join(root,'artifacts/finance-management/runtime');
mkdirSync(base,{recursive:true});
const directory=mkdtempSync(path.join(base,'preview-')),web=path.join(directory,'web');
for(const port of [8887,3117])await new Promise((resolve,reject)=>{
 const server=net.createServer();server.once('error',reject);
 server.listen(port,'127.0.0.1',()=>server.close(resolve));
});
cpSync(path.join(root,'apps/web'),web,{recursive:true,filter:source=>{
 const relative=path.relative(path.join(root,'apps/web'),source),name=path.basename(source);
 return !relative.split(path.sep).some(part=>part==='node_modules'||part.startsWith('.next'))
  && !name.startsWith('.env')&&!name.endsWith('.tsbuildinfo');
}});
symlinkSync(path.join(root,'apps/web/node_modules'),path.join(web,'node_modules'),'dir');
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),
 DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3117',COOKIE_SECURE:'false',
 REQUEST_LIMIT_LOGIN_REQUESTS:'600',API_URL:'http://127.0.0.1:8887',NEXT_DIST_DIR:'.next',
 NEXT_TELEMETRY_DISABLED:'1',TELEGRAM_REPORT_MENU_ENABLED:'false'};
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')
 ||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','TELEGRAM_BOT_TOKEN',
 'TELEGRAM_REPORT_BOT_TOKEN','TELEGRAM_REPORT_CHAT_ID','TEST_DATABASE_URL'].includes(key))delete env[key];
const fixture=spawnSync(path.join(root,'.venv/bin/python'),['scripts/finance_management_fixture.py',path.join(directory,'fixture.db')],{cwd:root,env,stdio:'inherit'});
if(fixture.status!==0)process.exit(fixture.status||1);
const children=[];let stopped=false;
function stop(){if(stopped)return;stopped=true;for(const child of children)if(child.exitCode===null){
 try{process.kill(-child.pid,'SIGTERM')}catch(error){if(error.code!=='ESRCH')throw error}
}}
process.on('SIGINT',stop);process.on('SIGTERM',stop);process.on('exit',stop);
for(const [command,args,cwd] of [
 [path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8887','--no-access-log'],root],
 [process.execPath,[path.join(root,'apps/web/node_modules/next/dist/bin/next'),'dev','--webpack','--hostname','127.0.0.1','--port','3117'],web],
]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit',detached:true});children.push(child);
 child.on('exit',()=>{if(!stopped)stop()});
}
process.stdout.write('FINANCE_MANAGEMENT_PREVIEW=http://127.0.0.1:3117\n');
