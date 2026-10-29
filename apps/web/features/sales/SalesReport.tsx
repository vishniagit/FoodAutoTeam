'use client';
import {createContext,useContext,useEffect,useMemo,useState} from 'react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {salesHref,salesRange} from '../../lib/salesContext';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {MARKETPLACE_NAMES} from '../../lib/marketplaces';
import {SearchInput} from '../../ui/SearchInput';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,DateInput} from '../../ui';
import {useSession} from '../workspace/AppShell';
import styles from './SalesReport.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Totals={sales_quantity:number;returns_quantity:number;sales_amount:string;returns_amount:string;net_quantity:number;net_amount:string};
type Row=Totals&{sku:string;article:string;name:string;product_id?:string|null};
type Report={provider:string;since:string;until:string;updated_at:string;notes:string;totals:Totals;operation_count:number;daily:(Totals&{day:string})[];products:Row[]};
type Source={provider:'wb'|'ozon'|'ym';configured:boolean;error?:string|null;report:Report|null;next_retry_at:string|null};
type Data={since:string;until:string;sources:Source[]};
type Job={id:string;status:string;progress:string;results:Record<string,{ok:boolean;error?:string}>};
type Sort='net_amount'|'sales_quantity'|'returns_quantity'|'returns_share'|'name';
const NAMES=MARKETPLACE_NAMES;
const rub=(x:string|number)=>Math.round(Number(x)).toLocaleString('ru-RU')+' ₽';
const iso=(d:Date)=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const when=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
/** Ready periods ending yesterday or covering last month; the report takes at most 31 days. */
export function presets(today:string){const t=new Date(today+'T12:00:00'),back=(n:number)=>{const d=new Date(t);d.setDate(d.getDate()-n);return iso(d);};
 const first=new Date(t.getFullYear(),t.getMonth()-1,1,12),last=new Date(t.getFullYear(),t.getMonth(),0,12);
 return [{key:'yesterday',label:'Вчера',since:back(1),until:back(1)},{key:'week',label:'7 дней',since:back(7),until:back(1)},{key:'month',label:'30 дней',since:back(30),until:back(1)},
  {key:'last',label:first.toLocaleDateString('ru-RU',{month:'long'}).replace(/^./,c=>c.toUpperCase()),since:iso(first),until:iso(last)}];}
/** Why the period can't be asked for, or '' when it can. */
export function invalid(since:string,until:string,today:string){if(!since||!until)return 'Укажите обе даты';if(since>until)return 'Начало позже конца';if(until>today)return 'Конец периода в будущем';
 const days=(new Date(until+'T12:00:00').getTime()-new Date(since+'T12:00:00').getTime())/864e5+1;return days>31?'Не больше 31 дня':'';}
/** Share of sold units that came back, in whole percent; null without sales. */
export function returnsShare(r:{sales_quantity:number;returns_quantity:number}){return r.sales_quantity?Math.round(r.returns_quantity*100/r.sales_quantity):null;}
/** Product rows matching every word of the search, sorted by the chosen column. */
export function arrange(rows:Row[],q:string,sort:Sort){const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const found=rows.filter(r=>words.every(w=>(r.name+' '+r.article+' '+r.sku).toLowerCase().includes(w)));
 const value=(r:Row)=>sort==='name'?0:sort==='returns_share'?returnsShare(r)??-1:Number(r[sort]);
 return sort==='name'?[...found].sort((a,b)=>(a.name||a.article).localeCompare(b.name||b.article,'ru')):[...found].sort((a,b)=>value(b)-value(a));}
const today=()=>iso(new Date());
/** The report keeps its own product order; the header buttons read it from here so they keep focus when it changes. */
const SortContext=createContext<{sort:Sort;setSort:(sort:Sort)=>void}>({sort:'net_amount',setSort:()=>undefined});
function SortHead({k,label}:{k:Sort;label:string}){const {sort,setSort}=useContext(SortContext);return <button className={"fat-sort-button "+(styles.sort)} onClick={()=>setSort(k)}>{label}{sort===k?' ↓':''}</button>;}
/** Figures keep `fat-num` rather than `numeric`: the report's own phone cards align them left. */
const reportColumns:ColumnDef<Row>[]=[
 {id:'name',header:()=><SortHead k="name" label="Товар"/>,cell:({row:{original:r}})=><>{r.product_id?<Link className="fat-link" href={'/products/'+r.product_id+'/sales'}><strong>{r.name||r.article||r.sku}</strong></Link>:<strong>{r.name||r.article||r.sku}</strong>}<small className={styles.sub}>{r.article&&r.article!==r.name?r.article+' · ':''}SKU {r.sku}</small></>},
 {id:'sales_quantity',header:()=><SortHead k="sales_quantity" label="Продано, шт."/>,meta:{className:'fat-num',label:'Продано'},cell:({row:{original:r}})=>r.sales_quantity},
 {id:'returns_quantity',header:()=><SortHead k="returns_quantity" label="Возвраты, шт."/>,meta:{className:'fat-num',label:'Возвраты'},cell:({row:{original:r}})=>r.returns_quantity},
 {id:'returns_share',header:()=><SortHead k="returns_share" label="Доля возвратов"/>,meta:{className:'fat-num',label:'Доля возвратов'},cell:({row:{original:r}})=>{const share=returnsShare(r);return share===null?'—':share>=15?<Badge tone="error">{share} %</Badge>:share+' %';}},
 {id:'net_amount',header:()=><SortHead k="net_amount" label="Итог, ₽"/>,meta:{className:'fat-num',label:'Итог'},cell:({row:{original:r}})=><strong>{rub(r.net_amount)}</strong>},
];
/** Sales from the marketplace reports: totals, days and products for a period, with CSV. */
export function SalesReport(){const params=useSearchParams();return <ReportWorkspace key={[params.get('from'),params.get('to'),params.get('provider')].join(':')}/>;}
function ReportWorkspace(){const user=useSession(),client=useQueryClient();const now=today();const ready=presets(now),params=useSearchParams(),router=useRouter(),asked=salesRange(params);const requestedProblem=asked?invalid(asked.since,asked.until,now):'';
 const [period,setPeriod]=useState<{since:string;until:string}|null>(()=>asked&&!requestedProblem?asked:null);const [draft,setDraft]=useState({since:'',until:''});const [channel,setChannel]=useState<'wb'|'ozon'|'ym'>(()=>params.get('provider')==='ym'?'ym':params.get('provider')==='ozon'?'ozon':'wb');const [q,setQ]=useState('');const [sort,setSort]=useState<Sort>('net_amount');const [job,setJob]=useState<Job|null>(null);const [more,setMore]=useState(false);
 const columns=useMemo(()=>reportColumns.map(c=>({...c,meta:{...c.meta,sort:c.id===sort?'descending' as const:undefined}})),[sort]);
 const latest=useQuery({queryKey:['sales-report-latest'],queryFn:()=>api<Data|null>('/marketplace-reports/latest'),enabled:period===null});
 const active=period??(latest.data?{since:latest.data.since,until:latest.data.until}:latest.isSuccess?{since:ready[1].since,until:ready[1].until}:null);
 const query=useQuery({queryKey:['sales-report',active?.since,active?.until],queryFn:()=>api<Data>('/marketplace-reports?'+new URLSearchParams(active!)),enabled:!!active});
 const sync=useMutation({mutationFn:()=>api<Job>('/marketplace-reports/sync','POST',{...active,provider:'all'}),onSuccess:setJob});
 useEffect(()=>{if(!job||job.status!=='running'&&job.status!=='queued')return;const t=setTimeout(async()=>{try{const next=await api<Job>('/marketplace-reports/jobs/'+job.id);setJob(next);if(next.status!=='running'&&next.status!=='queued')void client.invalidateQueries({queryKey:['sales-report']});}catch{setJob(null);}},3000);return()=>clearTimeout(t);},[job,client]);
 const header=<EntityHeader title="Отчёт о продажах" description="Продажи и возвраты по отчётам площадок за выбранный период: итоги, дни и товары" action={<Link className="fat-button fat-button-secondary" href={salesHref('/sales','/sales/report',params)}>Сводка продаж</Link>}/>;
 if(latest.error&&!period)return <>{header}<ErrorState error={latest.error} retry={()=>void latest.refetch()}/></>;
 if(latest.isPending&&!period||!active||query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error??latest.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,canSync=user.permissions.includes('marketplace_reports.sync'),dates=draft.since||draft.until?draft:{since:d.since,until:d.until},problem=invalid(dates.since,dates.until,now);
 const source=d.sources.find(s=>s.provider===channel)??d.sources[0],report=source?.report??null;
 const rows=report?arrange(report.products,q,sort):[];const peak=report?Math.max(1,...report.daily.map(x=>Math.abs(Number(x.net_amount)))):1;
 const running=job&&(job.status==='running'||job.status==='queued');
 const choose=(p:{since:string;until:string})=>{setPeriod(p);setDraft(p);setJob(null);router.replace('/sales/report?'+new URLSearchParams({from:p.since,to:p.until,provider:channel}),{scroll:false});};
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {requestedProblem&&<p className="fat-notice">Запрошенный период не применён: {requestedProblem}. Ниже явно указан период загруженного отчёта; выберите даты до 31 дня.</p>}
  <section data-ui="filters" className={styles.period} aria-label="Период">
   <div className="fat-chips" role="group" aria-label="Готовые периоды">{ready.map(p=><button className="fat-control" key={p.key} aria-pressed={p.since===d.since&&p.until===d.until} onClick={()=>choose(p)}>{p.label}</button>)}</div>
   <form className={styles.dates} onSubmit={e=>{e.preventDefault();if(!problem)choose(dates);}}>
    <DateInput label="С" value={dates.since} max={now} onChange={e=>setDraft({...dates,since:e.target.value})}/>
    <DateInput label="По" value={dates.until} max={now} onChange={e=>setDraft({...dates,until:e.target.value})}/>
    <Button type="submit" variant="secondary" disabled={!!problem}>Показать</Button>{problem&&<small className={styles.bad}>{problem}</small>}</form>
   <p className={styles.current}>{day(d.since)} — {day(d.until)}</p>
  </section>
  <ul className={styles.channels}>{d.sources.map(s=>{const r=s.report;return <li key={s.provider} data-on={s.provider===channel}>
   <button className={"fat-record-option "+(styles.pick)} onClick={()=>{setChannel(s.provider);router.replace('/sales/report?'+new URLSearchParams({from:d.since,to:d.until,provider:s.provider}),{scroll:false})}} aria-pressed={s.provider===channel}><span className={styles.name}>{NAMES[s.provider]}</span>
    {r?<><strong>{rub(r.totals.net_amount)}</strong><small>Продано {r.totals.sales_quantity} шт. на {rub(r.totals.sales_amount)} · возвраты {r.totals.returns_quantity} шт. на {rub(r.totals.returns_amount)}</small><small>Обновлено {when(r.updated_at)}</small></>
     :<><strong className={styles.none}>Нет отчёта</strong><small>{s.error??(s.configured?'За этот период отчёт ещё не загружали':'Ключ API площадки не подключён')}</small></>}</button></li>;})}</ul>
  {canSync&&<div className={styles.sync}><Button variant="secondary" onClick={()=>sync.mutate()} disabled={!!running||sync.isPending}>{running?'Загружаем…':'Загрузить отчёты за период'}</Button>
   <small>Отчёты читаются из кабинетов площадок по API; ничего не отправляется. Площадка ограничивает частоту запросов, большие периоды загружаются в фоне.</small>
   {job&&<p className={styles.job} role="status">{running?job.progress:job.status==='done'?'Отчёты загружены.':Object.entries(job.results).map(([p,x])=>`${NAMES[p]??p}: ${x.ok?'загружено':x.error??'ошибка'}`).join(' · ')}</p>}
   {sync.error&&<ErrorState error={sync.error}/>}</div>}
  {source?.error&&report&&<p className="fat-notice" role="status">{source.error}</p>}
  {source?.next_retry_at&&<p className="fat-muted">{NAMES[source.provider]} просит подождать до {when(source.next_retry_at)} — после этого загрузку можно повторить.</p>}
  {report?<>
   {report.daily.length>1&&<section data-ui="panel" className={styles.days} aria-label="По дням" data-help-anchor><HelpHeading as="h2" help={{id:'sales-sales-report.9a5f19d0'}}>По дням · {NAMES[source.provider]}</HelpHeading><ol tabIndex={0} aria-label={`Дневные продажи · ${NAMES[source.provider]}`}>{report.daily.map(x=>{const v=Number(x.net_amount);return <li key={x.day} title={`${day(x.day)}: ${rub(v)}`}>
    <span className={styles.barBox}><span className={v<0?styles.neg:styles.pos} style={{height:Math.max(2,Math.round(Math.abs(v)*100/peak))+'%'}}/></span><small>{new Date(x.day+'T12:00:00').getDate()}</small></li>;})}</ol>
    <p className="fat-muted">Высота — продажи за вычетом возвратов за день. Наведите на столбик, чтобы увидеть сумму.</p></section>}
   <section className={styles.products} data-help-anchor><div className={styles.tableHead}><HelpHeading as="h2" help={{id:'sales-sales-report.5179979d'}}>Товары · {NAMES[source.provider]} · {report.products.length}</HelpHeading>
    <SearchInput type="search" value={q} onValueChange={setQ} placeholder="Название, артикул или SKU" label="Поиск товара"/>
    <a className="fat-button fat-button-secondary" href={'/api/marketplace-reports/csv?'+new URLSearchParams({since:d.since,until:d.until,provider:source.provider})}>Скачать CSV</a></div>
    {rows.length?<><SortContext.Provider value={{sort,setSort}}><DataTable data={more||q?rows:rows.slice(0,20)} columns={columns} label="Отчёт о продажах" stickyColumn="name" sortable={false} className={styles.table} rowId={r=>r.sku} rowProps={()=>({'data-ui':'record-card'})}/></SortContext.Provider>{!more&&!q&&rows.length>20&&<Button variant="secondary" onClick={()=>setMore(true)}>Показать все {rows.length}</Button>}</>
     :<EmptyState title={q?'Товаров по запросу нет':'Продаж за период нет'} description={q?'Попробуйте другое название, артикул или SKU.':'Выберите другой период или загрузите отчёт площадки.'} action={q?<Button variant="secondary" onClick={()=>setQ('')}>Показать все товары</Button>:undefined}/>}
    <p className="fat-muted">{report.notes}</p></section></>
   :<EmptyState title={`Отчёта ${NAMES[source?.provider??'wb']} за этот период нет`} description={canSync?'Нажмите «Загрузить отчёты за период» — данные придут из кабинета площадки.':'Попросите руководителя или финансиста загрузить отчёты за этот период.'}/>}
 </>;}
