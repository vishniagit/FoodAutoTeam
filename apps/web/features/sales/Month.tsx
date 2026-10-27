'use client';
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,ComposedChart,Bar,Line,XAxis,YAxis,Tooltip,CartesianGrid,Legend} from 'recharts';
import {api} from '../../lib/api';
import {money} from '../../lib/format';
import {Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
import {signed} from './PriceEffect';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type Sums={so_far:string;same_days:string;previous_month:string;daily_rate:string;forecast:string;vs_same_days:number|null;vs_previous_month:number|null};
type Mover={id:string|null;code:string;name:string;revenue:string;previous:string;change:string};
export type Month={month:string;year:number;since:string;until:string;end:string;days:number;elapsed:number;previous:{month:string;since:string;until:string;same_until:string};complete:boolean;rate_days:number;pattern_weeks:number;
 total:Sums;channels:(Sums&{provider:string;name:string})[];by_day:{day:string;actual:string|null;previous:string|null}[];down:Mover[];up:Mover[]};
const day=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
/** Running totals for the chart: this month's actual so far and the previous month's, day by day. */
export function running(rows:Month['by_day']){let a=0,p=0;return rows.map((r,i)=>{if(r.actual!==null)a+=Number(r.actual);if(r.previous!==null)p+=Number(r.previous);return {day:i+1,actual:r.actual!==null?a:null,previous:r.previous!==null?p:null};});}
/** The month as CSV rows: one per marketplace and a total. */
export function monthRows(d:Month){const line=(name:string,s:Sums)=>[name,s.so_far,s.same_days,s.vs_same_days===null?'':String(s.vs_same_days).replace('.',','),s.daily_rate,s.forecast,s.previous_month,s.vs_previous_month===null?'':String(s.vs_previous_month).replace('.',',')];
 return [['Площадка',`С начала месяца по ${d.until}, ₽`,'Те же дни прошлого месяца, ₽','Изменение, %',`В день за последние ${d.rate_days} дней, ₽`,'Прогноз на месяц, ₽','Прошлый месяц, ₽','Прогноз к прошлому месяцу, %'],...d.channels.map(c=>line(c.name,c)),line('Всего',d.total)];}
/** The month so far against the same days of the previous one, and where it is heading. */
export function SalesMonth(){const user=useSession(),path=usePathname();
 const query=useQuery({queryKey:['sales-month'],queryFn:()=>api<Month>('/v2/sales/month')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Прогноз месяца" description="Сколько уже продали в этом месяце, как это относится к прошлому месяцу и сколько выйдет к концу"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,t=d.total,done=d.elapsed>=d.days;
 if(!Number(t.so_far)&&!Number(t.previous_month))return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Продаж пока нет" description="Площадки не прислали продаж ни за этот, ни за прошлый месяц. Проверьте подключения." href="/settings/integrations" label="Подключения"/></>;
 const chart=running(d.by_day);
 return <>{header}<Tabs active={path} items={tabs}/>
  <p className="fat-muted">{d.month[0].toUpperCase()+d.month.slice(1)} {d.year}: {done?'месяц закончился':`прошло ${d.elapsed} из ${d.days} дней`} · сравнение с прошлым месяцем ({d.previous.month}).</p>
  {!d.complete&&<p className="fat-notice">За часть дней площадки ещё не прислали продажи — цифры вырастут после загрузки.</p>}
  <KpiRow items={[
   {label:'С начала месяца',help:{id:'sales-month.dc4a5f14',context:{value:t.so_far,unit:'money',rounding:true}} as const,value:money(t.so_far),note:<>{signed(t.vs_same_days)} к тем же дням прошлого месяца ({money(t.same_days)})</>},
   {label:done?'Итог месяца':'Прогноз на месяц',value:money(t.forecast),note:<>{signed(t.vs_previous_month)} к прошлому месяцу ({money(t.previous_month)})</>},
   {label:'Выручка в день',help:{id:'sales-month.8557a263',context:{value:t.daily_rate,unit:'money',rounding:true}} as const,value:money(t.daily_rate),note:`в среднем за последние ${d.rate_days} дней`},
  ]} help={{id:'sales-month.block',context:responseHelpContext(d)}}/>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-month.d656e70b'}}>Нарастающим итогом</HelpHeading><div className="fat-chart"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={chart} margin={{left:8,right:8,top:8,bottom:0}}>
   <CartesianGrid vertical={false} stroke="var(--chart-grid)"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={72} tickFormatter={(v:number)=>(v/1e6).toLocaleString('ru-RU',{maximumFractionDigits:1})+' млн'}/>
   <Tooltip formatter={(v)=>money(String(v))} labelFormatter={(l)=>String(l)+'-е число'}/><Legend formatter={(v:string)=><span style={{color:'var(--chart-ink)'}}>{v}</span>}/>
   <Bar dataKey="actual" name={d.month[0].toUpperCase()+d.month.slice(1)} fill="var(--chart-1)" radius={[3,3,0,0]}/><Line dataKey="previous" name={d.previous.month[0].toUpperCase()+d.previous.month.slice(1)} stroke="var(--chart-5)" strokeWidth={2} dot={false}/></ComposedChart></ResponsiveContainer></div></section>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-month.b55ce06a'}}>По площадкам</HelpHeading><Button variant="secondary" onClick={()=>download(`month-${d.since}.csv`,monthRows(d))}>Скачать CSV</Button></div>
   <div className="fat-table-wrap fat-borderless" data-sticky-header="true" data-sticky-first="true" tabIndex={0} role="region" aria-label="Месяц по площадкам"><table className="fat-table fat-sales"><thead><tr><th>Площадка<ContextHelp help={{id:'sales-month.bf4f87eb'}}/></th><th className="fat-num">С начала месяца<ContextHelp help={{id:'sales-month.dc4a5f14'}}/></th><th className="fat-num">К тем же дням<ContextHelp help={{id:'sales-month.8b5bcc56'}}/></th><th className="fat-num">В день<ContextHelp help={{id:'sales-month.94682d7c'}}/></th><th className="fat-num">{done?'Итог':'Прогноз'}</th><th className="fat-num">{d.previous.month[0].toUpperCase()+d.previous.month.slice(1)}</th></tr></thead>
   <tbody>{[...d.channels.map(c=>({...c,key:c.provider})),{...t,name:'Всего',key:'total'}].map(c=><tr key={c.key}><td>{c.key==='total'?<strong>{c.name}</strong>:c.name}</td><td className="fat-num" data-label="С начала месяца">{money(c.so_far)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-month.dc4a5f14'}}/></span></td><td className="fat-num" data-label="К тем же дням">{signed(c.vs_same_days)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-month.8b5bcc56'}}/></span></td><td className="fat-num" data-label="В день">{money(c.daily_rate)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'sales-month.94682d7c'}}/></span></td><td className="fat-num" data-label={done?'Итог':'Прогноз'}><strong>{money(c.forecast)}</strong><br/><small className="fat-delta">{signed(c.vs_previous_month)}</small></td><td className="fat-num" data-label="Прошлый месяц">{money(c.previous_month)}</td></tr>)}</tbody></table></div></section>
  {(d.down.length>0||d.up.length>0)&&<div className="fat-grid">
   {d.down.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-month.ca0e16ab'}}>Больше всего отстают</HelpHeading><ul className="fat-list fat-compact">{d.down.map(m=><li key={m.code+(m.id??'')}>{m.id?<Link className="fat-link" href={'/products/'+m.id+'/sales'}>{m.name}</Link>:m.name}<small>{money(m.previous)} → {money(m.revenue)} · {money(m.change).replace('-','−')}</small></li>)}</ul></section>}
   {d.up.length>0&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-month.5d932aa7'}}>Больше всего прибавили</HelpHeading><ul className="fat-list fat-compact">{d.up.map(m=><li key={m.code+(m.id??'')}>{m.id?<Link className="fat-link" href={'/products/'+m.id+'/sales'}>{m.name}</Link>:m.name}<small>{money(m.previous)} → {money(m.revenue)} · +{money(m.change)}</small></li>)}</ul></section>}
  </div>}
  <p className="fat-muted fat-footnote">Выручка за вычетом возвратов по WB и Ozon с {day(d.since)} по {day(d.until)} (сравнение — с {day(d.previous.since)} по {day(d.previous.same_until)}). {done?'':`Прогноз — уже проданное плюс оставшиеся дни по средней выручке за последние ${d.rate_days} дней с поправкой на день недели (по последним ${d.pattern_weeks} неделям). Это прогноз, а не план: акции, отсутствие товара и сезон его сдвинут. `}Товары — по изменению выручки к тем же дням прошлого месяца.</p>
 </>;}
