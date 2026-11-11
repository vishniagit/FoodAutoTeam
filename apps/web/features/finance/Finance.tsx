'use client';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {textMatches} from '../../lib/textSearch';
import {useMemo,useState,type ReactNode} from 'react';
import {TrendingUp,TrendingDown,Receipt,Wallet,Package,ChartNoAxesCombined,ThumbsUp} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams} from 'next/navigation';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Button,ErrorState,EmptyState,Skeleton,Badge} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {SearchInput} from '../../ui/SearchInput';
import {PROVIDER_COLORS} from '../sales/Sales';
import {financeMetricHelp} from './contextHelp';
import {FinanceExpenseSummary} from './FinanceExpenseSummary';
import qualityStyles from './FinanceQuality.module.css';
import {CashAdvertisingPolicy} from './CashAdvertisingPolicy';
import {FinanceAnalytics} from './FinanceAnalytics';
import {financeAnalytics} from './analytics';
import {FinanceMonthPicker} from './FinanceMonthPicker';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
type Line={key:string;label:string;amount:string};
type Provider={provider:string;label:string;name:string;source:string;complete:boolean;payout_known?:boolean;revenue:string;payout:string;fees:string;lines:Line[];unknown:{key:string;label:string}[]};
type Row={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;shared?:boolean;units:number|null;offer_units?:number;unit_basis_known?:boolean;revenue:string;fees:string;payout:string;fees_complete:boolean;payout_known?:boolean;providers:string[];cost:string|null;version:number|null;cogs:string|null;profit:string|null;margin:string|null};
const sum=(v:string|null)=>v===null?undefined:Number(v);
/** Desktop product columns; the shared marketplace costs row has no units, revenue or cost. */
function unitColumns(canEdit:boolean):ColumnDef<Row>[]{return [
 {id:'name',header:'Товар',accessorFn:p=>`${p.name} ${p.code}`,meta:{help:{id:'finance-finance.638867d5'}},cell:({row:{original:p}})=><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.shared?'Подписки, реклама и услуги без привязки к товару':[p.code,...p.providers.map(x=>x==='wb'?'WB':x==='ym'?'Яндекс Маркет':'Ozon')].join(' · ')}</small>{p.unit_basis_known===false&&<Link className="fat-link" href={p.id?'/products/'+p.id+'/channels':'/products'}>Проверить комплектацию</Link>}</div></div>},
 {id:'units',header:'Продано',accessorFn:p=>p.shared?undefined:p.units??undefined,sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.43f162bc'}},cell:({row:{original:p}})=>p.shared?'':p.units===null?'—':number(p.units)+' шт.'},
 {id:'revenue',header:'Выручка',accessorFn:p=>p.shared?undefined:Number(p.revenue),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.84a44d44'}},cell:({row:{original:p}})=>p.shared?'':money(p.revenue)},
 {id:'fees',header:'Удержания',accessorFn:p=>p.payout_known===false?undefined:Number(p.fees),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.76b3ac76'}},cell:({row:{original:p}})=><>{p.payout_known===false?'—':money(p.fees)}{!p.fees_complete&&p.payout_known!==false&&<small className="fat-nowrap" title="Совокупные удержания из продаж без разбивки по статьям">оценка WB</small>}</>},
 {id:'payout',header:'К выплате',accessorFn:p=>p.payout_known===false?undefined:Number(p.payout),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.ba594dc9'}},cell:({row:{original:p}})=>p.payout_known===false?'—':money(p.payout)},
 {id:'cost',header:'Себестоимость, ₽/шт.',accessorFn:p=>sum(p.cost),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.93f70e81'}},cell:({row:{original:p}})=>p.shared||!p.id?'':canEdit&&p.version?<CostInput id={p.id} version={p.version} value={p.cost}/>:p.cost?money(p.cost):<span className="fat-muted">не указана</span>},
 {id:'profit',header:'Прибыль',accessorFn:p=>sum(p.profit),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.539b7009'}},cell:({row:{original:p}})=>p.profit!==null?<strong className={Number(p.profit)<0?'fat-negative':''}>{money(p.profit)}</strong>:<span className="fat-muted">—</span>},
 {id:'margin',header:'Маржа',accessorFn:p=>sum(p.margin),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'finance-finance.24c05e16'}},cell:({row:{original:p}})=>p.margin!==null?<Badge tone={Number(p.margin)<10?'error':Number(p.margin)<25?'warning':'success'}>{number(p.margin)} %</Badge>:''},
];}
type Article={label:ReactNode;strong?:boolean;values:ReactNode[];total:ReactNode;share:ReactNode};
/** Fees statement in a fixed order (revenue, articles, payout), one column per marketplace. A function header keeps the row title without a phone label. */
function articleColumns(providers:Provider[]):ColumnDef<Article>[]{return [
 {id:'label',header:()=>'Статья',meta:{help:{id:'finance-finance.7fd6de20'}},cell:({row:{original:a}})=>a.label},
 ...providers.map((p,i):ColumnDef<Article>=>({id:'p-'+p.provider,header:()=><><i className="fat-dot" style={{background:PROVIDER_COLORS[p.provider]}}/>{p.name}</>,meta:{numeric:true,label:p.name},cell:({row:{original:a}})=>a.values[i]})),
 {id:'total',header:'Всего',meta:{numeric:true,help:{id:'finance-finance.3b514390'}},cell:({row:{original:a}})=><>{a.total}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-finance.3b514390'}}/></span></>},
 {id:'share',header:'% выручки',meta:{numeric:true,help:{id:'finance-finance.5801d57a'}},cell:({row:{original:a}})=><>{a.share}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-finance.5801d57a'}}/></span></>},
];}
type Gap={key:string;title:string;description:string;href?:string;import_href?:string;action?:string;count?:number};
export type FinanceOverview={since:string;until:string;providers:Provider[];total:{revenue:string;fees:string;payout:string;cogs:string;payout_known?:boolean;cost_coverage:string|null;profit:string|null;profit_known:string;complete:boolean;ads_adjustment?:string;opex?:string|null;opex_count?:number;profit_after_opex?:string|null;profit_after_opex_known?:string|null;cost_missing_count?:number;cost_missing_revenue_share?:string|null;opex_prorated?:string|null;financial_expenses?:string;profit_after_financing?:string|null;bank_ads?:string;marketplace_ads?:string;ads_source?:string;accrual_compatible_window?:boolean;opex_accrual_since?:string;opex_accrual_until?:string};groups:{key:string;label:string}[];products:Row[];gaps:Gap[]};
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const share=(part:string|number,whole:string|number)=>Number(whole)?number(Math.round(Math.abs(Number(part))*1000/Math.abs(Number(whole)))/10)+' %':'—';
export function Finance(){const user=useSession(),path=usePathname(),params=useSearchParams(),provider=marketplaceProvider(params),period=usePeriod();const [q,setQ]=useState(''),[missing,setMissing]=useState(false),[adsOpen,setAdsOpen]=useState(false);
 const canEdit=user.permissions.includes('catalog.write')||user.roles.includes('finance');
 const query=useQuery({queryKey:['finance-overview',period,provider],queryFn:()=>api<FinanceOverview>('/v2/finance/overview?'+period.slice(1)+'&provider='+provider)});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const data=query.data;
 const rows=useMemo(()=>{if(!data)return [];return data.products.filter(p=>(!missing||(!p.cost&&!p.shared&&p.id))&&textMatches(q,p.name,p.code));},[data,q,missing]);
 const mobileRows=useMobileRows(rows,[q,missing,period].join('|'));
 const articleCols=useMemo(()=>data?articleColumns(data.providers):[],[data]);
 const header=<EntityHeader title="Финансы" description={data?`Сколько заработали на площадках · ${day(data.since)} — ${day(data.until)}`:'Сколько заработали на площадках'} action={<div className="fat-row"><PeriodPicker/><FinanceMonthPicker/></div>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const t=data.total;const keys=data.groups.filter(g=>data.providers.some(p=>p.lines.some(l=>l.key===g.key)||p.unknown.some(u=>u.key===g.key)));
 const missingCost=data.gaps.find(g=>g.key==='cost')?.count??data.products.filter(p=>p.id&&!p.shared&&!p.cost&&Number(p.revenue)>0).length;
 const stat=financeAnalytics(data),partial=t.profit===null&&t.cost_coverage!==null&&Number(t.cost_coverage)>0;
 const gap=t.cost_missing_revenue_share!=null?Number(t.cost_missing_revenue_share):t.cost_coverage!==null?Math.round((100-Number(t.cost_coverage))*10)/10:null;
 const fill=()=>{setMissing(true);document.getElementById('fat-unit')?.scrollIntoView({behavior:'smooth'});};
 const ask=(text:string)=>canEdit?<button type="button" className={'fat-link-button '+qualityStyles.ask} onClick={fill}>{text}</button>:text;
 const articles:Article[]=[{label:'Выручка по начислениям после возвратов',strong:true,values:data.providers.map(p=>money(p.revenue)),total:money(t.revenue),share:'100 %'},
  ...keys.map((g):Article=>{const values=data.providers.map(p=>p.lines.find(l=>l.key===g.key));const sum=values.reduce((s,l)=>s+Number(l?.amount??0),0);return {label:<>{g.label}{g.key==='wb_estimate'&&<><Badge tone="warning">оценка</Badge><ContextHelp help={{id:'finance.wb-estimate',context:{since:data.since,until:data.until,source:'Оперативные продажи WB',complete:false}}}/></>}</>,values:data.providers.map((p,i)=>values[i]?money(values[i]!.amount):p.unknown.some(u=>u.key===g.key)?<Badge tone="warning">нет данных</Badge>:<span className="fat-muted">—</span>),total:money(sum),share:<><span className="fat-bar"><i style={{width:Math.min(100,Math.abs(sum)*100/Math.max(1,Number(t.revenue)))+'%'}}/></span>{share(sum,t.revenue)}</>};}),
  {label:'К выплате',strong:true,values:data.providers.map(p=>p.payout_known===false?'—':money(p.payout)),total:t.payout_known===false?'—':money(t.payout),share:share(t.payout,t.revenue)}];
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Расчёт прибыли" items={[
  {label:'Выручка по начислениям',help:financeMetricHelp(data,'revenue'),value:money(t.revenue),icon:TrendingUp,tone:'blue',note:stat.units===null?'Количество требует проверки комплектации':`Продано ${number(stat.units)} шт.`},
  {label:'Удержания площадок',help:financeMetricHelp(data,'fees'),value:money(t.fees),icon:Receipt,tone:'rose',note:share(t.fees,t.revenue)+' от выручки'},
  {label:'Себестоимость',help:financeMetricHelp(data,'cogs'),value:Number(t.cogs)?money(-Number(t.cogs)):'—',icon:Package,tone:'slate',note:t.cost_coverage!==null?`Указана для ${t.cost_coverage} % выручки`:'Нет продаж'},
  {label:'Валовая прибыль',help:financeMetricHelp(data,'profit'),value:t.profit!==null?money(t.profit):partial?money(t.profit_known):'—',icon:ChartNoAxesCombined,tone:t.profit===null?'amber':Number(t.profit)<0?'rose':'mint',note:t.profit!==null?(Number(t.revenue)?`Маржа ${number(Number(t.profit)*100/Number(t.revenue))} %`:undefined):t.cost_coverage===null?'Нет продаж':gap!==null&&gap>0?ask(`Без себестоимости ${number(gap)}\u00a0% выручки`):missingCost?ask(`Без себестоимости ${missingCost} товаров`):'Не хватает данных'},
  {label:'К выплате',help:financeMetricHelp(data,'payout'),value:t.payout_known===false?'Не подтверждено':money(t.payout),icon:Wallet,tone:'violet',note:'Поступит от площадок'},
  {label:'Прибыльные товары',help:{id:'finance-finance-analytics.2225fe82'},value:number(stat.profitable),icon:ThumbsUp,tone:'mint',note:stat.unknown?`${stat.unknown} товаров без расчёта прибыли`:undefined},
  {label:'Убыточные товары',help:{id:'finance-finance-analytics.e3cf6841'},value:number(stat.losses),icon:TrendingDown,tone:stat.losses?'rose':'slate',note:stat.losses?'Список — в рейтинге «Убытки» ниже':undefined},
 ]} help={{id:'finance-finance.block',context:responseHelpContext(data)}}/>
 <FinanceExpenseSummary data={data}/>
 {data.gaps.length>0?<details className={'fat-todo '+qualityStyles.fold+' '+qualityStyles.quality} data-help-anchor><summary><i className={qualityStyles.dot} data-complete={t.complete}/>{t.complete?'Чтобы прибыль была точной':'Расчёт предварительный'} · что уточнить: {data.gaps.length}</summary><span className={qualityStyles.help}><ContextHelp help={{id:'finance-finance.9c0f9e3c'}}/></span><ol>{data.gaps.map(g=><li key={g.key}><div><strong>{g.title}</strong><small>{g.description}{g.import_href&&<> <Link className="fat-link" href={g.import_href}>Загрузить недельный отчёт WB</Link></>}</small></div>{g.key==='ads_source'?<Button variant="secondary" onClick={()=>setAdsOpen(value=>!value)}>Выбрать источник рекламы</Button>:g.key==='cost'?(canEdit?<Button variant="secondary" onClick={fill}>Заполнить</Button>:<small>Заполняет финансист</small>):g.href?<Link className="fat-button fat-button-secondary" href={g.href}>{g.action??'Открыть'}</Link>:null}</li>)}</ol></details>
  :!t.complete&&<p className={qualityStyles.status}><i className={qualityStyles.dot}/>Расчёт предварительный: часть данных не загружена</p>}
 {adsOpen&&<CashAdvertisingPolicy scope={JSON.stringify([user.id,user.tenant_id,user.permissions])} open/>}
 <FinanceAnalytics data={data}/>
 <details className={qualityStyles.fold} data-help-anchor><summary>Удержания по площадкам</summary><span className={qualityStyles.help}><ContextHelp help={{id:'finance-finance.3ad39814'}}/></span><DataTable data={articles} columns={articleCols} label="Удержания по статьям" stickyColumn="label" sortable={false} className="fat-pnl" frameClassName="fat-borderless" rowClassName={a=>a.strong?'fat-strong':undefined}/><p className="fat-muted fat-footnote">Источники: {data.providers.map(p=>`${p.name} — ${p.source}${p.complete?'':' (период загружен не полностью)'}`).join('; ')}.</p></details>
 <section className="fat-panel fat-flush" id="fat-unit"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'finance-finance.22e96f18'}}>Прибыль по товарам</HelpHeading><div className="fat-row"><SearchInput label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={setQ}/><div className="fat-segmented" role="group" aria-label="Фильтр"><button className="fat-control" aria-pressed={!missing} onClick={()=>setMissing(false)}>Все</button><button className="fat-control" aria-pressed={missing} onClick={()=>setMissing(true)}>Без себестоимости · {missingCost}</button></div></div></div>
  <ListCount shown={mobileRows.shown} total={data.products.length}/>
  {rows.length?<>{mobileRows.mobile?<MobileRecordList>{mobileRows.rows.map(p=><MobileRecordCard key={p.id??p.name+p.code} title={p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:p.name} identity={p.shared?'Общие расходы площадок':p.code} metrics={[{label:'Продано',value:p.shared||p.units===null?'—':number(p.units)+' шт.'},{label:'Выручка',value:p.shared?'—':money(p.revenue)},{label:'Прибыль',value:p.profit===null?(p.unit_basis_known===false?'Проверить комплектацию':'Нужна стоимость'):money(p.profit)}]}><p>Удержания: {p.payout_known===false?'—':money(p.fees)}{!p.fees_complete&&p.payout_known!==false&&' · оценка WB без разбивки'}</p><p>К выплате: {p.payout_known===false?'—':money(p.payout)}</p>{p.unit_basis_known===false&&<Link className="fat-link" href={p.id?'/products/'+p.id+'/channels':'/products'}>Проверить комплектацию</Link>}{!p.shared&&p.id&&<div>Себестоимость: {canEdit&&p.version?<CostInput id={p.id} version={p.version} value={p.cost}/>:p.cost?money(p.cost):'не указана'}</div>}{p.margin!==null&&<p>Маржа: {number(p.margin)} %</p>}</MobileRecordCard>)}</MobileRecordList>:<div className="fat-unit"><DataTable data={rows} columns={unitColumns(canEdit)} label="Экономика по товарам" stickyColumn="name" rowId={p=>p.id??p.name+p.code} rowClassName={p=>p.shared?'fat-shared':undefined}/></div>}<MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/></>
  :<EmptyState title={q?'Товары не найдены':missing?'Товаров без себестоимости нет':'Операций за период нет'} description={q?'Измените запрос или снимите фильтр.':missing?'Проверьте все товары в выбранном периоде.':'За выбранный период площадки не прислали операций.'} action={q||missing?<Button variant="secondary" onClick={()=>{setQ('');setMissing(false)}}>Сбросить фильтры</Button>:undefined}/>}
 </section>
 </div>;}
// The API keeps six decimals (390.000000); people type and read 390.
const plainCost=(value:string|null)=>value?.includes('.')?value.replace(/\.?0+$/,''):value??'';
/** Cost per unit edited in place. A newer value from the server replaces the field unless it is being edited; a version conflict (409) reloads the row and says so instead of keeping the rejected number. */
export function CostInput({id,version,value}:{id:string;version:number;value:string|null}){const client=useQueryClient();const [draft,setDraft]=useState(plainCost(value)),[shown,setShown]=useState(value),[editing,setEditing]=useState(false);
 if(value!==shown&&!editing){setShown(value);setDraft(plainCost(value));}
 const refresh=()=>{for(const key of ['finance-overview','sales-prices','products'])void client.invalidateQueries({queryKey:[key]});};
 const save=useMutation({mutationFn:(cost:string)=>api('/v2/products/'+id+'/cost','PATCH',{version,cost}),onSuccess:refresh,onError:error=>{if((error as {status?:number}).status===409){setDraft(plainCost(value));refresh();}}});
 const conflict=(save.error as {status?:number}|null)?.status===409;
 const commit=()=>{setEditing(false);const cost=draft.replace(',','.').trim();if(!cost||Number(cost)===Number(value)||Number(cost)<=0)return;save.mutate(cost);};
 return <span className="fat-cost"><input aria-label="Себестоимость за штуку" inputMode="decimal" placeholder="указать" value={draft} disabled={save.isPending} onFocus={()=>setEditing(true)} onChange={e=>setDraft(e.target.value)} onBlur={commit} onKeyDown={e=>{if(e.key==='Enter')(e.target as HTMLInputElement).blur();}}/>{save.error&&<small className="fat-negative" role="alert">{conflict?'Себестоимость уже изменили — показано новое значение':save.error.message}</small>}{save.isSuccess&&!save.isPending&&<small className="fat-saved">сохранено</small>}</span>;}
