'use client';
import {useEffect,useMemo,useState,type ReactNode} from 'react';
import Link from 'next/link';
import {usePathname,useRouter,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,LineChart,Line,XAxis,YAxis,CartesianGrid,Tooltip,Legend} from 'recharts';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {marketplaceName} from '../../lib/marketplaces';
import {MarketplaceLayoutContext} from '../../ui/MarketplaceLayoutContext';
import {useModuleVisibility} from '../../ui/ModuleVisibilityContext';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {EntityHeader,ErrorState,Skeleton,Select,Button} from '../../ui';
import {KpiRow} from '../../ui/KpiRow';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import styles from './MarketplaceWorkspace.module.css';
import {PageFiltersContext,type FilterSlot} from '../../ui/PageHeader';

export type AnalyticsKind='orders'|'sales'|'finance'|'stocks'|'prices'|'quality'|'funnel'|'payments'|'ads'|'promos'|'reviews'|'questions';
type Value=string|number|boolean|null;
type Source={account_id:string;account_label?:string;name:string;provider:string;status:string;complete:boolean;reason:string|null;updated_at:string|null;period:{since:string;until:string}|null;available_periods:{since:string;until:string;status:string}[]};
type Column={key:string;label:string;unit?:string};
export type MarketplaceAnalyticsData={title:string;kind:AnalyticsKind;since:string;until:string;complete:boolean;sources:Source[];metrics:{key:string;label:string;value:Value;unit:string}[];rows:Record<string,Value>[];columns:Column[];series:{date:string;account_id?:string;provider?:string;complete:boolean;values:Record<string,string|number|null>}[];lines:{key:string;label:string;unit:string}[];groups:{key:string;label:string;amount?:string;units?:number;cancelled_units?:number}[];weekly:{date:string;amount:string|null;complete:boolean}[];history_started_at:string|null;scope_note:string|null;filters:{shops:{id:number;name:string;model:string}[];models:string[];warehouses:string[]}};
const titles:Record<AnalyticsKind,string>={orders:'Продажи',sales:'Реализация',finance:'Финансы',stocks:'Остатки на складах площадок',prices:'Цены',quality:'Сопоставление с площадками',funnel:'Воронка продаж',payments:'Перечисления',ads:'Реклама',promos:'Акции',reviews:'Отзывы',questions:'Вопросы покупателей'};
const colors=['var(--market-ym)','var(--chart-1)','var(--chart-5)','var(--chart-2)'];
const format=(value:Value|undefined,unit?:string)=>value===null||value===undefined?'—':unit==='money'?money(String(value)):unit==='percent'?number(Number(value))+' %':unit==='number'||typeof value==='number'?number(Number(value)):typeof value==='boolean'?value?'Да':'Нет':String(value);

type Point=MarketplaceAnalyticsData['series'][number];
function seriesColumns(data:MarketplaceAnalyticsData,history:boolean):ColumnDef<Point>[]{return [
 {id:'date',header:'Дата',cell:({row:{original:p}})=>p.date},
 ...(history?[{id:'_source',header:'Площадка',cell:({row:{original:p}}:{row:{original:Point}})=>data.sources.find(s=>s.account_id===p.account_id)?.name??'—'} satisfies ColumnDef<Point>]:[]),
 ...data.lines.map((l):ColumnDef<Point>=>({id:'line:'+l.key,header:l.label,cell:({row:{original:p}})=>format(p.values[l.key],l.unit)})),
 {id:'_complete',header:'Покрытие',cell:({row:{original:p}})=>p.complete?'Подтверждено':'Частично или неизвестно'},
];}
/** Source rows in the API order; `open` rides on the row so the button keeps focus. */
type SourceRow={row:Record<string,Value>;open:(id:string)=>void};
function sourceColumns(columns:Column[]):ColumnDef<SourceRow>[]{return [
 {id:'_provider',header:'Площадка',cell:({row:{original:{row}}})=>row.provider==='ym'?'Яндекс Маркет':row.provider==='wb'?'WB':'Ozon'},
 ...columns.map((c):ColumnDef<SourceRow>=>({id:'column:'+c.key,header:c.label,cell:({row:{original:{row}}})=><>{c.key==='name'&&row.sku_id?<Link className="fat-link" href={'/products/'+encodeURIComponent(String(row.sku_id))}>{format(row[c.key])}</Link>:format(row[c.key],c.unit)}{c.key==='name'&&row.offer_id&&<small className="fat-row-note">{row.offer_id}</small>}</>})),
 {id:'_source',header:'Источник',cell:({row:{original:{row,open}}})=>row.id&&<Button variant="secondary" onClick={()=>void open(String(row.id))}>Исходная запись</Button>},
];}
/** Shared filters live in the URL and never trigger source generation. */
export function MarketplaceWorkspace({kind,children,extraKinds=[],keepLegacyForYandex=false,providerDetails}:{kind:AnalyticsKind;children?:ReactNode;extraKinds?:AnalyticsKind[];keepLegacyForYandex?:boolean;providerDetails?:ReactNode}){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),provider=marketplaceProvider(params);
 const user=useSession(),{visible}=useModuleVisibility(),[details,setDetails]=useState(false),[,setClaims]=useState(0),[slot]=useState<FilterSlot>(()=>{let owner:string|null=null,alone=false;return {claim:id=>{owner??=id;alone=false;return owner===id},release:id=>{if(owner===id){owner=null;setClaims(n=>n+1)}},check:()=>{if(owner===null&&!alone){alone=true;setClaims(n=>n+1)}},orphan:()=>alone}});
 // Content without a page header keeps the filters above it.
 useEffect(()=>slot.check());
 useEffect(()=>{if(params.get('from')||params.get('to'))return;const end=new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'}),choice=params.get('period'),days=choice==='7'?7:choice==='90'?90:30,start=choice==='0'?end.slice(0,8)+'01':new Date(Date.parse(end+'T12:00:00Z')-(days-1)*86400000).toISOString().slice(0,10),next=new URLSearchParams(params.toString());next.set('from',start);next.set('to',end);next.set('period',choice??'30');router.replace(path+'?'+next,{scroll:false});},[params,path,router]);
 const change=(value:string)=>{const next=new URLSearchParams(params.toString());next.set('provider',value);for(const key of ['campaign','model','warehouse','page'])next.delete(key);router.push(path+'?'+next,{scroll:false});};
 const native=!!children&&(provider!=='ym'||keepLegacyForYandex||['orders','sales','finance','stocks','prices'].includes(kind))&&!(provider==='ym'&&['campaign','model','warehouse'].some(key=>!!params.get(key)));
 const analytics=<><MarketplaceAnalytics kind={kind}/>{extraKinds.map(extra=><MarketplaceAnalytics key={extra} kind={extra}/>)}</>;
 const toolbar=<div className={styles.toolbar} role="group" aria-label="Отбор по площадке и периоду"><Select label="Площадка" hideLabel value={provider} onChange={event=>change(event.target.value)}><option value="all">Все площадки</option><option value="wb">WB</option><option value="ozon">Ozon</option><option value="ym">Яндекс Маркет</option></Select><PeriodPicker standalone/>{user.permissions.includes('integrations.read')&&visible('/settings/integrations')&&<Link className="fat-link" href="/settings/integrations">Подключения</Link>}</div>;
 return <MarketplaceLayoutContext.Provider value={true}><div className={styles.workspace} data-ui="marketplace-workspace" data-provider={provider}>
  <PageFiltersContext.Provider value={{slot,filters:toolbar}}>{slot.orphan()&&toolbar}
    {native?kind==='ads'&&provider==='ozon'?<><EntityHeader title={titles[kind]}/><p className="fat-notice">Рекламная аналитика Ozon недоступна: отдельный ключ Ozon Performance ещё не подключён.</p></>:children:<><EntityHeader title={titles[kind]} description={(provider==='all'?'Все площадки':marketplaceName(provider))+' · загруженные данные кабинета'}/>{analytics}</>}
  {native&&<details className={styles.evidence} onToggle={event=>setDetails(event.currentTarget.open)}><summary>Источники и подробности</summary>{details&&<div className={styles.evidenceBody}>{analytics}{provider==='ym'&&providerDetails}</div>}</details>}</PageFiltersContext.Provider>
 </div></MarketplaceLayoutContext.Provider>;
}

export function MarketplaceAnalytics({kind}:{kind:AnalyticsKind}){
 const params=useSearchParams(),path=usePathname(),router=useRouter(),user=useSession(),period=usePeriod(),provider=marketplaceProvider(params);
 const [shown,setShown]=useState(25),[raw,setRaw]=useState<unknown>(null),[rawError,setRawError]=useState<Error|null>(null);
 const yandexOnly=['funnel','payments','ads','promos','reviews','questions'].includes(kind);
 const queryParams=new URLSearchParams(period.startsWith('&')?period.slice(1):period);queryParams.set('kind',kind);queryParams.set('provider',yandexOnly&&provider==='all'?'ym':provider);
 if(kind==='funnel')queryParams.set('aggregation',params.get('aggregation')==='MONTH'?'MONTH':'WEEK');
 if(kind==='orders'||kind==='sales'){if(params.get('campaign'))queryParams.set('campaign',params.get('campaign')!);}
 if(['orders','sales','stocks'].includes(kind)&&params.get('model'))queryParams.set('model',params.get('model')!);
 if(kind==='stocks'&&params.get('warehouse'))queryParams.set('warehouse',params.get('warehouse')!);
 const key=queryParams.toString();
 const permitted=kind==='finance'||kind==='payments'?user.permissions.includes('finance.read'):kind==='quality'||kind==='stocks'?user.permissions.includes('catalog.read'):kind==='reviews'||kind==='questions'?user.permissions.includes('reviews.read'):kind==='orders'||kind==='sales'?user.permissions.includes('marketplace_reports.read'):user.permissions.includes('sales.read');
 const enabled=permitted&&!(yandexOnly&&provider!=='all'&&provider!=='ym');
 const query=useQuery({queryKey:['marketplace-analytics',user.tenant_id,user.id,user.permissions,key],queryFn:()=>api<MarketplaceAnalyticsData>('/marketplace-work/analytics?'+key),enabled});
 const rawColumns=useMemo(()=>sourceColumns(query.data?.columns??[]),[query.data]);
 if(!enabled)return null;
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const data=query.data;
 const update=(name:string,value:string)=>{const next=new URLSearchParams(params.toString());if(value)next.set(name,value);else next.delete(name);router.push(path+'?'+next,{scroll:false});};
 const open=async(id:string)=>{setRaw(null);setRawError(null);try{setRaw(await api('/marketplace-work/facts/'+encodeURIComponent(id)));}catch(error){setRawError(error instanceof Error?error:new Error(String(error)));}};
 const points=data.series.map(p=>({date:p.date,...Object.fromEntries(Object.entries(p.values).map(([k,v])=>[k,v===null?null:Number(v)]))}));
 const history=kind==='stocks'||kind==='prices';
 const charts=history?data.sources.map(source=>({key:source.account_id,title:source.account_label??source.name,provider:source.provider,points:data.series.filter(p=>p.account_id===source.account_id).map(p=>({date:p.date,...Object.fromEntries(Object.entries(p.values).map(([k,v])=>[k,v===null?null:Number(v)]))}))})).filter(chart=>chart.points.length):[{key:'period',title:'По периодам источника',provider,points}];
 const displayRows=data.rows.slice(0,shown);
 return <section className="fat-panel" aria-label={data.title+' · данные площадок'}>
  <h2>{data.title}</h2><p className="fat-muted">{data.since} — {data.until} · {data.sources.map(s=>s.name).filter((s,i,a)=>a.indexOf(s)===i).join(', ')||'Кабинеты не подключены'}</p>
  <div className={styles.filters}>
   {kind==='funnel'&&<Select label="Детализация Яндекс Маркета" value={params.get('aggregation')==='MONTH'?'MONTH':'WEEK'} onChange={e=>update('aggregation',e.target.value)}><option value="WEEK">По неделям</option><option value="MONTH">По месяцам</option></Select>}
   {data.filters.shops.length>0&&<Select label="Магазин" value={params.get('campaign')??''} onChange={e=>update('campaign',e.target.value)}><option value="">Все магазины</option>{data.filters.shops.map(s=><option key={s.id} value={String(s.id)}>{s.name} · {s.model}</option>)}</Select>}
   {data.filters.models.length>0&&<Select label="Модель" value={params.get('model')??''} onChange={e=>update('model',e.target.value)}><option value="">Все модели</option>{data.filters.models.map(model=><option key={model}>{model}</option>)}</Select>}
   {data.filters.warehouses.length>0&&<Select label="Склад" value={params.get('warehouse')??''} onChange={e=>update('warehouse',e.target.value)}><option value="">Все склады</option>{data.filters.warehouses.map(w=><option key={w}>{w}</option>)}</Select>}
  </div>
  {data.scope_note&&<p className="fat-muted">{data.scope_note}</p>}
  {!data.complete&&<p className="fat-notice">Период не подтверждён полностью. Суммы и количества отражают полученную часть; «—» и разрывы на графике означают отсутствие подтверждённых данных.</p>}
  <div className={styles.sources}>{data.sources.map(s=><details key={s.account_id}><summary>{s.name} · {s.complete?'данные подтверждены':s.status==='unavailable'?'источник недоступен':'данные неполные'} · {timestamp(s.updated_at)}</summary>{s.reason&&<p>{s.reason}</p>}{s.period&&<p>Последняя загрузка: {s.period.since} — {s.period.until}</p>}{s.available_periods.length>0&&<p>Полученные даты: {s.available_periods.map(p=>p.since+(p.status==='partial'?' (частично)':'')).join(', ')}</p>}<Link className="fat-link" href="/tools/marketplace-sources">Состояние источников</Link></details>)}</div>
  {data.metrics.length>0&&<KpiRow items={data.metrics.map(m=>({label:m.label,value:format(m.value,m.unit)}))}/>}
  {(kind==='orders'||kind==='stocks')&&<p className="fat-muted">Количество в единицах площадки. Пересчёт упаковок требует подтверждённого сопоставления.</p>}
  {kind==='finance'&&<p className="fat-muted">Корректировки услуг сохраняют знак. Рекламная аналитика повторно в расходы не прибавляется. Перечисления отображаются по отдельному отчёту платежей.</p>}
  {kind==='funnel'&&<p className="fat-muted">Показаны полные недели или месяцы внутри выбранного периода. Показы товаров Яндекса отличаются от открытий карточек WB/Ozon. Дневные показатели и количества из процентов не восстанавливаются.</p>}
  {kind==='ads'&&<p className="fat-muted">Расходы и эффективность приведены по исходным отчётам с точно выбранным периодом. Данные по кампаниям и товарам — разные представления одного источника. В финансах расходы учитываются по отчёту услуг.</p>}
  {kind==='payments'&&<p className="fat-muted">Банковское поступление подтверждается после сопоставления с записью журнала банка. <Link className="fat-link" href="/finance/expenses?tab=payouts">Открыть сверку с журналом банка</Link>. Повторные транзакции из соседних периодов учтены один раз.</p>}
  {(kind==='stocks'||kind==='prices')&&<p className="fat-muted">История наблюдений: {data.history_started_at?timestamp(data.history_started_at):'с первого успешного снимка после обновления'}. Прошлые значения не восстанавливаются.{points.length<2&&' Пока точек меньше двух, показан текущий состав.'}</p>}
  {points.length>0&&data.lines.length>0&&<>
   {charts.map(chart=><div key={chart.key}><h3>{chart.title}</h3><div className={styles.chart}><ResponsiveContainer width="100%" height="100%"><LineChart data={chart.points} margin={{top:10,right:15,left:0,bottom:5}}><CartesianGrid vertical={false}/><XAxis dataKey="date" tickFormatter={v=>history?String(v).slice(5,10):String(v)} minTickGap={22}/><YAxis width={70}/><Tooltip labelFormatter={l=>String(l)} formatter={(v,name)=>[format(v===null?null:Number(v),data.lines.find(l=>l.key===name)?.unit),data.lines.find(l=>l.key===name)?.label??String(name)]}/><Legend formatter={name=>data.lines.find(l=>l.key===name)?.label??String(name)}/>{data.lines.map((line,i)=><Line key={line.key} dataKey={line.key} stroke={i===0&&['wb','ozon','ym'].includes(chart.provider)?'var(--market-'+chart.provider+')':colors[i%colors.length]} strokeWidth={2} dot={chart.points.length<2} connectNulls={false} isAnimationActive={false}/>)}</LineChart></ResponsiveContainer></div></div>)}
   <details><summary>Таблица значений графика</summary><DataTable data={data.series} columns={seriesColumns(data,history)} label="Таблица значений графика" stickyHeader={false} sortable={false} rowHeader="date"/></details>
  </>}
  {data.groups.length>0&&<details open><summary>{kind==='orders'?'Товары с наибольшим числом заказанных единиц':kind==='payments'?'Платёжные поручения Маркета':'Структура расходов'}</summary><ul className="fat-list">{data.groups.map(g=><li key={g.key}>{g.label}<small>{g.amount!==undefined?money(g.amount):number(g.units??0)+' ед. · отменено '+number(g.cancelled_units??0)}</small></li>)}</ul></details>}
  {data.weekly.length>0&&<details><summary>Услуги по неделям</summary><ul className="fat-list">{data.weekly.map(w=><li key={w.date}>Неделя с {w.date}<small>{money(w.amount)}{!w.complete&&' · неполные данные'}</small></li>)}</ul></details>}
  {data.columns.length>0&&<details open><summary>Исходные строки · {data.rows.length}</summary><DataTable data={displayRows.map(row=>({row,open}))} columns={rawColumns} label={'Таблица: '+data.title} stickyHeader={false} sortable={false} empty="Загруженных строк за период нет. Статус покрытия указан выше."/>{data.rows.length>shown&&<Button variant="secondary" onClick={()=>setShown(shown+50)}>Ещё строки ({data.rows.length-shown})</Button>}</details>}
  {raw!==null&&<details open><summary>Исходная запись</summary><pre className={styles.raw}>{JSON.stringify(raw,null,2)}</pre><Button variant="secondary" onClick={()=>setRaw(null)}>Закрыть запись</Button></details>}{rawError!==null&&<ErrorState error={rawError} retry={()=>setRawError(null)}/>}
  {kind==='quality'&&<p><Link className="fat-link" href="/tools/marketplace-offers">Подтвердить сопоставление и упаковку</Link> · <Link className="fat-link" href="/finance/calculations/costs">Заполнить себестоимость</Link></p>}
 </section>;
}
