'use client';
import {useState} from 'react';
import Link from 'next/link';
import {MessageSquare,Star,TriangleAlert} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {PagedGrid} from '../../ui/PagedRows';
import styles from '../../ui/OverviewTiles.module.css';
import own from './Reviews.module.css';
import Image from 'next/image';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {usePeriod} from '../../ui/PeriodPicker';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton,Stars} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
type Review={id:string;channel:string;rating:number;text:string;status:string;safety_flag:boolean;day:string;answer:string|null;sku_id:string|null;name:string;code:string;photo_url:string|null;version?:number;draft?:string|null;suggestion?:{template:string;title:string;text:string}|null};
type Rated=Overview['products'][number];
/** Product rating columns. */
const ratingColumns:ColumnDef<Rated>[]=[
 {id:'name',header:'Товар',accessorFn:p=>`${p.name} ${p.code}`,meta:{help:{id:'sales-reviews.638867d5'}},cell:({row:{original:p}})=><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+p.id+'/sales'}>{p.name}</Link><small>{p.code}</small></div></div>},
 {id:'average',header:'Средняя оценка',accessorFn:p=>Number(p.average),enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-reviews.32b9d804'}},cell:({row:{original:p}})=><Badge tone={Number(p.average)<4?'error':Number(p.average)<4.5?'warning':'success'}><Stars value={Number(p.average)} size={11}/> {number(p.average)}</Badge>},
 {id:'reviews',header:'Отзывов за 30 дней',accessorKey:'reviews',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-reviews.21ca2ee6'}},cell:({row:{original:p}})=>number(p.reviews)},
 {id:'negative',header:'Оценка 1–3',accessorKey:'negative',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-reviews.94377f74'}},cell:({row:{original:p}})=>p.negative||<span className="fat-muted">0</span>},
];
type Overview={sources:{provider:string;name:string;enabled:boolean;updated_at:string|null;limitation:string|null}[];open:Review[];answered:Review[];products:{id:string;name:string;code:string;photo_url:string|null;reviews:number;average:string;negative:number}[];summary:{open:number;negative_open:number;safety_open:number;average_30:string|null;count_30:number}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
function Card({r}:{r:Review}){return <li className={'fat-review'+(r.safety_flag?' fat-review-danger':r.rating<=3?' fat-review-bad':'')}>
 <div className="fat-review-head"><span className={'fat-stars fat-stars-'+r.rating}><Stars value={r.rating}/></span><Badge tone={r.channel==='WB'?'wb':'ozon'}>{r.channel}</Badge>{r.safety_flag&&<Badge tone="error">Безопасность продукта</Badge>}<small>{short(r.day)}</small></div>
 <div className="fat-review-product">{r.photo_url&&<Image src={r.photo_url} alt="" width={28} height={28} unoptimized/>}{r.sku_id?<Link className="fat-link" href={'/products/'+r.sku_id+'/sales'}>{r.name}</Link>:<span>{r.name}</span>}</div>
 <p>{r.text}</p>{r.answer?<blockquote><small>Ответ продавца</small>{r.answer}</blockquote>:r.status==='answered'&&r.draft?<blockquote><small>Ответ отправлен в кабинете</small>{r.draft}</blockquote>:null}
 {r.version!==undefined&&['new','draft','escalated'].includes(r.status)&&<p><Link className="fat-button fat-button-secondary" href={'/sales/reviews/drafts?review='+encodeURIComponent(r.id)}>{r.draft?'Редактировать черновик ответа':'Подготовить ответ'}</Link></p>}
</li>;}
export function Reviews(){const params=useSearchParams(),provider=marketplaceProvider(params),period=usePeriod();const user=useSession(),path=usePathname();const [view,setView]=useState<'open'|'answered'|'products'>('open');
 const query=useQuery({queryKey:['sales-reviews',provider,period],queryFn:()=>api<Overview>('/v2/sales/reviews?provider='+provider+period)});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Отзывы" description="На что ответить и как оценивают товары" menu={<><a className="fat-button fat-button-ghost" href="https://seller.wildberries.ru/feedback-and-questions/feedbacks" target="_blank" rel="noreferrer">Кабинет WB ↗</a><Link className="fat-button fat-button-ghost" href="/sales/reviews/templates">Шаблоны ответов</Link></>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 {d.sources.some(x=>x.limitation||!x.enabled)&&<p className="fat-muted">{d.sources.filter(x=>x.limitation||!x.enabled).map((x,i)=><span key={x.provider}>{i>0&&' · '}{x.limitation??`${x.name}: загрузка отзывов выключена — включите поток «Отзывы» в подключениях.`}</span>)}</p>}
 <MetricTiles items={[{label:'Без ответа',help:{id:'sales-reviews.4361d127',context:{value:s.open,unit:'number'}} as const,value:number(s.open),icon:MessageSquare,tone:s.safety_open?'rose':'violet',featured:!s.safety_open,note:`${s.negative_open} негативных · ${s.safety_open} о безопасности`},{label:'Средняя оценка за 30 дней',help:{id:'sales-reviews.3b14bdba'} as const,value:s.average_30?<><span>{number(s.average_30)}</span> <Stars value={Number(s.average_30)} size={15}/></>:'—',icon:Star,tone:'amber',note:number(s.count_30)+' отзывов'},{label:'Товары с оценкой ниже 4,5',help:{id:'sales-reviews.c64a0256'} as const,value:d.products.filter(p=>Number(p.average)<4.5).length,icon:TriangleAlert,tone:'rose',note:'За 30 дней'}]} help={{id:'sales-reviews.block',context:responseHelpContext(d)}}/>
 <div className={"fat-segmented fat-view-switch "+own.views} role="group" aria-label="Показать"><button className="fat-control" aria-pressed={view==='open'} onClick={()=>setView('open')}>Ждут ответа · {d.open.length}</button><button className="fat-control" aria-pressed={view==='products'} onClick={()=>setView('products')}>Оценки товаров</button><button className="fat-control" aria-pressed={view==='answered'} onClick={()=>setView('answered')}>С ответом</button></div>
 {view==='products'?(d.products.length?<section className="fat-panel fat-flush"><DataTable data={d.products} columns={ratingColumns} label="Оценки товаров" stickyColumn="name" cards="sales" search="Товар или артикул"/></section>:<EmptyState title="Оценок пока нет" description="За 30 дней отзывов по связанным товарам нет."/>)
 :(view==='open'?d.open:d.answered).length?<PagedGrid as="ul" className="fat-reviews" items={view==='open'?d.open:d.answered} scope={'reviews-'+view} desktop={20} render={r=><Card key={r.id} r={r}/>}/>:<EmptyState title={view==='open'?'На все отзывы есть ответ':'Отзывов с ответом нет'} description="Отзывы загружаются с площадки каждый час."/>}
 <p className="fat-muted fat-footnote">Сайт не отправляет ответы на площадку: к каждому отзыву подобран ответ по шаблону — поправьте его, скопируйте в кабинет площадки и отметьте «Ответ отправлен». Отзывы со словами об отравлении, плесени, просрочке и т. п. помечаются «Безопасность продукта» и идут первыми. Обновлено: {d.sources.filter(x=>x.enabled).map(x=>`${x.name} ${timestamp(x.updated_at)}`).join(', ')||'—'}. Тексты ответов — <Link className="fat-link" href="/sales/reviews/templates">шаблоны</Link>.</p>
 </div>;}
