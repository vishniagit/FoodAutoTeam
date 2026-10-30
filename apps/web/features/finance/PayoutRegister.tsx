'use client';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,DateInput} from '../../ui';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from './SupplierPayments.module.css';
type Period={key:string;provider:'wb'|'ozon';channel:string;since:string;until:string;amount:string;report_amount:string;complete:boolean;without:string[];received:string;difference:string;
 state:'waiting'|'matched'|'accepted'|'mismatch'|'partial';state_name:string;task:boolean;receipts:{on:string;amount:string;bank_account:string;document:string}[]};
type Data={items:Period[];summary:{waiting:number;mismatch:number;expected_open:string};banks:string[];today:string;can:{write:boolean}};
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={waiting:'warning',partial:'warning',matched:'success',accepted:'success',mismatch:'error'};
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽';
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** What the entered amount means against the expected one: equal, short or over, in kopecks. */
export function compare(expected:string,received:string){const diff=Math.round(Number(received||0)*100)-Math.round(Number(expected)*100);return {diff,kind:diff===0?'equal':diff<0?'short':'over'} as const;}
/** Days a payout has been waited for after its period ended. */
export function waited(until:string,today:string){return Math.max(0,Math.round((new Date(today+'T12:00:00').getTime()-new Date(until+'T12:00:00').getTime())/864e5));}
/** Marketplace payouts by settlement period against bank receipts. */
export function PayoutRegister(){const client=useQueryClient();const [view,setView]=useState('open'),[search,setSearch]=useState('');const [ask,setAsk]=useState<Period|null>(null);
 const query=useQuery({queryKey:['payout-register'],queryFn:()=>api<Data>('/v2/finance/payouts/register')});
 const header=<EntityHeader title="Сверка выплат" description="Сколько площадки должны были перечислить за период и сколько пришло на счёт" menu={<Link className="fat-link" href="/finance/payouts">Выплаты по отчётам</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 const groups:[string,string,(p:Period)=>boolean][]=[['open','Ждём деньги',p=>p.state==='waiting'||p.state==='partial'],['mismatch','Расхождения',p=>p.state==='mismatch'],['done','Сверены',p=>p.state==='matched'||p.state==='accepted'],['all','Все',()=>true]];
 const shown=d.items.filter(groups.find(g=>g[0]===view)![2]).filter(p=>textMatches(search,p.channel,p.since,p.until,...p.receipts.flatMap(r=>[r.bank_account,r.document])));
 return <>{header}
  <div data-ui="metrics" className={own.tiles}><article data-help-anchor data-warn={s.waiting>0}><span>Периодов ждём<ContextHelp help={{id:'payout-register.waiting',context:{value:s.waiting,unit:'number'}}}/></span><strong data-ui="metric-value">{s.waiting}</strong></article><article data-help-anchor><span>Ещё должно прийти<ContextHelp help={{id:'payout-register.open',context:{value:s.expected_open,unit:'money'}}}/></span><strong data-ui="metric-value">{rub(s.expected_open)}</strong></article><article data-help-anchor data-bad={s.mismatch>0}><span>Расхождений<ContextHelp help={{id:'payout-register.mismatch',context:{value:s.mismatch,unit:'number'}}}/></span><strong data-ui="metric-value">{s.mismatch}</strong></article></div>
  <ListToolbar label="Поиск выплаты" placeholder="Площадка, период, счёт или платёжка" search={search} onSearch={setSearch} view={view} onView={setView} views={groups.map(([key,title,match])=>[key,title,d.items.filter(match).length])} shown={shown.length} total={d.items.length} initialView="open" reset={()=>{setSearch('');setView('open')}}/>
  {shown.length?<ul className={list.list}>{shown.map(p=><li key={p.key} className={list.item}><div className={list.body}>
   <div className={list.head}><Badge tone={p.provider==='wb'?'wb':'ozon'}>{p.channel}</Badge><strong>{day(p.since)} — {day(p.until)}</strong><Badge tone={TONE[p.state]}>{p.state_name}</Badge></div>
   <small className={list.meta}><span>Ожидали <ContextHelp help={{id:'payout-register.expected',context:{value:p.amount,unit:'money',since:p.since,until:p.until,provider:p.channel,complete:p.complete,warnings:p.without.length?['Не включено: '+p.without.join(', ')]:[]}}}/>{rub(p.amount)}{p.without.length>0&&<> (без: {p.without.join(', ')})</>}</span>{!p.complete&&<span>отчёт за период загружен не полностью</span>}
    {p.state==='waiting'&&<span>Период закончился {waited(p.until,d.today)} дн. назад</span>}</small>
   {p.receipts.length>0&&<><small className={own.counts}>Пришло <ContextHelp help={{id:'payout-register.received',context:{value:p.received,unit:'money',since:p.since,until:p.until}}}/><b>{rub(p.received)}</b>{Number(p.difference)!==0&&<> · разница <ContextHelp help={{id:'payout-register.difference',context:{value:p.difference,unit:'money',calculation:helpMoney(p.received)+' − '+helpMoney(p.amount)+' = '+helpMoney(p.difference)}}}/><b className={Number(p.difference)<0?own.bad:undefined}>{rub(p.difference)}</b></>}</small>
    <ul className={styles.history}>{p.receipts.map((r,i)=><li key={i}>{day(r.on)} · {rub(r.amount)} · {r.bank_account} · {r.document}</li>)}</ul></>}
   {p.state==='mismatch'&&<p className={list.next}>Дальше: разобраться с площадкой — <Link className="fat-link" href="/tasks">задача финансисту</Link></p>}
  </div><div className={list.actions}>{d.can.write&&(p.state==='waiting'||p.state==='partial')&&<Button variant="secondary" size="small" onClick={()=>setAsk(p)}>Пришли деньги</Button>}</div></li>)}</ul>
   :<EmptyState action={d.items.length?<Button variant="secondary" onClick={()=>{setSearch('');setView('all')}}>Показать все периоды</Button>:undefined} href={d.items.length?undefined:'/settings/integrations'} label="Подключения" title={d.items.length?'Выплаты по фильтру не найдены':'Закрытых периодов нет'} description="Периоды появляются, когда загружены отчёты площадок и период выплаты закончился."/>}
  <details className="fat-muted fat-footnote"><summary>Как сверять выплаты</summary><p>Ozon платит дважды в месяц, WB — раз в неделю. Ожидаемая сумма взята из отчётов площадок; WB использует полный финансовый отчёт, а до его загрузки — оценку по продажам без части удержаний. Отсутствующие статьи указаны у периода. Когда деньги пришли, внесите их по выписке банка и решите, что делать с разницей.</p></details>
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title="Пришли деньги">{ask&&<Received p={ask} banks={d.banks} today={d.today} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['payout-register']});}}/>}</Dialog>
 </>;}
function Received({p,banks,today,done}:{p:Period;banks:string[];today:string;done:()=>void}){
 const left=(Number(p.amount)-Number(p.received)).toFixed(2);
 const [v,setV]=useState({amount:left,on:today,bank:banks[0]??'',document:'',note:''});
 const c=compare(left,v.amount),identity=useRequestIdentity();
 const save=useMutation({mutationFn:(decision:'accept'|'mismatch')=>api<{state:string}>(`/v2/finance/payouts/${p.provider}/${p.since}/received`,'POST',identity({amount:Number(v.amount).toFixed(2),received_on:v.on,bank_account:v.bank.trim(),document:v.document.trim(),note:v.note.trim(),decision})),onSuccess:done});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const last=new Date(p.until+'T12:00:00');last.setDate(last.getDate()+30);const max=last.toISOString().slice(0,10)<today?last.toISOString().slice(0,10):today;
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/finance/payouts/register"} onSubmit={e=>{e.preventDefault();return save.mutateAsync((e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')==='mismatch'?'mismatch':'accept');}}>
  <p><b>{p.channel}</b> за {day(p.since)} — {day(p.until)} · ожидали {rub(left)}</p>
  <div className={styles.pair}><HelpField help={{id:'payout-register.received'}}>Сумма на счёт, ₽<input type="number" min={0.01} step={0.01} value={v.amount} onChange={set('amount')} required/></HelpField>
   <DateInput label="Дата по выписке" min={p.until} max={max} value={v.on} onChange={set('on')} required/></div>
  <div className={styles.pair}><label>Счёт<input value={v.bank} onChange={set('bank')} required maxLength={100} list="payout-banks" placeholder="Например: расчётный счёт в Точке"/><datalist id="payout-banks">{banks.map(b=><option key={b} value={b}/>)}</datalist></label>
   <label>Номер платёжки<input value={v.document} onChange={set('document')} required maxLength={100}/></label></div>
  {c.kind!=='equal'&&<p className={own.warn}>{c.kind==='short'?`Пришло меньше на ${rub(-c.diff/100)}.`:`Пришло больше на ${rub(c.diff/100)}.`}{c.kind==='short'&&p.provider==='wb'&&p.without.length>0&&(' В оценку WB не включено: '+p.without.join(', ')+'.')} Примите разницу или отметьте расхождение — тогда финансисту поставится задача разобраться.</p>}
  <label>Комментарий<textarea rows={2} value={v.note} onChange={set('note')} maxLength={2000} placeholder={c.kind==='short'?'Например: удержали логистику по отчёту':'Необязательно'}/></label>
  {save.error&&<ErrorState error={save.error}/>}
  <div className={own.row}><ContextHelp help={{id:'payout-register.decision'}}/>{c.kind==='equal'?<Button type="submit" disabled={save.isPending}>Сохранить</Button>:<><Button type="submit" disabled={save.isPending}>Принять разницу</Button><Button type="submit" name="decision" value="mismatch" variant="secondary" disabled={save.isPending}>Расхождение — разобраться</Button></>}</div></GuardedForm>;}

import {HelpField,ContextHelp} from '../../ui/ContextHelp';

import {helpMoney} from '../../lib/contextHelp';
