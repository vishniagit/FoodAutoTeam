import {pageRegistry,workspaceRegistry} from './navigation/registry';
import {retainedToolEntries} from './navigation/legacyEntries';
import {textMatches} from './textSearch';

export type ModuleSettings={version:number;hidden_modules:string[]};
export type ModuleNode={id:string;label:string;children:ModuleNode[]};
export type ModuleFilter='all'|'hidden'|'changed';
const protectedIds=new Set(['workspace:home','workspace:settings','page:/','page:/settings','page:/settings/modules']);
export const moduleProtected=(id:string)=>protectedIds.has(id);
export const moduleHidden=(id:string,hidden:readonly string[])=>!moduleProtected(id)&&hidden.includes(id);

/** Resolve historical addresses before checking the canonical owner, never by section URL prefix. */
function canonicalUrl(href:string){
 const url=new URL(href,'https://workspace.local');
 const id=url.pathname.match(/^\/(?:tools|legacy)\/([^/]+)$/)?.[1];
 const tool=retainedToolEntries.find(item=>item.id===id);
 if(tool){
  const target=new URL(tool.href,url);
  for(const [key,value] of url.searchParams)if(!target.searchParams.has(key))target.searchParams.set(key,value);
  return {url:target,tool:tool.retained?tool:undefined};
 }
 if(url.pathname==='/content')url.pathname='/products/content';
 if(url.pathname==='/finance/wb-fees')url.pathname='/finance/wb';
 if(url.pathname==='/reports/marketplaces')url.pathname='/sales/report';
 if(url.pathname==='/sales/yandex'){url.pathname='/sales';url.searchParams.set('provider','ym')}
 return {url};
}

export function moduleAncestors(href:string):string[]{
 const {url,tool}=canonicalUrl(href);
 if(tool)return ['workspace:'+tool.space,'tool:'+tool.id];
 if(url.pathname==='/tasks')url.searchParams.set('scope',url.searchParams.get('scope')==='mine'?'mine':'team');
 const page=pageRegistry.filter(item=>{
  const [path,query='']=item.href.split('?');
  return (url.pathname===path||path!=='/'&&url.pathname.startsWith(path+'/'))&&
   (!query||url.pathname===path&&[...new URLSearchParams(query)].every(([key,value])=>url.searchParams.get(key)===value));
 }).sort((a,b)=>b.href.split('?')[0].length-a.href.split('?')[0].length||b.href.length-a.href.length)[0];
 if(!page)return [];
 // Task details are shared by both queues; hiding one queue must not hide the other's tasks.
 if(page.href==='/tasks'&&url.pathname!=='/tasks')return ['workspace:tasks'];
 return ['workspace:'+page.workspace,...(page.objectHref&&page.objectHref!==page.href?['page:'+page.objectHref]:[]),'page:'+page.href];
}

export function moduleVisible(href:string,hidden:readonly string[]=[]){
 if(!hidden.length)return true;
 return !moduleAncestors(href).some(id=>moduleHidden(id,hidden));
}

/** Groups remain headings; object pages own their views, retained tools keep their business owner. */
export function moduleCatalog():ModuleNode[]{
 return workspaceRegistry.map(space=>{
  const pages=pageRegistry.filter(page=>page.workspace===space.id&&page.href!=='/tasks'&&!page.redirectTo);
  const node=(page:typeof pages[number]):ModuleNode=>({id:'page:'+page.href,label:page.objectLabel??page.label,
   children:pages.filter(child=>child.objectHref===page.href&&child.href!==page.href).map(child=>({id:'page:'+child.href,label:child.label,children:[]}))});
  return {id:'workspace:'+space.id,label:space.label,children:[
   ...pages.filter(page=>!page.objectHref||page.objectHref===page.href||!pages.some(parent=>parent.href===page.objectHref)).map(node),
   ...retainedToolEntries.filter(tool=>tool.retained&&tool.space===space.id).map(tool=>({id:'tool:'+tool.id,label:tool.label+' · инструмент',children:[]})),
  ]};
 });
}

/** Retain ancestors of matching rows so inherited hiding stays visible in the editor. */
export function filterModuleCatalog(nodes:ModuleNode[],query:string,filter:ModuleFilter,hidden:readonly string[],basis:readonly string[]):ModuleNode[]{
 function visit(node:ModuleNode,labels:string[],parentHidden:boolean,parentWasHidden:boolean):ModuleNode|null{
  const path=[...labels,node.label],ownHidden=moduleHidden(node.id,hidden),wasHidden=moduleHidden(node.id,basis);
  const effective=parentHidden||ownHidden,previous=parentWasHidden||wasHidden;
  const children=node.children.map(child=>visit(child,path,effective,previous)).filter((child):child is ModuleNode=>child!==null);
  const status=filter==='all'||filter==='hidden'&&effective||filter==='changed'&&(effective!==previous||ownHidden!==wasHidden);
  return children.length||status&&textMatches(query,...path)?{...node,children}:null;
 }
 return nodes.map(node=>visit(node,[],false,false)).filter((node):node is ModuleNode=>node!==null);
}

export function moduleStatistics(nodes:ModuleNode[],hidden:readonly string[],basis:readonly string[]=hidden){
 const stats={total:0,hidden:0,changed:0};
 function visit(node:ModuleNode,parentHidden:boolean){
  const ownHidden=moduleHidden(node.id,hidden),effective=parentHidden||ownHidden;
  if(!node.id.startsWith('workspace:')){stats.total++;if(effective)stats.hidden++}
  if(!moduleProtected(node.id)&&ownHidden!==moduleHidden(node.id,basis))stats.changed++;
  node.children.forEach(child=>visit(child,effective));
 }
 nodes.forEach(node=>visit(node,false));
 return stats;
}
