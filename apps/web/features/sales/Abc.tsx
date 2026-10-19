'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {change,Delta} from './Sales';
import {download,decimal} from '../../lib/csv';
import {story,unseen,type Effect,type Move} from './PriceEffect';
export type Grade='A'|'B'|'C';
export type Demand='X'|'Y'|'Z';
export type Stock={provider:string;out:boolean;days:number|null};
export type Item={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;grade:Grade;share:string;cumulative:string;revenue:string;previous_revenue:string;units:number;channels:Record<string,string>;previous_grade:Grade|null;stock:Stock[];xyz:Demand|null;variation:number|null};
type Group={grade:Grade;name:string;products:number;revenue:string;units:number;share:string};
type Report={days:number;since:string;until:string;complete:boolean;total:string;stock_known:boolean;groups:Group[];weeks:number;matrix:Record<string,number>;items:Item[];gone:{id:string|null;code:string;name:string;grade:Grade;revenue:string}[]};
const PERIODS=[30,90,180];
const SHOPS:Record<string,string>={wb:'WB',ozon:'Ozon'};
export const GRADE_TONE:Record<Grade,string>={A:'success',B:'ozon',C:'neutral'};
/** How the class changed against the previous period, in words; null when it did not. */
export function moved(i:Pick<Item,'grade'|'previous_grade'>){if(!i.previous_grade)return 'новый в продажах';if(i.previous_grade===i.grade)return null;return (i.previous_grade<i.grade?'опустился из ':'поднялся из ')+i.previous_grade;}
/** Stock warnings in words: «нет на складах WB», «Ozon: на 6 дн.». */
export function stockNote(stock:Stock[]){return stock.map(s=>s.out?'нет на складах '+(SHOPS[s.provider]??s.provider):(SHOPS[s.provider]??s.provider)+(s.days?': на '+s.days+' дн.':': меньше чем на день')).join(' · ');}
export const DEMAND:Record<Demand,string>={X:'ровный',Y:'колеблется',Z:'нерегулярный'};
/** What to do with a cell of the ABC×XYZ matrix, in words. */
export const ADVICE:[string,string][]=[['AX, BX','Держать запас без перебоев и заказывать регулярно — спрос предсказуем.'],['AY, AZ, BY','Нужен страховой запас: товар важный, а спрос скачет.'],['CX, CY','Заказывать понемногу и под спрос.'],['BZ, CZ','Проверить, нужен ли товар в ассортименте, или возить под заказ.']];
/** The table as CSV rows. */
export function rows(items:Item[]){return [['Артикул','Товар','Группа','Спрос','Колебания, %','Выручка, ₽','Доля, %','Накопленная доля, %','Выручка в прошлом периоде, ₽','Продано, шт.','Площадки','Запас'],
 ...items.map(i=>[i.code,i.name,i.grade,i.xyz??'',i.variation===null?'':String(i.variation),decimal(i.revenue),decimal(i.share),decimal(i.cumulative),decimal(i.previous_revenue),String(i.units),Object.keys(i.channels).map(c=>SHOPS[c]??c).join(', '),stockNote(i.stock)])];}
/** Leaders whose price rise, seen by buyers, left their revenue behind the marketplace: the latest such change per product. */
export function hurt(items:Item[],moves:Move[]){const leaders=new Map(items.filter(i=>i.grade==='A'&&i.id).map(i=>[i.id,i]));const out=new Map<string,Move>();
 for(const m of moves)if(leaders.has(m.id)&&m.verdict==='worse'&&m.price_change>0&&!unseen(m)&&!out.has(m.id+m.provider))out.set(m.id+m.provider,m);return [...out.values()];}
/** What needs a look first: leaders running out, leaders that slipped, leaders that stopped selling. */
export function attention(items:Item[]){return {
 short:items.filter(i=>i.grade==='A'&&i.stock.length>0),
 slipped:items.filter(i=>i.previous_grade==='A'&&i.grade!=='A'),
};}
export function Abc({period:asked}:{period?:string}){const user=useSession(),path=usePathname(),router=useRouter();const [grade,setGrade]=useState<Grade|''>(''),[demand,setDemand]=useState<Demand|''>('');
 const days=PERIODS.includes(Number(asked))?Number(asked):90;
 const query=useQuery({queryKey:['sales-abc',days],queryFn:()=>api<Report>('/v2/sales/abc?days='+days)});
 const prices=useQuery({queryKey:['price-effect',''],queryFn:()=>api<Effect>('/v2/sales/price-effect'),enabled:user.permissions.includes('sales.read')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="ABC-анализ" description="Какие товары приносят основную выручку, а какие почти не влияют на неё"/>;
 const chips=<div className="fat-chips" role="group" aria-label="Период">{PERIODS.map(p=><button key={p} className="fat-control" aria-pressed={p===days} onClick={()=>router.replace(path+'?days='+p)}>{p} дней</button>)}</div>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/>{chips}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/>{chips}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/>{chips}<EmptyState title="Продаж за период нет" description="Площадки не прислали продаж за выбранные дни. Проверьте подключения." href="/settings/integrations" label="Подключения"/></>;
 const look=attention(d.items),pricy=hurt(d.items,prices.data?.items??[]),shown=d.items.filter(i=>(!grade||i.grade===grade)&&(!demand||i.xyz===demand)),tone={A:'#469a88',B:'#5b7fd6',C:'#b8b2c4'};
 return <>{header}<Tabs active={path} items={tabs}/>{chips}
  {!d.complete&&<p className="fat-notice">За часть дней площадки ещё не прислали продажи — классы могут сдвинуться после загрузки.</p>}
  <div className="fat-kpis">{d.groups.map(g=><article key={g.grade} className="fat-kpi"><span>{g.grade} · {g.name}</span><strong>{number(g.products)} {g.products%10===1&&g.products%100!==11?'товар':g.products%10>=2&&g.products%10<=4&&(g.products%100<12||g.products%100>14)?'товара':'товаров'}</strong><small>{decimal(g.share)} % выручки · {money(g.revenue)}</small></article>)}</div>
  <div className="fat-split" aria-hidden="true">{d.groups.map(g=><span key={g.grade} style={{flexGrow:Number(g.share),background:tone[g.grade]}}/>)}</div>
  <section className="fat-panel"><h2>Выручка и стабильность спроса</h2>
   <p className="fat-muted">Спрос — насколько ровно товар продаётся по неделям за последние {d.weeks} недель: X — ровно (колебания до 25 %), Y — колеблется (до 50 %), Z — нерегулярно. Нажмите на число, чтобы увидеть эти товары.</p>
   <div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Группы и спрос"><table className="fat-table"><thead><tr><th>Группа</th>{(['X','Y','Z'] as const).map(x=><th key={x} className="fat-num">{x} · {DEMAND[x]}</th>)}</tr></thead>
    <tbody>{(['A','B','C'] as const).map(a=><tr key={a}><td><Badge tone={GRADE_TONE[a]}>{a}</Badge></td>{(['X','Y','Z'] as const).map(x=><td key={x} className="fat-num" data-label={x+' · '+DEMAND[x]}>{d.matrix[a+x]?<button type="button" className="fat-link" aria-pressed={grade===a&&demand===x} onClick={()=>{setGrade(a);setDemand(x);}}>{number(d.matrix[a+x])}</button>:<span className="fat-muted">—</span>}</td>)}</tr>)}</tbody></table></div>
   <ul className="fat-list fat-compact">{ADVICE.map(([cells,text])=><li key={cells}><b>{cells}</b><small>{text}</small></li>)}</ul></section>
  {(look.short.length>0||look.slipped.length>0||d.gone.length>0||pricy.length>0)&&<section className="fat-panel"><h2>Что проверить</h2>
   {look.short.length>0&&<><h3>Лидеры с малым запасом</h3><ul className="fat-list fat-compact">{look.short.map(i=><li key={i.code}><Name i={i}/><small>{decimal(i.share)} % выручки · {stockNote(i.stock)}</small></li>)}</ul></>}
   {look.slipped.length>0&&<><h3>Выпали из группы A</h3><ul className="fat-list fat-compact">{look.slipped.map(i=><li key={i.code}><Name i={i}/><small>теперь {i.grade} · {money(i.previous_revenue)} → {money(i.revenue)}</small></li>)}</ul></>}
   {pricy.length>0&&<><h3>Лидеры после подорожания</h3><ul className="fat-list fat-compact">{pricy.map(m=><li key={m.id+m.provider}><Link className="fat-link" href={'/products/'+m.id+'/sales'}>{m.name}</Link><small>{m.channel}: {story(m)}</small></li>)}</ul></>}
   {d.gone.length>0&&<><h3>Перестали продаваться</h3><ul className="fat-list fat-compact">{d.gone.map(g=><li key={g.code}>{g.id?<Link className="fat-link" href={'/products/'+g.id}>{g.name}</Link>:g.name}<small>был {g.grade} · {money(g.revenue)} в прошлом периоде · продаж нет</small></li>)}</ul></>}
  </section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {shown.length}</h2><div className="fat-row"><div className="fat-chips" role="group" aria-label="Группа">{(['','A','B','C'] as const).map(g=><button key={g} className="fat-control" aria-pressed={grade===g} onClick={()=>setGrade(g)}>{g||'Все'}</button>)}</div>
    <div className="fat-chips" role="group" aria-label="Спрос">{(['','X','Y','Z'] as const).map(x=><button key={x} className="fat-control" aria-pressed={demand===x} onClick={()=>setDemand(x)}>{x?x+' · '+DEMAND[x]:'Любой спрос'}</button>)}</div>
    <Button variant="secondary" onClick={()=>download(`abc-${d.since}-${d.until}.csv`,rows(shown))}>Скачать CSV</Button></div></div>
   <div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Товары по группам"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th>Группа</th><th>Спрос</th><th className="fat-num">Выручка</th><th className="fat-num">Доля</th><th className="fat-num">Накопленная доля</th><th className="fat-num">К прошлому периоду</th><th className="fat-num">Продано, шт.</th>{d.stock_known&&<th>Запас</th>}</tr></thead>
   <tbody>{shown.map(i=>{const m=moved(i);return <tr key={i.code+(i.id??'')}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Name i={i}/><small>{i.code}{Object.keys(i.channels).length?' · '+Object.keys(i.channels).map(c=>SHOPS[c]??c).join(', '):''}</small></div></div></td>
    <td data-label="Группа"><Badge tone={GRADE_TONE[i.grade]}>{i.grade}</Badge>{m&&<small className="fat-muted"> {m}</small>}</td>
    <td data-label="Спрос">{i.xyz?<>{i.xyz} · {DEMAND[i.xyz]}<br/><small className="fat-muted">колебания {i.variation} %</small></>:<small className="fat-muted">мало данных</small>}</td>
    <td className="fat-num" data-label="Выручка">{money(i.revenue)}</td><td className="fat-num" data-label="Доля">{decimal(i.share)} %</td><td className="fat-num" data-label="Накопленная доля">{decimal(i.cumulative)} %</td>
    <td className="fat-num" data-label="К прошлому периоду"><Delta value={change(i.revenue,i.previous_revenue)}/></td><td className="fat-num" data-label="Продано, шт.">{number(i.units)}</td>
    {d.stock_known&&<td data-label="Запас">{i.stock.length?<span className={i.grade==='A'?'fat-negative':undefined}>{stockNote(i.stock)}</span>:<span className="fat-muted">—</span>}</td>}</tr>;})}</tbody></table></div></section>
  <p className="fat-muted fat-footnote">Выручка за вычетом возвратов по WB и Ozon с {d.since} по {d.until}. Группа A — товары, которые вместе дают первые 80 % выручки, B — следующие 15 %, C — остальные 5 %. Сравнение — с таким же числом дней до начала периода. Спрос считается по последним полным неделям, а не за весь период: иначе рост продаж выглядел бы как нерегулярный спрос; товар без продаж в первую из этих недель помечен «мало данных». Запас — только предупреждения: товара нет на складах площадки или его хватит меньше чем на 14 дней; продажи со своего склада сюда не входят.</p>
 </>;}
function Name({i}:{i:Pick<Item,'id'|'name'>}){return i.id?<Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link>:<span>{i.name}</span>;}
