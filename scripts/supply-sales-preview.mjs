// Owned temporary database, API and web only. No worker or external credentials.
import {spawn,spawnSync} from 'node:child_process';
import {mkdtempSync,realpathSync,existsSync,readFileSync} from 'node:fs';
import path from 'node:path';
const root=process.cwd(),directory=mkdtempSync('/tmp/supply-sales-preview-');
const built=process.argv[2]==='--built'?realpathSync(process.argv[3]):null;
if(built&&(!built.startsWith(root+'/.tools/public-demo/portal-candidate-')||!existsSync(path.join(built,'apps/web/.next/BUILD_ID'))))throw new Error('An owned, successfully built portal candidate is required');
if(built){const rewrites=JSON.parse(readFileSync(path.join(built,'apps/web/.next/routes-manifest.json'),'utf8')).rewrites;const rules=Array.isArray(rewrites)?rewrites:Object.values(rewrites).flat();if(!rules.some(rule=>rule.source==='/api/:path*'&&rule.destination==='http://127.0.0.1:8884/:path*'))throw new Error('Build the candidate with API_URL=http://127.0.0.1:8884 before using synthetic data');}
const env={...process.env,PYTHONPATH:root,DATABASE_URL:'sqlite:///'+path.join(directory,'fixture.db'),DEMO_MODE:'true',DEMO_EXTENDED_DATA:'false',WEB_ORIGIN:'http://127.0.0.1:3114',COOKIE_SECURE:'false',REQUEST_LIMIT_LOGIN_REQUESTS:'600',API_URL:'http://127.0.0.1:8884',NEXT_DIST_DIR:'.next-supply-sales',NEXT_TELEMETRY_DISABLED:'1'};
if(built)env.NEXT_DIST_DIR='.next';
for(const key of Object.keys(env))if(key.startsWith('WB_')||key.startsWith('OZON_')||key.startsWith('YANDEX_')||key.startsWith('AUTOPILOT_')||['OPENAI_API_KEY','DEMO_DATABASE_URL','MARKETPLACE_REPORTS_DATABASE_URL','TEST_DATABASE_URL'].includes(key))delete env[key];
// Override the fixed .env.telegram reader with synthetic, non-working values.
env.TELEGRAM_BOT_TOKEN='000000000:synthetic_token_for_local_preview_only';
env.TELEGRAM_REPORT_CHAT_IDS='-100000000001:42';
env.MARKETPLACE_TENANT_ID='demo';
// The API can issue synthetic link codes; no worker is started to poll Telegram.
env.TELEGRAM_REPORT_MENU_ENABLED='true';
const prepared=spawnSync(path.join(root,'.venv/bin/python'),['-m','scripts.supply_sales_fixture',path.join(directory,'fixture.db')],{cwd:root,env,stdio:'inherit'});
if(prepared.status!==0)process.exit(prepared.status??1);
const children=[];let stopped=false;
function stop(){if(stopped)return;stopped=true;for(const child of children)if(child.exitCode===null)child.kill('SIGTERM')}
process.on('SIGINT',stop);process.on('SIGTERM',stop);
for(const [command,args,cwd] of [[path.join(root,'.venv/bin/python'),['-m','uvicorn','apps.api.main:app','--host','127.0.0.1','--port','8884','--no-access-log'],root],[process.execPath,[path.join(built??root,'apps/web/node_modules/next/dist/bin/next'),built?'start':'dev',...built?[]:['--webpack'],'--hostname','127.0.0.1','--port','3114'],path.join(built??root,'apps/web')]]){
 const child=spawn(command,args,{cwd,env,stdio:'inherit'});children.push(child);child.on('exit',()=>{if(!stopped)stop()});
}
process.stdout.write('SUPPLY_SALES_PREVIEW=http://127.0.0.1:3114\n');
