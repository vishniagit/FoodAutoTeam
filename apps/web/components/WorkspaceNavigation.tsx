'use client';
import {useId,useLayoutEffect,useRef,useState} from 'react';
import {ChevronDown,Search,Users,Package,Truck,ShoppingBag,ChartNoAxesCombined,Settings,type LucideIcon} from 'lucide-react';
import type {User} from '../lib/types';
import './WorkspaceNavigation.css';

export type WorkspacePage={readonly id:string;readonly name:string;readonly icon:LucideIcon;readonly permission?:string};
export const workspaceGroups=[
 {id:'work',name:'Мой день',pages:['overview']},
 {id:'team',name:'Командная работа',pages:['tasks','approvals','notifications','personal-delivery','team-digests','notification-settings','task-transitions','workload','effort','monthly-adoption','knowledge','assistant-tools']},
 {id:'products',name:'Товары',pages:['catalog','marketplace-offers','sku-matrix','import-defects','food-specs','sku-attributes','core-field-provenance','sku-launch','new-products','designer','packaging','content','content-quality','content-experiments','ideas','radar','compliance','quality-expiry','quality','catalog-quality','catalog-extended-export']},
 {id:'supply',name:'Запасы и снабжение',pages:['marketplace-stocks','suppliers','supplier-sku-conditions','rfqs','contracts','samples','procurement','shipment-plans','planning','forecast-decisions','forecast-quality','supply-risk','quarantine','disposal']},
 {id:'sales',name:'Продажи и покупатели',pages:['marketplace-sales','sales','sales-signals','change-reviews','reviews','buyer-conversations','review-analysis']},
 {id:'finance',name:'Финансы и отчёты',pages:['management-profit','finance','finance-mapping','order-payments','payout-reconciliation','lot-costs','lot-allocations','price-economics','data-marts']},
 {id:'system',name:'Настройки',pages:['marketplace-sources','team','process-maps','process-uat','task-types','calendar','automatic-capture','automation','forecast-automation','crm','pii-lifecycle','access-policies','request-metrics','queue-health','retention','ai-gateway','prompts','onboarding','sessions','streams','integrations','audit']},
] as const;

export function navigationAllowed(user:User,page:WorkspacePage){
 if(page.id==='tasks')return user.permissions.includes('tasks.read')||user.permissions.includes('approvals.read');
 const can=(permission:string)=>user.permissions.includes(permission);
 if(page.id==='access-policies')return user.roles.includes('admin')&&can('team.write');
 if(page.id==='supplier-sku-conditions')return can('catalog.read')&&(can('suppliers.read')||can('procurement.read'));
 if(page.id==='pii-lifecycle')return can('reviews.read')||can('crm.read');
 if(page.id==='content-experiments')return can('content.read')||can('sales.read');
 if(page.id==='order-payments')return can('procurement.read')||can('finance.read');
 return !page.permission||can(page.permission);
}
export function groupForPage(id:string){return workspaceGroups.find(group=>(group.pages as readonly string[]).includes(id))?.id??'system';}
type Props={section?:string|null;onOpenSection?:(id:string)=>void;user:User;current:string;query:string;onQueryChange:(query:string)=>void;onNavigate:(id:string)=>void;pages:readonly WorkspacePage[]};
const normalize=(text:string)=>text.toLocaleLowerCase('ru').replaceAll('ё','е').trim();

export function WorkspaceNavigation(props:Props){
 return <NavigationSession key={props.section??props.current} {...props}/>;
}
export const primaryPages:Record<string,readonly string[]>={
 work:['overview'],team:['tasks','workload','personal-delivery','team-digests'],products:['catalog','new-products','marketplace-offers','content','ideas'],supply:['marketplace-stocks','procurement','planning','shipment-plans'],sales:['marketplace-sales','sales','reviews','buyer-conversations'],finance:['management-profit','finance','payout-reconciliation','data-marts'],system:['marketplace-sources','team','onboarding','integrations'],
};
const groupIcons:Record<string,LucideIcon>={team:Users,products:Package,supply:Truck,sales:ShoppingBag,finance:ChartNoAxesCombined,system:Settings};
function NavigationSession({user,current,section,onOpenSection,query,onQueryChange,onNavigate,pages}:Props){
 const latest=useRef(user);useLayoutEffect(()=>{latest.current=user;},[user]);
 const filter=normalize(query),seen=new Set<string>();
 const available=pages.filter(page=>{if(['approvals','notifications'].includes(page.id)||seen.has(page.id))return false;seen.add(page.id);return navigationAllowed(user,page);});
 const activeGroup=section??groupForPage(current),active=workspaceGroups.find(group=>group.id===activeGroup)!;
 const children=available.filter(page=>groupForPage(page.id)===activeGroup);
 const primary=primaryPages[activeGroup].map(id=>children.find(page=>page.id===id)).filter((page):page is WorkspacePage=>Boolean(page));
 const shown=primary.length?primary:children.slice(0,4),extras=children.filter(page=>!shown.some(item=>item.id===page.id));
 const panelId=useId(),[toolsOpen,setToolsOpen]=useState(()=>extras.some(page=>page.id===current));
 function navigate(page:WorkspacePage){if(latest.current===user&&navigationAllowed(user,page))onNavigate(page.id);}
 function item(page:WorkspacePage,sub=false){return <button type="button" key={page.id} className={`${sub?'workspace-nav-subitem ':' '}nav-item${!section&&(current===page.id||(page.id==='tasks'&&current==='approvals'))?' selected':''}`} aria-current={!section&&(current===page.id||(page.id==='tasks'&&current==='approvals'))?'page':undefined} onClick={()=>navigate(page)}><page.icon size={16} aria-hidden="true"/><span>{page.name}</span></button>;}
 const results=available.filter(page=>normalize(page.name+(page.id==='tasks'?' задачи согласования обсуждения':'')).includes(filter));
 return <div className="workspace-nav"><label className="workspace-nav-search"><Search size={15} aria-hidden="true"/><input aria-label="Поиск раздела" placeholder="Найти раздел…" value={query} onChange={event=>onQueryChange(event.target.value)}/>{query&&<button className="fat-icon-button" type="button" aria-label="Очистить поиск раздела" onClick={()=>onQueryChange('')}>×</button>}</label><nav aria-label="Разделы рабочего пространства">{filter?<div className="workspace-nav-results">{workspaceGroups.map(group=>{const matches=results.filter(page=>groupForPage(page.id)===group.id);return matches.length?<section key={group.id} aria-label={group.name}><h3 className="workspace-nav-label">{group.name}</h3>{matches.map(page=>item(page))}</section>:null;})}{results.length===0&&<p className="workspace-nav-empty" role="status">Доступные разделы не найдены.</p>}</div>:<>
 <div className="workspace-nav-work" aria-label="Рабочие разделы">{primaryPages.work.map(id=>available.find(page=>page.id===id)).filter((page):page is WorkspacePage=>Boolean(page)).map(page=>item(page))}</div>
 <div className="workspace-nav-hubs" aria-label="Бизнес-разделы"><span className="workspace-nav-label">Рабочее пространство</span>{workspaceGroups.filter(group=>group.id!=='work').sort((a,b)=>['team','products','supply','sales','finance','system'].indexOf(a.id)-['team','products','supply','sales','finance','system'].indexOf(b.id)).map(group=>{const candidates=available.filter(page=>groupForPage(page.id)===group.id);const target=primaryPages[group.id].map(id=>candidates.find(page=>page.id===id)).find(Boolean)??candidates[0];if(!target)return null;const GroupIcon=groupIcons[group.id];return <button type="button" key={group.id} className={`workspace-nav-hub${activeGroup===group.id?' selected':''}`} aria-current={activeGroup===group.id?'location':undefined} onClick={()=>{const next=primaryPages[group.id].map(id=>pages.find(page=>page.id===id&&navigationAllowed(user,page))).find(Boolean)??pages.find(page=>groupForPage(page.id)===group.id&&navigationAllowed(user,page));if(next&&latest.current===user&&navigationAllowed(user,next)){if(onOpenSection&&group.id!=='team')onOpenSection(group.id);else navigate(next);}}}><GroupIcon size={20} aria-hidden="true"/><span>{group.name}</span></button>;})}</div>
 {!onOpenSection&&(activeGroup!=='work'||extras.length>0)&&children.length>0&&<section className="workspace-nav-context" aria-label={`Инструменты: ${active.name}`}><h3 className="workspace-nav-label">{active.name}</h3>{activeGroup!=='work'&&shown.map(page=>item(page,true))}{extras.length>0&&<div className="workspace-nav-tools"><button type="button" className="workspace-nav-all" aria-expanded={toolsOpen} aria-controls={panelId} onClick={()=>setToolsOpen(value=>!value)}>Все инструменты {active.name}<ChevronDown size={13} aria-hidden="true"/></button><div id={panelId} hidden={!toolsOpen}>{extras.map(page=>item(page,true))}</div></div>}</section>}
 {available.length===0&&<p className="workspace-nav-empty" role="status">Нет доступных разделов.</p>}</>}</nav></div>;
}
