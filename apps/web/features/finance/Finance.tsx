'use client';
import {ListCount} from '../../ui/ListToolbar';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {textMatches} from '../../lib/textSearch';
import {useMemo,useState} from 'react';
import {TrendingUp,Receipt,Wallet,Package,ChartNoAxesCombined} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {EntityHeader,Tabs,Button,ErrorState,EmptyState,Skeleton,Badge} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {SearchInput} from '../../ui/SearchInput';
import {PROVIDER_COLORS} from '../sales/Sales';
import opexStyles from './OpexJournal.module.css';
import {opexMoney} from './opex';
import {FinanceAnalytics} from './FinanceAnalytics';
import {FinanceMonthPicker} from './FinanceMonthPicker';
type Line={key:string;label:string;amount:string};
type Provider={provider:string;label:string;name:string;source:string;complete:boolean;revenue:string;payout:string;fees:string;lines:Line[];unknown:{key:string;label:string}[]};
type Row={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;shared?:boolean;units:number;revenue:string;fees:string;payout:string;fees_complete:boolean;providers:string[];cost:string|null;version:number|null;cogs:string|null;profit:string|null;margin:string|null};
type Gap={key:string;title:string;description:string;href?:string;count?:number};
export type FinanceOverview={since:string;until:string;providers:Provider[];total:{revenue:string;fees:string;payout:string;cogs:string;cost_coverage:string|null;profit:string|null;profit_known:string;complete:boolean;opex?:string|null;opex_count?:number;profit_after_opex?:string|null;financial_expenses?:string;profit_after_financing?:string|null;bank_ads?:string;marketplace_ads?:string;ads_source?:string;accrual_compatible_window?:boolean;opex_accrual_since?:string;opex_accrual_until?:string};groups:{key:string;label:string}[];products:Row[];gaps:Gap[]};
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const share=(part:string|number,whole:string|number)=>Number(whole)?number(Math.round(Math.abs(Number(part))*1000/Math.abs(Number(whole)))/10)+' %':'—';
export function Finance(){const user=useSession(),path=usePathname(),period=usePeriod();const [q,setQ]=useState(''),[missing,setMissing]=useState(false);
 const canEdit=user.permissions.includes('catalog.write')||user.roles.includes('finance');
 const query=useQuery({queryKey:['finance-overview',period],queryFn:()=>api<FinanceOverview>('/v2/finance/overview?'+period.slice(1))});
 const tabs=routes.filter(i=>(i.href==='/finance'||i.href.startsWith('/finance/'))&&allowed(i,user.permissions)).map(i=>i.href==='/finance'?{...i,label:'Прибыль'}:i);
 const data=query.data;
 const rows=useMemo(()=>{if(!data)return [];return data.products.filter(p=>(!missing||(!p.cost&&!p.shared&&p.id))&&textMatches(q,p.name,p.code));},[data,q,missing]);
 const mobileRows=useMobileRows(rows,[q,missing,period].join('|'));
 const header=<EntityHeader title="Финансы" description={data?`Сколько заработали на площадках · ${day(data.since)} — ${day(data.until)}`:'Сколько заработали на площадках'} action={<div className="fat-row"><PeriodPicker/><FinanceMonthPicker/></div>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const t=data.total;const keys=data.groups.filter(g=>data.providers.some(p=>p.lines.some(l=>l.key===g.key)||p.unknown.some(u=>u.key===g.key)));
 const missingCost=data.products.filter(p=>p.id&&!p.shared&&!p.cost&&Number(p.revenue)>0).length;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles label="Расчёт прибыли" items={[
  {label:'Выручка по начислениям',value:money(t.revenue),icon:TrendingUp,tone:'blue',note:'Финансовые операции площадок; даты начисления'},
  {label:'Удержания площадок',value:money(t.fees),icon:Receipt,tone:'rose',note:share(t.fees,t.revenue)+' от выручки'},
  {label:'К выплате',value:money(t.payout),icon:Wallet,tone:'violet',note:'Поступит от площадок'},
  {label:'Себестоимость',value:Number(t.cogs)?money(-Number(t.cogs)):'—',icon:Package,tone:'slate',note:t.cost_coverage!==null?`Указана для ${t.cost_coverage} % выручки`:'Нет продаж'},
  {label:'Валовая прибыль',value:t.profit!==null?money(t.profit):'не посчитана',icon:ChartNoAxesCombined,tone:t.profit===null?'amber':Number(t.profit)<0?'rose':'mint',note:t.profit!==null?(Number(t.revenue)?`Маржа ${number(Number(t.profit)*100/Number(t.revenue))} %${t.complete?'':' · предварительно'}`:''):missingCost?`Нужна себестоимость ${missingCost} товаров`:'Не хватает данных'},
 ]}/>
 <section className="fat-panel" aria-label="Общие расходы и прибыль"><dl className={opexStyles.totals}><div><dt><Link className="fat-link" href={'/finance/expenses'+(period?'?'+new URLSearchParams({from:data.since,to:data.until}):'')}>{t.accrual_compatible_window===false?'Расходы за месяцы периода':'Операционные расходы'}</Link></dt><dd>{t.opex==null?'Операционные расходы не внесены':opexMoney(t.opex)}</dd></div><div><dt><Link className="fat-link" href={'/finance/expenses'+(period?'?'+new URLSearchParams({from:data.since,to:data.until}):'')}>Прибыль после расходов</Link></dt><dd>{t.profit_after_opex==null?'—':opexMoney(t.profit_after_opex)}</dd></div></dl>{t.opex!=null&&t.profit==null&&<p className="fat-muted">Для прибыли после расходов сначала укажите себестоимость товаров.</p>}{t.accrual_compatible_window===false&&<p className="fat-muted">Расходы начислены за календарные месяцы. Для сопоставимой прибыли выберите полный месяц выше.</p>}<details><summary>Состав расходов и реклама</summary><p>Оплата производства, переводы и тело кредитов участвуют в движении денег. В операционные расходы они не входят.</p>{t.financial_expenses!=null&&<p>Финансовые расходы: {opexMoney(t.financial_expenses)}. После них: {t.profit_after_financing==null?'—':opexMoney(t.profit_after_financing)}.</p>}<p>Реклама в выписке: {opexMoney(t.bank_ads??'0.00')}. В удержаниях площадок: {opexMoney(t.marketplace_ads??'0.00')}.</p>{t.ads_source==='unresolved'&&<p>Источник рекламы ещё не выбран владельцем. Банковская реклама показана отдельно и пока исключена из прибыли; результат предварительный.</p>}</details></section>
 <FinanceAnalytics data={data}/>

 {data.gaps.length>0&&<section className="fat-panel fat-todo"><h2>Чтобы прибыль была точной</h2><ol>{data.gaps.map(g=><li key={g.key}><div><strong>{g.title}</strong><small>{g.description}</small></div>{g.key==='cost'?(canEdit?<button className="fat-button fat-button-secondary" onClick={()=>{setMissing(true);document.getElementById('fat-unit')?.scrollIntoView({behavior:'smooth'});}}>Заполнить</button>:<small>Заполняет финансист</small>):g.href?<Link className="fat-button fat-button-secondary" href={g.href}>Открыть</Link>:null}</li>)}</ol></section>}
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Удержания по статьям</h2></div><div tabIndex={0} className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true"><table className="fat-table fat-pnl"><thead><tr><th>Статья</th>{data.providers.map(p=><th key={p.provider} className="fat-num"><i className="fat-dot" style={{background:PROVIDER_COLORS[p.provider]}}/>{p.name}</th>)}<th className="fat-num">Всего</th><th className="fat-num">% выручки</th></tr></thead><tbody>
  <tr className="fat-strong"><td>Выручка по начислениям после возвратов</td>{data.providers.map(p=><td key={p.provider} className="fat-num" data-label={p.name}>{money(p.revenue)}</td>)}<td className="fat-num" data-label="Всего">{money(t.revenue)}</td><td className="fat-num" data-label="% выручки">100 %</td></tr>
  {keys.map(g=>{const values=data.providers.map(p=>p.lines.find(l=>l.key===g.key));const sum=values.reduce((s,l)=>s+Number(l?.amount??0),0);return <tr key={g.key}><td>{g.label}</td>{data.providers.map((p,i)=><td key={p.provider} className="fat-num" data-label={p.name}>{values[i]?money(values[i]!.amount):p.unknown.some(u=>u.key===g.key)?<Badge tone="warning">нет данных</Badge>:<span className="fat-muted">—</span>}</td>)}<td className="fat-num" data-label="Всего">{money(sum)}</td><td className="fat-num" data-label="% выручки"><span className="fat-bar"><i style={{width:Math.min(100,Math.abs(sum)*100/Math.max(1,Number(t.revenue)))+'%'}}/></span>{share(sum,t.revenue)}</td></tr>;})}
  <tr className="fat-strong"><td>К выплате</td>{data.providers.map(p=><td key={p.provider} className="fat-num" data-label={p.name}>{money(p.payout)}</td>)}<td className="fat-num" data-label="Всего">{money(t.payout)}</td><td className="fat-num" data-label="% выручки">{share(t.payout,t.revenue)}</td></tr>
 </tbody></table></div><p className="fat-muted fat-footnote">Источники: {data.providers.map(p=>`${p.name} — ${p.source}${p.complete?'':' (период загружен не полностью)'}`).join('; ')}.</p></section>
 <section className="fat-panel fat-flush" id="fat-unit"><div className="fat-panel-head"><h2>Прибыль по товарам</h2><div className="fat-row"><SearchInput label="Поиск товара" placeholder="Название или артикул" value={q} onValueChange={setQ}/><div className="fat-segmented" role="group" aria-label="Фильтр"><button className="fat-control" aria-pressed={!missing} onClick={()=>setMissing(false)}>Все</button><button className="fat-control" aria-pressed={missing} onClick={()=>setMissing(true)}>Без себестоимости · {missingCost}</button></div></div></div>
  <ListCount shown={mobileRows.shown} total={data.products.length}/>
  {rows.length?<>{mobileRows.mobile?<MobileRecordList>{mobileRows.rows.map(p=><MobileRecordCard key={p.id??p.name+p.code} title={p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:p.name} identity={p.shared?'Общие расходы площадок':p.code} metrics={[{label:'Продано',value:p.shared?'—':number(p.units)+' шт.'},{label:'Выручка',value:p.shared?'—':money(p.revenue)},{label:'Прибыль',value:p.profit===null?'Нужна стоимость':money(p.profit)}]}><p>Удержания: {money(p.fees)}{!p.fees_complete&&' · без логистики WB'}</p><p>К выплате: {money(p.payout)}</p>{!p.shared&&p.id&&<div>Себестоимость: {canEdit&&p.version?<CostInput id={p.id} version={p.version} value={p.cost}/>:p.cost?money(p.cost):'не указана'}</div>}{p.margin!==null&&<p>Маржа: {number(p.margin)} %</p>}</MobileRecordCard>)}</MobileRecordList>:<div tabIndex={0} className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true"><table className="fat-table fat-unit"><thead><tr><th>Товар</th><th className="fat-num">Продано</th><th className="fat-num">Выручка</th><th className="fat-num">Удержания</th><th className="fat-num">К выплате</th><th className="fat-num">Себестоимость, ₽/шт.</th><th className="fat-num">Прибыль</th><th className="fat-num">Маржа</th></tr></thead>
  <tbody>{rows.map(p=><tr key={p.id??p.name+p.code} className={p.shared?'fat-shared':''}><td><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{p.id?<Link className="fat-link" href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.shared?'Подписки, реклама и услуги без привязки к товару':<>{p.code}{p.providers.map(x=><Badge key={x} tone={x}>{x==='wb'?'WB':'Ozon'}</Badge>)}</>}</small></div></div></td>
   <td className="fat-num" data-label="Продано">{p.shared?'':number(p.units)+' шт.'}</td><td className="fat-num" data-label="Выручка">{p.shared?'':money(p.revenue)}</td><td className="fat-num" data-label="Удержания">{money(p.fees)}{!p.fees_complete&&<small className="fat-nowrap" title="Логистика и хранение WB не загружены">без логистики WB</small>}</td><td className="fat-num" data-label="К выплате">{money(p.payout)}</td>
   <td className="fat-num" data-label="Себестоимость">{p.shared||!p.id?'':canEdit&&p.version?<CostInput id={p.id} version={p.version} value={p.cost}/>:p.cost?money(p.cost):<span className="fat-muted">не указана</span>}</td>
   <td className="fat-num" data-label="Прибыль">{p.profit!==null?<strong className={Number(p.profit)<0?'fat-negative':''}>{money(p.profit)}</strong>:<span className="fat-muted">—</span>}</td><td className="fat-num" data-label="Маржа">{p.margin!==null?<Badge tone={Number(p.margin)<10?'error':Number(p.margin)<25?'warning':'success'}>{number(p.margin)} %</Badge>:''}</td></tr>)}</tbody></table></div>}<MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/></>
  :<EmptyState title={q?'Товары не найдены':missing?'Товаров без себестоимости нет':'Операций за период нет'} description={q?'Измените запрос или снимите фильтр.':missing?'Проверьте все товары в выбранном периоде.':'За выбранный период площадки не прислали операций.'} action={q||missing?<Button variant="secondary" onClick={()=>{setQ('');setMissing(false)}}>Сбросить фильтры</Button>:undefined}/>}
 </section>
 <p className="fat-muted fat-footnote">Валовая прибыль = к выплате − себестоимость. Прибыль после расходов учитывает общие расходы по месяцу начисления, включая внесённые налоги. Проценты по кредитам показаны отдельно. Неразнесённые операции требуют проверки. Журнал: <Link className="fat-link" href="/finance/expenses">Расходы</Link>.</p>
 </div>;}
export function CostInput({id,version,value}:{id:string;version:number;value:string|null}){const client=useQueryClient();const [draft,setDraft]=useState(value??'');
 const save=useMutation({mutationFn:(cost:string)=>api('/v2/products/'+id+'/cost','PATCH',{version,cost}),onSuccess:()=>{void client.invalidateQueries({queryKey:['finance-overview']});void client.invalidateQueries({queryKey:['sales-prices']});void client.invalidateQueries({queryKey:['products']});}});
 const commit=()=>{const cost=draft.replace(',','.').trim();if(!cost||cost===value||Number(cost)<=0)return;save.mutate(cost);};
 return <span className="fat-cost"><input aria-label="Себестоимость за штуку" inputMode="decimal" placeholder="указать" value={draft} disabled={save.isPending} onChange={e=>setDraft(e.target.value)} onBlur={commit} onKeyDown={e=>{if(e.key==='Enter')(e.target as HTMLInputElement).blur();}}/>{save.error&&<small className="fat-negative" role="alert">{save.error.message}</small>}{save.isSuccess&&!save.isPending&&<small className="fat-saved">сохранено</small>}</span>;}
