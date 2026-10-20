import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {loadEnvFile} from 'node:process';
import {pythonRuntime} from './python-runtime.mjs';
import {loadDatabaseEnv} from './database-env.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
loadDatabaseEnv(root);
const credentials=path.join(root, '.env.marketplaces');
if(existsSync(credentials))loadEnvFile(credentials);
const {python,pythonPath}=pythonRuntime(root);
// No demo seeding or API server is started by this cron entry point.
// No SQLite fallback: since the PostgreSQL cutover (19.10.2026) a missing .env.database must fail loudly,
// not quietly read the stale slimteam.db copy.
const database=process.env.DATABASE_URL || process.env.DEMO_DATABASE_URL;
if(!database)throw new Error('DATABASE_URL не задан: нет .env.database (см. docs/postgresql-production.txt)');
const env={...process.env,PYTHONPATH:pythonPath,DATABASE_URL:database};
const tenantIndex=process.argv.indexOf('--tenant');
if(tenantIndex>=0){
  const tenant=process.argv[tenantIndex+1];
  if(!tenant || tenant.startsWith('--'))throw new Error('--tenant requires an organization');
  env.MARKETPLACE_TENANT_ID=tenant;
}
const operation=process.argv[2] || 'tick';
// The per-minute tick appends to a log: each line gets a UTC time, idle ticks are not written.
const quiet=operation==='tick';
const child=spawnSync(python,['-m','apps.worker.marketplace_cron',operation],{cwd:root,env,stdio:quiet?['inherit','pipe','pipe']:'inherit',timeout:120000,encoding:'utf8'});
if(quiet){
  const at=new Date().toISOString();
  for(const [stream,text] of [[process.stdout,child.stdout],[process.stderr,child.stderr]])
    for(const line of (text||'').split('\n'))if(line.trim()&&line.trim()!=='{"processed": 0}')stream.write(at+' '+line+'\n');
}
if(child.error){process.stderr.write(new Date().toISOString()+' Marketplace cron failed to start or timed out.\n');process.exitCode=1;}
else process.exitCode=child.status ?? 1;
