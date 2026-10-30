'use client';
import {useSearchParams} from 'next/navigation';
import {CalendarDays,Package,TriangleAlert} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {useQuery} from '@tanstack/react-query';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {usePeriod} from '../../ui/PeriodPicker';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {SourceNotices,type MarketplaceSource} from './SourceNotices';
import {ContextHelp} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type Promo={id:string;key?:string;channel:string;cabinet_url:string;out_label?:string;name:string;description:string;advantages:string[];start:string|null;end:string|null;status:'now'|'soon';auto:boolean;in_total:number;in_stock:number|null;out_total:number;out_stock:number|null;participation:number|null;excluded:number;ranging:{condition:string|null;rate:number|null;boost:number|null}[]};
type Data={sources?:MarketplaceSource[];items:Promo[];enabled:boolean;updated_at:string|null;error:string|null;next_request_at:string|null;summary:{now:number;soon:number;in_now:number;thin:number};limitation:string};
/** Marketplace descriptions arrive with HTML tags; show them as plain text. */
export const plain=(v:string)=>v.replace(/<br\s*\/?>/gi,'\n').replace(/<[^>]+>/g,'').replace(/&nbsp;/g,' ').replace(/\n{3,}/g,'\n\n').trim();
const day=(v:string|null)=>v?new Date(v).toLocaleDateString('ru-RU',{day:'numeric',month:'short'}):'—';
function Card({p}:{p:Promo}){
 return <li className="fat-review">
  <div className="fat-review-head"><Badge tone={p.channel==='Ozon'?'ozon':'wb'}>{p.channel}</Badge><Badge tone={p.status==='now'?'success':'neutral'}>{p.status==='now'?'идёт':'скоро'}</Badge>{p.auto&&<Badge>автоакция</Badge>}<strong>{p.name}</strong><small>{day(p.start)} — {day(p.end)}</small><a className="fat-link" href={p.cabinet_url} target="_blank" rel="noreferrer">Кабинет {p.channel}</a></div>
  <dl className="fat-econ">
   <div><dt>Наши товары в акции<ContextHelp help={{id:'sales-promos.6aaf74c4'}}/></dt><dd>{number(p.in_total)}{p.in_stock!==null&&<small>с остатком — {number(p.in_stock)}</small>}</dd></div>
   <div><dt>{p.out_label??'Не участвуют'}</dt><dd>{number(p.out_total)}{p.out_stock!==null&&<small>с остатком — {number(p.out_stock)}</small>}{p.auto&&p.out_total>0&&<small>в автоакцию WB включает товар, когда цена со скидкой ниже порога акции</small>}</dd></div>
   {p.participation!=null&&<div><dt>Доля участвующих товаров<ContextHelp help={{id:'sales-promos.b8ca2792'}}/></dt><dd>{number(p.participation)} %</dd></div>}
   {p.ranging.length>0&&<div><dt>Буст в поиске<ContextHelp help={{id:'sales-promos.5c423249'}}/></dt><dd>{p.ranging.map((r,i)=><small key={i}>{r.rate!=null?`при участии от ${r.rate} % товаров`:r.condition} — +{r.boost} к позиции</small>)}</dd></div>}
  </dl>
  {(p.description||p.advantages.length>0)&&<details><summary>Условия акции</summary>{p.description&&<p className="fat-muted" style={{whiteSpace:'pre-line'}}>{plain(p.description)}</p>}{p.advantages.length>0&&<p className="fat-muted">{p.advantages.join(' · ')}</p>}</details>}
 </li>;}
export function Promos(){const params=useSearchParams(),provider=marketplaceProvider(params),period=usePeriod();const query=useQuery({queryKey:['sales-promos',provider,period],queryFn:()=>api<Data>('/v2/sales/promos?provider='+provider+period)});
 const header=<><EntityHeader title="Акции" description="Акции WB и Ozon: сроки и участие наших товаров"/><SourceNotices sources={query.data?.sources}/></>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 if(!d.items.length)return <>{header}<EmptyState title={d.updated_at?'Предстоящих акций нет':'Календарь акций ещё не загружен'} description="Проверьте доступ и загрузку данных в подключениях." href="/settings/integrations" label="Подключения"/></>;
 return <div className={styles.workspace}>{header}
 <p className="fat-muted">Обновлено {timestamp(d.updated_at)}{d.limitation?' · '+d.limitation:''}</p>
 <MetricTiles items={[{label:'Идут сейчас',help:{id:'sales-promos.0a0b830a',context:{value:s.now,unit:'number'}} as const,value:number(s.now),icon:CalendarDays,featured:true,note:'Скоро начнутся — '+number(s.soon)},{label:'Участий наших товаров',help:{id:'sales-promos.06739c9f',context:{value:s.in_now,unit:'number'}} as const,value:number(s.in_now),icon:Package,tone:'blue',note:'В текущих акциях; товар может быть в нескольких'},{label:'Акций почти без наших товаров',help:{id:'sales-promos.4b5c76c5',context:{value:s.thin,unit:'number'}} as const,value:number(s.thin),icon:TriangleAlert,tone:s.thin?'amber':'mint',note:'Среди акций с данными об остатках и доле участия'}]} help={{id:'sales-promos.block',context:responseHelpContext(d)}}/>
 <ul className="fat-reviews">{d.items.map(p=><Card key={p.key??p.id} p={p}/>)}</ul>
 <p className="fat-muted fat-footnote">Календарь WB охватывает следующие 60 дней; Ozon возвращает доступные кабинету акции. Количество товаров с остатком показывается, когда площадка передаёт его в календаре. Состав акции и участие товаров изменяются в кабинете соответствующей площадки.</p>
 </div>;}
