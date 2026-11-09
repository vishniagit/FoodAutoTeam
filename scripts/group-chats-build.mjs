// Build a copied source tree so another running Next server keeps its artifacts.
import {cpSync,mkdirSync,mkdtempSync,symlinkSync,openSync,closeSync,writeFileSync} from 'node:fs';
import {spawn} from 'node:child_process';
import path from 'node:path';
const root=process.cwd(),base=path.join(root,'artifacts/group-chats/builds');
mkdirSync(base,{recursive:true});
const directory=mkdtempSync(path.join(base,'build-')),web=path.join(directory,'web');
cpSync(path.join(root,'apps/web'),web,{recursive:true,filter:source=>{
 const relative=path.relative(path.join(root,'apps/web'),source),name=path.basename(source);
 return !relative.split(path.sep).some(part=>part==='node_modules'||part.startsWith('.next'))
  &&!name.startsWith('.env')&&!name.endsWith('.tsbuildinfo');
}});
symlinkSync(path.join(root,'apps/web/node_modules'),path.join(web,'node_modules'),'dir');
const log=openSync(path.join(root,'artifacts/group-chats/build.log'),'w');
const child=spawn(process.execPath,[path.join(root,'apps/web/node_modules/next/dist/bin/next'),'build','--webpack'],{
 cwd:web,env:{...process.env,NEXT_DIST_DIR:'.next-group-chats-build',NEXT_TELEMETRY_DISABLED:'1',API_URL:'http://127.0.0.1:8887'},
 stdio:['ignore',log,log],detached:true,
});
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{try{process.kill(-child.pid,signal)}catch(error){if(error.code!=='ESRCH')throw error}});
child.on('exit',code=>{
 closeSync(log);writeFileSync(path.join(root,'artifacts/group-chats/build-result.json'),JSON.stringify({directory,exit_code:code}));
 console.log('Production build exit: '+code+'; artifacts/group-chats/build.log');process.exitCode=code??1;
});
