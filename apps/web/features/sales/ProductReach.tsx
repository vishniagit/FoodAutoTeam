'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {Badge,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {DEMAND,GRADE_TONE,moved,stockNote,type Item} from './Abc';
import {part,type Geo} from './Geo';
import {HelpHeading} from '../../ui/ContextHelp';
const WORDS={A:'входит в товары, которые дают 80 % выручки',B:'в средней группе: следующие 15 % выручки',C:'в группе с малым вкладом: последние 5 % выручки'};
/** The product's place in sales: its ABC group over 90 days and where WB buyers of it live. */
export function ProductReach({id}:{id:string}){const user=useSession();const can=user.permissions.includes('marketplace_reports.read');
 const abc=useQuery({queryKey:['sales-abc',90],queryFn:()=>api<{items:Item[]}>('/v2/sales/abc?days=90'),enabled:can});
 const geo=useQuery({queryKey:['sales-geo',90,id],queryFn:()=>api<Geo>('/v2/sales/geo?days=90&sku='+encodeURIComponent(id)),enabled:can});
 if(!can)return null;
 const item=abc.data?.items.find(i=>i.id===id),g=geo.data,m=item&&moved(item);
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-product-reach.d2836786'}}>Место в продажах · 90 дней</HelpHeading>
  {abc.isPending?<Skeleton/>:item?<p><Badge tone={GRADE_TONE[item.grade]}>{item.grade}</Badge> {WORDS[item.grade]} — {item.share.replace('.',',')} % всей выручки{m?` (${m})`:''}. {item.xyz?`Спрос ${DEMAND[item.xyz]} (${item.xyz}): по неделям продажи колеблются на ${item.variation} %.`:'Для оценки спроса мало недель с продажами.'}{item.stock.length>0&&<> <span className="fat-negative">Запас: {stockNote(item.stock)}.</span></>} <Link className="fat-link" href="/sales/abc">ABC-анализ</Link></p>
   :abc.data?<p className="fat-muted">За 90 дней продаж товара не было — в ABC-анализ он не попал.</p>:null}
  {geo.isPending?<Skeleton/>:g?.connected&&g.units?<p>На Wildberries чаще всего покупают: {(g.okrugs??[]).slice(0,3).map(o=>`${o.short??o.name} — ${part(o.units,g.units??0)}`).join(', ')}. {g.shipped?.seller?`Со своего склада отгружено ${part(g.shipped.seller,g.shipped.seller+g.shipped.wb+g.shipped.other)} из ${number(g.units)} шт.`:`Все ${number(g.units)} шт. отгружены со складов WB.`} <Link className="fat-link" href={'/sales/geo?days=90&sku='+encodeURIComponent(id)}>Вся география</Link></p>
   :g?.connected?<p className="fat-muted">На Wildberries за 90 дней этот товар не продавался.</p>:null}
 </section>;}
