'use client';
import {useLayoutEffect,useRef} from 'react';
import type {User} from '../lib/types';
import {sectionScenarios} from '../lib/workspaceScenarios';
import {ArrowLeft} from 'lucide-react';
import {navigationAllowed,groupForPage,workspaceGroups,type WorkspacePage} from './WorkspaceNavigation';
const primary:Record<string,string[]>={work:['tasks','approvals','notifications'],team:['tasks','personal-delivery','workload','team-digests'],products:['catalog','new-products','content','designer','quality','ideas'],supply:['procurement','suppliers','planning','quarantine'],sales:['marketplace-sales','sales','reviews','review-analysis'],finance:['finance','price-economics','payout-reconciliation'],system:['onboarding','team','sessions','access-policies','integrations','crm']};
const labels:Record<string,string>={catalog:'Каталог','new-products':'Новые продукты',content:'Контент',designer:'Дизайн',quality:'Качество',ideas:'Идеи',procurement:'Заказы и приёмка',suppliers:'Поставщики',planning:'Запасы и прогноз',quarantine:'Карантин',crm:'Сделки и клиенты',reviews:'Покупатели','review-analysis':'Темы отзывов',team:'Сотрудники',workload:'Нагрузка','process-maps':'Процессы',automation:'Автоматизация',finance:'Отчёты','price-economics':'Экономика цены','payout-reconciliation':'Сверка выплат',onboarding:'Готовность',sessions:'Сессии','access-policies':'Доступ',integrations:'Интеграции'};
const toolCategories:readonly {label:string;ids:readonly string[]}[]=[
 {label:'Данные товара',ids:['sku-matrix','import-defects','food-specs','sku-attributes','core-field-provenance','catalog-extended-export']},
 {label:'Контент и запуск',ids:['packaging','content-quality','content-experiments','sku-launch','radar']},
 {label:'Документы и контроль качества',ids:['compliance','quality-expiry','catalog-quality','contracts','samples']},
 {label:'Поставщики и движение товара',ids:['supplier-sku-conditions','rfqs','shipment-plans','disposal']},
 {label:'Прогноз и риски',ids:['forecast-decisions','forecast-quality','supply-risk','forecast-automation']},
 {label:'Продажи и общение',ids:['buyer-conversations','sales-signals','change-reviews']},
 {label:'Платежи и себестоимость',ids:['order-payments','lot-costs','lot-allocations','finance-mapping','data-marts']},
 {label:'Организация работы',ids:['effort','monthly-adoption','process-uat','task-types','calendar','automatic-capture','knowledge','assistant-tools']},
 {label:'Уведомления и история',ids:['personal-delivery','team-digests','notification-settings','task-transitions','overview','audit']},
 {label:'Настройки и обслуживание',ids:['pii-lifecycle','request-metrics','queue-health','retention','ai-gateway','prompts','streams']},
];
export function WorkflowContext({user,current,pages,onNavigate,scenarioKey,onOpenSection,hidden}:{user:User;current:string;pages:readonly WorkspacePage[];onNavigate:(id:string,scenario?:string)=>void;scenarioKey?:string|null;onOpenSection?:(id:string,scenario?:string)=>void;hidden?:boolean}){
 const latest=useRef(user);useLayoutEffect(()=>{latest.current=user;},[user]);
 if(current==='overview'||hidden)return null;
 const group=workspaceGroups.find(item=>item.id===groupForPage(current));if(!group)return null;
 const allowed=pages.filter(page=>groupForPage(page.id)===group.id&&navigationAllowed(user,page));if(allowed.length<2)return null;
 const ids=primary[group.id]||[];const main=ids.flatMap(id=>{const page=allowed.find(item=>item.id===id);return page?[page]:[];});const selected=allowed.find(page=>page.id===current);if(selected&&!main.includes(selected))main.push(selected);const extra=allowed.filter(page=>!main.includes(page));
 const go=(id:string)=>{const page=allowed.find(item=>item.id===id);if(page&&latest.current===user&&navigationAllowed(user,page))onNavigate(id);};
 if(onOpenSection&&group.id!=='work'){
  const allFlows=Object.entries(sectionScenarios).flatMap(([section,flows])=>flows.map(flow=>({section,flow})));
  const active=allFlows.find(item=>item.flow.id===scenarioKey&&item.flow.steps.includes(current))??allFlows.find(item=>item.section===group.id&&item.flow.steps.includes(current));
  const candidates=active?active.flow.steps.flatMap(id=>{const page=pages.find(item=>item.id===id);return page&&navigationAllowed(user,page)?[page]:[];}):allowed;
  return <nav className="process-context" aria-label="Контекст рабочего процесса"><button className="fat-button fat-button-secondary" type="button" onClick={()=>{if(latest.current===user&&pages.some(page=>groupForPage(page.id)===(active?.section??group.id)&&navigationAllowed(user,page)))onOpenSection(active?.section??group.id,active?.flow.id);}}><ArrowLeft size={14} aria-hidden="true"/>{active?.flow.title??group.name}</button><label><span>Текущий инструмент</span><select aria-label="Инструмент рабочего процесса" value={current} onChange={event=>{const page=candidates.find(item=>item.id===event.target.value);if(page&&latest.current===user&&navigationAllowed(user,page))onNavigate(page.id,active?.flow.id);}}>{candidates.map(page=><option key={page.id} value={page.id}>{page.name}</option>)}</select></label></nav>;
 }
 const categorized=new Set(toolCategories.flatMap(category=>category.ids));
 return <nav className="workspace-section-tabs" aria-label={`Процесс: ${group.name}`}><div>{main.map(page=><button className="fat-button fat-button-secondary" key={page.id} aria-label={`Перейти: ${page.name}`} aria-current={page.id===current?'page':undefined} onClick={()=>go(page.id)}>{labels[page.id]||page.name}</button>)}</div>{extra.length>0&&<label className="workspace-tools-select"><span>Инструменты раздела</span><select aria-label="Другие инструменты раздела" value="" onChange={event=>go(event.target.value)}><option value="">Выбрать инструмент · {extra.length}</option>{toolCategories.map(category=>{const tools=extra.filter(page=>category.ids.includes(page.id));return tools.length?<optgroup key={category.label} label={category.label}>{tools.map(page=><option key={page.id} value={page.id}>{page.name}</option>)}</optgroup>:null;})}{extra.filter(page=>!categorized.has(page.id)).map(page=><option key={page.id} value={page.id}>{page.name}</option>)}</select></label>}</nav>;
}
