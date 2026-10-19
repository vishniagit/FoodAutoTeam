'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {usePathname,useSearchParams} from 'next/navigation';
import {ChevronLeft,ChevronRight,ChevronDown,Layers} from 'lucide-react';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceTabs.module.css';
type Item={href:string;label:string;selected:boolean;count?:number};
function NavigationRow({items,label,groups=false}:{items:Item[];label:string;groups?:boolean}){
 const ref=useRef<HTMLElement>(null),[edges,setEdges]=useState({left:false,right:false});
 const signature=items.map(item=>item.href+item.selected).join('|');
 useEffect(()=>{const nav=ref.current;if(!nav)return;const update=()=>setEdges({left:nav.scrollLeft>1,right:nav.scrollLeft+nav.clientWidth<nav.scrollWidth-1});const reveal=()=>{const active=nav.querySelector<HTMLElement>('[aria-current]');if(active){if(active.offsetLeft<nav.scrollLeft)nav.scrollLeft=active.offsetLeft;else if(active.offsetLeft+active.offsetWidth>nav.scrollLeft+nav.clientWidth)nav.scrollLeft=active.offsetLeft+active.offsetWidth-nav.clientWidth;}update();};reveal();nav.addEventListener('scroll',update);const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(nav);return()=>{nav.removeEventListener('scroll',update);observer?.disconnect();}},[signature]);
 const scroll=(direction:number)=>ref.current?.scrollBy({left:direction*Math.max(160,ref.current.clientWidth*.7),behavior:window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 return <div className={styles.row} data-groups={groups}>{edges.left&&<button type="button" className={styles.arrow} aria-label={'Предыдущие вкладки: '+label} onClick={()=>scroll(-1)}><ChevronLeft size={15} aria-hidden="true"/></button>}<nav ref={ref} className={styles.links} aria-label={label}>{items.map(item=><Link key={item.href} href={item.href} scroll={false} className={styles.link} aria-current={item.selected?(groups?'true':'page'):undefined}>{item.label}{item.count!==undefined&&<span className={styles.count} aria-hidden="true">{item.count}</span>}</Link>)}</nav>{edges.right&&<button type="button" className={styles.arrow} aria-label={'Следующие вкладки: '+label} onClick={()=>scroll(1)}><ChevronRight size={15} aria-hidden="true"/></button>}</div>;
}
export function WorkspaceTabs({permissions,roles=[]}:{permissions:string[];roles?:string[]}){
 const path=usePathname(),params=useSearchParams(),navigation=workspaceNavigation(path,permissions,params,roles);
 const [expanded,setExpanded]=useState(false);
 if(!navigation)return null;
 const href=(target:string)=>workspaceHref(target,path,params);
 const items=navigation.group.items;
 return <><section className={styles.navigation} data-ui="workspace-navigation" data-workspace={navigation.id} aria-label={'Рабочее пространство: '+navigation.label}>{navigation.groups.length>1&&<div className={styles.top}><span className={styles.name}>{navigation.label}</span><NavigationRow groups label={'Группы: '+navigation.label} items={navigation.groups.map(group=>({label:group.label,count:group.items.length,href:href(group.id===navigation.group.id?navigation.active:group.items[0].href),selected:group.id===navigation.group.id}))}/><button type="button" className={styles.expand} aria-expanded={expanded} aria-controls="workspace-module-map" onClick={()=>setExpanded(!expanded)}><Layers size={14} aria-hidden="true"/><span>Все подмодули</span><ChevronDown size={14} aria-hidden="true"/></button></div>}<NavigationRow label={'Страницы: '+navigation.label} items={items.map(item=>({label:item.label,href:href(item.href),selected:item.href===navigation.active}))}/>{expanded&&navigation.groups.length>1&&<div id="workspace-module-map" className={styles.map} role="region" aria-label={'Все подмодули: '+navigation.label}>{navigation.groups.map(group=><div key={group.id}><strong>{group.label}</strong><ul>{group.items.map(item=><li key={item.href}><Link href={href(item.href)} scroll={false} aria-current={item.href===navigation.active?'page':undefined} onClick={()=>setExpanded(false)}>{item.label}</Link></li>)}</ul></div>)}</div>}</section>{navigation.object&&<section className={styles.navigation} data-ui="object-navigation" aria-label={'Объект: '+navigation.object.label}><NavigationRow label={'Вкладки: '+navigation.object.label} items={navigation.object.tabs.map(item=>({...item,href:href(item.href),selected:item.href===path}))}/></section>}</>;
}
