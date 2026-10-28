'use client';
import Link from 'next/link';
import {useEffect,useRef,useState} from 'react';
import {useSearchParams} from 'next/navigation';
import {ChevronDown,SquareKanban,Package,PackagePlus,Palette,TrendingUp,Truck,Wallet,Users,Settings} from 'lucide-react';
import type {NavItem} from '../../lib/nav';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceSidebar.module.css';
import {useModuleVisibility} from './ModuleVisibility';
const icons={tasks:SquareKanban,products:Package,'new-products':PackagePlus,content:Palette,sales:TrendingUp,supply:Truck,finance:Wallet,team:Users,settings:Settings};
type Navigation=NonNullable<ReturnType<typeof workspaceNavigation>>;
type Props={path:string;permissions:string[];entries:NavItem[];appearance?:'sidebar'|'dialog';onNavigate?:()=>void;roles?:string[];rail?:boolean};
/** Remounted by pathname: direct visits, Back and Forward always reveal the active branch. */
/** rail: the collapsed sidebar — one icon link per section, the name in its tooltip. */
export function WorkspaceSidebar({path,permissions,entries,appearance='sidebar',onNavigate,roles=[],rail=false}:Props){
 const {hiddenModules}=useModuleVisibility();
 const params=useSearchParams(),current=workspaceNavigation(path,permissions,params,roles,hiddenModules);
 const [expanded,setExpanded]=useState<string|null>(()=>current?.id??null);
 return <ul className={styles.menu} data-ui="workspace-sidebar" data-appearance={appearance}>{entries.map(item=>{
  const space=workspaceNavigation(item.href,permissions,undefined,roles,hiddenModules);if(!space)return null;
  const active=space.id===current?.id,open=expanded===space.id,Icon=icons[space.id as keyof typeof icons],id='workspace-'+appearance+'-'+space.id;
  if(rail)return <li key={space.id} data-workspace={space.id}><Link className={styles.rootRow} data-active={active} href={workspaceHref(item.href,path,params)} aria-label={item.label} title={item.label} aria-current={active?'page':undefined} onClick={onNavigate}>{Icon&&<Icon size={19} aria-hidden="true"/>}</Link></li>;
  return <li key={space.id} data-workspace={space.id}><button className={styles.rootRow} data-active={active} type="button" aria-label={'Подменю: '+item.label} aria-expanded={open} aria-controls={id} onClick={()=>setExpanded(open?null:space.id)}>{Icon&&<Icon size={19} aria-hidden="true"/>}<span>{item.label}</span><ChevronDown size={15} aria-hidden="true"/></button>
   {open&&<SpaceGroups id={id} space={active&&current?current:space} current={active?current:null} path={path} href={target=>workspaceHref(target,path,params)} onNavigate={onNavigate}/>}</li>;
 })}</ul>;
}
function SpaceGroups({id,space,current,path,href,onNavigate}:{id:string;space:Navigation;current:Navigation|null;path:string;href:(target:string)=>string;onNavigate?:()=>void}){
 const {visible}=useModuleVisibility();
 return <ul id={id} className={styles.groups} aria-label={'Подменю: '+space.label}>{space.groups.map(group=>{
  const catalog=space.id==='settings'&&group.id==='tools';
  const items=(catalog?[{href:'/settings/tools',label:'Служебные инструменты'}]:group.items).filter(item=>!['/tasks?scope=mine','/tasks/calendar'].includes(item.href)&&visible(item.href));
  return items.length?<li key={group.id}>{space.groups.length>1&&<p className={styles.group}>{group.label}</p>}<ul className={styles.pages} aria-label={space.label+': '+group.label}>{items.map(item=><li key={item.href}><PageLink href={href(item.href)} path={path} label={item.label} active={catalog?current?.group.id==='tools':item.href===current?.active} onNavigate={onNavigate}/></li>)}</ul></li>:null;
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
