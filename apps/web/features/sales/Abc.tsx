'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {change,Delta} from './Sales';
export type Grade='A'|'B'|'C';
export type Stock={provider:string;out:boolean;days:number|null};
export type Item={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;grade:Grade;share:string;cumulative:string;revenue:string;previous_revenue:string;units:number;channels:Record<string,string>;previous_grade:Grade|null;stock:Stock[]};
type Group={grade:Grade;name:string;products:number;revenue:string;units:number;share:string};
type Report={days:number;since:string;until:string;complete:boolean;total:string;stock_known:boolean;groups:Group[];items:Item[];gone:{id:string|null;code:string;name:string;grade:Grade;revenue:string}[]};
const PERIODS=[30,90,180];
const SHOPS:Record<string,string>={wb:'WB',ozon:'Ozon'};
export const GRADE_TONE:Record<Grade,'success'|'info'|'neutral'>={A:'success',B:'info',C:'neutral'};
/** How the class changed against the previous period, in words; null when it did not. */
export function moved(i:Pick<Item,'grade'|'previous_grade'>){if(!i.previous_grade)return 'новый в продажах';if(i.previous_grade===i.grade)return null;return (i.previous_grade<i.grade?'опустился из ':'поднялся из ')+i.previous_grade;}
/** Stock warnings in words: «нет на складах WB», «Ozon: на 6 дн.». */
export function stockNote(stock:Stock[]){return stock.map(s=>s.out?'нет на складах '+(SHOPS[s.provider]??s.provider):(SHOPS[s.provider]??s.provider)+(s.days?': на '+s.days+' дн.':': меньше чем на день')).join(' · ');}
/** What needs a look first: leaders running out, leaders that slipped, leaders that stopped selling. */
export function attention(items:Item[]){return {
 short:items.filter(i=>i.grade==='A'&&i.stock.length>0),
 slipped:items.filter(i=>i.previous_grade==='A'&&i.grade!=='A'),
};}
export function Abc({period:asked}:{period?:string}){const user=useSession(),path=usePathname(),router=useRouter();const [grade,setGrade]=useState<Grade|''>('');
 const days=PERIODS.includes(Number(asked))?Number(asked):90;
 const query=useQuery({queryKey:['sales-abc',days],queryFn:()=>api<Report>('/v2/sales/abc?days='+days)});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="ABC-анализ" description="Какие товары приносят основную выручку, а какие почти не влияют на неё"/>;
 const chips=<div className="fat-chips" role="group" aria-label="Период">{PERIODS.map(p=><button key={p} className="fat-control" aria-pressed={p===days} onClick={()=>router.replace(path+'?days='+p)}>{p} дней</button>)}</div>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/>{chips}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/>{chips}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/>{chips}<EmptyState title="Продаж за период нет" description="Площадки не прислали продаж за выбранные дни. Проверьте подключения." href="/settings/integrations" label="Подключения"/></>;
 const look=attention(d.items),shown=d.items.filter(i=>!grade||i.grade===grade),tone={A:'#469a88',B:'#5b7fd6',C:'#b8b2c4'};
 return <>{header}<Tabs active={path} items={tabs}/>{chips}
  {!d.complete&&<p className="fat-notice">За часть дней площадки ещё не прислали продажи — классы могут сдвинуться после загрузки.</p>}
  <div className="fat-kpis">{d.groups.map(g=><article key={g.grade} className="fat-kpi"><span>{g.grade} · {g.name}</span><strong>{number(g.products)} {g.products%10===1&&g.products%100!==11?'товар':g.products%10>=2&&g.products%10<=4&&(g.products%100<12||g.products%100>14)?'товара':'товаров'}</strong><small>{g.share} % выручки · {money(g.revenue)}</small></article>)}</div>
  <div className="fat-split" aria-hidden="true">{d.groups.map(g=><span key={g.grade} style={{flexGrow:Number(g.share),background:tone[g.grade]}}/>)}</div>
  {(look.short.length>0||look.slipped.length>0||d.gone.length>0)&&<section className="fat-panel"><h2>Что проверить</h2>
   {look.short.length>0&&<><h3>Лидеры с малым запасом</h3><ul className="fat-list fat-compact">{look.short.map(i=><li key={i.code}><Name i={i}/><small>{i.share} % выручки · {stockNote(i.stock)}</small></li>)}</ul></>}
   {look.slipped.length>0&&<><h3>Выпали из группы A</h3><ul className="fat-list fat-compact">{look.slipped.map(i=><li key={i.code}><Name i={i}/><small>теперь {i.grade} · {money(i.previous_revenue)} → {money(i.revenue)}</small></li>)}</ul></>}
   {d.gone.length>0&&<><h3>Перестали продаваться</h3><ul className="fat-list fat-compact">{d.gone.map(g=><li key={g.code}>{g.id?<Link className="fat-link" href={'/products/'+g.id}>{g.name}</Link>:g.name}<small>был {g.grade} · {money(g.revenue)} в прошлом периоде · продаж нет</small></li>)}</ul></>}
  </section>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {shown.length}</h2><div className="fat-chips" role="group" aria-label="Группа">{(['','A','B','C'] as const).map(g=><button key={g} className="fat-control" aria-pressed={grade===g} onClick={()=>setGrade(g)}>{g||'Все'}</button>)}</div></div>
   <div className="fat-table-wrap fat-borderless" tabIndex={0} role="region" aria-label="Товары по группам"><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th>Группа</th><th className="fat-num">Выручка</th><th className="fat-num">Доля</th><th className="fat-num">Накопленная доля</th><th className="fat-num">К прошлому периоду</th><th className="fat-num">Продано, шт.</th>{d.stock_known&&<th>Запас</th>}</tr></thead>
   <tbody>{shown.map(i=>{const m=moved(i);return <tr key={i.code+(i.id??'')}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Name i={i}/><small>{i.code}{Object.keys(i.channels).length?' · '+Object.keys(i.channels).map(c=>SHOPS[c]??c).join(', '):''}</small></div></div></td>
    <td data-label="Группа"><Badge tone={GRADE_TONE[i.grade]}>{i.grade}</Badge>{m&&<small className="fat-muted"> {m}</small>}</td>
    <td className="fat-num" data-label="Выручка">{money(i.revenue)}</td><td className="fat-num" data-label="Доля">{i.share} %</td><td className="fat-num" data-label="Накопленная доля">{i.cumulative} %</td>
    <td className="fat-num" data-label="К прошлому периоду"><Delta value={change(i.revenue,i.previous_revenue)}/></td><td className="fat-num" data-label="Продано, шт.">{number(i.units)}</td>
    {d.stock_known&&<td data-label="Запас">{i.stock.length?<span className={i.grade==='A'?'fat-negative':undefined}>{stockNote(i.stock)}</span>:<span className="fat-muted">—</span>}</td>}</tr>;})}</tbody></table></div></section>
  <p className="fat-muted fat-footnote">Выручка за вычетом возвратов по WB и Ozon с {d.since} по {d.until}. Группа A — товары, которые вместе дают первые 80 % выручки, B — следующие 15 %, C — остальные 5 %. Сравнение — с таким же числом дней до начала периода. Запас — только предупреждения: товара нет на складах площадки или его хватит меньше чем на 14 дней; продажи со своего склада сюда не входят.</p>
 </>;}
function Name({i}:{i:Pick<Item,'id'|'name'>}){return i.id?<Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link>:<span>{i.name}</span>;}
