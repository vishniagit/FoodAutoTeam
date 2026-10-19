'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {useSearchParams} from 'next/navigation';
import {ChevronDown,ListTodo,Package,Palette,TrendingUp,Truck,Wallet,Users,Settings} from 'lucide-react';
import type {NavItem} from '../../lib/nav';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceSidebar.module.css';
const icons={tasks:ListTodo,products:Package,'new-products':Palette,sales:TrendingUp,supply:Truck,finance:Wallet,team:Users,settings:Settings};
type Navigation=NonNullable<ReturnType<typeof workspaceNavigation>>;
type Props={path:string;permissions:string[];entries:NavItem[];appearance?:'sidebar'|'dialog';onNavigate?:()=>void;roles?:string[]};
/** Remounted by pathname: direct visits, Back and Forward always reveal the active branch. */
export function WorkspaceSidebar({path,permissions,entries,appearance='sidebar',onNavigate,roles=[]}:Props){
 const params=useSearchParams(),current=workspaceNavigation(path,permissions,params,roles);
 const [expanded,setExpanded]=useState<string|null>(()=>current?.id??null);
 return <ul className={styles.menu} data-ui="workspace-sidebar" data-appearance={appearance}>{entries.map(item=>{
  const space=workspaceNavigation(item.href,permissions,undefined,roles);if(!space)return null;
  const active=space.id===current?.id,open=expanded===space.id,Icon=icons[space.id as keyof typeof icons],id='workspace-'+appearance+'-'+space.id;
  return <li key={space.id} data-workspace={space.id}><div className={styles.rootRow} data-active={active}>
   <Link className={'fat-nav-link '+styles.rootLink} href={workspaceHref(item.href,path,params)} aria-current={active?'location':undefined} onClick={onNavigate}>{Icon&&<Icon size={19} aria-hidden="true"/>}<span>{item.label}</span></Link>
   <button className={styles.toggle} type="button" aria-label={'Подменю: '+item.label} aria-expanded={open} aria-controls={id} onClick={()=>setExpanded(open?null:space.id)}><ChevronDown size={15} aria-hidden="true"/></button>
  </div>{open&&<SpaceGroups key={space.id} id={id} space={active&&current?current:space} current={active?current:null} path={path} href={target=>workspaceHref(target,path,params)} onNavigate={onNavigate}/>}</li>;
 })}</ul>;
}
function SpaceGroups({id,space,current,path,href,onNavigate}:{id:string;space:Navigation;current:Navigation|null;path:string;href:(target:string)=>string;onNavigate?:()=>void}){
 const [expanded,setExpanded]=useState(current?.group.id??space.groups[0].id);
 return <ul id={id} className={styles.groups} aria-label={'Подменю: '+space.label}>{space.groups.map(group=>{
  const open=expanded===group.id,active=group.id===current?.group.id,pagesId=id+'-'+group.id;
  return <li key={group.id}><button type="button" className={styles.group} data-active={active} aria-expanded={open} aria-controls={pagesId} onClick={()=>setExpanded(open?'':group.id)}><span>{group.label}</span><span className={styles.count} aria-hidden="true">{group.items.length}</span><ChevronDown size={12} aria-hidden="true"/></button>
   {open&&<ul id={pagesId} className={styles.pages} aria-label={space.label+': '+group.label}>{group.items.map(item=><li key={item.href}><PageLink href={href(item.href)} path={path} label={item.label} active={item.href===current?.active} onNavigate={onNavigate}/></li>)}</ul>}
  </li>;
 })}</ul>;
}
function PageLink({href,path,label,active,onNavigate}:{href:string;path:string;label:string;active:boolean;onNavigate?:()=>void}){
 const ref=useRef<HTMLAnchorElement>(null);
 useEffect(()=>{
  if(!active)return;
  const link=ref.current,container=link?.closest<HTMLElement>('.fat-sidebar-scroll');if(!link||!container)return;
  const reveal=()=>{const a=link.getBoundingClientRect(),b=container.getBoundingClientRect();if(a.bottom>b.bottom)container.scrollTop+=a.bottom-b.bottom+8;else if(a.top<b.top)container.scrollTop-=b.top-a.top+8};
  reveal();const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(container);return()=>observer?.disconnect();
 },[active,path]);
 return <Link ref={ref} className={styles.childLink} data-ui="workspace-subpage" href={href} aria-current={active?'page':undefined} onClick={onNavigate}>{label}</Link>;
}
