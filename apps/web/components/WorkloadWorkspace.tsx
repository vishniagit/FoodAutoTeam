"use client";
import {taskDeadline,undatedLast} from '../lib/taskDeadline';
import {AdaptiveTable} from './AdaptiveTable';
import {useEffect,useLayoutEffect,useRef,useState,type MutableRefObject} from 'react';
import {api} from '../lib/api';
import {date,roleNames,type User} from '../lib/types';
import {Select,Button,Skeleton} from '../ui';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';

type Metrics={active:number;open:number;in_progress:number;waiting:number;overdue:number;done_in_period:number;cancelled_in_period:number;closed_without_event_basis:number;observed_close_hours:number|null;business_sla_tasks:number;effort:{planned_minutes:string;tasks_with_norm:number;tasks_without_norm:number}};
type Summary={as_of:string;period_start:string;days:number;scope:string;summary:Metrics};
type Group=Metrics&{key:string;label:string;active_employee:boolean|null};
type Overdue={id:string;title:string;role:string;source:string;status:string;due_at:string|null;assignee_name:string|null;overdue_hours:number};
type Page<T>={items:T[];as_of:string;has_more:boolean;next_cursor:string|null};
const sources:Record<string,string>={manual:'Ручные задачи',crm_followup:'CRM: следующий контакт',design_review:'Дизайн: согласование',stock_low:'Пополнение остатков',sample_action:'Образцы: запрос и оценка',sample_review:'Образцы: решение',review_escalation:'Отзывы: проверка безопасности',price_change_approve:'Цена: согласование изменения',idea_committee_review:'Идеи: рассмотрение комитетом',idea_sku_request:'Идеи: создание товара',idea_supplier_search:'Идеи: поиск поставщика',unmatched_finance_lines:'Финансы: разнесение операций',payout_mismatch:'Финансы: сверка выплаты',sku_link_missing:'Товары: подтверждение связи',purchase_order_approve:'Закупки: утверждение заказа',purchase_payment:'Закупки: подготовка оплаты',supply_delayed:'Поставка: перенос даты',acceptance_mismatch:'Приёмка: расхождение',quality_claim:'Качество: претензия поставщику',lot_expiring:'Партия: срок годности',quality_doc_expiring:'Документы: срок действия',token_expiring:'Доступ: срок действия'};
const statusNames:Record<string,string>={open:'К выполнению',in_progress:'В работе',waiting:'Ожидают решения'};
const hours=(value:number|null)=>value===null?'Неизвестно':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(value)+' ч';
const scopeOf=(user:User)=>JSON.stringify([user.roles,user.permissions]);
const canRead=(user:User)=>user.permissions.includes('tasks.read')&&user.permissions.includes('team.read');
const message=(error:unknown)=>error instanceof Error?error.message:'Не удалось загрузить отчёт';

export function WorkloadWorkspace({user}:{user:User}){
 const latestUser=useRef(user);useLayoutEffect(()=>{latestUser.current=user;},[user]);
 const [identity,setIdentity]=useState({user,generation:0});
 if(identity.user!==user)setIdentity({user,generation:identity.generation+1});
 if(!canRead(user))return <p role="alert">Недостаточно прав для отчёта нагрузки.</p>;
 return <WorkloadSession key={identity.generation+'|'+scopeOf(user)} user={user} latestUser={latestUser}/>;
}
function WorkloadSession({user,latestUser}:{user:User;latestUser:MutableRefObject<User>}){
 const [days,setDays]=useState(30),[revision,setRevision]=useState(0),[group,setGroup]=useState('person');
 const [scope]=useState(()=>scopeOf(user)),alive=useRef(false);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=()=>alive.current&&latestUser.current===user&&scopeOf(user)===scope&&canRead(user);
 return <div className="workload-workspace">
  <div className="workload-toolbar"><Select label="Период завершений" value={days} onChange={e=>{if(current())setDays(Number(e.target.value));}}><option value={7}>7 дней</option><option value={30}>30 дней</option><option value={90}>90 дней</option></Select><Button variant="secondary" className="secondary" onClick={()=>{if(current())setRevision(value=>value+1);}}>Обновить нагрузку</Button></div>
  <SummaryView key={'summary:'+days+':'+revision} path={'/workload/summary?days='+days} current={current}/>
  <section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'workload-workspace.bf568422'}}>Распределение нагрузки</HelpHeading></div><div className="tabs" role="group" aria-label="Группировка нагрузки">{[['person','По исполнителям'],['role','По ролям'],['type','По типам']].map(([value,label])=><button key={value} aria-pressed={group===value} className={`fat-control ${group===value?'active':''}`} onClick={()=>{if(current())setGroup(value);}}>{label}</button>)}</div>
   <GroupsView key={'groups:'+group+':'+days+':'+revision} group={group} days={days} current={current}/>
  </section>
  <section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'workload-workspace.a691622e'}}>Просроченные задачи</HelpHeading></div><OverdueView key={'overdue:'+days+':'+revision} days={days} current={current}/></section>
  <p className="workload-note">Средний срок жизни — календарные часы от создания до последнего однозначного зарегистрированного события завершения. Это не трудозатраты. Без такого события дата неизвестна и завершение не попадает в период. Нормативы отражают текущую оценку; экономия часов требует отдельных замеров. Разделы читаются независимо из текущих данных, а не из единого замороженного снимка.</p>
 </div>;
}
function useRead<T>(path:string,current:()=>boolean){
 const [retry,setRetry]=useState(0);
 const [state,setState]=useState<{path:string;retry:number;value:T|null;error:string;loading:boolean}>(()=>({path,retry,value:null,error:'',loading:true}));
 if(state.path!==path||state.retry!==retry)setState({path,retry,value:null,error:'',loading:true});
 const latest=useRef(current);useLayoutEffect(()=>{latest.current=current;},[current]);
 useLayoutEffect(()=>{let active=true;api<T>(path).then(value=>{if(active&&latest.current())setState({path,retry,value,error:'',loading:false});}).catch(error=>{if(active&&latest.current())setState({path,retry,value:null,error:message(error),loading:false});});return()=>{active=false;};},[path,retry]);
 return {...state,retry:()=>{if(latest.current())setRetry(value=>value+1);}};
}
function ReadState({loading,error,retry}:{loading:boolean;error:string;retry:()=>void}){return <>{loading&&<Skeleton label="Загрузка нагрузки" lines={2}/>}{error&&<div role="alert" className="error">{error}<Button variant="secondary" className="secondary" onClick={retry}>Повторить загрузку</Button></div>}</>;}
function SummaryView({path,current}:{path:string;current:()=>boolean}){
 const read=useRead<Summary>(path,current),report=read.value;
 return <><ReadState {...read}/>{report&&!read.loading&&<>
  <p className="workload-scope">{report.scope==='own_roles'?'Задачи ваших ролей':'Все доступные задачи организации'} · Сводка на {date(report.as_of)}. Открытая нагрузка включает всю текущую очередь; период {report.days} дней ограничивает завершения и отмены по событиям.</p>
  <div className="workload-counters">{[['Открытая нагрузка',report.summary.active],['К выполнению',report.summary.open],['В работе',report.summary.in_progress],['Ожидают решения',report.summary.waiting],['Просрочены',report.summary.overdue],['Завершены по событиям за период',report.summary.done_in_period]].map(([label,value])=><div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
  <p>Закрытых задач без однозначной даты события: {report.summary.closed_without_event_basis}. Они не считаются завершениями за период. Текущая оценка: {report.summary.effort.planned_minutes} мин.; задач без норматива: {report.summary.effort.tasks_without_norm}.</p>
 </>}</>;
}
function usePage<T>(base:string,current:()=>boolean){
 const [cursor,setCursor]=useState<string|null>(null),[history,setHistory]=useState<(string|null)[]>([]);
 const path=base+(cursor?'&cursor='+encodeURIComponent(cursor):'');const read=useRead<Page<T>>(path,current),navigating=useRef(false);
 useEffect(()=>{if(!read.loading)navigating.current=false;},[read.loading,read.value,read.error]);
 return {...read,next:()=>{if(current()&&!navigating.current&&!read.loading&&read.value?.next_cursor){navigating.current=true;setHistory(values=>[...values,cursor].slice(-20));setCursor(read.value.next_cursor);}},previous:()=>{if(current()&&!navigating.current&&!read.loading&&history.length){navigating.current=true;setCursor(history.at(-1)??null);setHistory(values=>values.slice(0,-1));}},canPrevious:history.length>0};
}
function Pager({read,label}:{read:ReturnType<typeof usePage>;label:string}){return <><p>Показано {read.value?.items.length??0} записей на странице · до25. Это не общий размер списка. Срез: {read.value?date(read.value.as_of):'неизвестен'}.</p><div className="workload-toolbar"><Button variant="secondary" className="secondary" disabled={read.loading||!read.canPrevious} onClick={read.previous}>Предыдущая страница {label}</Button><Button variant="secondary" className="secondary" disabled={read.loading||!read.value?.has_more} onClick={read.next}>Следующая страница {label}</Button></div></>;}
function GroupsView({group,days,current}:{group:string;days:number;current:()=>boolean}){
 const read=usePage<Group>('/workload/groups-page?limit=25&group='+group+'&days='+days,current);
 const label=(row:Group)=>group==='role'?roleNames[row.label]||row.label:group==='type'?sources[row.label]||row.label:row.label+(row.active_employee===false?' · неактивен':'');
 return <><ReadState {...read}/>{read.value&&!read.loading&&<><div className="table-scroll"><AdaptiveTable mobileLayout="table"><thead><tr><th>Группа<ContextHelp help={{id:'workload-workspace.ae8ad7b5'}}/></th><th>Открытые<ContextHelp help={{id:'workload-workspace.75bcc804'}}/></th><th>В работе<ContextHelp help={{id:'workload-workspace.9db2ea4b'}}/></th><th>Ожидают<ContextHelp help={{id:'workload-workspace.9cf13148'}}/></th><th>Просрочены<ContextHelp help={{id:'workload-workspace.d4e48c34'}}/></th><th>Завершены<ContextHelp help={{id:'workload-workspace.9c9add92'}}/></th><th>Отменены<ContextHelp help={{id:'workload-workspace.eaf1e863'}}/></th><th>Дата неизвестна<ContextHelp help={{id:'workload-workspace.31cd4a03'}}/></th><th>Средний срок жизни<ContextHelp help={{id:'workload-workspace.30a93aa7'}}/></th></tr></thead><tbody>{read.value.items.map(row=><tr key={row.key}><td>{label(row)}</td><td>{row.open}</td><td>{row.in_progress}</td><td>{row.waiting}</td><td>{row.overdue}</td><td>{row.done_in_period}</td><td>{row.cancelled_in_period}</td><td>{row.closed_without_event_basis}</td><td>{hours(row.observed_close_hours)}</td></tr>)}</tbody></AdaptiveTable></div>{!read.value.items.length&&<p>Доступных групп задач пока нет.</p>}<Pager read={read} label="групп"/></>}</>;
}
function OverdueView({days,current}:{days:number;current:()=>boolean}){
 const read=usePage<Overdue>('/workload/overdue-page?limit=25&days='+days,current);
 return <><ReadState {...read}/>{read.value&&!read.loading&&<><div className="table-scroll"><AdaptiveTable mobileLayout="table"><thead><tr><th>Задача<ContextHelp help={{id:'workload-workspace.4a19af34'}}/></th><th>Роль / исполнитель<ContextHelp help={{id:'workload-workspace.fc2ed234'}}/></th><th>Статус<ContextHelp help={{id:'workload-workspace.f7f293b5'}}/></th><th>Срок<ContextHelp help={{id:'workload-workspace.71e1ea68'}}/></th><th>Просрочка<ContextHelp help={{id:'workload-workspace.37165f05'}}/></th></tr></thead><tbody>{[...read.value.items].sort(undatedLast).map(row=><tr key={row.id}><td>{row.title}<small className="workload-source">{sources[row.source]||row.source}</small></td><td>{roleNames[row.role]||row.role}<small className="workload-source">{row.assignee_name||'Очередь роли'}</small></td><td>{statusNames[row.status]||row.status}</td><td>{taskDeadline(row.due_at,date)}</td><td>{row.due_at===null?'—':hours(row.overdue_hours)}</td></tr>)}</tbody></AdaptiveTable></div>{!read.value.items.length&&<p>Просроченных задач на странице нет.</p>}<Pager read={read} label="просрочек"/></>}</>;
}
