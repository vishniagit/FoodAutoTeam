// Prepare all role sessions before visual GET requests acquire stand locks.
// Never print credentials or cookies; the output must stay in F6a's temp directory.
const {createRequire}=require('node:module');
const {readFileSync,writeFileSync,mkdirSync,chmodSync}=require('node:fs');
const {resolve}=require('node:path');
const {request}=createRequire(resolve(__dirname,'../../apps/platform/package.json'))('@playwright/test');
async function prepare() {
 const work=resolve(process.env.F6A_WORK_DIR||'/tmp/codex-F6a-work');
 if(!work.startsWith('/tmp/codex-F6a-'))throw new Error('Use a /tmp/codex-F6a-* work directory');
 mkdirSync(work,{recursive:true});
 const accounts=readFileSync('/home/vishnia/Foodautoteam-stand/accounts.env','utf8');
 const states={};
 for(const role of ['head','manager','designer']) {
  const context=await request.newContext();
  try {
   const line=accounts.split('\n').find(value=>value.startsWith(`STAND_${role.toUpperCase()}_PASSWORD=`));
   if(!line)throw new Error('Stand account missing');
   const password=line.slice(line.indexOf('=')+1).replace(/^["']|["']$/g,'');
   const response=await context.post('http://127.0.0.1:13110/api/auth/local/login',{
    timeout:20000,headers:{Origin:'http://127.0.0.1:13110'},data:{login:`stand-${role}`,password},
   });
   if(response.status()!==200)throw new Error(`Stand authentication ${role}: ${response.status()}`);
   states[role]=(await context.storageState()).cookies;
  } finally {await context.dispose();}
 }
 writeFileSync(`${work}/sessions.json`,JSON.stringify(states),{mode:0o600});
 chmodSync(`${work}/sessions.json`,0o600);
 console.log('Three stand role sessions prepared in the private temporary state file.');
}
prepare().catch(()=>{console.error('Stand role session preparation failed. Check the local stand and account permissions.');process.exitCode=1;});
