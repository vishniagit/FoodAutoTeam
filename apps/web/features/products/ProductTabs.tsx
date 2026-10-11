'use client';
import Link from 'next/link';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {money,number,timestamp} from '../../lib/format';
import {Badge,EmptyState} from '../../ui';
import {PROVIDER_COLORS,Delta,change} from '../sales/Sales';
type Channel={units:number;returns:number;revenue?:string};
type Week={since:string;until:string;channels:Record<string,Channel>};
type Stock={providers:{provider:string;total:number;warehouses:{name:string;units:number}[];empty:number;updated_at:string|null}[];missing:string[]};
const NAMES:Record<string,string>={wb:'Wildberries',ozon:'Ozon'};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const units=(w:Week)=>Object.values(w.channels).reduce((s,c)=>s+c.units,0);
export function ProductSales({id,weeks}:{id:string;weeks:Week[]}){
 const providers=[...new Set(weeks.flatMap(w=>Object.keys(w.channels)))].sort().reverse();
 if(!providers.length)return <EmptyState title="Продаж за 8 недель нет" description="Площадки не прислали продаж этого товара. Проверьте связи с предложениями и загрузки." href={'/products/'+id+'/channels'} label="Маркетплейсы товара"/>;
 const last=weeks[weeks.length-1],before=weeks.slice(-4,-1);const usual=before.reduce((s,w)=>s+units(w),0)/3;
 const finance=providers.some(p=>weeks.some(w=>w.channels[p]?.revenue!==undefined));
 return <>
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-main"><span>Последняя неделя · {short(last.since)} — {short(last.until)}</span><strong>{number(units(last))} шт.</strong><small><Delta value={usual?change(units(last),usual):null}/> к обычной неделе ({number(Math.round(usual))} шт.)</small></article>
  {providers.map(p=>{const now=last.channels[p]?.units??0,avg=before.reduce((s,w)=>s+(w.channels[p]?.units??0),0)/3;return <article className="fat-kpi" key={p}><span>{NAMES[p]??p}</span><strong>{number(now)} шт.</strong><small><Delta value={avg?change(now,avg):null}/> · обычно {number(Math.round(avg))}</small></article>;})}
 </div>
 <section className="fat-panel"><h2>По неделям</h2><div className="fat-legend">{providers.map(p=><span key={p}><i style={{background:PROVIDER_COLORS[p]}}/>{NAMES[p]}</span>)}</div>
  <div className="fat-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={weeks.map(w=>({week:short(w.since),...Object.fromEntries(providers.map(p=>[p,w.channels[p]?.units??0]))}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="week" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={40} allowDecimals={false}/><Tooltip formatter={(v,name)=>[number(Number(v))+' шт.',NAMES[String(name)]??String(name)]}/>{providers.map((p,i)=><Bar key={p} dataKey={p} stackId="s" fill={PROVIDER_COLORS[p]} radius={i===providers.length-1?[3,3,0,0]:0}/>)}</BarChart></ResponsiveContainer></div>
 </section>
 <section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Неделя</th>{providers.map(p=><th key={p} className="fat-num">{NAMES[p]}, шт.</th>)}<th className="fat-num">Всего, шт.</th><th className="fat-num">Возвраты</th>{finance&&<th className="fat-num">Выручка</th>}</tr></thead>
  <tbody>{[...weeks].reverse().map(w=><tr key={w.since}><td>{short(w.since)} — {short(w.until)}</td>{providers.map(p=><td key={p} className="fat-num" data-label={NAMES[p]}>{number(w.channels[p]?.units??0)}</td>)}<td className="fat-num" data-label="Всего"><strong>{number(units(w))}</strong></td><td className="fat-num" data-label="Возвраты">{number(Object.values(w.channels).reduce((s,c)=>s+c.returns,0))}</td>{finance&&<td className="fat-num" data-label="Выручка">{money(Object.values(w.channels).reduce((s,c)=>s+Number(c.revenue??0),0))}</td>}</tr>)}</tbody></table></div></section>
 <section className="fat-panel"><h2>Если продажи падают — что проверить</h2><ul className="fat-checklist">
  <li><Link href={'/products/'+id+'/stock'}>Остаток на складах площадок</Link><small>Товар мог закончиться на части складов — покупателям дальше везти, и площадка показывает его реже.</small></li>
  <li><Link href="/sales/prices">Цена и участие в акциях</Link><small>Сравните цену с прошлой неделей и с конкурентами.</small></li>
  <li><Link href="/sales/reviews">Свежие отзывы и рейтинг</Link><small>Несколько плохих отзывов подряд заметно снижают продажи.</small></li>
  <li><span>Реклама</span><small>Статистика рекламы пока не загружается — проверьте кампании в кабинете площадки.</small></li>
 </ul></section>
 </>;}
export function ProductStock({id,data}:{id:string;data:Stock}){
 if(!data.providers.length)return <EmptyState title="Остатки не загружены" description={data.missing.length?`Нет данных по ${data.missing.map(p=>NAMES[p]??p).join(', ')}: у подключения нет доступа к остаткам.`:'Товар не связан с предложениями площадок.'} href={data.missing.length?'/settings/integrations':'/products/'+id+'/channels'} label={data.missing.length?'Подключения':'Маркетплейсы товара'}/>;
 return <>
 <div className="fat-kpis">{data.providers.map(p=><article className="fat-kpi" key={p.provider}><span>{NAMES[p.provider]??p.provider}</span><strong>{number(p.total)} шт.</strong><small>на {p.warehouses.length} складах{p.empty?` · пусто на ${p.empty}`:''} · {timestamp(p.updated_at)}</small></article>)}
  {data.missing.map(p=><article className="fat-kpi" key={p}><span>{NAMES[p]??p}</span><strong>нет данных</strong><small><Link href="/settings/integrations">нет доступа к остаткам</Link></small></article>)}</div>
 {data.providers.map(p=><section className="fat-panel fat-flush" key={p.provider}><div className="fat-panel-head"><h2><Badge tone={p.provider}>{p.provider==='wb'?'WB':'Ozon'}</Badge> Склады с остатком</h2></div>
  {p.warehouses.length?<ul className="fat-warehouses">{p.warehouses.map(w=><li key={w.name}><span>{w.name}</span><i style={{width:Math.max(4,w.units*100/Math.max(...p.warehouses.map(x=>x.units)))+'%',background:PROVIDER_COLORS[p.provider]}}/><strong>{number(w.units)}</strong></li>)}</ul>:<p className="fat-muted" style={{padding:'0 20px 20px'}}>Товара нет ни на одном складе.</p>}
 </section>)}
 </>;}
