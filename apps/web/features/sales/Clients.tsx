'use client';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import {Ellipsis} from 'lucide-react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {ActionMenu,Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput,type ActionMenuItem} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
type Step={id:string;kind:string;kind_name:string;text:string;at:string;who:string|null;task:{id:string;open:boolean;due:string|null}|null};
type Deal={id:string;version:number;title:string;customer_id:string;customer:string;amount:string;stage:string;stage_name:string;next:string|null;next_name:string|null;expected_on:string;late:boolean;
 owner_role:string;owner_name:string;assignee_id:string|null;assignee:string|null;loss_reason:string;can:boolean;history:Step[];open_steps:number};
type Customer={id:string;version:number;name:string;company:string;email:string;phone:string;source:string;note:string;active:boolean;deals:number;open_amount:string;won_amount:string};
type Data={deals:Deal[];customers:Customer[];summary:{open:number;open_amount:string;late:number;won_amount:string};owners:{key:string;name:string}[];today:string;can:{write:boolean}};
type Ask={kind:'deal';deal:Deal|null;customer?:string}|{kind:'customer';customer:Customer|null}|{kind:'step';deal:Deal}|{kind:'lost'|'reopen';deal:Deal};
const rub=(x:string|number)=>{const n=Number(x);return n.toLocaleString('ru-RU',{minimumFractionDigits:n%1?2:0,maximumFractionDigits:2})+' ₽';};
const plus=(x:string,n:number)=>{const d=new Date(x+'T12:00:00');d.setDate(d.getDate()+n);return d.toISOString().slice(0,10);};
const day=(x:string)=>new Date(x.length===10?x+'T12:00:00':x).toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={new:'neutral',qualified:'neutral',proposal:'neutral',negotiation:'warning',won:'success',lost:'error'};
/** The deal a link points at: by deal, by a call or meeting of it, or none. */
export function target(deals:Pick<Deal,'id'|'history'>[],deal?:string,step?:string){return deal??(step?deals.find(d=>d.history.some(h=>h.id===step))?.id:undefined);}
/** Planned calls and meetings still open, nearest first. */
export function planned(d:Pick<Deal,'history'>){return d.history.filter(h=>h.task?.open).sort((a,b)=>(a.task!.due??'').localeCompare(b.task!.due??''));}
/** Customers and deals: what is in work, at which stage, for how much and what is next. */
export function Clients({deal,step,customer}:{deal?:string;step?:string;customer?:string}={}){const client=useQueryClient();const [view,setView]=useState(customer?'customers':deal||step?'all':'open');const [q,setQ]=useState('');const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['crm'],queryFn:()=>api<Data>('/v2/sales/clients')});
 const refresh=()=>{setAsk(null);void client.invalidateQueries({queryKey:['crm']});};
 const move=useMutation({mutationFn:(d:Deal)=>api('/crm/deals/'+d.id,'PATCH',{version:d.version,stage:d.next}),onSuccess:refresh});
 const d=query.data;
 const header=<EntityHeader title="Клиенты и сделки" description="Оптовые и корпоративные клиенты: сделки по этапам, суммы, сроки и следующий шаг" action={d?.can.write?d.customers.some(c=>c.active)?<Button onClick={()=>setAsk({kind:'deal',deal:null})}>Новая сделка</Button>:d.customers.length?<Button onClick={()=>setAsk({kind:'customer',customer:null})}>Новый клиент</Button>:undefined:undefined} menu={d?.can.write&&(d.customers.some(c=>c.active)||!d.customers.length)?<Button variant="ghost" onClick={event=>{event.currentTarget.closest('details')?.removeAttribute('open');setAsk({kind:'customer',customer:null});}}>Новый клиент</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!d)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const focus=target(d.deals,deal,step);
 const groups:[string,string,(x:Deal)=>boolean][]=[['open','В работе',x=>!['won','lost'].includes(x.stage)],['won','Выиграны',x=>x.stage==='won'],['lost','Проиграны',x=>x.stage==='lost'],['all','Все сделки',()=>true]];
 const scopedDeals=d.deals.filter(x=>(!focus||x.id===focus)&&(!customer||x.customer_id===customer)),scopedCustomers=d.customers.filter(c=>!customer||c.id===customer);
 const deals=scopedDeals.filter(x=>view==='customers'||groups.find(g=>g[0]===view)![2](x)).filter(x=>textMatches(q,x.title,x.customer,x.owner_name,x.assignee));
 const customers=scopedCustomers.filter(c=>textMatches(q,c.name,c.company,c.email,c.phone,c.source,c.note));
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <div data-ui="metrics" className={own.tiles}><article><span>В работе · {d.summary.open}</span><strong data-ui="metric-value">{rub(d.summary.open_amount)}</strong></article><article data-bad={d.summary.late>0}><span>Срок прошёл</span><strong data-ui="metric-value">{d.summary.late}</strong></article><article><span>Выиграно</span><strong data-ui="metric-value">{rub(d.summary.won_amount)}</strong></article></div>
  <ListToolbar label="Поиск" placeholder={view==='customers'?'Имя, компания или телефон':'Сделка, клиент или ответственный'} search={q} onSearch={setQ} view={view} onView={setView} viewLabel="Список" views={[...groups.map(([key,title,match])=>[key,title,scopedDeals.filter(match).length] as const),['customers','Клиенты',scopedCustomers.length]]} shown={view==='customers'?customers.length:deals.length} total={view==='customers'?scopedCustomers.length:scopedDeals.length} initialView={view==='customers'?'customers':deal||step?'all':'open'} reset={()=>{setQ('');if(view!=='customers')setView(deal||step?'all':'open')}}/>
  {(focus||customer)&&<p className="fat-muted">{focus?'Показана одна сделка':'Сделки одного клиента'} · <Link className="fat-link" href="/sales/clients">все сделки</Link></p>}
  {move.error&&<ErrorState error={move.error}/>}
  {view==='customers'?(customers.length?<ul className={list.list}>{customers.map(c=><li key={c.id} className={list.item}><div className={list.body}>
    <div className={list.head}>{c.deals>0?<Link className="fat-link" href={'/sales/clients?customer='+c.id}><strong>{c.name}</strong></Link>:<strong>{c.name}</strong>}{!c.active&&<Badge tone="neutral">В архиве</Badge>}</div>
    <small className={list.meta}>{c.company&&<span>{c.company}</span>}{c.phone&&<a className="fat-link" href={'tel:'+c.phone.replace(/[^\d+]/g,'')}>{c.phone}</a>}{c.email&&<a className="fat-link" href={'mailto:'+c.email}>{c.email}</a>}{c.source&&c.source!=='manual'&&<span>откуда: {c.source}</span>}</small>
    <small className={own.counts}><span>Сделок <b>{c.deals}</b></span>{Number(c.open_amount)>0&&<span>в работе <b>{rub(c.open_amount)}</b></span>}{Number(c.won_amount)>0&&<span>выиграно <b>{rub(c.won_amount)}</b></span>}</small>
    {c.note&&<p className={list.next}>{c.note}</p>}
   </div>{d.can.write&&<div className={list.actions}><ActionMenu label={<Ellipsis size={16} aria-hidden="true"/>} ariaLabel={'Действия: '+c.name} variant="ghost" items={[{key:'edit',label:'Изменить',onSelect:()=>setAsk({kind:'customer',customer:c})},...(c.active?[{key:'deal',label:'Новая сделка',onSelect:()=>setAsk({kind:'deal',deal:null,customer:c.id})}]:[])]}/></div>}</li>)}</ul>
    :<EmptyState title={scopedCustomers.length?'Клиенты не найдены':'Клиентов пока нет'} action={scopedCustomers.length?<Button variant="secondary" onClick={()=>setQ('')}>Сбросить поиск</Button>:d.can.write?<Button onClick={()=>setAsk({kind:'customer',customer:null})}>Добавить первого клиента</Button>:undefined} description={scopedCustomers.length?'Измените запрос или очистите поиск.':'Добавьте оптового покупателя, магазин или дистрибьютора.'}/>)
   :deals.length?<ul className={list.list}>{deals.map(x=>{const next=planned(x)[0],last=x.history[0];return <li key={x.id} className={list.item+(focus===x.id?' '+own.focus:'')}><div className={list.body}>
    <div className={list.head}><strong>{x.title}</strong><Badge tone={TONE[x.stage]??'neutral'}>{x.stage_name}</Badge>{x.late&&<Badge tone="error">Срок прошёл</Badge>}</div>
    <small className={list.meta}><Link className="fat-link" href={'/sales/clients?customer='+x.customer_id}>{x.customer}</Link><span>{rub(x.amount)}</span><span>{x.stage==='won'||x.stage==='lost'?'ожидалась':'ожидаем'} {day(x.expected_on)}</span><span>{x.assignee??x.owner_name}</span></small>
    {x.stage==='lost'&&x.loss_reason&&<p className={list.next}>Причина: {x.loss_reason}</p>}
    {next?<p className={list.next}>Дальше: {next.kind_name.toLowerCase()} {next.task?.due&&<>до {day(next.task.due)} </>}— {next.text} <Link className="fat-link" href={'/tasks/'+next.task!.id}>задача</Link></p>
     :last?<p className="fat-muted">Последнее: {last.kind_name.toLowerCase()} {day(last.at)} — {last.text}</p>:!['won','lost'].includes(x.stage)&&<p className={list.next}>Следующий шаг не запланирован</p>}
    {x.history.length>0&&<details><summary>История · {x.history.length}</summary><ul className={styles.history}>{x.history.map(h=><li key={h.id}><b>{h.kind_name}</b> {day(h.at)}{h.who?' · '+h.who:''}: {h.text}{h.task&&<> · <Link className="fat-link" href={'/tasks/'+h.task.id}>{h.task.open?'задача открыта':'задача закрыта'}</Link></>}</li>)}</ul></details>}
   </div>{x.can&&<div className={list.actions}>{x.next&&<Button variant="secondary" disabled={move.isPending} onClick={()=>move.mutate(x)}>{x.next==='won'?'Выиграна':'→ '+x.next_name}</Button>}
    <ActionMenu label={<Ellipsis size={16} aria-hidden="true"/>} ariaLabel={'Действия: '+x.title} variant="ghost" items={dealActions(x,setAsk)}/></div>}</li>;})}</ul>
   :<EmptyState title={d.deals.length?'Сделок по этому фильтру нет':'Сделок пока нет'} action={d.deals.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all');}}>Показать все сделки</Button>:d.can.write?<Button onClick={()=>setAsk(d.customers.some(c=>c.active)?{kind:'deal',deal:null}:{kind:'customer',customer:null})}>{d.customers.some(c=>c.active)?'Создать первую сделку':'Добавить первого клиента'}</Button>:undefined} description={d.customers.length?'В этом фильтре сделок нет.':'Сначала добавьте клиента, затем — сделку с ним.'}/>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={!ask?'':ask.kind==='customer'?(ask.customer?'Клиент · '+ask.customer.name:'Новый клиент'):ask.kind==='deal'?(ask.deal?'Сделка · '+ask.deal.title:'Новая сделка'):ask.kind==='step'?'Записать по сделке · '+ask.deal.title:ask.kind==='lost'?'Сделка проиграна':'Вернуть сделку в работу'}>
   {ask?.kind==='customer'&&<CustomerForm c={ask.customer} done={refresh}/>}{ask?.kind==='deal'&&<DealForm x={ask.deal} customer={ask.customer} data={d} done={refresh}/>}
   {ask?.kind==='step'&&<StepForm x={ask.deal} done={refresh}/>}{(ask?.kind==='lost'||ask?.kind==='reopen')&&<StageForm x={ask.deal} lost={ask.kind==='lost'} done={refresh}/>}</Dialog>
 </>;}
/** A deal's less frequent actions: record a step, edit, mark lost or reopen. */
function dealActions(x:Deal,setAsk:(ask:Ask)=>void):ActionMenuItem[]{const open=!['won','lost'].includes(x.stage);return [
 {key:'step',label:'Записать звонок или заметку',onSelect:()=>setAsk({kind:'step',deal:x})},
 ...(open?[{key:'edit',label:'Изменить',onSelect:()=>setAsk({kind:'deal',deal:x})},{key:'lost',label:'Проиграна',onSelect:()=>setAsk({kind:'lost',deal:x})}]:[]),
 ...(x.stage==='lost'?[{key:'reopen',label:'Вернуть в работу',onSelect:()=>setAsk({kind:'reopen',deal:x})}]:[]),
];}
function CustomerForm({c,done}:{c:Customer|null;done:()=>void}){const [v,setV]=useState({name:c?.name??'',company:c?.company??'',email:c?.email??'',phone:c?.phone??'',source:c?.source&&c.source!=='manual'?c.source:'',note:c?.note??'',active:c?.active??true});
 const set=(k:'name'|'company'|'email'|'phone'|'source'|'note')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>{const body={name:v.name.trim(),company:v.company.trim(),email:v.email.trim(),phone:v.phone.trim(),source:v.source.trim()||'manual',note:v.note.trim()};return c?api('/crm/customers/'+c.id,'PUT',{...body,version:c.version,active:v.active}):api('/crm/customers','POST',body);},onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/sales/clients"} unsafeCreate={!c} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <div className={styles.pair}><label>Имя или название<input value={v.name} onChange={set('name')} required minLength={2} maxLength={200}/></label><label>Компания<input value={v.company} onChange={set('company')} maxLength={200}/></label></div>
  <div className={styles.pair}><label>Телефон<input type="tel" value={v.phone} onChange={set('phone')} maxLength={60}/></label><label>Email<input type="email" value={v.email} onChange={set('email')} maxLength={200}/></label></div>
  <label>Откуда пришёл<input value={v.source} onChange={set('source')} maxLength={120} placeholder="Например: выставка, сайт, рекомендация"/></label>
  <label>Заметка<textarea rows={3} value={v.note} onChange={set('note')} maxLength={4000}/></label>
  {c&&<label className={own.check}><input type="checkbox" checked={!v.active} onChange={e=>setV({...v,active:!e.target.checked})}/>В архиве — новые сделки с ним не заводятся</label>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{c?'Сохранить':'Добавить клиента'}</Button></GuardedForm>;}
function DealForm({x,customer,data,done}:{x:Deal|null;customer?:string;data:Data;done:()=>void}){
 const options=data.customers.filter(c=>c.active||c.id===x?.customer_id);
 const [v,setV]=useState(()=>({customer:x?.customer_id??customer??'',title:x?.title??'',amount:x?Number(x.amount).toString():'',on:x?.expected_on??plus(data.today,14),owner:x?.owner_role??'marketplace_manager'}));
 const set=(k:'customer'|'title'|'amount'|'on'|'owner')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>{const body={customer_id:v.customer,title:v.title.trim(),amount:Number(v.amount.replace(',','.')).toFixed(2),owner_role:v.owner,assignee_id:v.owner===x?.owner_role?x.assignee_id:null,expected_on:v.on};
  return x?api('/crm/deals/'+x.id,'PUT',{...body,version:x.version}):api('/crm/deals','POST',body);},onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/sales/clients"} unsafeCreate={!x} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <Select label="Клиент" value={v.customer} onChange={set('customer')} required><option value="">Выберите клиента</option>{options.map(c=><option key={c.id} value={c.id}>{c.name}{c.company?' · '+c.company:''}</option>)}</Select>
  <label>Что продаём<input value={v.title} onChange={set('title')} required minLength={3} maxLength={200} placeholder="Например: поставка пастилы в сеть кофеен, 200 коробок"/></label>
  <div className={styles.pair}><label>Сумма, ₽<input inputMode="decimal" value={v.amount} onChange={set('amount')} required pattern="[0-9]+([.,][0-9]{1,2})?"/></label><DateInput label="Когда ждём решения" value={v.on} onChange={set('on')} required/></div>
  <Select label="Ведёт" value={v.owner} onChange={set('owner')}>{data.owners.map(o=><option key={o.key} value={o.key}>{o.name}</option>)}</Select>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!v.customer}>{x?'Сохранить':'Создать сделку'}</Button></GuardedForm>;}
function StepForm({x,done}:{x:Deal;done:()=>void}){const closed=['won','lost'].includes(x.stage);const [v,setV]=useState({kind:closed?'note':'call',text:'',days:'2'});
 const save=useMutation({mutationFn:()=>api('/crm/deals/'+x.id+'/activities','POST',{kind:v.kind,text:v.text.trim(),due_days:Number(v.days)}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/sales/clients?deal="+x.id} unsafeCreate={true} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <Select label="Что записать" value={v.kind} onChange={e=>setV({...v,kind:e.target.value})} disabled={closed}><option value="call">Запланировать звонок</option><option value="meeting">Запланировать встречу</option><option value="note">Заметка о том, что было</option></Select>
  <label>{v.kind==='note'?'Что произошло':'О чём'}<textarea rows={3} value={v.text} onChange={e=>setV({...v,text:e.target.value})} required minLength={3} maxLength={4000}/></label>
  {v.kind!=='note'&&<><label>Через сколько дней<input type="number" min={1} max={365} value={v.days} onChange={e=>setV({...v,days:e.target.value})} required/></label>
   <p className="fat-muted">Ведущему сделку ({x.assignee??x.owner_name.toLowerCase()}) придёт задача со сроком. Если сделку закроют, задача отменится.</p></>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Записать</Button></GuardedForm>;}
function StageForm({x,lost,done}:{x:Deal;lost:boolean;done:()=>void}){const [reason,setReason]=useState('');
 const save=useMutation({mutationFn:()=>api('/crm/deals/'+x.id,'PATCH',{version:x.version,stage:lost?'lost':'new',reason:reason.trim()}),onSuccess:done});
 return <GuardedForm draft={reason} busy={save.isPending} error={save.error} reviewHref={"/sales/clients?deal="+x.id} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <p><b>{x.title}</b> · {x.customer} · {rub(x.amount)}</p>
  <label>{lost?'Почему не получилось':'Почему возвращаем'}<textarea rows={3} value={reason} onChange={e=>setReason(e.target.value)} required minLength={3} maxLength={2000} placeholder={lost?'Например: выбрали поставщика дешевле':'Например: клиент вернулся с новым запросом'}/></label>
  {lost&&x.open_steps>0&&<p className="fat-muted">Запланированные звонки и встречи по сделке отменятся.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||reason.trim().length<3}>{lost?'Сделка проиграна':'Вернуть в работу'}</Button></GuardedForm>;}
