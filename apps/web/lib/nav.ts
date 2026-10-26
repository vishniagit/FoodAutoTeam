import {workspaceDefinitions,workspaceObjects} from './workspaces';
import {retainedAllowed,toolByPath} from './retainedTools';
export type {NavItem} from './navigation/registry';
import {navigationItem,pageRegistry,workspaceRegistry,type NavItem} from './navigation/registry';
import {moduleHidden,moduleVisible} from './moduleVisibility';
export const sections:NavItem[]=workspaceRegistry.filter(space=>space.section).map(space=>({...navigationItem(pageRegistry.find(page=>page.href===space.href)!),label:space.label}));
export const routes:NavItem[]=pageRegistry.map(navigationItem);
/** Query variants are distinct pages; a bare /tasks opens the team queue. */
export function routeFor(href:string) {
 const [path,query='']=href.split('?'),params=new URLSearchParams(query);
 return routes.filter(route=>{
  const [target,search]=route.href.split('?');
  if(search)return path===target&&[...new URLSearchParams(search)].every(([key,value])=>params.get(key)===value);
  return path===target||target!=='/'&&path.startsWith(target+'/');
 }).sort((a,b)=>b.href.length-a.href.length)[0];
}
export function allowed(item:NavItem,permissions:string[],hidden:readonly string[]=[]) {return moduleVisible(item.href,hidden)&&(item.anyPermissions?item.anyPermissions.some(permission=>permissions.includes(permission)):!item.permission||permissions.includes(item.permission));}
export const legacyHref=(page:string)=>'/legacy/'+encodeURIComponent(page);

export function workspaceSections(permissions:string[],roles:string[]=[],hidden:readonly string[]=[]){
 const entries=[{href:'/tasks?scope=team',label:'Задачи',permission:'tasks.read'},...sections];
 return entries.flatMap(item=>{
  const id=item.href==='/products/new'?'new-products':item.href.split('?')[0].slice(1);
  if(moduleHidden('workspace:'+id,hidden))return [];
  if(item.href!=='/content'&&allowed(item,permissions,hidden))return [item];
  const space=workspaceDefinitions.find(space=>space.id===id);
  const paths=space?.groups.flatMap(group=>group.paths)??[];
  const fallback=paths.map(path=>{
   const route=routes.find(route=>route.href===path);
   if(route&&allowed(route,permissions,hidden))return route;
   const tab=workspaceObjects.find(object=>object.href===path)?.tabs.map(tab=>routes.find(route=>route.href===tab.href)).find(route=>route&&allowed(route,permissions,hidden));
   if(tab)return tab;
   const tool=toolByPath(path);
   return tool&&retainedAllowed(tool,{roles,permissions},hidden)?{href:path,label:tool.label,permission:tool.permission??undefined}:undefined;
  }).find(Boolean);
  return fallback?[{...fallback,label:item.label}]:[];
 });
}
