'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {ResponsiveContainer,BarChart,Bar,XAxis,YAxis,Tooltip,CartesianGrid} from 'recharts';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {PROVIDER_COLORS,Delta,change} from './Sales';
type Item={id:string|null;name:string;code:string;photo_url:string|null;nm_ids:string[];spend:string;spend_before:string;views:number;clicks:number;ctr:string|null;cpc:string|null;orders:number;cpo:string|null;ads_revenue:string;revenue:string;drr:string|null;campaigns:string[]};
type Campaign={id:string;spend:string;spend_before:string;views:number;clicks:number;orders:number;ads_revenue:string;products:number;cpo:string|null;drr_ads:string|null;last_day:string|null};
type Data={since:string;until:string;enabled:boolean;updated_at:string|null;error:string|null;next_request_at:string|null;items:Item[];campaigns:Campaign[];days:{day:string;spend:string;orders:number}[];
 summary:{spend:string;spend_before:string;revenue:string;drr:string|null;orders:number;campaigns:number};limitation:string};
const DRR=15,MIN=1000;
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
// The same test as rule S5: spend above the floor and a high ДРР or no orders.
export function costly(i:Pick<Item,'spend'|'orders'|'drr'>){return Number(i.spend)>=MIN&&(!i.orders||i.drr===null||Number(i.drr)>=DRR);}
function Drr({value}:{value:string|null}){if(value===null)return <span className="fat-muted">нет продаж</span>;const v=Number(value);return <Badge tone={v>=DRR?'error':v>=DRR*2/3?'warning':'success'}>{number(v)} %</Badge>;}
export function Ads(){const user=useSession(),path=usePathname();const [view,setView]=useState<'products'|'campaigns'>('products');
 const query=useQuery({queryKey:['sales-ads'],queryFn:()=>api<Data>('/v2/sales/ads')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Реклама WB" description="Сколько стоит реклама и окупается ли она продажами" action={<a className="fat-button fat-button-secondary" href="https://cmp.wildberries.ru/campaigns/list" target="_blank" rel="noreferrer">Кабинет рекламы WB</a>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 if(!d.days.length)return <>{header}<Tabs active={path} items={tabs}/>{d.error&&<p className="fat-notice">{d.error.includes('ограничила запросы')?`WB ограничил запросы рекламы. Следующая попытка — ${timestamp(d.next_request_at)}.`:d.error}</p>}<EmptyState title="Статистика рекламы ещё не загружена" description={d.enabled?'Поток «Реклама» загружает статистику раз в сутки; WB отдаёт её не чаще раза в час, первая загрузка займёт до двух часов.':'Включите поток «Реклама» в подключениях.'} href="/settings/integrations" label="Подключения"/></>;
 const flagged=d.items.filter(costly);
 return <>{header}<Tabs active={path} items={tabs}/>
 <p className="fat-notice">Неделя {short(d.since)} — {short(d.until)}: {d.limitation} Обновлено: {timestamp(d.updated_at)}.</p>
 <div className="fat-kpis">
  <article className="fat-kpi fat-kpi-main"><span>Расход на рекламу за неделю</span><strong>{money(s.spend)}</strong><small><Delta value={change(s.spend,s.spend_before)} inverse/> к прошлой неделе · кампаний: {s.campaigns}</small></article>
  <article className={'fat-kpi'+(s.drr&&Number(s.drr)>=DRR?' fat-kpi-alert':'')}><span>ДРР по WB</span><strong>{s.drr?number(s.drr)+' %':'—'}</strong><small>реклама к выручке WB {money(s.revenue)}</small></article>
  <article className="fat-kpi"><span>Заказов с рекламы</span><strong>{number(s.orders)}</strong><small>{s.orders?'≈ '+money(Number(s.spend)/s.orders)+' за заказ':'—'}</small></article>
  <article className={'fat-kpi'+(flagged.length?' fat-kpi-alert':'')}><span>Дорогая реклама</span><strong>{flagged.length}</strong><small>от {money(MIN)} в неделю и ДРР от {DRR} % или без заказов</small></article>
 </div>
 <section className="fat-panel"><h2>Расход по дням</h2><div className="fat-chart fat-chart-small"><ResponsiveContainer width="100%" height="100%"><BarChart data={d.days.map(x=>({day:short(x.day),spend:Number(x.spend)}))} margin={{left:0,right:8,top:8,bottom:0}}><CartesianGrid vertical={false} stroke="#ebe8f2"/><XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={11}/><YAxis tickLine={false} axisLine={false} fontSize={11} width={56}/><Tooltip formatter={v=>[money(Number(v)),'Расход']}/><Bar dataKey="spend" fill={PROVIDER_COLORS.wb} radius={[3,3,0,0]}/></BarChart></ResponsiveContainer></div></section>
 <div className="fat-segmented fat-view-switch" role="group" aria-label="Показать"><button aria-pressed={view==='products'} onClick={()=>setView('products')}>По товарам · {d.items.length}</button><button aria-pressed={view==='campaigns'} onClick={()=>setView('campaigns')}>По кампаниям · {d.campaigns.length}</button></div>
 {view==='products'?<section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Расход</th><th className="fat-num">Показы · CTR</th><th className="fat-num">Клик</th><th className="fat-num">Заказы с рекламы</th><th className="fat-num">За заказ</th><th className="fat-num">Выручка WB</th><th className="fat-num">ДРР</th></tr></thead>
  <tbody>{d.items.map(i=><tr key={i.id??i.nm_ids.join()} className={costly(i)?'fat-row-alert':undefined}><td><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div>{i.id?<Link href={'/products/'+i.id+'/sales'}>{i.name}</Link>:<span>{i.name}</span>}<small>{[i.code,'WB '+i.nm_ids.join(', '),'кампаний: '+i.campaigns.length].filter(Boolean).join(' · ')}</small></div></div></td>
   <td className="fat-num" data-label="Расход">{money(i.spend)}<small><Delta value={change(i.spend,i.spend_before)} inverse/></small></td>
   <td className="fat-num" data-label="Показы">{number(i.views)}<small>{i.ctr?number(i.ctr)+' %':'—'}</small></td>
   <td className="fat-num" data-label="Клик">{i.cpc?money(i.cpc):'—'}</td>
   <td className="fat-num" data-label="Заказы">{i.orders?number(i.orders):<span className="fat-negative">0</span>}<small>{Number(i.ads_revenue)?money(i.ads_revenue):''}</small></td>
   <td className="fat-num" data-label="За заказ">{i.cpo?money(i.cpo):'—'}</td>
   <td className="fat-num" data-label="Выручка WB">{money(i.revenue)}</td>
   <td className="fat-num" data-label="ДРР"><Drr value={i.drr}/></td></tr>)}</tbody></table></div></section>
 :<section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Кампания</th><th className="fat-num">Расход</th><th className="fat-num">Показы</th><th className="fat-num">Клики</th><th className="fat-num">Заказы</th><th className="fat-num">За заказ</th><th className="fat-num">Сумма заказов</th><th className="fat-num">Расход к заказам</th></tr></thead>
  <tbody>{d.campaigns.map(c=><tr key={c.id}><td><a href={'https://cmp.wildberries.ru/campaigns/edit/'+c.id} target="_blank" rel="noreferrer">№ {c.id} ↗</a><small>товаров: {c.products}{c.last_day?' · расход до '+short(c.last_day):''}</small></td>
   <td className="fat-num" data-label="Расход">{money(c.spend)}<small><Delta value={change(c.spend,c.spend_before)} inverse/></small></td><td className="fat-num" data-label="Показы">{number(c.views)}</td><td className="fat-num" data-label="Клики">{number(c.clicks)}</td>
   <td className="fat-num" data-label="Заказы">{number(c.orders)}</td><td className="fat-num" data-label="За заказ">{c.cpo?money(c.cpo):'—'}</td><td className="fat-num" data-label="Сумма заказов">{money(c.ads_revenue)}</td><td className="fat-num" data-label="Расход к заказам">{c.drr_ads?number(c.drr_ads)+' %':'—'}</td></tr>)}</tbody></table></div></section>}
 <p className="fat-muted fat-footnote">ДРР — расход на рекламу за неделю к выручке товара на WB за ту же неделю (цена продавца по продажам). «Заказы с рекламы» и их сумма — по данным WB о заказах после показа рекламы. Красная строка — то же условие, что у правила S5 «Дорогая реклама» (пороги меняются в Настройках → Автоматизация). Сайт кампании не меняет и бюджеты не пополняет.</p>
 </>;}
