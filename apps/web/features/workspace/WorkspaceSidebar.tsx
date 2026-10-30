'use client';
import Link from 'next/link';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {useSearchParams} from 'next/navigation';
import {ChevronDown,type LucideIcon} from 'lucide-react';
import type {NavItem} from '../../lib/nav';
import {workspaceNavigation} from '../../lib/workspaceNavigation';
import {workspaceHref} from '../../lib/workspaceHref';
import styles from './WorkspaceSidebar.module.css';
import {useModuleVisibility} from './ModuleVisibility';
import {navClusters,pageIcon,pinnedCluster,pinnedIcons,sectionIcons} from './navigationIcons';
type Navigation=NonNullable<ReturnType<typeof workspaceNavigation>>;
type Appearance='sidebar'|'dialog';
type Props={path:string;permissions:string[];entries:NavItem[];appearance?:Appearance;onNavigate?:()=>void;roles?:string[];rail?:boolean};
function Cluster({label,children}:{label:string;children:ReactNode}){return <div className={styles.cluster}>{label&&<p className={styles.clusterLabel}>{label}</p>}{children}</div>;}
function NavIcon({icon:Icon,size}:{icon?:LucideIcon;size:number}){return Icon?<Icon size={size} aria-hidden="true"/>:<span className={styles.dot} aria-hidden="true"/>;}
/** «Мой день»: the personal shortcuts above the sections; rail keeps the name in the tooltip. */
export function PinnedNav({items,appearance='sidebar',rail=false}:{items:{href:string;label:string;current:boolean}[];appearance?:Appearance;rail?:boolean}){
 return <div className={styles.menu} data-appearance={appearance} data-rail={rail||undefined} data-pinned><Cluster label={pinnedCluster}><nav aria-label="Личное пространство" className={styles.list}>{items.map(item=><Link key={item.href} className={styles.rootRow} data-active={item.current} href={item.href} aria-current={item.current?'page':undefined} aria-label={rail?item.label:undefined} title={rail?item.label:undefined}><NavIcon icon={pinnedIcons[item.href]} size={18}/>{!rail&&<span>{item.label}</span>}</Link>)}</nav></Cluster></div>;
}
/** Remounted by pathname: direct visits, Back and Forward always reveal the active branch. */
/** rail: the collapsed sidebar — one icon link per section, the name in its tooltip. */
export function WorkspaceSidebar({path,permissions,entries,appearance='sidebar',onNavigate,roles=[],rail=false}:Props){
 const {hiddenModules}=useModuleVisibility();
 const params=useSearchParams(),current=workspaceNavigation(path,permissions,params,roles,hiddenModules);
 const [expanded,setExpanded]=useState<string|null>(()=>current?.id??null);
 const rows=entries.flatMap(item=>{const space=workspaceNavigation(item.href,permissions,undefined,roles,hiddenModules);return space?[{item,space}]:[];});
 const clusters=rows.reduce<{label:string;rows:typeof rows}[]>((list,row)=>{const label=navClusters.find(cluster=>cluster.spaces.includes(row.space.id))?.label??'',last=list.at(-1);if(last&&last.label===label)last.rows.push(row);else list.push({label,rows:[row]});return list;},[]);
 return <div className={styles.menu} data-ui="workspace-sidebar" data-appearance={appearance} data-rail={rail||undefined}>{clusters.map(cluster=><Cluster key={cluster.rows[0].space.id} label={cluster.label}><ul className={styles.list}>{cluster.rows.map(({item,space})=>{
  const active=space.id===current?.id,open=expanded===space.id,icon=sectionIcons[space.id],id='workspace-'+appearance+'-'+space.id;
  if(rail)return <li key={space.id} data-workspace={space.id}><Link className={styles.rootRow} data-active={active} href={workspaceHref(item.href,path,params)} aria-label={item.label} title={item.label} aria-current={active?'page':undefined} onClick={onNavigate}><NavIcon icon={icon} size={18}/></Link></li>;
  return <li key={space.id} data-workspace={space.id}><button className={styles.rootRow} data-active={active} type="button" aria-label={'Подменю: '+item.label} aria-expanded={open} aria-controls={id} onClick={()=>setExpanded(open?null:space.id)}><NavIcon icon={icon} size={18}/><span>{item.label}</span><ChevronDown className={styles.chevron} size={14} aria-hidden="true"/></button>
   {open&&<SpaceGroups id={id} space={active&&current?current:space} current={active?current:null} path={path} href={target=>workspaceHref(target,path,params)} onNavigate={onNavigate}/>}</li>;
 })}</ul></Cluster>)}</div>;
}
function SpaceGroups({id,space,current,path,href,onNavigate}:{id:string;space:Navigation;current:Navigation|null;path:string;href:(target:string)=>string;onNavigate?:()=>void}){
 const {visible}=useModuleVisibility();
 return <ul id={id} className={styles.groups} aria-label={'Подменю: '+space.label}>{space.groups.map(group=>{
  const catalog=space.id==='settings'&&group.id==='tools';
  const items=(catalog?[{href:'/settings/tools',label:'Служебные инструменты'}]:group.items).filter(item=>!['/tasks?scope=mine','/tasks/calendar'].includes(item.href)&&visible(item.href));
  return items.length?<li key={group.id}>{space.groups.length>1&&<p className={styles.group}>{group.label}</p>}<ul className={styles.pages} aria-label={space.label+': '+group.label}>{items.map(item=><li key={item.href}><PageLink href={href(item.href)} icon={pageIcon(item.href)} path={path} label={item.label} active={catalog?current?.group.id==='tools':item.href===current?.active} onNavigate={onNavigate}/></li>)}</ul></li>:null;
 })}</ul>;
}

function PageLink({href,icon,path,label,active,onNavigate}:{href:string;icon?:LucideIcon;path:string;label:string;active:boolean;onNavigate?:()=>void}){
 const ref=useRef<HTMLAnchorElement>(null);
 useEffect(()=>{
  if(!active)return;
  const link=ref.current,container=link?.closest<HTMLElement>('.fat-sidebar-scroll');if(!link||!container)return;
  const reveal=()=>{const a=link.getBoundingClientRect(),b=container.getBoundingClientRect();if(a.bottom>b.bottom)container.scrollTop+=a.bottom-b.bottom+8;else if(a.top<b.top)container.scrollTop-=b.top-a.top+8};
  reveal();const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(container);return()=>observer?.disconnect();
 },[active,path]);
 return <Link ref={ref} className={styles.childLink} data-ui="workspace-subpage" href={href} aria-current={active?'page':undefined} onClick={onNavigate}><NavIcon icon={icon} size={16}/><span>{label}</span></Link>;
}
