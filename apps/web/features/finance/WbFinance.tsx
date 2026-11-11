'use client';
import {useMemo,useState,type ReactNode} from 'react';
import {NextAttempt} from '../../ui/NextAttempt';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {CheckCircle2,Clock3,FileSpreadsheet,PackageSearch,ReceiptText,ShieldCheck,Wallet} from 'lucide-react';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {Badge,Button,DateInput,EntityHeader,ErrorState,KpiRow,Select,Skeleton} from '../../ui';
import {wbMetricHelp} from './contextHelp';
import {WbFinanceImport} from './WbFinanceImport';
import {WbFinanceCharts} from './WbFinanceCharts';
import {WbOperationsTable,WbProductsTable,WbReportsTable} from './WbFinanceTables';
import type {WbOverview,WbView} from './wbFinance';
import {wbDay,wbFilters,wbMoment,wbMoney} from './wbFinance';
import styles from './WbFinance.module.css';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
const TITLES={overview:'Финансы WB',reports:'Отчёты WB',products:'Товары WB',operations:'Операции WB'};
function DateRange({data,onApply}:{data:WbOverview;onApply:(since:string,until:string)=>void}){
 const [since,setSince]=useState(data.since),[until,setUntil]=useState(data.until);
 return <form className={styles.period} aria-label="Период финансов WB" onSubmit={event=>{event.preventDefault();onApply(since,until)}}>
  <DateInput label="Начало периода" value={since} max={until} required onChange={event=>setSince(event.target.value)}/><DateInput label="Конец периода" value={until} min={since} required onChange={event=>setUntil(event.target.value)}/><Button type="submit" variant="secondary">Показать</Button>
 </form>;
}
function SourceState({data}:{data:WbOverview}){
 const source=data.source,waiting=['retry','queued','running'].includes(source.status),label=data.ready?'Данные периода полные':!data.connected?'Кабинет WB не подключён':waiting?'Отчёт загружается':!source.enabled?'Загрузка выключена':'Нет полного отчёта за период';
 const note=source.error&&(source.error.startsWith('Площадка ограничила')?'WB временно ограничил частоту запросов. Загрузка продолжится автоматически.':source.error);
 if(data.ready)return <p className={styles.sourceLine} aria-label="Полнота финансов WB"><ShieldCheck size={16} aria-hidden="true"/><strong>{label}</strong><span>{source.origin==='cabinet'?'полный отчёт из файла сверен с кабинетом':'суммы только из полностью загруженных отчётов'}</span><span>обновлено {wbMoment(source.updated_at)}<ContextHelp help={{id:'finance-wb-finance.77cc9b39'}}/></span>{note&&<span>{note}</span>}</p>;
 return <section className={styles.source} aria-label="Полнота финансов WB"><div><div className={styles.sourceTitle}><ShieldCheck className={styles.sourceIcon} size={21} aria-hidden="true"/><strong>{label}</strong><Badge tone={data.ready?'success':'warning'}>{data.ready?'Проверено':'Суммы скрыты'}</Badge></div><p>{data.ready?source.origin==='cabinet'?'Показан полный отчёт из файла, сверенный с контрольным количеством и начислением кабинета.':'Показаны суммы только из полностью загруженных финансовых отчётов.':'Частично сохранённые страницы не используются для финансовых показателей.'}</p>{note&&<p>{note}</p>}</div><dl className={styles.sourceMeta}><div><dt>Последнее завершение<ContextHelp help={{id:'finance-wb-finance.77cc9b39'}}/></dt><dd>{wbMoment(source.updated_at)}</dd></div>{!data.ready&&source.next_attempt_at&&<div><dt>Следующая попытка<ContextHelp help={{id:'finance-wb-finance.58f12fbb'}}/></dt><dd><NextAttempt value={source.next_attempt_at}/></dd></div>}</dl></section>;
}
function Waiting({data}:{data:WbOverview}){return <>
 <section className={'fat-panel '+styles.waiting}><h2>{data.quality.length?'Нужна проверка данных WB':data.connected?'Ждём полный финансовый отчёт':'Подключите кабинет WB'}</h2><p>{data.quality.length?data.quality.join(' '):'После завершения загрузки здесь появятся выручка, удержания, начисления к выплате и экономика товаров. Предварительные суммы не показываются.'}</p><ol className={styles.steps}><li data-done={data.connected}><CheckCircle2 size={18} aria-hidden="true"/>Кабинет {data.connected?'найден':'не подключён'}</li><li data-done={data.source.pages>0}><FileSpreadsheet size={18} aria-hidden="true"/>{number(data.source.pages)} страниц · {number(data.source.loaded_rows)} строк</li><li data-done={false}><Clock3 size={18} aria-hidden="true"/>Проверка полноты ещё не завершена</li></ol><p style={{marginTop:16}}><Link className="fat-link" href="/settings/integrations">Проверить подключение</Link></p></section>
 </>;}
function Summary({data}:{data:WbOverview}){
 const t=data.total,price=(value:string|null|undefined)=>data.ready?wbMoney(value,data.currency):'—';
 return <KpiRow label="Финансовые показатели WB" items={[
  {label:'Выручка после возвратов',help:wbMetricHelp(data,'revenue'),value:price(t?.revenue),note:data.ready?`${number(t!.sold)} продано · ${number(t!.returned)} возвращено`:'После полной загрузки'},
  {label:'Удержания WB',help:wbMetricHelp(data,'deductions'),value:price(t?.deductions),note:data.ready&&t?.deduction_pct!=null?number(t.deduction_pct)+' % выручки':'Комиссия и услуги площадки'},
  {label:'Начислено к выплате',help:wbMetricHelp(data,'payout'),value:price(t?.payout),note:'По отчёту WB · не банковское поступление'},
  {label:'Валовая прибыль',help:wbMetricHelp(data,'profit'),value:price(t?.profit),note:data.ready&&t?.unit_basis_known===false?'Проверьте комплектацию':data.ready&&!t?.cost_complete?'Нужна себестоимость товаров':data.ready&&t?.margin!=null?'Маржа '+number(t.margin)+' %':'После себестоимости · без общих расходов'},
 ]} help={{id:'finance-wb-finance.block',context:responseHelpContext(data)}}/>;
}
type WbLine=WbOverview['lines'][number];type WbWeek=WbOverview['weeks'][number];
// Card titles keep their help in the header only and stay unlabelled on phones, as before.
function lineColumns(currency:string):ColumnDef<WbLine>[]{return [
 {id:'label',header:()=><>Статья<ContextHelp help={{id:'finance-wb-finance.7fd6de20'}}/></>,cell:({row:{original:r}})=>r.label},
 {id:'amount',header:'Изменение начисления',meta:{numeric:true,help:{id:'finance-wb-finance.c63a0921'}},cell:({row:{original:r}})=>wbMoney(r.amount,currency)},
 {id:'share',header:'Доля выручки',meta:{numeric:true,help:{id:'finance-wb-finance.496dafb6'}},cell:({row:{original:r}})=>r.share===null?'—':number(r.share)+' %'},
];}
function weekColumns(currency:string):ColumnDef<WbWeek>[]{return [
 {id:'period',header:()=><>Период<ContextHelp help={{id:'finance-wb-finance.b2822e2b'}}/></>,cell:({row:{original:r}})=><>{wbDay(r.since)} — {wbDay(r.until)}</>},
 {id:'revenue',header:'Выручка',meta:{numeric:true,help:{id:'finance-wb-finance.84a44d44'}},cell:({row:{original:r}})=>wbMoney(r.revenue,currency)},
 {id:'deductions',header:'Удержания',meta:{numeric:true,help:{id:'finance-wb-finance.76b3ac76'}},cell:({row:{original:r}})=>wbMoney(r.deductions,currency)},
 {id:'payout',header:'Начислено',meta:{numeric:true,help:{id:'finance-wb-finance.a3621bef'}},cell:({row:{original:r}})=>wbMoney(r.payout,currency)},
 {id:'profit',header:'Валовая прибыль',meta:{numeric:true,help:{id:'finance-wb-finance.0f20fe39'}},cell:({row:{original:r}})=>wbMoney(r.profit,currency)},
];}
function Overview({data,params}:{data:WbOverview;params:string}){
 const lines=useMemo(()=>lineColumns(data.currency),[data.currency]),weeks=useMemo(()=>weekColumns(data.currency),[data.currency]);
 if(!data.ready||!data.total)return <div className={styles.available}>{[{view:'reports',title:'Отчёты WB',text:'Номера, периоды и суммы проверенных отчётов',Icon:FileSpreadsheet},{view:'products',title:'Экономика товаров',text:'Выручка, удержания, себестоимость и прибыль',Icon:PackageSearch},{view:'operations',title:'Детализация операций',text:'Продажи, возвраты и услуги с выгрузкой CSV',Icon:ReceiptText}].map(({view,title,text,Icon})=><Link key={view} href={'/finance/wb/'+view+(params?'?'+new URLSearchParams([...new URLSearchParams(params)].map(([key,value])=>[key==='since'?'from':key==='until'?'to':key,value])):'')}><Icon size={23} aria-hidden="true"/><div><strong>{title}</strong><small>{text}</small></div></Link>)}</div>;
 const t=data.total;
 return <>
  <WbFinanceCharts data={data}/>
  <section className="fat-panel" aria-label="Сверка начисления WB"><HelpHeading as="h2" help={{id:'finance-wb-finance.7b4aaf06'}}>От выручки до начисления</HelpHeading><dl className={styles.flow}><div><dt>Выручка после возвратов<ContextHelp help={{id:'finance-wb-finance.209b8be0'}}/></dt><dd>{wbMoney(t.revenue,data.currency)}<small>Продажи минус возвраты</small></dd></div><div><dt>Минус удержания<ContextHelp help={{id:'finance-wb-finance.0e343a29'}}/></dt><dd>{wbMoney(t.deductions,data.currency)}<small>Комиссия, платёжные услуги и расходы WB</small></dd></div><div><dt>Плюс компенсации<ContextHelp help={{id:'finance-wb-finance.e1ebc66d'}}/></dt><dd>{wbMoney(t.compensation,data.currency)}<small>С учётом корректировок</small></dd></div><div><dt>Начислено к выплате<ContextHelp help={{id:'finance-wb-finance.8a7c91a3'}}/></dt><dd>{wbMoney(t.payout,data.currency)}<small>Выручка − удержания + компенсации</small></dd></div></dl><div className={styles.links}><Link className="fat-link" href="/finance/payouts/register">Сверить с банковским поступлением</Link><Link className="fat-link" href="/products/costs">Указать себестоимость</Link></div></section>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'finance-wb-finance.3ad39814'}}>Удержания по статьям</HelpHeading></div><DataTable data={data.lines.filter(row=>Number(row.amount)!==0)} columns={lines} label="Статьи финансов WB" mobileCards stickyHeader={false} sortable={false} className="fat-sales" frameClassName="fat-borderless" rowId={r=>r.key}/></section>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'finance-wb-finance.362a9520'}}>Результат по неделям</HelpHeading></div><DataTable data={data.weeks} columns={weeks} label="Финансы WB по неделям" mobileCards stickyHeader={false} sortable={false} className="fat-sales" frameClassName="fat-borderless" rowId={r=>r.since}/></section>
 </>;
}
export function WbFinancePage({view='overview'}:{view?:WbView}){
 const router=useRouter(),search=useSearchParams(),params=wbFilters(new URLSearchParams(search.toString())).toString();
 const query=useQuery({queryKey:['wb-finance',params],queryFn:()=>api<WbOverview>('/v2/finance/wb'+(params?'?'+params:'')),refetchInterval:60000});
 const header=(menu?:ReactNode)=><EntityHeader title={TITLES[view]} description="Отчёты реализации, удержания и результат товаров по данным WB" menu={menu}/>;
 if(query.isPending)return <>{header()}<Skeleton/></>;
 if(query.error||!query.data)return <>{header()}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const data=query.data,change=(key:string,value:string)=>{const next=new URLSearchParams(search.toString());if(value)next.set(key,value);else next.delete(key);next.delete('report');router.push('/finance/wb'+(view==='overview'?'':'/'+view)+'?'+next,{scroll:false})};
 const apply=(since:string,until:string)=>{const next=new URLSearchParams(search.toString());next.set('from',since);next.set('to',until);next.delete('report');router.push('/finance/wb'+(view==='overview'?'':'/'+view)+'?'+next,{scroll:false})};
 const effective=new URLSearchParams(params);effective.set('since',data.since);effective.set('until',data.until);effective.set('currency',data.currency);
 return <div className={styles.workspace}>{header(<WbFinanceImport data={data}/>)}
  <DateRange key={data.since+'|'+data.until} data={data} onApply={apply}/>
  {(data.currencies.length>1||data.accounts.length>1||search.get('account_id')||data.selected_report)&&<div className={styles.tableActions}>{data.currencies.length>1&&<Select label="Валюта отчёта" value={data.currency} onChange={event=>change('currency',event.target.value)}>{data.currencies.map(value=><option key={value}>{value}</option>)}</Select>}{data.accounts.length>1&&<Select label="Кабинет WB" value={search.get('account_id')??''} onChange={event=>change('account_id',event.target.value)}><option value="">Все кабинеты</option>{data.accounts.map(account=><option key={account.id} value={account.id}>{account.label}</option>)}</Select>}{search.get('account_id')&&<Button variant="secondary" onClick={()=>change('account_id','')}>Все кабинеты</Button>}{data.selected_report&&<Button variant="secondary" onClick={()=>change('report','')}>Снять отбор отчёта</Button>}</div>}
  <SourceState data={data}/><Summary data={data}/>
  {!data.ready&&<Waiting data={data}/>}
  {data.ready&&data.total?.unit_basis_known===false&&<p className="fat-notice">Отчёты WB загружены. Себестоимость и прибыль неизвестны: <Link className="fat-link" href="/products">проверьте комплектацию предложений</Link>.</p>}
  {view==='overview'?<Overview data={data} params={effective.toString()}/>:view==='reports'?<WbReportsTable key={effective.toString()} data={data} params={effective.toString()}/>:view==='products'?<WbProductsTable key={effective.toString()} data={data} params={effective.toString()}/>:<WbOperationsTable key={effective.toString()} data={data} params={effective.toString()}/>}
  <p className={styles.footnote}><Wallet size={14} aria-hidden="true"/> Начислено к выплате — расчёт по отчёту WB, а не подтверждение получения денег. Валовая прибыль учитывает текущую себестоимость карточек товаров и коэффициенты упаковки; общие расходы бизнеса и налоги здесь не распределяются. Частичные загрузки в расчёты не включаются.</p>
 </div>;
}
