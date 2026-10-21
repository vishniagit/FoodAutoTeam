import {readFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const project=fileURLToPath(new URL('../../apps/web/',import.meta.url));
const slash=value=>value.split(path.sep).join('/');
const relative=(root,file)=>slash(path.relative(root,file));
const canonical=value=>value.replace(/\.(?:tsx?|jsx?)$/,'').replace(/\/index$/,'');

export function dependencyEdge(filename,request,root=project,sessionOnly=false){
 if(!request.startsWith('.'))return null;
 const source=relative(root,filename),target=canonical(relative(root,path.resolve(path.dirname(filename),request)));
 const [layer,domain]=source.split('/'),[targetLayer,targetDomain]=target.split('/');
 if(layer==='features'){
  if(sessionOnly&&['features/workspace/AppShell','features/workspace/SessionBoundary'].includes(target))return null;
  if(targetLayer==='components'||targetLayer==='features'&&domain!==targetDomain)return source+' -> '+target;
 }
 if(['ui','lib'].includes(layer)&&['features','components'].includes(targetLayer))return source+' -> '+target;
 return null;
}

export function createBoundaryRule(baseline,root=project){
 const allowed=new Set(baseline.allowedEdges),legacy=new Set(baseline.legacyFiles);
 return {
  meta:{type:'problem',schema:[],messages:{crossBoundary:'New cross-module dependency: {{edge}}',newLegacy:'New business components belong in features or ui: {{file}}'}},
  create(context){
   const filename=context.filename;
   const check=(node,source)=>{
    if(typeof source?.value!=='string')return;
    const sessionOnly=node.type==='ImportDeclaration'&&node.specifiers.length>0&&node.specifiers.every(specifier=>specifier.type==='ImportSpecifier'&&specifier.imported.name==='useSession');
    const edge=dependencyEdge(filename,source.value,root,sessionOnly);
    if(edge&&!allowed.has(edge))context.report({node:source,messageId:'crossBoundary',data:{edge}});
   };
   return {
    Program(node){const file=relative(root,filename);if(file.startsWith('components/')&&!legacy.has(file))context.report({node,messageId:'newLegacy',data:{file}})},
    ImportDeclaration(node){check(node,node.source)},
    ExportNamedDeclaration(node){check(node,node.source)},
    ExportAllDeclaration(node){check(node,node.source)},
    ImportExpression(node){check(node,node.source)},
   };
  },
 };
}

const baseline=JSON.parse(readFileSync(new URL('./architecture-baseline.json',import.meta.url),'utf8'));
export default {rules:{boundaries:createBoundaryRule(baseline)}};
