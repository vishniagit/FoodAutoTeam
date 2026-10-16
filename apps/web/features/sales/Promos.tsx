'use client';
import Link from 'next/link';
import {CalendarDays,Package,TriangleAlert} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {SectionTabs} from '../workspace/SectionTabs';
type Promo={id:string;name:string;description:string;advantages:string[];start:string|null;end:string|null;status:'now'|'soon';auto:boolean;in_total:number;in_stock:number;out_total:number;out_stock:number;participation:number|null;excluded:number;ranging:{condition:string|null;rate:number|null;boost:number|null}[]};
type Data={items:Promo[];enabled:boolean;updated_at:string|null;error:string|null;next_request_at:string|null;summary:{now:number;soon:number;in_now:number;thin:number};limitation:string};
const day=(v:string|null)=>v?new Date(v).toLocaleDateString('ru-RU',{day:'numeric',month:'short'}):'—';
const CABINET='https://seller.wildberries.ru/dp-promo-calendar';
function Card({p}:{p:Promo}){
 return <li className="fat-review">
  <div className="fat-review-head"><Badge tone={p.status==='now'?'success':'neutral'}>{p.status==='now'?'идёт':'скоро'}</Badge>{p.auto&&<Badge>автоакция</Badge>}<strong>{p.name}</strong><small>{day(p.start)} — {day(p.end)}</small></div>
  {p.description&&<p className="fat-muted">{p.description}</p>}
  <dl className="fat-econ">
   <div><dt>Наши товары в акции</dt><dd>{number(p.in_total)}<small>с остатком — {number(p.in_stock)}</small></dd></div>
   <div><dt>Не участвуют</dt><dd>{number(p.out_total)}<small>с остатком — {number(p.out_stock)}</small>{p.auto&&p.out_total>0&&<small>в автоакцию WB включает товар, когда цена со скидкой ниже порога акции</small>}</dd></div>
   {p.participation!=null&&<div><dt>Доля участвующих товаров</dt><dd>{number(p.participation)} %</dd></div>}
   {p.ranging.length>0&&<div><dt>Буст в поиске</dt><dd>{p.ranging.map((r,i)=><small key={i}>{r.rate!=null?`при участии от ${r.rate} % товаров`:r.condition} — +{r.boost} к позиции</small>)}</dd></div>}
  </dl>
  {p.advantages.length>0&&<p className="fat-muted">{p.advantages.join(' · ')}</p>}
 </li>;}
export function Promos(){const query=useQuery({queryKey:['sales-promos'],queryFn:()=>api<Data>('/v2/sales/promos')});
 const header=<><Link className="fat-button fat-button-secondary" href="/sales/prices">← Цены</Link><EntityHeader title="Акции WB" description="Какие акции идут и скоро начнутся, сколько наших товаров участвует и сколько может" action={<a className="fat-button fat-button-secondary" href={CABINET} target="_blank" rel="noreferrer">Календарь акций WB</a>}/></>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 if(!d.items.length)return <>{header}<SectionTabs/>{d.error&&<p className="fat-notice">{d.error.includes('ограничила запросы')?`WB ограничил запросы календаря акций. Следующая попытка — ${timestamp(d.next_request_at)}.`:d.error}</p>}<EmptyState title={d.updated_at?'Акций на 60 дней нет':'Календарь акций ещё не загружен'} description={d.enabled?'Поток «Акции» загружает календарь раз в сутки; WB отдаёт его не чаще раза в час, первая загрузка — до двух часов.':'Включите поток «Акции» в подключениях.'} href="/settings/integrations" label="Подключения"/></>;
 return <div className={styles.workspace}>{header}<SectionTabs/>
 <p className="fat-notice">Календарь на 60 дней, обновлено {timestamp(d.updated_at)}. {d.limitation}</p>
 <MetricTiles items={[{label:'Идут сейчас',value:number(s.now),icon:CalendarDays,featured:true,note:'Скоро начнутся — '+number(s.soon)},{label:'Участий наших товаров',value:number(s.in_now),icon:Package,tone:'blue',note:'В текущих акциях; товар может быть в нескольких'},{label:'Акций почти без наших товаров',value:number(s.thin),icon:TriangleAlert,tone:s.thin?'amber':'mint',note:'Участвует меньше 10 %, а товары с остатком есть'}]}/>
 <ul className="fat-reviews">{d.items.map(p=><Card key={p.id} p={p}/>)}</ul>
 <p className="fat-muted fat-footnote">Данные календаря акций WB: сколько товаров продавца в акции и вне её, в том числе с остатком на складах. Список товаров по каждой акции сайт не загружает — для базового ключа WB это по запросу в час на акцию; смотрите его в кабинете. Добавить товары в акцию можно только в кабинете WB.</p>
 </div>;}
