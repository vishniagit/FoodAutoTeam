// Theme guard: fixed hex colours and !important may not grow. Colours come from the
// tokens in ui/foundation.css (light and dark values); a fixed colour breaks the dark theme.
// The baseline holds today's counts per file; it may only shrink. `--update` rewrites it.
import {readFileSync,writeFileSync,readdirSync,statSync} from 'node:fs';
import {join,relative} from 'node:path';
import {fileURLToPath} from 'node:url';

const project=fileURLToPath(new URL('../../apps/web/',import.meta.url));
const baselineFile=fileURLToPath(new URL('./colors-baseline.json',import.meta.url));
const skip=new Set(['node_modules','public','tests']);
const generated=/\.generated\.|next-env\.d\.ts$/;
const patterns={hex:/#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![\w-])/g,important:/!important/g};

function files(dir){
 const out=[];
 for(const name of readdirSync(dir)){
  if(skip.has(name)||name.startsWith('.'))continue;
  const path=join(dir,name);
  if(statSync(path).isDirectory())out.push(...files(path));
  else if(/\.(css|tsx?)$/.test(name)&&!generated.test(name))out.push(path);
 }
 return out;
}
// Only CSS colour positions count in TS/TSX: quoted values like '#5b44c2', not ids or anchors.
function count(path,kind){
 const text=readFileSync(path,'utf8');
 if(kind==='important')return path.endsWith('.css')?(text.match(patterns.important)??[]).length:0;
 if(path.endsWith('.css'))return (text.replace(/\/\*[\s\S]*?\*\//g,'').match(patterns.hex)??[]).length;
 return (text.match(/['"`]#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?['"`]/g)??[]).length;
}

export function measure(){
 const result={hex:{},important:{}};
 for(const path of files(project)){
  const name=relative(project,path);
  for(const kind of ['hex','important']){const n=count(path,kind);if(n)result[kind][name]=n;}
 }
 return result;
}

export function check(current,baseline){
 const problems=[];
 for(const kind of ['hex','important'])for(const [name,n] of Object.entries(current[kind])){
  const allowed=baseline[kind]?.[name]??0;
  if(n>allowed)problems.push(`${name}: ${kind==='hex'?'fixed colours':'!important'} ${n}, allowed ${allowed}. Use tokens from ui/foundation.css.`);
 }
 return problems;
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
 const current=measure();
 if(process.argv.includes('--update')){writeFileSync(baselineFile,JSON.stringify(current,null,1)+'\n');console.log('colors baseline updated');}
 else{const problems=check(current,JSON.parse(readFileSync(baselineFile,'utf8')));for(const p of problems)console.log(p);process.exitCode=problems.length?1:0;}
}
