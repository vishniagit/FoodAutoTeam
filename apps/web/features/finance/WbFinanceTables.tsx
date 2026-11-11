'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import type {WbOverview,WbJournal,WbReport,WbProduct} from './wbFinance';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {WB_GROUPS,wbDay,wbMoney,wbReportHref} from './wbFinance';
import styles from './WbFinance.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
const SIZE=25;
function Pager({page,total,onPage,size=SIZE}:{page:number;total:number;onPage:(page:number)=>void;size?:number}){return total>size?<div className={styles.pagination}><span className="fat-muted">{number(page*size+1)}–{number(Math.min(total,(page+1)*size))} из {number(total)}</span><Button variant="secondary" disabled={page===0} onClick={()=>onPage(page-1)}>Назад</Button><Button variant="secondary" disabled={(page+1)*size>=total} onClick={()=>onPage(page+1)}>Далее</Button></div>:null;}
function Export({kind,params,ready,q='',category=''}:{kind:string;params:string;ready:boolean;q?:string;category?:string}){const query=new URLSearchParams(params);query.set('kind',kind);if(q)query.set('q',q);if(category)query.set('category',category);return ready?<a className="fat-button fat-button-secondary" href={'/api/v2/finance/wb/export?'+query} download>Скачать CSV</a>:<Button variant="secondary" disabled>CSV после загрузки</Button>;}
const sum=(v:string|null|undefined)=>v===null||v===undefined?undefined:Number(v);
/** Report columns; a report's own currency formats its sums. */
const reportColumns:ColumnDef<WbReport>[]=[
 {id:'report',header:'Номер и период',accessorFn:r=>r.since,meta:{help:{id:'finance-wb-finance-tables.b534b44f'}},cell:({row:{original:row}})=><><Link className={'fat-link '+styles.reportId} href={wbReportHref(row)}>№ {row.id}</Link><small className="fat-muted">{wbDay(row.since)} — {wbDay(row.until)} · тип {row.type}</small></>},
 {id:'account',header:'Кабинет',accessorKey:'account',meta:{help:{id:'finance-wb-finance-tables.46c7be08'}}},
 {id:'rows',header:'Операций',accessorKey:'rows',meta:{numeric:true,help:{id:'finance-wb-finance-tables.9cf0de93'}},cell:({row:{original:row}})=>number(row.rows)},
 {id:'revenue',header:'Выручка',accessorFn:r=>sum(r.total?.revenue),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.84a44d44'}},cell:({row:{original:row}})=>wbMoney(row.total?.revenue,row.currency)},
 {id:'deductions',header:'Удержания',accessorFn:r=>sum(r.total?.deductions),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.76b3ac76'}},cell:({row:{original:row}})=>wbMoney(row.total?.deductions,row.currency)},
 {id:'payout',header:'Начислено к выплате',accessorFn:r=>sum(r.total?.payout),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.8a7c91a3'}},cell:({row:{original:row}})=><strong>{wbMoney(row.total?.payout,row.currency)}</strong>},
 {id:'operations',header:'',enableSorting:false,cell:({row:{original:row}})=><Link className="fat-link" href={wbReportHref(row,'operations')}>Операции</Link>},
];
/** Product economics columns in the overview currency; products without a cost sort last by profit. */
function productColumns(currency:string):ColumnDef<WbProduct>[]{return [
 {id:'name',header:'Товар',accessorFn:r=>`${r.name} ${r.code}`,meta:{help:{id:'finance-wb-finance-tables.638867d5'}},cell:({row:{original:row}})=><>{row.id?<Link className="fat-link" href={'/products/'+row.id+'/economics'}>{row.name}</Link>:<strong>{row.name}</strong>}<small className="fat-muted">{row.code}{!row.linked?' · товар не сопоставлен':''}</small></>},
 {id:'sold',header:'Продано / возвраты',accessorKey:'sold',meta:{numeric:true,help:{id:'finance-wb-finance-tables.2a7096cf'}},cell:({row:{original:row}})=><>{number(row.sold)} / {number(row.returned)}</>},
 {id:'revenue',header:'Выручка',accessorFn:r=>sum(r.revenue),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.84a44d44'}},cell:({row:{original:row}})=>wbMoney(row.revenue,currency)},
 {id:'deductions',header:'Удержания',accessorFn:r=>sum(r.deductions),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.76b3ac76'}},cell:({row:{original:row}})=>wbMoney(row.deductions,currency)},
 {id:'payout',header:'Начислено',accessorFn:r=>sum(r.payout),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.a3621bef'}},cell:({row:{original:row}})=>wbMoney(row.payout,currency)},
 {id:'cogs',header:'Себестоимость',accessorFn:r=>sum(r.cogs),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.24993fca'}},cell:({row:{original:row}})=>row.cogs===null?<Link className="fat-link" href={row.unit_basis_known===false?row.id?'/products/'+row.id+'/channels':'/products':'/products/costs'}>{row.unit_basis_known===false?'Проверить комплектацию':'Не указана'}</Link>:wbMoney(row.cogs,currency)},
 {id:'profit',header:'Валовая прибыль',accessorFn:r=>sum(r.profit),sortUndefined:'last',meta:{numeric:true,help:{id:'finance-wb-finance-tables.0f20fe39'}},cell:({row:{original:row}})=><><strong className={row.profit!==null&&Number(row.profit)<0?styles.negative:undefined}>{wbMoney(row.profit,currency)}</strong>{row.margin!==null&&<small className="fat-muted">Маржа {number(row.margin)} %</small>}</>},
];}
/** One server page of operations in the server's order. Title columns keep their help in the header only and stay unlabelled on phones, as before. */
function operationColumns(currency:string):ColumnDef<WbJournal['items'][number]>[]{return [
 {id:'day',header:()=><>Дата и отчёт<ContextHelp help={{id:'finance-wb-finance-tables.356b4e6d'}}/></>,cell:({row:{original:row}})=><><strong>{wbDay(row.day)}</strong><small className="fat-muted">№ {row.report_id}<br/>ID {row.id}</small></>},
 {id:'name',header:()=><>Товар<ContextHelp help={{id:'finance-wb-finance-tables.638867d5'}}/></>,cell:({row:{original:row}})=><>{row.sku_id?<Link className="fat-link" href={'/products/'+row.sku_id+'/economics'}>{row.name}</Link>:<span>{row.name}</span>}<small className="fat-muted">{row.code}</small></>},
 {id:'operation',header:()=><>Операция<ContextHelp help={{id:'finance-wb-finance-tables.33ba2227'}}/></>,meta:{className:styles.operation},cell:({row:{original:row}})=><><strong>{row.operation}</strong>{row.document&&<small className="fat-muted">{row.document}</small>}<details><summary>Состав начисления</summary><dl>{Number(row.revenue)!==0&&<div><dt>Выручка<ContextHelp help={{id:'finance-wb-finance-tables.84a44d44'}}/></dt><dd>{wbMoney(row.revenue,currency)}</dd></div>}{Object.entries(row.components).filter(([,amount])=>Number(amount)!==0).map(([key,amount])=><div key={key}><dt>{WB_GROUPS[key]}</dt><dd>{wbMoney(amount,currency)}</dd></div>)}</dl>{Number(row.transport_reference)!==0&&<p className="fat-muted">Перевозка сторонними организациями: {wbMoney(row.transport_reference,currency)} справочно. На начисление продавцу не влияет.</p>}</details></>},
 {id:'quantity',header:'Количество',meta:{numeric:true,help:{id:'finance-wb-finance-tables.576698c4'}},cell:({row:{original:row}})=>row.quantity||'—'},
 {id:'revenue',header:'Выручка',meta:{numeric:true,help:{id:'finance-wb-finance-tables.84a44d44'}},cell:({row:{original:row}})=>wbMoney(row.revenue,currency)},
 {id:'payout',header:'Начислено к выплате',meta:{numeric:true,help:{id:'finance-wb-finance-tables.8a7c91a3'}},cell:({row:{original:row}})=><strong className={Number(row.payout)<0?styles.negative:undefined}>{wbMoney(row.payout,currency)}</strong>},
];}
export function WbReportsTable({data,params}:{data:WbOverview;params:string}){
 const [q,setQ]=useState(''),rows=data.reports.filter(row=>(row.id+' '+row.account).toLocaleLowerCase().includes(q.toLocaleLowerCase()));
 return <section className="fat-panel fat-flush"><div className="fat-panel-head"><div><HelpHeading as="h2" help={{id:'finance-wb-finance-tables.c2f79af8'}}>Отчёты WB</HelpHeading><p className="fat-muted">Только отчёты, полностью попавшие в загруженные периоды</p></div><div className={styles.tableActions}><SearchInput label="Номер отчёта или кабинет" value={q} onValueChange={setQ}/><Export kind="reports" params={params} ready={data.ready} q={q}/></div></div>
  <p className={styles.tableCount}>Найдено отчётов: {number(rows.length)}</p>
  {rows.length?<><DataTable data={rows} columns={reportColumns} label="Загруженные отчёты WB" stickyColumn="report" cards="sales" rowId={r=>r.key}/></>:<div className={styles.empty}><div><strong>Полностью загруженных отчётов за период пока нет</strong><p>Они появятся здесь после завершения загрузки WB.</p></div></div>}
 </section>;
}
export function WbProductsTable({data,params}:{data:WbOverview;params:string}){
 const [q,setQ]=useState(''),[order,setOrder]=useState('revenue');
 const rows=data.products.filter(row=>(row.name+' '+row.code).toLocaleLowerCase().includes(q.toLocaleLowerCase())).sort((a,b)=>{
  const av=order==='profit'?a.profit:order==='fees'?a.deductions:a.revenue,bv=order==='profit'?b.profit:order==='fees'?b.deductions:b.revenue;
  return av===null&&bv===null?0:av===null?1:bv===null?-1:Number(bv)-Number(av);
 });
 return <section className="fat-panel fat-flush"><div className="fat-panel-head"><div><HelpHeading as="h2" help={{id:'finance-wb-finance-tables.9a74825e'}}>Экономика товаров WB</HelpHeading><p className="fat-muted">Прибыль без распределения общих расходов и налогов</p></div><div className={styles.tableActions}><SearchInput label="Название или артикул" value={q} onValueChange={setQ}/><Select label="Сортировка" value={order} onChange={event=>setOrder(event.target.value)}><option value="revenue">По выручке</option><option value="profit">По валовой прибыли</option><option value="fees">По удержаниям</option></Select><Export kind="products" params={params} ready={data.ready} q={q}/></div></div>
  <p className={styles.tableCount}>Товаров: {number(rows.length)}{data.shared_payout!==null&&Number(data.shared_payout)!==0?' · Общие начисления кабинета: '+wbMoney(data.shared_payout,data.currency):''}</p>
  {rows.length?<><DataTable data={rows} columns={productColumns(data.currency)} label="Экономика товаров WB" stickyColumn="name" cards="sales" rowId={r=>r.key}/></>:<div className={styles.empty}><div><strong>{data.ready?'Товары не найдены':'Товары появятся после полной загрузки'}</strong><p>{data.ready?'Измените поиск или выбранный период.':'Частичные финансовые суммы не показываются.'}</p></div></div>}
 </section>;
}
export function WbOperationsTable({data,params}:{data:WbOverview;params:string}){
 const [draft,setDraft]=useState(''),[q,setQ]=useState(''),[category,setCategory]=useState(''),[page,setPage]=useState(0);
 const queryParams=new URLSearchParams(params);queryParams.set('q',q);queryParams.set('category',category);queryParams.set('offset',String(page*50));
 const query=useQuery({queryKey:['wb-finance-operations',params,q,category,page],queryFn:()=>api<WbJournal>('/v2/finance/wb/operations?'+queryParams),enabled:data.ready});
 const rows=query.data?.items??[];
 const columns=useMemo(()=>operationColumns(data.currency),[data.currency]);
 return <section className="fat-panel fat-flush"><div className="fat-panel-head"><div><HelpHeading as="h2" help={{id:'finance-wb-finance-tables.590fd154'}}>Детализация операций WB</HelpHeading><p className="fat-muted">Из полностью загруженных отчётов; без подмены банковской выписки</p></div><div className={styles.tableActions}><form onSubmit={event=>{event.preventDefault();setQ(draft);setPage(0)}}><SearchInput label="Товар, операция или номер отчёта" value={draft} onValueChange={setDraft}/><Button type="submit" variant="secondary" disabled={!data.ready}>Найти</Button></form><Select label="Статья" value={category} onChange={event=>{setCategory(event.target.value);setPage(0)}}><option value="">Все статьи</option>{Object.entries(WB_GROUPS).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select><Export kind="operations" params={params} q={q} category={category} ready={data.ready}/></div></div>
  {!data.ready?<div className={styles.empty}><div><strong>Детализация станет доступна после полной загрузки</strong><p>Неполные строки не попадают в расчёты и CSV.</p></div></div>:query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:rows.length?<><p className={styles.tableCount}>Операций по отбору: {number(query.data?.total??0)}</p><DataTable data={rows} columns={columns} label="Операции финансов WB" mobileCards sortable={false} className="fat-sales" frameClassName="fat-borderless" rowId={r=>r.key}/><Pager page={page} total={query.data?.total??0} onPage={setPage} size={50}/></>:<div className={styles.empty}><div><strong>Операций по отбору нет</strong><p>Измените поиск или статью.</p></div></div>}
 </section>;
}
