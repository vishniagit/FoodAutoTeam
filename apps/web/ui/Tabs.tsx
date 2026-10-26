'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {ChevronLeft,ChevronRight} from 'lucide-react';
import {useWorkspaceNavigation} from './WorkspaceNavigationContext';
import {isWorkspaceMenu} from '../lib/workspaceNavigation';
import {useModuleVisibility} from './ModuleVisibilityContext';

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
 const ref=useRef<HTMLElement>(null),[edges,setEdges]=useState({overflow:false,left:false,right:false});
 const selected=activeTab(items,active),content=items.map(i=>i.href+i.label).join('|');
 useEffect(()=>{
  const nav=ref.current;if(!nav)return;
  const update=()=>setEdges({overflow:nav.scrollWidth>nav.clientWidth+1,left:nav.scrollLeft>1,right:nav.scrollLeft+nav.clientWidth<nav.scrollWidth-1});
  const resize=()=>{const current=nav.querySelector<HTMLElement>('[aria-current="page"]');if(current){if(current.offsetLeft<nav.scrollLeft)nav.scrollLeft=current.offsetLeft;else if(current.offsetLeft+current.offsetWidth>nav.scrollLeft+nav.clientWidth)nav.scrollLeft=current.offsetLeft+current.offsetWidth-nav.clientWidth;}update();};
  resize();nav.addEventListener('scroll',update);window.addEventListener('resize',resize);
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(resize);observer?.observe(nav);
  return()=>{nav.removeEventListener('scroll',update);window.removeEventListener('resize',resize);observer?.disconnect();};
 },[selected,content]);
 const scroll=(direction:number)=>{const nav=ref.current;if(nav)nav.scrollBy({left:direction*Math.max(180,nav.clientWidth*.7),behavior:typeof window.matchMedia==='function'&&window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});};
 return <div className="fat-tabs-shell">
  {edges.overflow&&<button type="button" className="fat-icon-button" aria-label="Прокрутить вкладки влево" disabled={!edges.left} onClick={()=>scroll(-1)}><ChevronLeft size={16} aria-hidden="true"/></button>}
  <nav ref={ref} className="fat-tabs" aria-label="Вкладки">{items.map(i=><Link className="fat-tab" key={i.href} href={i.href} scroll={false} aria-current={i.href===selected?'page':undefined}>{i.label}</Link>)}</nav>
  {edges.overflow&&<button type="button" className="fat-icon-button" aria-label="Прокрутить вкладки вправо" disabled={!edges.right} onClick={()=>scroll(1)}><ChevronRight size={16} aria-hidden="true"/></button>}
 </div>;
}
