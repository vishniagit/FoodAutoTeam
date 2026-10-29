'use client';
import {useState} from 'react';
import Link from 'next/link';
import {MessageSquare,TriangleAlert,TrendingDown} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton,Stars} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
type Quote={id:string;day:string;rating:number;text:string;sku_id:string|null;name:string|null};
type Theme={code:string;title:string;hint:string;recent:number;before:number;products:{id:string;name:string;count:number}[];quotes:Quote[]};
type Product={id:string;name:string;code:string;photo_url:string|null;reviews:number;average:string|null;before:string|null;change:string|null;falling:boolean;negative:number;theme:{code:string;title:string;count:number}|null};
type Data={since:string;until:string;recent_since:string;themes:Theme[];products:Product[];weeks:{week:string;count:number;average:string;negative:number}[];summary:{reviews:number;recent:number;complaints:number;falling:number}};
const rate=(v:string|number)=>new Intl.NumberFormat('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(v));
const Rating=({v}:{v:string|null})=>v?<><Stars value={Number(v)} size={11}/> {rate(v)}</>:<>—</>;
const day=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const tone=(v:string|null)=>!v?'neutral':Number(v)<4?'error':Number(v)<4.5?'warning':'success';
function Trend({t}:{t:Theme}){const diff=t.recent-t.before;
 if(t.before===0&&t.recent>0)return <Badge tone="warning">новое</Badge>;
 if(Math.abs(diff)<1||Math.abs(diff)<t.before*0.25)return <span className="fat-muted">как раньше</span>;
 return <Badge tone={diff>0?'error':'success'}>{diff>0?'чаще':'реже'}, было ≈{number(t.before)} в месяц</Badge>;}
/** Table columns; ratings sort products without reviews last. */
const rating=(v:string|null)=>v?Number(v):undefined;
const insightColumns:ColumnDef<Product>[]=[
 {id:'name',header:'Товар',accessorFn:p=>`${p.name} ${p.code}`,meta:{help:{id:'sales-review-insights.638867d5'}},cell:({row:{original:p}})=><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+p.id+'/sales'}>{p.name}</Link><small>{p.code}</small></div></div>},
 {id:'average',header:'Оценка за 30 дней',accessorFn:p=>rating(p.average),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-review-insights.ee130e9a'}},cell:({row:{original:p}})=><Badge tone={tone(p.average)}><Rating v={p.average}/></Badge>},
 {id:'before',header:'Раньше',accessorFn:p=>rating(p.before),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-review-insights.6dc4e7b6'}},cell:({row:{original:p}})=><><Rating v={p.before}/>{p.change&&Number(p.change)!==0&&<small className={p.falling?'fat-negative':''}>{Number(p.change)>0?'+':'−'}{rate(Math.abs(Number(p.change)))}</small>}</>},
 {id:'reviews',header:'Отзывов',accessorKey:'reviews',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-review-insights.d39221a9'}},cell:({row:{original:p}})=>number(p.reviews)},
 {id:'negative',header:'Оценка 1–3',accessorKey:'negative',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-review-insights.94377f74'}},cell:({row:{original:p}})=>p.negative||<span className="fat-muted">0</span>},
 {id:'theme',header:'Главная жалоба',accessorFn:p=>p.theme?.title??'',meta:{help:{id:'sales-review-insights.af02b03f'}},cell:({row:{original:p}})=>p.theme?<>{p.theme.title}<small> · {p.theme.count}</small></>:<span className="fat-muted">—</span>},
];
export function ReviewInsights(){const user=useSession(),path=usePathname();const [all,setAll]=useState(false);
 const query=useQuery({queryKey:['review-insights'],queryFn:()=>api<Data>('/v2/sales/reviews/insights')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Аналитика отзывов" description="На что жалуются в отзывах и у каких товаров падает оценка — за 30 дней против 60 дней до этого"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 if(!s.reviews)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Отзывов пока нет" description="Включите поток «Отзывы» в подключениях." href="/settings/integrations" label="Подключения"/></>;
 const max=Math.max(...d.weeks.map(w=>w.count),1);const rows=all?d.products:d.products.filter(p=>p.falling||(p.negative>0&&Number(p.average)<4.5));
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 <MetricTiles items={[{label:'Отзывов за 30 дней',help:{id:'sales-review-insights.21ca2ee6',context:{value:s.recent,unit:'number'}} as const,value:number(s.recent),icon:MessageSquare,featured:true,note:'За 90 дней — '+number(s.reviews)},{label:'Жалоб за 30 дней',help:{id:'sales-review-insights.da899b74',context:{value:s.complaints,unit:'number'}} as const,value:number(s.complaints),icon:TriangleAlert,tone:s.complaints?'amber':'mint',note:'Отзывы на 1–4 звезды с понятной причиной'},{label:'Оценка падает',help:{id:'sales-review-insights.5d946219'} as const,value:s.falling,icon:TrendingDown,tone:s.falling?'rose':'mint',note:'Товаров: минус 0,3 звезды и больше'}]} help={{id:'sales-review-insights.block',context:responseHelpContext(d)}}/>
 <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-review-insights.7aacc500'}}>Жалобы по темам</HelpHeading><p className="fat-muted">Отзыв может попасть в несколько тем. Отзывы на 4 звезды учитываются только с жалобой на сборку, срок или упаковку.</p>
  <div className="fat-themes">{d.themes.map(t=><article key={t.code} className={'fat-theme'+(t.code==='safety'&&t.recent?' fat-theme-alert':'')}>
   <div className="fat-theme-head"><h3>{t.title}</h3><strong>{t.recent}</strong></div>
   <div className="fat-theme-trend"><Trend t={t}/></div>
   <small className="fat-muted">{t.hint}</small>
   {t.products.length>0&&<small className="fat-muted">Чаще всего за 90 дней:</small>}{t.products.length>0&&<ul className="fat-theme-products">{t.products.map(p=><li key={p.id}><Link className="fat-link" href={'/products/'+p.id+'/sales'}>{p.name}</Link><span>{p.count}</span></li>)}</ul>}
   {t.quotes.slice(0,2).map(q=><blockquote key={q.id} className="fat-quote"><Stars value={q.rating}/> · {day(q.day)}<br/>{q.text}</blockquote>)}
  </article>)}</div></section>
 <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-review-insights.75f30778'}}>Оценки товаров</HelpHeading><div className="fat-segmented" role="group" aria-label="Показать"><button className="fat-control" aria-pressed={!all} onClick={()=>setAll(false)}>Требуют внимания</button><button className="fat-control" aria-pressed={all} onClick={()=>setAll(true)}>Все · {d.products.length}</button></div></div>
  {rows.length?<DataTable data={rows} columns={insightColumns} label="Оценки товаров" stickyColumn="name" cards="sales" search="Товар или артикул"/>
  :<EmptyState title="Все оценки в порядке" description="Нет товаров с падающей оценкой или низкими отзывами за 30 дней."/>}</section>
 <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-review-insights.7278be70'}}>Отзывы по неделям</HelpHeading><ul className="fat-week-bars">{d.weeks.map(w=><li key={w.week}><span>{day(w.week)}</span><i style={{width:w.count*100/max+'%'}}><b style={{width:(w.count?w.negative*100/w.count:0)+'%'}}/></i><small>{w.count} · {rate(w.average)} <Stars value={1} max={1} size={10}/>{w.negative?` · оценка 1–3: ${w.negative}`:''}</small></li>)}</ul>
  <p className="fat-muted fat-footnote">Красная часть полосы — отзывы на 1–3 звезды. Последняя неделя может быть неполной.</p></section>
 </div>;}
