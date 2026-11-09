'use client';
import {useState,type CSSProperties} from 'react';
import {Package,TriangleAlert,ShieldCheck,FileText,Star,LayoutGrid,Table2,ArrowUpRight} from 'lucide-react';
import {MetricTiles,type Metric} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {ProductScope} from './ProductScope';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,ErrorState,EmptyState,Skeleton} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {productWorkspaceScope} from './productWorkspace';
import {ContentTaskButton,type ContentCard} from './ProductContent';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Score={rating:number|null;groups:{key:string;name:string;rating:number;weight:number;improve:string[];gain:number}[]};
type Card=ContentCard&{ref:string;sku_id:string|null;content_rating?:Score|null};
type Data={loaded_at:string|null;items:Card[];summary:Record<string,number>;cards:number;clean:number;providers:{wb:{cards:number;clean:number;loaded_at:string|null};ozon:{cards:number;clean:number;loaded_at:string|null;content_rating:number|null;low_rating:number}};issues:{code:string;level:string;title:string}[];limitation:string};
const TONE:Record<string,string>={error:'error',warning:'warning',info:'neutral'};
const NAME={wb:'WB',ozon:'Ozon'} as const;
const LOW=60;
// What to add first: the group that would add the most points.
function ScoreCell({s}:{s:Score}){const next=s.groups.find(g=>g.gain>0&&g.improve.length);
 return <><span className={s.rating!==null&&s.rating<LOW?'fat-negative':''}>{s.rating===null?'—':number(s.rating)}</span>{next&&<small title={next.name}>+{number(next.gain)}: {next.improve.slice(0,3).join(', ').toLowerCase()}</small>}</>;}
/** Table columns; «Что поправить» sorts by errors, then warnings. */
function auditColumns(rated:boolean,canWrite:boolean):ColumnDef<Card>[]{return [
 {id:'name',header:'Карточка',accessorFn:c=>[c.name,c.subject,c.code,c.external_id,c.account].filter(Boolean).join(' '),meta:{help:{id:'products-content-audit.85ef6e43'}},cell:({row:{original:c}})=><div className="fat-product-cell">{c.photo_url?<Image src={c.photo_url} alt="" width={40} height={53} unoptimized/>:<span className="fat-photo-empty"/>}<div>{c.sku_id?<Link className="fat-link" href={'/products/'+c.sku_id}>{c.name}</Link>:<span>{c.name}</span>}<small>{[c.subject,c.code,c.account,NAME[c.provider]+' '+c.external_id].filter(Boolean).join(' · ')}</small></div></div>},
 {id:'units',header:'Продано за неделю',accessorKey:'units_week',enableGlobalFilter:false,meta:{numeric:true,help:{id:'products-content-audit.b62b971d'}},cell:({row:{original:c}})=>c.units_week?number(c.units_week):<span className="fat-muted">0</span>},
 {id:'photos',header:'Фото',accessorKey:'photos',enableGlobalFilter:false,meta:{numeric:true,help:{id:'products-content-audit.fb8ffc73'}},cell:({row:{original:c}})=><>{c.photos}{c.video&&<small>есть видео</small>}</>},
 {id:'description',header:'Описание, знаков',accessorKey:'description',enableGlobalFilter:false,meta:{numeric:true,help:{id:'products-content-audit.28637259'}},cell:({row:{original:c}})=>number(c.description)},
 ...(rated?[{id:'rating',header:'Рейтинг Ozon',accessorFn:(c:Card)=>c.content_rating?.rating??undefined,sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true,help:{id:'products-content-audit.eeecaf61'}},cell:({row:{original:c}}:{row:{original:Card}})=>c.content_rating?<ScoreCell s={c.content_rating}/>:<span className="fat-muted">—</span>} satisfies ColumnDef<Card>]:[]),
 {id:'issues',header:'Что поправить',accessorFn:c=>c.errors*1000+c.warnings,sortDescFirst:true,enableGlobalFilter:false,meta:{help:{id:'products-content-audit.34715540'}},cell:({row:{original:c}})=><ul className="fat-issues">{c.issues.filter(x=>x.level!=='info').map(x=><li key={x.code}><Badge tone={TONE[x.level]}>{x.title}</Badge>{x.detail&&<small>{x.detail}</small>}</li>)}{!c.errors&&!c.warnings&&<li className="fat-muted">всё заполнено</li>}</ul>},
 {id:'open',header:'',enableSorting:false,enableGlobalFilter:false,cell:({row:{original:c}})=><div style={{display:'grid',gap:8,justifyItems:'start',minWidth:'max-content'}}><a className="fat-button fat-button-secondary" href={c.url} target="_blank" rel="noreferrer">на {NAME[c.provider]} ↗</a>{canWrite&&c.errors+c.warnings>0&&<ContentTaskButton card={c}/>}</div>},
];}
export function MarketplaceContentAudit(props:{sku?:string}={}){return <ContentAuditWorkspace key={props.sku??'all'} {...props}/>;}
function ContentAuditWorkspace({sku}:{sku?:string}={}){const user=useSession(),path=usePathname();const canWrite=user.permissions.includes('content.write');const [filter,setFilter]=useState(sku?'all':'problems'),[provider,setProvider]=useState<'all'|'wb'|'ozon'>('all'),[layout,setLayout]=useState<'tiles'|'table'>('tiles');
 const query=useQuery({queryKey:['content-audit',productWorkspaceScope(user)],queryFn:()=>api<Data>('/v2/products/content-audit')});
 const tabs=routes.filter(i=>(i.href==='/products'||i.href.startsWith('/products/'))&&allowed(i,user.permissions)).map(i=>i.href==='/products'?{...i,label:'Реестр'}:i);
 const header=<EntityHeader title="Контент карточек" description="Что поправить в карточках WB и Ozon: фото, описание, характеристики для продуктов питания, документы, модерация и габариты"/>;
 if(query.isPending)return <>{header}{sku?<ProductScope sku={sku}/>:<Tabs active={path} items={tabs}/>}<Skeleton/></>;
 if(!query.data)return <>{header}{sku?<ProductScope sku={sku}/>:<Tabs active={path} items={tabs}/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data,scoped=all.items.filter(item=>!sku||item.sku_id===sku);
 const cardsFor=(key:'wb'|'ozon')=>scoped.filter(item=>item.provider===key);
 const ratedCards=cardsFor('ozon').filter(item=>item.content_rating?.rating!=null),average=ratedCards.length?ratedCards.reduce((sum,item)=>sum+item.content_rating!.rating!,0)/ratedCards.length:null;
 const d=sku?{...all,items:scoped,cards:scoped.length,providers:{wb:{...all.providers.wb,cards:cardsFor('wb').length,clean:cardsFor('wb').filter(item=>!item.errors&&!item.warnings).length},ozon:{...all.providers.ozon,cards:cardsFor('ozon').length,clean:cardsFor('ozon').filter(item=>!item.errors&&!item.warnings).length,content_rating:average,low_rating:ratedCards.filter(item=>item.content_rating!.rating!<LOW).length}}}:all;
 if(!d.cards)return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{sku?<ProductScope sku={sku}/>:<Tabs active={path} items={tabs}/>}<EmptyState title={sku?'У товара нет карточек площадок':'Карточки ещё не загружены'} description={sku?'Свяжите этот товар с предложениями WB и Ozon, чтобы проверить его контент.':'Карточки приходят с потоком «Каталог» WB и Ozon.'} href={sku?'/products/'+sku+'/channels':'/settings/integrations'} label={sku?'Маркетплейсы товара':'Подключения'}/></>;
 const items=d.items.filter(i=>provider==='all'||i.provider===provider);
 const low=(i:Card)=>i.content_rating?.rating!=null&&i.content_rating.rating<LOW;
 const rows=items.filter(i=>filter==='all'?true:filter==='problems'?i.errors+i.warnings>0:filter==='low_rating'?low(i):i.issues.some(x=>x.code===filter));
 const rated=provider!=='wb'&&d.providers.ozon.content_rating!==null;
 const withErrors=items.filter(i=>i.errors).length,clean=items.filter(i=>!i.errors&&!i.warnings).length;
 const count=(code:string)=>items.filter(i=>i.issues.some(x=>x.code===code)).length;
 const loaded=(['wb','ozon'] as const).filter(p=>d.providers[p].cards).map(p=>NAME[p]+' — '+timestamp(d.providers[p].loaded_at)).join(', ');
 const metrics:Metric[]=[{label:'Карточек',help:{id:'products-content-audit.9434eb9c'} as const,value:items.length,icon:Package,featured:true,note:`Без замечаний — ${clean}`},{label:'С ошибками',help:{id:'products-content-audit.0c10beb4'} as const,value:withErrors,icon:TriangleAlert,tone:withErrors?'rose':'mint',note:'Фото, описание, документы, модерация и габариты'},{label:'Не прошли проверку площадки',help:{id:'products-content-audit.3ca25fbc'} as const,value:count('documents')+count('moderation'),icon:ShieldCheck,tone:count('documents')+count('moderation')?'amber':'mint',note:'Документы WB и модерация Ozon'},{label:'Не заполнены характеристики',help:{id:'products-content-audit.73f9a7e8'} as const,value:count('missing_fields'),icon:FileText,tone:'blue',note:'Состав, срок, КБЖУ, вес, декларация'}];
 if(rated)metrics.push({label:'Рейтинг контента Ozon',help:{id:'products-content-audit.d9273e82',context:{value:d.providers.ozon.content_rating,unit:'number'}} as const,value:number(d.providers.ozon.content_rating),icon:Star,tone:'violet',note:`В среднем из 100; ниже ${LOW} — у ${d.providers.ozon.low_rating}`});

 return <div className={styles.workspace}>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{sku?<ProductScope sku={sku}/>:<Tabs active={path} items={tabs}/>}
 <p className="fat-notice">{d.limitation} Данные на: {loaded}; карточки обновляются раз в сутки.</p>
 <div className="fat-chips" role="group" aria-label="Площадка">{(['all','wb','ozon'] as const).filter(p=>p==='all'||d.providers[p].cards).map(p=><button className="fat-control" key={p} aria-pressed={provider===p} onClick={()=>setProvider(p)}>{p==='all'?'Все площадки':NAME[p]} · {p==='all'?d.cards:d.providers[p].cards}</button>)}</div>
 <MetricTiles label="Сводка контента" items={metrics} help={{id:'products-content-audit.block',context:responseHelpContext(d)}}/>
 <div className="fat-chips" role="group" aria-label="Показать">
  <button className="fat-control" aria-pressed={filter==='problems'} onClick={()=>setFilter('problems')}>С замечаниями · {items.length-clean}</button>
  {d.issues.filter(i=>count(i.code)).map(i=><button className="fat-control" key={i.code} aria-pressed={filter===i.code} onClick={()=>setFilter(i.code)}>{i.title} · {count(i.code)}</button>)}
  {rated&&d.providers.ozon.low_rating>0&&<button className="fat-control" aria-pressed={filter==='low_rating'} onClick={()=>setFilter('low_rating')}>Рейтинг Ozon ниже {LOW} · {d.providers.ozon.low_rating}</button>}
  <button className="fat-control" aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>Все · {items.length}</button>
 </div>
 <div className={styles.toolbar}><HelpHeading as="h2" help={{id:'products-content-audit.76f080ee'}}>Карточки площадок · {rows.length}</HelpHeading><div className={styles.view} role="group" aria-label="Вид контента"><button className="fat-control" type="button" aria-pressed={layout==='tiles'} onClick={()=>setLayout('tiles')}><LayoutGrid size={16} aria-hidden="true"/>Карточки</button><button className="fat-control" type="button" aria-pressed={layout==='table'} onClick={()=>setLayout('table')}><Table2 size={16} aria-hidden="true"/>Таблица</button></div></div>
 <section className="fat-panel fat-flush">{rows.length?(layout==='table'?<DataTable data={rows} columns={auditColumns(rated,canWrite)} label="Карточки площадок" stickyColumn="name" cards="sales" search="Название или артикул"/>:<div className={`${styles.statusGrid} ${styles.compactGrid}`}>{rows.map((c,index)=><article data-ui="record-card" className={`${styles.card} ${styles.numericCard}`} key={c.ref} data-tone={c.errors?'rose':c.warnings?'amber':'mint'} style={{'--tile-delay':`${Math.min(index,8)*45}ms`} as CSSProperties}><div className={styles.cardHead}>{c.photo_url?<Image className={styles.photo} src={c.photo_url} alt="" width={60} height={60} unoptimized/>:<span className={styles.icon}><Package size={23} aria-hidden="true"/></span>}<Badge tone={c.provider}>{NAME[c.provider]}</Badge></div>{c.sku_id?<Link className={`fat-entity-link ${styles.productLink}`} href={'/products/'+c.sku_id}>{c.name}<small>{c.code}</small></Link>:<><h3>{c.name}</h3><small>{c.code}</small></>}<small>{[c.subject,c.account,NAME[c.provider]+' '+c.external_id].filter(Boolean).join(' · ')}</small><dl className={styles.cardNumbers} style={{gridTemplateColumns:'repeat(3,minmax(0,1fr))'}}><div><dt>За неделю<ContextHelp help={{id:'products-content-audit.71bc38fc'}}/></dt><dd>{number(c.units_week)}</dd></div><div><dt>Фото<ContextHelp help={{id:'products-content-audit.fb8ffc73'}}/></dt><dd>{c.photos}</dd></div><div><dt>Описание<ContextHelp help={{id:'products-content-audit.f5441f6a'}}/></dt><dd>{number(c.description)}</dd></div></dl>{c.video&&<Badge tone="neutral">Есть видео</Badge>}{rated&&<div className={styles.facts}><div data-help-anchor><span>Рейтинг Ozon<ContextHelp help={{id:'products-content-audit.fact-eeecaf61',context:{...responseHelpContext(d),value:c.content_rating?.rating,unit:'number',source:'Оценка контента Ozon; обновлено '+(d.providers.ozon.loaded_at??'дата неизвестна')}}}/></span><strong>{c.content_rating?<ScoreCell s={c.content_rating}/>:<span>—</span>}</strong></div></div>}<div className={styles.issueList}>{c.issues.filter(issue=>issue.level!=='info').map(issue=><div key={issue.code}><Badge tone={TONE[issue.level]}>{issue.title}</Badge>{issue.detail&&<p>{issue.detail}</p>}</div>)}{!c.errors&&!c.warnings&&<Badge tone="success">Всё заполнено</Badge>}</div><div className={styles.cardFooter}><a className="fat-button fat-button-secondary" href={c.url} target="_blank" rel="noreferrer">На {NAME[c.provider]} <ArrowUpRight size={16} aria-hidden="true"/></a>{canWrite&&c.errors+c.warnings>0&&<ContentTaskButton card={c}/>}</div></article>)}</div>)
  :<EmptyState title="Замечаний нет" description="По выбранному фильтру карточек нет."/>}</section>
 <p className="fat-muted fat-footnote">Проверки: фото (не меньше 5), описание (от 1 000 знаков), характеристики, обязательные для продуктов питания (состав, срок годности, вес или объём, калорийность, белки, жиры и углеводы, номер декларации), статус документов в WB и срок действия декларации, модерация Ozon, габариты. Если в карточке Ozon есть rich-контент, короткое описание не считается замечанием. Рейтинг Ozon — оценка контента самим Ozon (медиа, описание, остальные характеристики); под ним — сколько баллов добавит группа и что в ней заполнить. Видео не считается ошибкой. Править карточки — в кабинетах площадок; сайт сам на площадки не пишет.</p>
 </div>;}
