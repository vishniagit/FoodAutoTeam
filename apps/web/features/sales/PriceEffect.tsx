'use client';
import {textMatches} from '../../lib/textSearch';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,ComposedChart,Bar,Line,XAxis,YAxis,Tooltip,CartesianGrid,Legend} from 'recharts';
import {api} from '../../lib/api';
import {ListToolbar} from '../../ui/ListToolbar';
import {MobileListMore,useMobileRows} from '../../ui/MobileList';
import styles from './Trends.module.css';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,Select,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download,decimal} from '../../lib/csv';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
export type Verdict='better'|'same'|'worse'|'early';
export type Move={conclusion?:{demand:'up'|'down'|'flat'|'unknown';revenue:'up'|'down'|'flat'|'unknown';confidence:'observed'|'preliminary'|'insufficient';title:string;text:string};id:string;code:string;name:string;photo_url:string|null;provider:string;channel:string;week:string;week_end:string;price_before:string;price_after:string;price_change:number;buyer_before?:string|null;buyer_after?:string|null;buyer_change?:number|null;
 units_before:string|null;units_after:string|null;units_change:number|null;revenue_before:string|null;revenue_after:string|null;revenue_change:number|null;market_change:number|null;versus_market:number|null;verdict:Verdict};
type Week={start:string;end:string;units:number;seller:string|null;buyer:string|null};
export type Effect={since:string;until:string;weeks:number;step:number;min_units:number;items:Move[];counts:Record<Verdict,number>;series?:{provider:string;channel:string;weeks:Week[]}[]};
export const VERDICT:Record<Verdict,{name:string;tone:string}>={better:{name:'Выручка лучше площадки',tone:'success'},same:{name:'Как площадка',tone:'neutral'},worse:{name:'Выручка хуже площадки',tone:'error'},early:{name:'Рано судить',tone:'warning'}};
const day=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** A signed percent in Russian: 5.8 → «+5,8 %», −12 → «−12 %»; a dash when unknown. */
export function signed(v:number|null){if(v===null)return '—';return (v>0?'+':v<0?'−':'')+String(Math.abs(v)).replace('.',',')+' %';}
/** What happened, in one sentence: «Цену подняли на 6,7 %: продажи −48,5 %, выручка −44,9 % при −21,7 % у площадки». */
export function story(m:Move){const up=m.price_change>0;const head=`Цену ${up?'подняли':'снизили'} на ${signed(Math.abs(m.price_change)).replace('+','')}`;
 if(m.verdict==='early'||m.units_change===null)return head+': прошла только неделя после изменения, судить рано.';
 return `${head}: продажи ${signed(m.units_change)}, выручка ${signed(m.revenue_change)}${m.market_change!==null?` при ${signed(m.market_change)} у площадки`:''}.${unseen(m)?' Покупатель изменения почти не заметил: цена для него сдвинулась на '+signed(m.buyer_change??0)+'.':''}`;}
/** The buyer barely saw the change (under 2 % against the seller's 5 % and more): a marketplace discount absorbed it. */
export function unseen(m:Pick<Move,'price_change'|'buyer_change'>){return m.buyer_change!==null&&m.buyer_change!==undefined&&Math.abs(m.buyer_change)<2;}
/** The list as CSV rows. */
export function effectRows(items:Move[]){return [['Артикул','Товар','Площадка','Неделя изменения','Цена до, ₽','Цена после, ₽','Изменение цены, %','Цена для покупателя до, ₽','Цена для покупателя после, ₽','Продажи в неделю до, шт.','Продажи в неделю после, шт.','Изменение продаж, %','Выручка в неделю до, ₽','Выручка в неделю после, ₽','Изменение выручки, %','Площадка за те же недели, %','Итог','Вывод о спросе и выручке','Пояснение'],
 ...items.map(m=>[m.code,m.name,m.channel,m.week,m.price_before,m.price_after,decimal(m.price_change),m.buyer_before??'',m.buyer_after??'',m.units_before?decimal(m.units_before):'',m.units_after?decimal(m.units_after):'',m.units_change===null?'':decimal(m.units_change),m.revenue_before??'',m.revenue_after??'',m.revenue_change===null?'':decimal(m.revenue_change),m.market_change===null?'':decimal(m.market_change),VERDICT[m.verdict].name,m.conclusion?.title??'',m.conclusion?.text??story(m)])];}
/** Which changes a filter keeps: direction of the price and the verdict. */
export function choose(items:Move[],direction:string,verdict:string,search=''){return items.filter(m=>(!direction||(direction==='up'?m.price_change>0:m.price_change<0))&&(!verdict||m.verdict===verdict)&&textMatches(search,m.name,m.code));}
/** Price changes and what sales did after them, against the marketplace over the same weeks. */
export function PriceEffect(){const user=useSession(),path=usePathname();const [direction,setDirection]=useState(''),[verdict,setVerdict]=useState(''),[search,setSearch]=useState('');
 const query=useQuery({queryKey:['price-effect','',user.tenant_id,user.id,user.roles,user.permissions],queryFn:()=>api<Effect>('/v2/sales/price-effect')});
 const filtered=choose(query.data?.items??[],direction,verdict,search),mobileRows=useMobileRows(filtered,direction+'|'+verdict+'|'+search);
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Цена и продажи" description="Как изменились продажи в штуках и выручка после изменения цены · только активные товары"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Изменений цены не найдено" description={`За ${d.weeks} недель цена продавца ни у одного товара с заметными продажами не менялась на ${d.step} % и больше.`}/></>;
 const shown=filtered,up=d.items.filter(m=>m.price_change>0),down=d.items.filter(m=>m.price_change<0);
 const share=(list:Move[])=>{const done=list.filter(m=>m.verdict!=='early');return done.length?`лучше площадки — ${done.filter(m=>m.verdict==='better').length} из ${done.length}`:'судить рано';};
 return <>{header}<Tabs active={path} items={tabs}/>
  <KpiRow items={[
   {label:'Изменений цены',help:{id:'sales-price-effect.2dddcd41',context:{value:d.items.length,unit:'number'}} as const,value:number(d.items.length),note:`за ${d.weeks} недель · с ${day(d.since)}`},
   {label:'Подняли цену',help:{id:'sales-price-effect.72f78db0',context:{value:up.length,unit:'number'}} as const,value:number(up.length),note:share(up)},
   {label:'Снизили цену',help:{id:'sales-price-effect.c5f835b8',context:{value:down.length,unit:'number'}} as const,value:number(down.length),note:share(down)},
   {label:'Выручка хуже площадки',help:{id:'sales-price-effect.017fb42a',context:{value:d.counts.worse,unit:'number'}} as const,value:number(d.counts.worse),note:'на 5 % и больше'},
  ]} help={{id:'sales-price-effect.block',context:responseHelpContext(d)}}/>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-price-effect.a211f43d'}}>Как читать</HelpHeading><p className="fat-muted">Изменение — цена продавца сдвинулась на {d.step} % и больше и продержалась неделю. Сравниваются две недели до и две недели после; неделя, когда цена менялась, не учитывается. Загруженные продажи вашего магазина на площадке за те же недели тоже растут или падают, поэтому сравнительный итог по выручке: лучше, хуже (на 5 % и больше) или так же. Акции, реклама и отсутствие товара на складе тоже влияют на продажи: продажи в штуках показывают наблюдаемый спрос, но сами по себе не доказывают влияние цены. В выводе отдельно отмечены изменения продаж и выручки, короткие и неполные периоды. Сдвиг меньше 5 % считается небольшим.</p></section>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-price-effect.b928b03b'}}>Изменения цены</HelpHeading></div><div className="fat-pad"><ListToolbar label="Найти товар" placeholder="Название или артикул" search={search} onSearch={setSearch} view={direction} onView={setDirection} viewLabel="Цена" views={[["","Все",d.items.length],["up","Подняли",up.length],["down","Снизили",down.length]]} shown={shown.length} total={d.items.length} initialView="" extraActive={!!verdict} reset={()=>{setSearch('');setDirection('');setVerdict('')}}><Select label="Итог" value={verdict} onChange={e=>setVerdict(e.target.value)}><option value="">Любой итог</option>{(['better','same','worse','early'] as const).map(v=><option key={v} value={v}>{VERDICT[v].name} · {d.counts[v]}</option>)}</Select><Button variant="secondary" onClick={()=>download(`price-effect-${d.since}-${d.until}.csv`,effectRows(shown))}>Скачать CSV</Button></ListToolbar></div>
   {shown.length?<div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Изменения цены"><table className={'fat-table fat-sales '+styles.priceTable}><thead><tr><th>Товар<ContextHelp help={{id:'sales-price-effect.638867d5'}}/></th><th>Неделя<ContextHelp help={{id:'sales-price-effect.9207563d'}}/></th><th className="fat-num">Цена<ContextHelp help={{id:'sales-price-effect.367e2792'}}/></th><th className="fat-num">Продажи в неделю<ContextHelp help={{id:'sales-price-effect.8c12c8ed'}}/></th><th className="fat-num">Выручка в неделю<ContextHelp help={{id:'sales-price-effect.bc09d62e'}}/></th><th className="fat-num">Площадка<ContextHelp help={{id:'sales-price-effect.bf4f87eb'}}/></th><th>Итог и вывод<ContextHelp help={{id:'sales-price-effect.7590ada3'}}/></th></tr></thead>
   <tbody>{mobileRows.rows.map(m=><tr key={m.id+m.provider+m.week}><td><div className="fat-product-cell">{m.photo_url?<Image src={m.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+m.id+'/sales'}>{m.name}</Link><small>{m.code} · {m.channel}</small></div></div></td>
    <td data-label="Неделя">{day(m.week)} – {day(m.week_end)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.9207563d'}}/></span></td>
    <td className="fat-num" data-label="Цена">{money(m.price_before)} → {money(m.price_after)}<br/><small className={m.price_change>0?'fat-delta fat-up':'fat-delta fat-down'}>{signed(m.price_change)}</small>{m.buyer_before&&m.buyer_after&&<><br/><small className="fat-muted">для покупателя {money(m.buyer_before)} → {money(m.buyer_after)}{unseen(m)?' · почти без изменений':''}</small></>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.367e2792'}}/></span></td>
    <td className="fat-num" data-label="Продажи в неделю">{m.units_before?decimal(m.units_before):'—'} → {m.units_after?decimal(m.units_after):'…'}<br/><small className="fat-delta">{signed(m.units_change)}</small><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.8c12c8ed'}}/></span></td>
    <td className="fat-num" data-label="Выручка в неделю">{m.revenue_before?money(m.revenue_before):'—'} → {m.revenue_after?money(m.revenue_after):'…'}<br/><small>{signed(m.revenue_change)}</small><span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.bc09d62e'}}/></span></td>
    <td className="fat-num" data-label="Площадка">{signed(m.market_change)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.bf4f87eb'}}/></span></td>
    <td data-label="Итог и вывод" className={styles.conclusion}>{m.conclusion&&<><strong>{m.conclusion.title}</strong>{m.conclusion.confidence!=='observed'&&<small>{m.conclusion.confidence==='insufficient'?'Недостаточно наблюдений':'Предварительный вывод'}</small>}<p>{m.conclusion.text}</p></>}<Badge tone={VERDICT[m.verdict].tone}>{VERDICT[m.verdict].name}</Badge>{m.versus_market!==null&&<small className="fat-muted"> {signed(m.versus_market)}</small>}{m.verdict==='worse'&&m.price_change>0&&!unseen(m)&&<><br/><Link className="fat-link" href={'/sales/prices/preview?sku='+encodeURIComponent(m.id)}>Проверить цену</Link></>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.7590ada3'}}/></span></td></tr>)}</tbody></table></div>
   :<EmptyState title="Изменения цены не найдены" description="Снимите фильтры или измените поиск товара." action={<Button variant="secondary" onClick={()=>{setSearch('');setDirection('');setVerdict('')}}>Сбросить фильтры</Button>}/>}<MobileListMore remaining={mobileRows.remaining} onMore={mobileRows.more}/></section>
  <p className="fat-muted fat-footnote">По продажам WB и Ozon с {day(d.since)} по {day(d.until)}: цена продавца — та, что поставили вы (на WB — после вашей скидки), её средняя за неделю по проданным штукам. Товары, которые продавались меньше {d.min_units} шт. в неделю до изменения, не показаны: на нескольких штуках проценты ничего не говорят. Сравнение с площадкой — все загруженные продажи вашего магазина на ней за те же недели, включая исторические товары. Цена для покупателя — сколько он заплатил после скидки площадки: если она почти не изменилась, покупатель изменения не заметил, поэтому связывать динамику продаж с вашей ценой нельзя без дополнительных данных. Правило S17 ставит менеджеру задачу, если подорожание, которое увидели покупатели, обернулось выручкой хуже площадки (по умолчанию на 15 %; порог — в «Автоматизации»).</p>
 </>;}
/** The product's price and sales by week on each marketplace, with its price changes. */
export function ProductPrice({id}:{id:string}){const user=useSession();const can=user.permissions.includes('sales.read');
 const query=useQuery({queryKey:['price-effect',id],queryFn:()=>api<Effect>('/v2/sales/price-effect?sku='+encodeURIComponent(id)),enabled:can});
 if(!can)return null;
 if(query.isPending)return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-price-effect.3f290e3d'}}>Цена и продажи по неделям</HelpHeading><Skeleton/></section>;
 const d=query.data;
 const series=(d?.series??[]).filter(s=>s.weeks.some(w=>w.units));
 if(!d||!series.length)return null;
 return <section className="fat-panel"><HelpHeading as="h2" help={{id:'sales-price-effect.3f290e3d'}}>Цена и продажи по неделям</HelpHeading>
  {series.map(s=><div key={s.provider}><h3>{s.channel}</h3><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={s.weeks.map(w=>({week:day(w.start),units:w.units,price:w.seller?Number(w.seller):null}))} margin={{left:0,right:8,top:8,bottom:0}}>
   <CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="week" tickLine={false} axisLine={false} fontSize={11}/><YAxis yAxisId="units" tickLine={false} axisLine={false} fontSize={11} width={36}/><YAxis yAxisId="price" orientation="right" tickLine={false} axisLine={false} fontSize={11} width={48} domain={['auto','auto']}/>
   <Tooltip/><Legend formatter={(v:string)=><span style={{color:'var(--chart-ink)'}}>{v}</span>}/><Bar yAxisId="units" dataKey="units" name="Продано, шт." fill="var(--chart-1-soft)" radius={[3,3,0,0]}/><Line yAxisId="price" dataKey="price" name="Цена продавца, ₽" stroke="var(--chart-1)" strokeWidth={2} dot={false} connectNulls/></ComposedChart></ResponsiveContainer></div>
   <details><summary>Данные по неделям</summary><div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label={'Цена и продажи по неделям · '+s.channel}><table className="fat-table"><thead><tr><th>Неделя<ContextHelp help={{id:'sales-price-effect.9207563d'}}/></th><th className="fat-num">Продано, шт.<ContextHelp help={{id:'sales-price-effect.b3c7955d'}}/></th><th className="fat-num">Цена продавца<ContextHelp help={{id:'sales-price-effect.2afabe3e'}}/></th><th className="fat-num">Цена для покупателя<ContextHelp help={{id:'sales-price-effect.37d07c6a'}}/></th></tr></thead>
    <tbody>{s.weeks.map(w=><tr key={w.start}><td>{day(w.start)} – {day(w.end)}</td><td className="fat-num" data-label="Продано, шт.">{number(w.units)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.b3c7955d'}}/></span></td><td className="fat-num" data-label="Цена продавца">{w.seller?money(w.seller):'—'}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.2afabe3e'}}/></span></td><td className="fat-num" data-label="Цена для покупателя">{w.buyer?money(w.buyer):'—'}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-price-effect.37d07c6a'}}/></span></td></tr>)}</tbody></table></div></details></div>)}
  {d.items.length>0?<ul className="fat-list fat-compact">{d.items.map(m=><li key={m.provider+m.week}><span>{m.channel} · {day(m.week)}: <Badge tone={VERDICT[m.verdict].tone}>{VERDICT[m.verdict].name}</Badge></span><small>{story(m)}{m.conclusion&&<> {m.conclusion.title}. {m.conclusion.text}</>}</small></li>)}</ul>
   :<p className="fat-muted">Заметных изменений цены (на {d.step} % и больше) за {d.weeks} недель не было.</p>}
  <p className="fat-muted"><Link className="fat-link" href="/sales/price-effect">Все изменения цены</Link></p></section>;}
