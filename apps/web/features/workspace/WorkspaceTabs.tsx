'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {usePathname,useSearchParams} from 'next/navigation';
import {ChevronLeft,ChevronRight} from 'lucide-react';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceTabs.module.css';
import {useModuleVisibility} from './ModuleVisibility';
type Item={href:string;label:string;selected:boolean;count?:number};
function NavigationRow({items,label,groups=false}:{items:Item[];label:string;groups?:boolean}){
 const selected=items.find(item=>item.selected)??items[0];
 const ref=useRef<HTMLElement>(null),[edges,setEdges]=useState({left:false,right:false});
 const signature=items.map(item=>item.href+item.selected).join('|');
 useEffect(()=>{const nav=ref.current;if(!nav)return;const update=()=>setEdges({left:nav.scrollLeft>1,right:nav.scrollLeft+nav.clientWidth<nav.scrollWidth-1});const reveal=()=>{const active=nav.querySelector<HTMLElement>('[aria-current]');if(active){if(active.offsetLeft<nav.scrollLeft)nav.scrollLeft=active.offsetLeft;else if(active.offsetLeft+active.offsetWidth>nav.scrollLeft+nav.clientWidth)nav.scrollLeft=active.offsetLeft+active.offsetWidth-nav.clientWidth;}update();};reveal();nav.addEventListener('scroll',update);const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(nav);return()=>{nav.removeEventListener('scroll',update);observer?.disconnect();}},[signature]);
 const scroll=(direction:number)=>ref.current?.scrollBy({left:direction*Math.max(160,ref.current.clientWidth*.7),behavior:window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 return <><label className={styles.mobile}><span>Раздел</span><select aria-label={label.replace('Вкладки:','Раздел:')} value={selected?.href??''} onChange={event=>{const anchor=Array.from(ref.current?.querySelectorAll<HTMLAnchorElement>('a')??[]).find(link=>link.getAttribute('href')===event.target.value);anchor?.click();event.currentTarget.value=selected?.href??''}}>{items.map(item=><option key={item.href} value={item.href}>{item.label}{item.count!==undefined?' ('+item.count+')':''}</option>)}</select></label><div className={styles.row} data-groups={groups}>{edges.left&&<button type="button" className={styles.arrow} aria-label={'Предыдущие вкладки: '+label} onClick={()=>scroll(-1)}><ChevronLeft size={15} aria-hidden="true"/></button>}<nav ref={ref} className={styles.links} aria-label={label}>{items.map(item=><Link key={item.href} href={item.href} scroll={false} className={styles.link} aria-current={item.selected?(groups?'true':'page'):undefined}>{item.label}{item.count!==undefined&&<span className={styles.count} aria-hidden="true">{item.count}</span>}</Link>)}</nav>{edges.right&&<button type="button" className={styles.arrow} aria-label={'Следующие вкладки: '+label} onClick={()=>scroll(1)}><ChevronRight size={15} aria-hidden="true"/></button>}</div></>;
}
/** Only tabs belonging to an object remain in the content area. */
export function WorkspaceTabs({permissions,roles=[]}:{permissions:string[];roles?:string[]}){
 const {hiddenModules}=useModuleVisibility();
 const path=usePathname(),params=useSearchParams(),object=workspaceNavigation(path,permissions,params,roles,hiddenModules)?.object;
 if(!object)return null;
 return <section className={styles.navigation} data-ui="object-navigation" aria-label={'Объект: '+object.label}><NavigationRow label={'Вкладки: '+object.label} items={object.tabs.map(item=>({...item,href:workspaceHref(item.href,path,params),selected:item.href===path}))}/></section>;
}
