'use client';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {textMatches} from '../../lib/textSearch';
import {createContext,useCallback,useContext,useMemo,useState} from 'react';
import {TrendingUp,ShoppingBag,Tag,RotateCcw,Wallet} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import css from './Sales.module.css';
import type {KpiItem} from '../../ui/KpiRow';
import {salesSummary} from './analytics';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid,ReferenceLine} from 'recharts';
import {api} from '../../lib/api';
import {marketplaceHref,marketplaceProvider} from '../../lib/marketplaceContext';
import {marketplaceName} from '../../lib/marketplaces';
import {useModuleVisibility} from '../../ui/ModuleVisibilityContext';
import {salesHref} from '../../lib/salesContext';
import {compact,money,number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Button,ErrorState,EmptyState,Skeleton} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {SearchInput} from '../../ui/SearchInput';
import {SalesAnalytics} from './SalesAnalytics';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
type Totals={revenue:string;returns_amount:string;net:string;units:number;returns:number;average:string|null};
type Provider={provider:string;label:string;name:string;complete:boolean;previous_complete:boolean;current:Totals;previous:Totals};
type Row={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;provider?:string;revenue:string;previous_revenue:string;units:number;returns:number;channels:Record<string,{revenue:string;units:number}>};
type Overview={since:string;until:string;previous:{since:string;until:string};complete:boolean;previous_complete:boolean;total:{current:Totals;previous:Totals};providers:Provider[];daily:Record<string,string|null>[];products:Row[];updated_at:string|null};
export const PROVIDER_COLORS:Record<string,string>={wb:'var(--market-wb)',ozon:'var(--market-ozon)',ym:'var(--market-ym)'};
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function change(current:number|string,previous:number|string){const now=Number(current),before=Number(previous);if(!before)return null;return Math.round((now-before)*1000/Math.abs(before))/10;}
/** A KPI tile's comparison line; nothing when the periods can't be compared. */
const kpiDelta=(value:number|null):Pick<KpiItem,'delta'|'deltaTone'>=>value===null?{}:{delta:<>{value>0?'▲ ':value<0?'▼ ':''}{number(Math.abs(value))} % к прошлому</>,deltaTone:Math.abs(value)<1?'neutral':value>0?'success':'danger'};
export function Delta({value,inverse=false}:{value:number|null;inverse?:boolean}){if(value===null)return <span className="fat-delta" title="Один из периодов загружен не полностью">нет сравнения</span>;const good=inverse?value<0:value>0;return <span className={'fat-delta '+(Math.abs(value)<1?'':good?'fat-up':'fat-down')}>{value>0?'▲':value<0?'▼':''} {number(Math.abs(value))} %</span>;}
type Sort='revenue'|'change'|'units';type Filter='all'|'up'|'down'|'unlinked';
/** The page keeps its own product order; the header buttons read it from here so they keep focus when it changes. */
const SortContext=createContext<{sort:Sort;setSort:(sort:Sort)=>void}>({sort:'revenue',setSort:()=>undefined});
function SortHead({k,label,arrow}:{k:Sort;label:string;arrow:string}){const {sort,setSort}=useContext(SortContext);return <button className="fat-sort-button" onClick={()=>setSort(k)} aria-pressed={sort===k}>{label}{sort===k&&arrow}</button>;}
function productColumns(providers:Provider[],compare:(current:number|string,previous:number|string)=>number|null,previousComplete:boolean):ColumnDef<Row>[]{return [
 {id:'name',header:'Товар',meta:{help:{id:'sales-sales.638867d5'}},cell:({row:{original:p}})=><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.code}{!p.linked&&<> · <Link className="fat-link" href="/products/quality">не связан с товаром</Link></>}{p.returns>0&&<> · возвратов {p.returns}</>}</small></div></div>},
 ...providers.map((c):ColumnDef<Row>=>({id:'provider:'+c.provider,header:c.name,meta:{numeric:true},cell:({row:{original:p}})=>p.channels[c.provider]?money(p.channels[c.provider].revenue):<span className="fat-muted">—</span>})),
 {id:'revenue',header:()=><SortHead k="revenue" label="Выручка" arrow=" ↓"/>,meta:{numeric:true,label:'Выручка'},cell:({row:{original:p}})=><strong>{money(p.revenue)}</strong>},
 {id:'units',header:()=><SortHead k="units" label="Шт." arrow=" ↓"/>,meta:{numeric:true,label:'Шт.'},cell:({row:{original:p}})=>number(p.units)},
 {id:'change',header:()=><SortHead k="change" label="К прошлому" arrow=" ↑"/>,meta:{numeric:true,label:'К прошлому'},cell:({row:{original:p}})=>Number(p.previous_revenue)?<Delta value={compare(p.revenue,p.previous_revenue)}/>:<span className="fat-delta">{previousComplete?'новые продажи':'нет сравнения'}</span>},
];}
export function Sales(){const visibility=useModuleVisibility();const user=useSession(),path=usePathname(),params=useSearchParams(),period=usePeriod(),provider=marketplaceProvider(params);const [q,setQ]=useState(''),[sort,setSort]=useState<Sort>('revenue'),[filter,setFilter]=useState<Filter>('all');
 const query=useQuery({queryKey:['sales-overview',period,provider],queryFn:()=>api<Overview>('/v2/sales/overview?'+new URLSearchParams(period.slice(1))+'&provider='+provider)});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const data=query.data;const compare=useCallback((current:number|string,previous:number|string)=>data?.complete&&data?.previous_complete?change(current,previous):null,[data?.complete,data?.previous_complete]);
 const rows=useMemo(()=>{if(!data)return [];return data.products.filter(p=>{const c=compare(p.revenue,p.previous_revenue);if(filter==='up'&&!(c!==null&&c>0))return false;if(filter==='down'&&!(c!==null&&c<0)&&!(Number(p.previous_revenue)>0&&Number(p.revenue)<=0))return false;if(filter==='unlinked'&&p.linked)return false;return textMatches(q,p.name,p.code);}).sort((a,b)=>sort==='units'?b.units-a.units:sort==='change'?(compare(a.revenue,a.previous_revenue)??Infinity)-(compare(b.revenue,b.previous_revenue)??Infinity):Number(b.revenue)-Number(a.revenue));},[data,q,sort,filter,compare]);
 const mobileRows=useMobileRows(rows,[q,sort,filter,period].join('|'));
 const columns=useMemo(()=>data?productColumns(data.providers,compare,data.previous_complete):[],[data,compare]);
 const providerLabel=provider==='all'?'WB, Ozon и Яндекс Маркет':marketplaceName(provider);
 const header=<EntityHeader title="Продажи" description={data?`${providerLabel} · ${day(data.since)} — ${day(data.until)} · сравнение с ${day(data.previous.since)} — ${day(data.previous.until)}`:providerLabel} action={<div className="fat-row">{user.permissions.includes('finance.read')&&<Link className="fat-button fat-button-secondary" href={marketplaceHref('/finance',path,params)}><Wallet size={16} aria-hidden="true"/>Прибыль</Link>}<PeriodPicker/></div>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 if(!data.providers.length&&!data.products.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Данные площадки ещё не загружены" description={providerLabel+' · подключите кабинет и проверьте загрузку продаж.'} href={user.permissions.includes('integrations.read')&&visibility.visible('/settings/integrations')?'/settings/integrations':undefined} label="Проверить подключения"/></>;
 const {current,previous}=data.total;const total=Number(current.net)||0,comparable=data.complete&&data.previous_complete,s=salesSummary(data.products,data.since,data.until,current.net),share=(v:string)=>total?number(Math.round(Number(v)*1000/total)/10)+' %':'—';
 const down=data.products.filter(p=>{const c=compare(p.revenue,p.previous_revenue);return c!==null&&c<=-20&&Number(p.previous_revenue)>=30000;}).sort((a,b)=>(Number(a.revenue)-Number(a.previous_revenue))-(Number(b.revenue)-Number(b.previous_revenue))).slice(0,5);
 const incomplete=data.providers.filter(p=>!p.complete).map(p=>p.name),prevIncomplete=data.providers.filter(p=>!p.previous_complete).map(p=>p.name);
 const was=`Прошлый период (${day(data.previous.since)} — ${day(data.previous.until)})`;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {incomplete.length>0&&<p className="fat-notice">За период загружены не все дни: {incomplete.join(', ')}. Суммы могут быть неполными{!comparable&&', сравнение скрыто'} — <Link className="fat-link" href="/settings/integrations">состояние загрузок</Link>.</p>}
 {prevIncomplete.length>0&&incomplete.length===0&&<p className="fat-notice">Прошлый период загружен не полностью ({prevIncomplete.join(', ')}), сравнение с ним скрыто.</p>}
 <MetricTiles items={[
  {label:'Выручка',help:{id:'sales-sales.c4433a25',context:{value:current.net,unit:'money',rounding:true}} as const,value:money(current.net),icon:TrendingUp,featured:true,...kpiDelta(compare(current.net,previous.net)),note:s.daily===null?undefined:money(s.daily)+' в день',hint:`Оперативные продажи по дате продажи. В день — выручка периода на ${number(s.days)} календарных дней. ${was} — ${money(previous.net)}${comparable?'':'; сравнение появится, когда оба периода загрузятся полностью'}.`},
  {label:'Продано',help:{id:'sales-sales.43f162bc'} as const,value:number(current.units)+' шт.',icon:ShoppingBag,tone:'blue',...kpiDelta(compare(current.units,previous.units)),hint:`${was} — ${number(previous.units)} шт.`},
  {label:'Средняя цена',help:{id:'sales-sales.2b44680f',context:{value:current.average,unit:'money',rounding:true}} as const,value:money(current.average),icon:Tag,tone:'mint',...kpiDelta(previous.average?compare(current.average??0,previous.average):null),hint:`${was} — ${money(previous.average)}`},
  {label:'Возвраты',help:{id:'sales-sales.74a7af05'} as const,value:number(current.returns)+' шт.',icon:RotateCcw,tone:'rose',note:<>{money(current.returns_amount)} · {current.units?number(Math.round(current.returns*1000/current.units)/10):0} %</>,hint:'Сумма возвратов и их доля от проданных штук'},
 ]} help={{id:'sales-sales.block',context:responseHelpContext(data)}}/>
 <section className={'fat-panel '+css.overview}><div className={css.grid}>
  <div data-help-anchor><HelpHeading as="h2" help={{id:'sales-sales.c7397f0b'}}>Площадки</HelpHeading>
   <table className={css.table} aria-label="Площадки"><thead><tr><th scope="col">Площадка</th><th scope="col">Выручка</th><th scope="col">Доля</th><th scope="col" className={css.wide}>Шт.</th><th scope="col" className={css.wide}>Средняя</th>{comparable&&<th scope="col" className={css.wide}>К прошлому</th>}</tr></thead>
    <tbody>{data.providers.map(p=>{const d=compare(p.current.net,p.previous.net);return <tr key={p.provider} data-zero={!Number(p.current.net)&&!p.current.units||undefined}><th scope="row"><span className={css.name}><i style={{background:PROVIDER_COLORS[p.provider]}} aria-hidden="true"/>{p.name}</span><small className={css.sub}>{number(p.current.units)} шт. · ср. {money(p.current.average)}{comparable&&<> · <Delta value={d}/></>}</small></th><td>{money(p.current.net)}</td><td>{share(p.current.net)}</td><td className={css.wide}>{number(p.current.units)}</td><td className={css.wide}>{money(p.current.average)}</td>{comparable&&<td className={css.wide}><Delta value={d}/></td>}</tr>;})}</tbody>
    {data.providers.length>1&&<tfoot><tr><th scope="row">Всего</th><td>{money(current.net)}</td><td>{total?'100 %':'—'}</td><td className={css.wide}>{number(current.units)}</td><td className={css.wide}>{money(current.average)}</td>{comparable&&<td className={css.wide}><Delta value={compare(current.net,previous.net)}/></td>}</tr></tfoot>}
   </table>
   {down.length>0&&<><HelpHeading as="h3" help={{id:'sales-sales.c07aefbd'}}>Сильнее всего упали</HelpHeading><ul className="fat-list fat-compact">{down.map(p=><li key={p.id??p.code}>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:p.name}<small>{money(p.previous_revenue)} → {money(p.revenue)} · <Delta value={compare(p.revenue,p.previous_revenue)}/></small></li>)}</ul></>}
  </div>
  <div className={css.daily} data-help-anchor><HelpHeading as="h2" help={{id:'sales-sales.9a5f19d0'}}>По дням</HelpHeading>
   <div className={'fat-chart '+css.chart}>{data.daily.length?<ResponsiveContainer width="100%" height="100%"><BarChart stackOffset="sign" data={data.daily.map(d=>({...d,...Object.fromEntries(data.providers.map(p=>[p.provider,d[p.provider]===null||d[p.provider]===undefined?null:Number(d[p.provider])]))}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="day" tickFormatter={day} tickLine={false} axisLine={false} fontSize={11} minTickGap={16}/><YAxis tickFormatter={compact} tickLine={false} axisLine={false} fontSize={11} width={56}/><ReferenceLine y={0} stroke="var(--chart-muted)"/><Tooltip formatter={(v,name)=>[money(Number(v)),data.providers.find(p=>p.provider===name)?.name??String(name)]} labelFormatter={l=>day(String(l))}/>{data.providers.map((p,i)=><Bar key={p.provider} dataKey={p.provider} stackId="s" fill={PROVIDER_COLORS[p.provider]} radius={i===data.providers.length-1?[3,3,0,0]:0}/>)}</BarChart></ResponsiveContainer>:<p className="fat-muted">Нет дневных операций за выбранный период.</p>}</div>
   {data.daily.length>0&&<details className={css.data}><summary>Данные по дням</summary><ul className="fat-list fat-compact">{data.daily.map(d=><li key={d.day??''}>{day(d.day??'')}<small>{data.providers.map(p=>`${p.name}: ${money(d[p.provider])}`).join('; ')}</small></li>)}</ul></details>}
  </div>
 </div></section>
 <SalesAnalytics products={data.products} since={data.since} until={data.until} net={current.net} complete={data.complete} previousComplete={data.previous_complete}/>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-sales.5179979d'}}>Товары · {rows.length}</HelpHeading><div className="fat-row"><SearchInput label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={setQ}/><div className="fat-segmented" role="group" aria-label="Фильтр">{([['all','Все'],['up','Растут'],['down','Падают'],['unlinked','Не связаны']] as [Filter,string][]).filter(([k])=>k!=='unlinked'||data.products.some(p=>!p.linked)).map(([k,l])=><button className="fat-control" key={k} aria-pressed={filter===k} onClick={()=>setFilter(k)}>{l}</button>)}</div></div></div>
  <ListCount shown={mobileRows.shown} total={data.products.length}/>
  {rows.length?<>{mobileRows.mobile?<MobileRecordList>{mobileRows.rows.map(p=><MobileRecordCard key={p.id??p.code+p.provider} title={p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:p.name} identity={p.code} metrics={[{label:'Выручка',value:money(p.revenue)},{label:'Продано',value:number(p.units)+' шт.'},{label:'К прошлому',value:<Delta value={compare(p.revenue,p.previous_revenue)}/>}]}>{data.providers.map(c=><p key={c.provider}>{c.name}: {p.channels[c.provider]?money(p.channels[c.provider].revenue):'—'}</p>)}{p.returns>0&&<p>Возвратов: {p.returns}</p>}{!p.linked&&<Link className="fat-link" href="/products/quality">Связать с товаром</Link>}</MobileRecordCard>)}</MobileRecordList>:<SortContext.Provider value={{sort,setSort}}><DataTable data={rows} columns={columns} label="Товары" stickyColumn="name" cards="sales" sortable={false} rowId={p=>p.id??p.code+p.provider}/></SortContext.Provider>}<MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/></>
  :<EmptyState title={q||filter!=='all'?'Товары не найдены':'Продаж за период нет'} description={q||filter!=='all'?'Измените запрос или снимите фильтры.':'За выбранный период площадки не прислали продаж.'} action={q||filter!=='all'?<Button variant="secondary" onClick={()=>{setQ('');setFilter('all')}}>Сбросить фильтры</Button>:undefined}/>}
 </section>
 <p className="fat-muted fat-footnote">Выручка — по ценам продавца, по дате продажи или возврата, без комиссий и удержаний (они в разделе <Link className="fat-link" href={marketplaceHref('/finance',path,params)}>Финансы</Link>). Обновлено: {timestamp(data.updated_at)}. Поштучный отчёт с выгрузкой CSV — <Link className="fat-link" href={salesHref('/sales/report',path,params)}>детальный отчёт</Link>.</p>
 </div>;}
