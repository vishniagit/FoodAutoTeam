import {retainedAllowed,toolByPath} from './retainedTools';
import {allowed,routes,type NavItem} from './nav';
import {workspaceDefinitions,workspaceObjects} from './workspaces';
import {moduleHidden,moduleVisible} from './moduleVisibility';
export {workspaceDefinitions} from './workspaces';
export type {WorkspaceDefinition,WorkspaceGroup} from './workspaces';

type Params={get:(key:string)=>string|null};
const owners=workspaceDefinitions.flatMap(space=>space.groups.flatMap(group=>group.paths.map(path=>({path,space,group}))));
export function workspaceObject(path:string){return workspaceObjects.find(object=>object.tabs.some(tab=>tab.href===path.split('?')[0]));}
/** Match query-specific task queues before falling back to the team queue. */
export function workspaceRoute(href:string,params?:Params){
 const [path,query='']=href.split('?'),search=params??new URLSearchParams(query);
 const object=workspaceObject(path),target=path==='/content'?'/products/content':object?.href??path;
 return owners.filter(item=>{
  const [page,query]=item.path.split('?');
  if(!(target===page||page!=='/'&&target.startsWith(page+'/')))return false;
  return !query||[...new URLSearchParams(query)].every(([key,value])=>(key==='scope'?(search.get(key)==='mine'?'mine':'team'):search.get(key))===value);
 }).sort((a,b)=>b.path.split('?')[0].length-a.path.split('?')[0].length)[0];
}
/** Static cross-page menus are owned by the shell; object tabs remain local. */
export function isWorkspaceMenu(items:{href:string}[]){return items.length>0&&items.every(item=>routes.some(route=>route.href===item.href.split('?')[0]));}
export function workspaceNavigation(path:string,permissions:string[],params?:Params,roles:string[]=[],hidden:readonly string[]=[]){
 const tool=toolByPath(path),match=workspaceRoute(tool&&!tool.retained?tool.href:path,params),space=match?.space;
 if(!space||moduleHidden('workspace:'+space.id,hidden))return null;
 const groups=space.groups.map(group=>({...group,items:group.paths.flatMap(href=>{
  const tool=toolByPath(href);
  if(tool)return retainedAllowed(tool,{roles,permissions},hidden)?[{href,label:tool.label,permission:tool.permission??undefined}]:[];
  const route=routes.find(item=>item.href===href);
  if(route&&allowed(route,permissions,hidden))return [{...route,label:workspaceObjects.find(object=>object.href===href)?.label??route.label}];
  const object=workspaceObjects.find(object=>object.href===href),fallback=object?.tabs.map(tab=>routes.find(route=>route.href===tab.href)).find(route=>route&&allowed(route,permissions,hidden));
  return fallback?[{...fallback,label:object?.label??route?.label??fallback.label}]:[];
 })})).filter(group=>group.items.length);
 const group=groups.find(item=>item.paths.includes(match.path))??groups[0];
 const active=group?.items.find(item=>item.href===match.path||workspaceObject(item.href)?.href===match.path)?.href??match.path;
 const object=workspaceObject(path);
 const tabs=object?.tabs.filter(tab=>{const route=routes.find(item=>item.href===tab.href);return route&&allowed(route,permissions,hidden)&&moduleVisible(tab.href,hidden)});
 return group?{id:space.id,label:space.label,groups,group,active,object:object?{...object,tabs:tabs??[]}:undefined}:null;
}
export function workspaceMenuItems(path:string,permissions:string[]):NavItem[]{return workspaceNavigation(path,permissions)?.groups.flatMap(group=>group.items)??[];}
/** A root shortcut must never mark a sibling queue or the home page active. */
export function primaryNavigationActive(href:string,path:string,params:Params){
 if(href.startsWith('/tasks?'))return path==='/tasks'&&(params.get('scope')??'team')===new URLSearchParams(href.split('?')[1]).get('scope');
 return path===href;
}
