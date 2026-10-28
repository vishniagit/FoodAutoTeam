'use client';
import Link from 'next/link';
import {ChevronLeft,ChevronRight} from 'lucide-react';
import {useWorkspaceNavigation} from './WorkspaceNavigationContext';
import {isWorkspaceMenu} from '../lib/workspaceNavigation';
import {useModuleVisibility} from './ModuleVisibilityContext';
import {useTabScroll} from './useTabScroll';

type Item={href:string;label:string};
export function activeTab(items:Item[],path:string){
 return items.filter(i=>{const href=i.href.split('?')[0];return path===href||href!=='/'&&path.startsWith(href+'/');}).sort((a,b)=>b.href.split('?')[0].length-a.href.split('?')[0].length)[0]?.href;
}
export function Tabs({items,active}:{items:Item[];active:string}){
 const managed=useWorkspaceNavigation();
 const {visible}=useModuleVisibility();
 if(managed&&isWorkspaceMenu(items))return null;
 const shown=items.filter(item=>visible(item.href));
 return shown.length?<TabLinks items={shown} active={active}/>:null;
}
function TabLinks({items,active}:{items:Item[];active:string}){
 const selected=activeTab(items,active),{ref,edges,scroll}=useTabScroll(selected+'|'+items.map(i=>i.href+i.label).join('|'));
 return <div className="fat-tabs-shell">
  {edges.overflow&&<button type="button" className="fat-icon-button" aria-label="Прокрутить вкладки влево" disabled={!edges.left} onClick={()=>scroll(-1)}><ChevronLeft size={16} aria-hidden="true"/></button>}
  <nav ref={ref} className="fat-tabs" aria-label="Вкладки">{items.map(i=><Link className="fat-tab" key={i.href} href={i.href} scroll={false} aria-current={i.href===selected?'page':undefined}>{i.label}</Link>)}</nav>
  {edges.overflow&&<button type="button" className="fat-icon-button" aria-label="Прокрутить вкладки вправо" disabled={!edges.right} onClick={()=>scroll(1)}><ChevronRight size={16} aria-hidden="true"/></button>}
 </div>;
}
