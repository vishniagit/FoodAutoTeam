import {retainedTools,retainedAllowed,toolByPath} from './retainedTools';
import {allowed,routes,type NavItem} from './nav';
import {workspaceDefinitions} from './workspaces';
export {workspaceDefinitions} from './workspaces';
export type {WorkspaceDefinition,WorkspaceGroup} from './workspaces';

const labels:Record<string,string>={'/':'Обзор','/products':'Реестр','/products/new':'Все новинки','/products/fill':'Заполнение данных','/products/costs':'Себестоимость товаров','/sales':'Обзор продаж','/sales/reviews/drafts':'Черновики ответов','/finance':'Прибыль','/team':'Обзор команды','/settings':'Состояние','/products/editor':'Редактор фото'};
const owners=workspaceDefinitions.filter(space=>space.id!=='home').flatMap(space=>space.groups.flatMap(group=>group.paths.map(path=>({path,space,group}))));
export function workspaceRoute(path:string){return owners.filter(item=>path===item.path||path.startsWith(item.path+'/')).sort((a,b)=>b.path.length-a.path.length)[0];}
/** Static cross-page menus are owned by the shell; entity tabs remain local. */
export function isWorkspaceMenu(items:{href:string}[]){return items.length>0&&items.every(item=>routes.some(route=>route.href===item.href.split('?')[0]));}
export function workspaceNavigation(path:string,permissions:string[]){
 const tool=toolByPath(path),match=workspaceRoute(tool?.root??path),space=tool?workspaceDefinitions.find(s=>s.id===tool.space):path==='/'?workspaceDefinitions[0]:match?.space;
 if(!space)return null;
 const groups=space.groups.map(group=>({...group,items:group.paths.flatMap(href=>{const route=routes.find(item=>item.href===href);return route&&allowed(route,permissions)?[{...route,label:labels[href]??route.label}]:[]})})).filter(group=>group.items.length);
 if(tool){const items=retainedTools.filter(t=>t.space===space.id&&(t.retained||t.id===tool.id)&&retainedAllowed(t,{roles:[],permissions})).map(t=>({href:'/tools/'+t.id,label:t.label,permission:t.permission??undefined}));if(items.length)groups.push({id:'tools',label:'Дополнительные инструменты',paths:items.map(t=>t.href),items})}
 const active=tool?path:match?.path??'/',group=groups.find(item=>item.paths.includes(active))??groups[0];
 return group?{id:space.id,label:space.label,groups,group,active}:null;
}
export function workspaceMenuItems(path:string,permissions:string[]):NavItem[]{return workspaceNavigation(path,permissions)?.groups.flatMap(group=>group.items)??[];}
