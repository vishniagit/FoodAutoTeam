'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,ErrorState,EmptyState,Skeleton} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Totals={revenue:string;returns_amount:string;net:string;units:number;returns:number;average:string|null};
type Provider={provider:string;label:string;name:string;complete:boolean;previous_complete:boolean;current:Totals;previous:Totals};
type Row={id:string|null;code:string;name:string;photo_url:string|null;linked:boolean;provider?:string;revenue:string;previous_revenue:string;units:number;returns:number;channels:Record<string,{revenue:string;units:number}>};
type Overview={since:string;until:string;previous:{since:string;until:string};complete:boolean;previous_complete:boolean;total:{current:Totals;previous:Totals};providers:Provider[];daily:Record<string,string>[];products:Row[];updated_at:string|null};
export const PROVIDER_COLORS:Record<string,string>={wb:'#a23bd6',ozon:'#1f6bff'};
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function change(current:number|string,previous:number|string){const now=Number(current),before=Number(previous);if(!before)return null;return Math.round((now-before)*1000/Math.abs(before))/10;}
export function Delta({value,inverse=false}:{value:number|null;inverse?:boolean}){if(value===null)return <span className="fat-delta">нет сравнения</span>;const good=inverse?value<0:value>0;return <span className={'fat-delta '+(Math.abs(value)<1?'':good?'fat-up':'fat-down')}>{value>0?'▲':value<0?'▼':''} {number(Math.abs(value))} %</span>;}
type Sort='revenue'|'change'|'units';type Filter='all'|'up'|'down'|'unlinked';
export function Sales(){const user=useSession(),path=usePathname(),period=usePeriod();const [q,setQ]=useState(''),[sort,setSort]=useState<Sort>('revenue'),[filter,setFilter]=useState<Filter>('all');
 const query=useQuery({queryKey:['sales-overview',period],queryFn:()=>api<Overview>('/v2/sales/overview?'+period.slice(1))});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const data=query.data;
 const rows=useMemo(()=>{if(!data)return [];const text=q.trim().toLowerCase();return data.products.filter(p=>{const c=change(p.revenue,p.previous_revenue);if(filter==='up'&&!(c!==null&&c>0))return false;if(filter==='down'&&!(c!==null&&c<0)&&!(Number(p.previous_revenue)>0&&Number(p.revenue)<=0))return false;if(filter==='unlinked'&&p.linked)return false;return !text||p.name.toLowerCase().includes(text)||p.code.toLowerCase().includes(text);}).sort((a,b)=>sort==='units'?b.units-a.units:sort==='change'?(change(a.revenue,a.previous_revenue)??Infinity)-(change(b.revenue,b.previous_revenue)??Infinity):Number(b.revenue)-Number(a.revenue));},[data,q,sort,filter]);
 const header=<EntityHeader title="Продажи" description={data?`Wildberries и Ozon вместе · ${day(data.since)} — ${day(data.until)} · сравнение с ${day(data.previous.since)} — ${day(data.previous.until)}`:'Wildberries и Ozon вместе'} action={<PeriodPicker/>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const {current,previous}=data.total;const total=Number(current.net)||0;
 const down=data.products.filter(p=>{const c=change(p.revenue,p.previous_revenue);return c!==null&&c<=-20&&Number(p.previous_revenue)>=30000;}).sort((a,b)=>(Number(a.revenue)-Number(a.previous_revenue))-(Number(b.revenue)-Number(b.previous_revenue))).slice(0,5);
 const incomplete=data.providers.filter(p=>!p.complete).map(p=>p.name),prevIncomplete=data.providers.filter(p=>!p.previous_complete).map(p=>p.name);
 return <>{header}<Tabs active={path} items={tabs}/>
 {incomplete.length>0&&<p className="fat-notice">За выбранный период загружены не все дни: {incomplete.join(', ')}. Суммы могут быть меньше фактических — <Link href="/settings/integrations">состояние загрузок</Link>.</p>}
 {prevIncomplete.length>0&&incomplete.length===0&&<p className="fat-notice">Прошлый период загружен не полностью ({prevIncomplete.join(', ')}), поэтому сравнение может быть завышено.</p>}
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-main"><span>Выручка после возвратов</span><strong>{money(current.net)}</strong><small><Delta value={change(current.net,previous.net)}/> к прошлому периоду ({money(previous.net)})</small></article>
  <article className="fat-kpi"><span>Продано</span><strong>{number(current.units)} шт.</strong><small><Delta value={change(current.units,previous.units)}/></small></article>
  <article className="fat-kpi"><span>Средняя цена</span><strong>{money(current.average)}</strong><small><Delta value={previous.average?change(current.average??0,previous.average):null}/></small></article>
  <article className="fat-kpi"><span>Возвраты</span><strong>{number(current.returns)} шт.</strong><small>{money(current.returns_amount)} · {current.units?number(Math.round(current.returns*1000/current.units)/10):0} % от продаж</small></article>
 </div>
 <div className="fat-sales-grid">
  <section className="fat-panel"><h2>Площадки</h2><div className="fat-split" aria-hidden="true">{data.providers.map(p=><span key={p.provider} style={{flexGrow:Math.max(Number(p.current.net),0),background:PROVIDER_COLORS[p.provider]}}/>)}</div>
   <ul className="fat-provider-list">{data.providers.map(p=><li key={p.provider}><i style={{background:PROVIDER_COLORS[p.provider]}}/><div><strong>{p.name}</strong><small>{number(p.current.units)} шт. · средняя {money(p.current.average)}{!p.complete&&' · период загружен не полностью'}</small></div><div className="fat-provider-sum"><strong>{money(p.current.net)}</strong><small>{total?number(Math.round(Number(p.current.net)*1000/total)/10):0} % · <Delta value={change(p.current.net,p.previous.net)}/></small></div></li>)}</ul>
   {down.length>0&&<><h3>Сильнее всего упали</h3><ul className="fat-list fat-compact">{down.map(p=><li key={p.id??p.code}>{p.id?<Link href={'/products/'+p.id}>{p.name}</Link>:p.name}<small>{money(p.previous_revenue)} → {money(p.revenue)} · <Delta value={change(p.revenue,p.previous_revenue)}/></small></li>)}</ul></>}
  </section>
  <section className="fat-panel"><h2>По дням</h2><div className="fat-legend">{data.providers.map(p=><span key={p.provider}><i style={{background:PROVIDER_COLORS[p.provider]}}/>{p.name}</span>)}</div>
   <div className="fat-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.daily.map(d=>({...d,...Object.fromEntries(data.providers.map(p=>[p.provider,Number(d[p.provider]??0)]))}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="day" tickFormatter={day} tickLine={false} axisLine={false} fontSize={11} minTickGap={16}/><YAxis tickFormatter={v=>v>=1e6?number(v/1e6)+' млн':v>=1e3?number(Math.round(v/1e3))+' тыс':String(v)} tickLine={false} axisLine={false} fontSize={11} width={64}/><Tooltip formatter={(v,name)=>[money(Number(v)),data.providers.find(p=>p.provider===name)?.name??String(name)]} labelFormatter={l=>day(String(l))}/>{data.providers.map((p,i)=><Bar key={p.provider} dataKey={p.provider} stackId="s" fill={PROVIDER_COLORS[p.provider]} radius={i===data.providers.length-1?[3,3,0,0]:0}/>)}</BarChart></ResponsiveContainer></div>
  </section>
 </div>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><h2>Товары · {rows.length}</h2><div className="fat-row"><input aria-label="Поиск товара" placeholder="Название или артикул" value={q} onChange={e=>setQ(e.target.value)}/><div className="fat-segmented" role="group" aria-label="Фильтр">{([['all','Все'],['up','Растут'],['down','Падают'],['unlinked','Не связаны']] as [Filter,string][]).filter(([k])=>k!=='unlinked'||data.products.some(p=>!p.linked)).map(([k,l])=><button key={k} aria-pressed={filter===k} onClick={()=>setFilter(k)}>{l}</button>)}</div></div></div>
  {rows.length?<div className="fat-table-wrap fat-borderless"><table className="fat-table fat-sales"><thead><tr><th>Товар</th>{data.providers.map(p=><th key={p.provider} className="fat-num">{p.name}</th>)}<th className="fat-num"><button onClick={()=>setSort('revenue')} aria-pressed={sort==='revenue'}>Выручка{sort==='revenue'&&' ↓'}</button></th><th className="fat-num"><button onClick={()=>setSort('units')} aria-pressed={sort==='units'}>Шт.{sort==='units'&&' ↓'}</button></th><th className="fat-num"><button onClick={()=>setSort('change')} aria-pressed={sort==='change'}>К прошлому{sort==='change'&&' ↑'}</button></th></tr></thead>
   <tbody>{rows.map(p=><tr key={p.id??p.code+p.provider}><td><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{p.id?<Link href={'/products/'+p.id}>{p.name}</Link>:<strong>{p.name}</strong>}<small>{p.code}{!p.linked&&<> · <Link href="/products/quality">не связан с товаром</Link></>}{p.returns>0&&<> · возвратов {p.returns}</>}</small></div></div></td>{data.providers.map(c=><td key={c.provider} className="fat-num" data-label={c.name}>{p.channels[c.provider]?money(p.channels[c.provider].revenue):<span className="fat-muted">—</span>}</td>)}<td className="fat-num" data-label="Выручка"><strong>{money(p.revenue)}</strong></td><td className="fat-num" data-label="Шт.">{number(p.units)}</td><td className="fat-num" data-label="К прошлому">{Number(p.previous_revenue)?<Delta value={change(p.revenue,p.previous_revenue)}/>:<span className="fat-delta">новые продажи</span>}</td></tr>)}</tbody></table></div>
  :<EmptyState title="Нет продаж" description={q||filter!=='all'?'По этому фильтру ничего не найдено.':'За выбранный период площадки не прислали продаж.'}/>}
 </section>
 <p className="fat-muted fat-footnote">Выручка — по ценам продавца, по дате продажи или возврата, без комиссий и удержаний (они в разделе <Link href="/finance">Финансы</Link>). Обновлено: {timestamp(data.updated_at)}. Поштучный отчёт с выгрузкой CSV — <Link href="/sales/report">детальный отчёт</Link>.</p>
 </>;}
