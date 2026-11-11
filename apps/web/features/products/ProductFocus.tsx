'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {ChevronRight} from 'lucide-react';
import {Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {DEMAND,stockNote,type Item} from '../sales/Abc';
import {kindsNote,type Stuck,type StuckItem} from '../supply/Stuck';
import {type WbCard,type WbStock} from '../supply/WbStock';
import {story,unseen,type Effect,type Move} from '../sales/PriceEffect';
import {FLAG,type Funnel,type FunnelItem} from '../sales/Funnel';
import {lasts,type TurnItem,type Turnover} from '../supply/Turnover';
import {schemeNote,type FeeItem,type OzonFees} from '../finance/OzonFees';
import {signed as trendSigned,trendNote,type TrendItem,type Trends} from '../sales/Trends';
import {channelNote,type ChannelItem,type Channels} from '../sales/Channels';
import {HelpHeading} from '../../ui/ContextHelp';
import ov from './ProductOverview.module.css';
/** FBS logistics per unit above FBO by at least this many roubles is worth a look. */
export const FBS_GAP=20;
const FEE_DAYS=28,HALF=4;
export type Point={key:string;tone:string;title:string;text:string;href:string};
/** What matters about one product, most pressing first, from the reports it appears in. */
export function focus(id:string,{abc,stuck,wb,moves,funnel,ozon,fees,trend,channel}:{abc?:Item;stuck?:StuckItem;wb?:WbCard[];moves?:Move[];funnel?:FunnelItem;ozon?:TurnItem;fees?:FeeItem;trend?:TrendItem;channel?:ChannelItem}):Point[]{const out:Point[]=[];
 if(abc&&abc.grade==='A'&&abc.stock.length)out.push({key:'leader',tone:'error',title:'Лидер продаж с малым запасом',text:`${abc.share.replace('.',',')} % выручки за 90 дней · ${stockNote(abc.stock)}.`,href:`/products/${id}/stock`});
 // A few units are noise, as for rule S16.
 if(stuck&&stuck.units!==null&&stuck.units>=5)out.push({key:'stuck',tone:'warning',title:'Проблемный запас на Ozon',text:kindsNote(stuck.kinds).replace(/^./,c=>c.toUpperCase()),href:`/products/${id}/stock`});
 for(const c of wb??[]){
  if(c.status==='stuck')out.push({key:'wb'+c.nm_id,tone:'warning',title:'Запас на складах WB не продаётся',text:`${number(c.stock)} шт. на складах WB, за 28 дней оттуда продано ${number(c.sold_wb)}, со своего склада — ${number(c.sold_own)}.`,href:`/products/${id}/stock`});
  else if(c.status==='ship')out.push({key:'wb'+c.nm_id,tone:'neutral',title:'Можно довезти на WB',text:`${number(c.ship)} шт. — продаётся со своего склада, на складах WB почти нет.`,href:`/products/${id}/stock`});
 }
 // WB stock that does not move is above; Ozon's slow stock is here.
 if(ozon&&(ozon.band==='slow'||ozon.band==='stuck'))out.push({key:'ozon-slow',tone:'warning',title:'Медленный запас на Ozon',text:`${number(ozon.available)} шт. на складах Ozon, ${lasts(ozon)} при нынешних продажах — подумайте об акции и не довозите.`,href:`/products/${id}/stock`});
 if(trend?.status==='stopped')out.push({key:'trend',tone:'error',title:'Перестал продаваться',text:`За ${HALF} недели до — ${number(trend.before)} шт., последние 2 недели продаж нет. ${trendNote(trend)}.`,href:`/products/${id}/sales`});
 else if(trend?.status==='down')out.push({key:'trend',tone:'warning',title:'Продажи падают',text:`${trendSigned(trend.change)} за ${HALF} недели к ${HALF} предыдущим: ${number(trend.before)} → ${number(trend.after)} шт.${trendNote(trend)?' '+trendNote(trend)+'.':''}`,href:`/products/${id}/sales`});
 else if(trend?.short)out.push({key:'trend',tone:'warning',title:'Растёт быстрее запаса',text:`${trendSigned(trend.change)} за ${HALF} недели к ${HALF} предыдущим. ${trendNote(trend)}.`,href:`/products/${id}/stock`});
 const hurt=(moves??[]).find(m=>m.verdict==='worse'&&m.price_change>0&&!unseen(m));
 if(hurt)out.push({key:'price',tone:'warning',title:`Подорожание на ${hurt.channel} не окупилось`,text:story(hurt),href:`/products/${id}/sales`});
 for(const f of funnel?.flags??[])out.push({key:'funnel'+f,tone:'warning',title:'WB: '+FLAG[f].name.toLowerCase(),text:FLAG[f].why,href:`/products/${id}/sales`});
 if(funnel&&funnel.causes.length)out.push({key:'funnel-week',tone:'warning',title:'WB: хуже прошлой недели',text:funnel.causes.join('; ')+'.',href:`/products/${id}/sales`});
 const lag=channel?.channels.find(c=>c.provider===channel.lag)?.name;
 if(channel&&lag&&(channel.status==='no_card'||channel.status==='no_stock'||channel.status==='weaker'))out.push({key:'channels',tone:channel.status==='weaker'?'info':'warning',title:channel.status==='no_card'?`Нет карточки на ${lag}`:channel.status==='no_stock'?`Нет запаса на складах ${lag}`:`На ${lag} продаётся хуже`,text:channelNote(channel)+'.',href:`/products/${id}/channels`});
 if(abc&&!out.length)out.push({key:'grade',tone:'success',title:`Группа ${abc.grade}${abc.xyz?abc.xyz:''}`,text:`${abc.share.replace('.',',')} % выручки за 90 дней${abc.xyz?`, спрос ${DEMAND[abc.xyz]}`:''}. Явных проблем в продажах и запасе нет.`,href:`/products/${id}/sales`});
 if(trend?.status==='up'&&!trend.short)out.push({key:'trend',tone:'success',title:'Продажи растут',text:`${trendSigned(trend.change)} за ${HALF} недели к ${HALF} предыдущим: ${number(trend.before)} → ${number(trend.after)} шт.`,href:`/products/${id}/sales`});
 // A saving, not a problem: after the grade line, so a product with no problems still says so.
 if(fees&&Number(fees.fbs_diff)>=FBS_GAP)out.push({key:'ozon-fbs',tone:'neutral',title:'Ozon: со своего склада дороже',text:`Логистика ${schemeNote(fees)} за шт. — за ${FEE_DAYS} дней ${money(fees.fbs_extra)} лишних удержаний Ozon при доставке со своего склада.`,href:`/products/${id}/economics`});
 return out;}
/** The product's pressing points on its overview tab. */
export function ProductFocus({id}:{id:string}){const user=useSession(),can=(p:string)=>user.permissions.includes(p);
 const abc=useQuery({queryKey:['sales-abc',90],queryFn:()=>api<{items:Item[]}>('/v2/sales/abc?days=90'),enabled:can('marketplace_reports.read')});
 const stuck=useQuery({queryKey:['supply-stuck'],queryFn:()=>api<Stuck>('/v2/supply/stuck'),enabled:can('catalog.read')});
 const wb=useQuery({queryKey:['supply-wb',28],queryFn:()=>api<WbStock>('/v2/supply/wb?days=28'),enabled:can('catalog.read')});
 const moves=useQuery({queryKey:['price-effect',id],queryFn:()=>api<Effect>('/v2/sales/price-effect?sku='+encodeURIComponent(id)),enabled:can('sales.read')});
 const funnel=useQuery({queryKey:['sales-funnel'],queryFn:()=>api<Funnel>('/v2/sales/funnel'),enabled:can('sales.read')});
 const turnover=useQuery({queryKey:['supply-turnover'],queryFn:()=>api<Turnover>('/v2/supply/turnover'),enabled:can('catalog.read')});
 const fees=useQuery({queryKey:['finance-ozon-fees'],queryFn:()=>api<OzonFees>('/v2/finance/ozon-fees'),enabled:can('finance.read')});
 const trends=useQuery({queryKey:['sales-trends'],queryFn:()=>api<Trends>('/v2/sales/trends'),enabled:can('sales.read')});
 const channels=useQuery({queryKey:['sales-channels'],queryFn:()=>api<Channels>('/v2/sales/channels'),enabled:can('sales.read')});
 const queries=[abc,stuck,wb,moves,funnel,turnover,fees,trends,channels].filter(q=>q.fetchStatus!=='idle'||q.data||q.isError);
 if(!queries.length)return null;
 const points=focus(id,{abc:abc.data?.items.find(i=>i.id===id),stuck:stuck.data?.items.find(i=>i.id===id),wb:wb.data?.items.filter(i=>i.id===id),moves:moves.data?.items.filter(item=>item.id===id),funnel:funnel.data?.items.find(i=>i.id===id),ozon:turnover.data?.items.find(i=>i.id===id&&i.provider==='ozon'),fees:fees.data?.items.find(i=>i.id===id),trend:trends.data?.items.find(i=>i.id===id),channel:channels.data?.items.find(i=>i.id===id)});
 const loading=queries.some(q=>q.isPending),failed=queries.some(q=>q.isError);
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-focus.16cdb4a5'}}>Что важно по товару</HelpHeading>
  {loading?<Skeleton/>:points.length?<ul className={ov.points}>{points.map(p=><li key={p.key}><Link className={ov.point} href={p.href}><i className={ov.dot} data-tone={p.tone} aria-hidden="true"/><strong>{p.title}</strong><span>{p.text}</span><ChevronRight size={16} aria-hidden="true"/></Link></li>)}</ul>
   :<p className="fat-muted">{failed?'Часть проверок не загрузилась. Обновите страницу, чтобы проверить товар.':'Явных проблем в продажах и запасе нет.'}</p>}
</section>;}
