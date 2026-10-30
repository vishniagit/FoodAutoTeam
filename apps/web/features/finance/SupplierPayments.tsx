'use client';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput} from '../../ui';
import {ActionMenu} from '../../ui/FormControls';
import {Ellipsis} from 'lucide-react';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from './SupplierPayments.module.css';
type Stage={stage_id:string;label:string;due_on:string;amount:string;paid:string;remaining:string;state:'planned'|'partial'|'paid';late:boolean};
type Plan={id:string;version:number;status:string;source_ref:string;source_note:string;current:boolean;stages:Stage[]};
type Item={order_id:string;order_version:number;order_status:string;supplier:string;supplier_id:string;sku_name:string;quantity:number;total:string;expected_on:string;task_id:string|null;
 plan:Plan|null;state:'none'|'draft'|'ready'|'paid'|'cancelled'|'broken';paid:string;remaining:string;next_due:string|null;late:boolean;problem?:string};
type Data={pagination?:{offset:number;limit:number;total:number;has_more:boolean};items:Item[];summary:{overdue:string;week:string;no_plan:number;unconfirmed:number};statuses:Record<string,string>;today:string;can:{terms:boolean;pay:boolean}};
type Kind='terms'|'refresh'|'confirm'|'payment'|'cancel';
type Draft={id?:string;label:string;due_on:string;amount:string};
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={none:'warning',draft:'warning',paid:'success',cancelled:'neutral',broken:'error'};
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{minimumFractionDigits:0,maximumFractionDigits:2})+' ₽';
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
const plus=(x:string,n:number)=>{const d=new Date(x+'T12:00:00');d.setDate(d.getDate()+n);return d.toISOString().slice(0,10);};
/** Splits a total in kopecks by percents; the last stage takes the rounding rest so the sum stays exact. */
export function split(total:string,shares:number[]){const cents=Math.round(Number(total)*100);let left=cents;
 return shares.map((p,i)=>{const part=i===shares.length-1?left:Math.round(cents*p/100);left-=part;return (part/100).toFixed(2);});}
/** Ready schedules: all before shipping, half and half, 30 / 70. */
export function templates(total:string,today:string,expected:string){const before=expected>today?expected:today;
 return [{key:'full',label:'100 % предоплата',stages:[{label:'Предоплата',due_on:today,amount:total}]},
  {key:'half',label:'50 / 50',stages:split(total,[50,50]).map((amount,i)=>({label:i?'Перед отгрузкой':'Предоплата',due_on:i?before:today,amount}))},
  {key:'third',label:'30 / 70',stages:split(total,[30,70]).map((amount,i)=>({label:i?'После приёмки':'Предоплата',due_on:i?plus(before,7):today,amount}))}];}
/** Difference between the stages and the order total in kopecks: 0 when the schedule adds up. */
export function gap(total:string,stages:{amount:string}[]){return Math.round(Number(total)*100)-stages.reduce((s,x)=>s+Math.round(Number(x.amount||0)*100),0);}
/** Stage ids for saving: kept ones stay, new ones get the next free «sN». */
export function ids(stages:{id?:string}[]){const used=new Set(stages.map(s=>s.id).filter(Boolean));let n=1;
 return stages.map(s=>{if(s.id)return s.id;while(used.has('s'+n))n++;used.add('s'+n);return 's'+n;});}
type Ask={item:Item;kind:Kind};
/** Payments to suppliers: schedule per approved order, what is paid, due and late. */
export function SupplierPayments({order}:{order?:string}={}){const client=useQueryClient();const [offset,setOffset]=useState(0);const [view,setView]=useState(order?'all':'open'),[search,setSearch]=useState('');const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['supplier-payments',order,offset],queryFn:()=>api<Data>('/v2/finance/supplier-payments?'+new URLSearchParams({limit:'25',offset:String(offset),...(order?{order_id:order}:{})}))});
 const header=<EntityHeader title="Оплаты поставщикам" description="Графики оплат по согласованным заказам: что оплачено, что к оплате и что просрочено" action={<Link className="fat-button fat-button-secondary" href="/supply/orders">Заказы поставщикам</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 if((d.pagination?.total??d.items.length)===0)return <>{header}<EmptyState title="Согласованных заказов нет" description="Графики оплат появляются у заказов после согласования руководителем." action={<Link className="fat-button fat-button-secondary" href="/supply/orders">Открыть заказы поставщикам</Link>}/></>;
 const groups:[string,string,(i:Item)=>boolean][]=[['open','К оплате',i=>i.state==='ready'],['setup','Нужен график',i=>i.state==='none'||i.state==='draft'||i.state==='broken'||!!i.plan&&!i.plan.current&&i.state!=='paid'&&i.state!=='cancelled'],['paid','Оплаченные',i=>i.state==='paid'],['all','Все',()=>true]];
 const shown=d.items.filter(groups.find(g=>g[0]===view)![2]).filter(i=>textMatches(search,i.sku_name,i.supplier,i.plan?.source_ref,...(i.plan?.stages.map(s=>s.label)??[])));
 return <>{header}{d.pagination&&<p className="fat-muted">Показатели и фильтры относятся к текущей странице заказов · всего заказов {d.pagination.total}.{order&&<Link className="fat-link" href="/finance/supplier-payments"> Все платежи →</Link>}</p>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <div data-ui="metrics" className={own.tiles}><article data-help-anchor data-bad={Number(s.overdue)>0}><span>Просрочено<ContextHelp help={{id:'supplier-payment.overdue',context:{value:s.overdue,unit:'money'}}}/></span><strong data-ui="metric-value">{rub(s.overdue)}</strong></article><article data-help-anchor><span>На этой неделе<ContextHelp help={{id:'supplier-payment.week',context:{value:s.week,unit:'money'}}}/></span><strong data-ui="metric-value">{rub(s.week)}</strong></article>
   <article data-help-anchor data-warn={s.no_plan>0}><span>Без графика<ContextHelp help={{id:'supplier-payment.no-plan',context:{value:s.no_plan,unit:'number'}}}/></span><strong data-ui="metric-value">{s.no_plan}</strong></article><article data-help-anchor><span>Ждут подтверждения<ContextHelp help={{id:'supplier-payment.unconfirmed',context:{value:s.unconfirmed,unit:'number'}}}/></span><strong data-ui="metric-value">{s.unconfirmed}</strong></article></div>
  <ListToolbar label="Поиск платежа" placeholder="Товар, поставщик или документ" search={search} onSearch={setSearch} view={view} onView={setView} views={groups.map(([key,title,match])=>[key,title,d.items.filter(match).length])} shown={shown.length} total={d.items.length} initialView="open" reset={()=>{setSearch('');setView('open')}}/>
  {shown.length?<ul className={list.list}>{shown.map(i=><Row key={i.order_id} i={i} d={d} act={kind=>setAsk({item:i,kind})}/>)}</ul>
   :<EmptyState title={d.items.length?'Платежей по этому фильтру нет':'Согласованных заказов нет'} action={d.items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all')}}>Показать все заказы</Button>:<Link className="fat-button fat-button-secondary" href="/supply/orders">Открыть заказы поставщикам</Link>} description="Графики оплат появляются у заказов после согласования руководителем."/>}
  <details className="fat-muted fat-footnote"><summary>Как работают графики оплат</summary><p>После согласования заказа закупщик или финансист задаёт график оплат, финансист его подтверждает и отмечает оплаты по платёжкам. Отсюда ничего не платится и в банк не уходит.</p></details>
  {d.pagination&&<div className="fat-block-actions"><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-25))}>Предыдущие заказы</Button><span>Страница {offset/25+1}</span><Button variant="secondary" disabled={!d.pagination.has_more} onClick={()=>setOffset(n=>n+25)}>Следующие заказы</Button></div>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?{terms:'График оплат',refresh:'Обновить график по заказу',confirm:'Подтвердить график',payment:'Отметить оплату',cancel:'Отменить график'}[ask.kind]:''}>
   {ask&&<Form {...ask} today={d.today} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['supplier-payments']});}}/>}</Dialog>
 </>;}
function Row({i,d,act}:{i:Item;d:Data;act:(k:Kind)=>void}){const p=i.plan,stale=!!p&&!p.current&&i.state!=='paid'&&i.state!=='cancelled';
 const paidShare=Number(i.total)?Math.round(Number(i.paid)*100/Number(i.total)):0;
 const actions:Kind[]=[];
 if(stale&&d.can.terms)actions.push('refresh');
 else{if((i.state==='none'||i.state==='draft'||i.state==='cancelled')&&d.can.terms)actions.push('terms');
  if(i.state==='draft'&&d.can.pay)actions.push('confirm');if(i.state==='ready'&&d.can.pay)actions.push('payment');
  if((i.state==='draft'||i.state==='ready')&&d.can.pay)actions.push('cancel');}
 const names={terms:i.plan?'Изменить график':'Задать график',refresh:'Обновить по заказу',confirm:'Подтвердить',payment:'Отметить оплату',cancel:'Отменить график'},main=(['payment','confirm','refresh','terms'] as Kind[]).find(k=>actions.includes(k)),rest=actions.filter(k=>k!==main);
 return <li className={list.item}><div className={list.body}>
  <div className={list.head}><strong>{i.supplier}</strong><Badge tone={i.late?'error':stale?'warning':TONE[i.state]??'neutral'}>{i.late?'Просрочена оплата':stale?'Заказ изменился':d.statuses[i.state]}</Badge></div>
  <small className={list.meta}><Link className="fat-link" href={'/supply/orders/'+i.order_id}>{i.sku_name}</Link><span>{i.quantity} шт. · {i.order_status}</span><span>Сумма {rub(i.total)}</span><span>Поставка {day(i.expected_on)}</span>{p&&<span>Основание: {p.source_ref}</span>}</small>
  {p&&<><div className={own.bar} role="img" aria-label={`Оплачено ${paidShare} %`}><span style={{width:paidShare+'%'}}/></div>
   <ContextHelp help={{id:'supplier-payment.schedule'}}/><ol className={own.stages}>{p.stages.map(st=><li key={st.stage_id} data-state={st.state} data-late={st.late}><b>{st.label}</b> · {rub(st.amount)} до {day(st.due_on)}<small>{st.state==='paid'?'оплачено':st.state==='partial'?`оплачено ${rub(st.paid)}, осталось ${rub(st.remaining)}`:st.late?'просрочено':'не оплачено'}</small></li>)}</ol></>}
  {i.problem&&<p className={own.warn}>{i.problem}</p>}
  {stale&&<p className={own.warn}>Заказ изменился после того, как задали график (например, его отгрузили). Обновите график по заказу — финансист подтвердит его заново, оплаты сохранятся.</p>}
  {i.state==='ready'&&i.next_due&&<p className={list.next}>Дальше: оплатить {rub(i.remaining)}, ближайший срок {day(i.next_due)}</p>}
  {i.state==='none'&&<p className={list.next}>Дальше: задать график оплат{i.task_id&&<> · <Link className="fat-link" href={'/tasks/'+i.task_id}>задача финансисту</Link></>}</p>}
  {i.state==='draft'&&!stale&&<p className={list.next}>Дальше: финансист подтверждает график</p>}
 </div><div className={list.actions}>{main&&<Button variant={main==='payment'||main==='confirm'?'primary':'secondary'} size="small" onClick={()=>act(main)}>{names[main]}</Button>}{rest.length>0&&<ActionMenu variant="ghost" label={<Ellipsis size={16} aria-hidden="true"/>} ariaLabel={'Ещё действия с графиком: '+i.supplier} items={rest.map(k=>({key:k,label:names[k],onSelect:()=>act(k)}))}/>}</div></li>;}
function Form({item:i,kind,today,done}:Ask&{today:string;done:()=>void}){
 const ready=templates(i.total,today,i.expected_on);const p=i.plan;
 const [stages,setStages]=useState<Draft[]>(()=>p&&p.status!=='cancelled'?p.stages.map(s=>({id:s.stage_id,label:s.label,due_on:s.due_on,amount:s.amount})):ready[1].stages);
 const open=p?.stages.filter(s=>Number(s.remaining)>0)??[];
 const [v,setV]=useState(()=>({ref:kind==='terms'||kind==='refresh'?p?.source_ref??'':'',note:kind==='refresh'?'Заказ изменился, график тот же':'',stage:open[0]?.stage_id??'',amount:open[0]?.remaining??'',paid_on:today}));
 const off=gap(i.total,stages),identity=useRequestIdentity();
 const set=(n:number,k:keyof Draft)=>(e:{target:{value:string}})=>setStages(stages.map((s,j)=>j===n?{...s,[k]:e.target.value}:s));
 const save=useMutation({mutationFn:()=>{const base={order_version:i.order_version,version:p?.version??0,source_ref:v.ref.trim(),source_note:v.note.trim()};const path='/order-payments/orders/'+i.order_id+'/';
  if(kind==='terms'||kind==='refresh'){const body=kind==='refresh'?p!.stages.map(s=>({stage_id:s.stage_id,label:s.label,due_on:s.due_on,amount:s.amount})):ids(stages).map((id,n)=>({stage_id:id,label:stages[n].label.trim(),due_on:stages[n].due_on,amount:Number(stages[n].amount).toFixed(2)}));return api(path+'terms','PUT',identity({...base,stages:body}));}
  if(kind==='payment')return api(path+'payments','POST',identity({...base,stage_id:v.stage,amount:Number(v.amount).toFixed(2),paid_on:v.paid_on}));
  return api(path+kind,'POST',identity(base));},onSuccess:done});
 const stage=open.find(s=>s.stage_id===v.stage);
 return <GuardedForm draft={{v,stages}} busy={save.isPending} error={save.error} reviewHref={"/finance/supplier-payments"} onSubmit={e=>{e.preventDefault();if(kind!=='terms'||off===0)return save.mutateAsync();}}>
  <p><b>{i.supplier}</b> · {i.sku_name} · {rub(i.total)}{Number(i.paid)>0&&<>, оплачено {rub(i.paid)}</>}</p>
  {kind==='terms'&&<>{!p||p.status==='cancelled'?<div className="fat-chips" role="group" aria-label="Готовые графики">{ready.map(t=><button className="fat-control" type="button" key={t.key} onClick={()=>setStages(t.stages)}>{t.label}</button>)}</div>:null}
   <ol className={own.edit}>{stages.map((s,n)=>{const fixed=Number(p?.stages.find(x=>x.stage_id===s.id)?.paid??0)>0;return <li key={n}><input aria-label={`Этап ${n+1}`} value={s.label} onChange={set(n,'label')} required minLength={3} maxLength={200}/>
    <DateInput hideLabel label={`Срок этапа ${n+1}`} value={s.due_on} onChange={set(n,'due_on')} required/><input type="number" aria-label={`Сумма этапа ${n+1}`} min={0.01} step={0.01} value={s.amount} onChange={set(n,'amount')} required/>
    <button type="button" className={"fat-icon-button fat-icon-button-danger "+(own.remove)} aria-label={`Убрать этап ${n+1}`} disabled={stages.length<2||fixed} onClick={()=>setStages(stages.filter((_,j)=>j!==n))}>×</button></li>;})}</ol>
   <div className={own.row}><Button type="button" variant="secondary" disabled={stages.length>=20} onClick={()=>setStages([...stages,{label:'Ещё платёж',due_on:today,amount:(Math.max(0,off)/100).toFixed(2)}])}>Добавить этап</Button>
    <span className={off===0?own.ok:own.bad}>{off===0?'Сумма сходится с заказом':off>0?`Не распределено ${rub(off/100)}`:`Больше суммы заказа на ${rub(-off/100)}`}</span></div>
   {p&&Number(i.paid)>0&&<p className="fat-muted">Оплаченные этапы нельзя убрать или уменьшить ниже оплаченного.</p>}
   <p className="fat-muted">После сохранения финансист подтверждает график, и только тогда можно отмечать оплаты.</p></>}
  {kind==='refresh'&&<p className="fat-muted">График сохранится тем же, но уже по текущей версии заказа. Затем его снова подтверждает финансист.</p>}
  {kind==='confirm'&&<><ContextHelp help={{id:'supplier-payment.schedule'}}/><ol className={own.stages}>{p!.stages.map(s=><li key={s.stage_id}><b>{s.label}</b> · {rub(s.amount)} до {day(s.due_on)}</li>)}</ol></>}
  {kind==='payment'&&<><Select help={{id:'supplier-payment.schedule'}} label="Этап" value={v.stage} onChange={e=>{const st=open.find(x=>x.stage_id===e.target.value);setV({...v,stage:e.target.value,amount:st?.remaining??v.amount});}}>{open.map(s=><option key={s.stage_id} value={s.stage_id}>{s.label} — осталось {rub(s.remaining)}</option>)}</Select>
   <div className={styles.pair}><HelpField help={{id:'supplier-payment.schedule'}}>Сумма, ₽<input type="number" min={0.01} max={stage?Number(stage.remaining):undefined} step={0.01} value={v.amount} onChange={e=>setV({...v,amount:e.target.value})} required/></HelpField>
    <DateInput help={{id:'cash.payment'}} label="Дата оплаты" max={today} value={v.paid_on} onChange={e=>setV({...v,paid_on:e.target.value})} required/></div></>}
  {kind==='cancel'&&<p className="fat-muted">График перестанет считаться обязательством. Уже отмеченные оплаты останутся в истории.</p>}
  <label>{kind==='payment'?'Платёжное поручение':kind==='terms'||kind==='refresh'?'Основание: счёт или договор':'Документ'}<input value={v.ref} onChange={e=>setV({...v,ref:e.target.value})} required minLength={3} maxLength={200} placeholder={kind==='payment'?'Например: п/п 418 от 15.10':'Например: счёт 15 от 10.10'}/></label>
  <label>Комментарий<textarea rows={2} value={v.note} onChange={e=>setV({...v,note:e.target.value})} required minLength={3} maxLength={500}/></label>
  <p className="fat-muted">Без ссылок и символов «?» и «@»: в историю попадает номер документа.</p>
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending||kind==='terms'&&off!==0}>{{terms:'Сохранить график',refresh:'Обновить график',confirm:'Подтвердить график',payment:'Отметить оплату',cancel:'Отменить график'}[kind]}</Button></GuardedForm>;}

import {ContextHelp,HelpField} from '../../ui/ContextHelp';
