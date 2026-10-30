'use client';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {scopedHref} from '../../lib/productContext';
import {timestamp} from '../../lib/format';
import {Badge,EmptyState,ErrorState,ExpandableList,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import {BundleEditor,EditProduct,OfferPackaging} from './ProductEditors';
import type {Product} from './types';
import {useProductSection} from './useProductSection';
import {none} from './ProductList';
import {HelpHeading} from '../../ui/ContextHelp';
import styles from './ProductDetails.module.css';
type Data={components:{component_id:string;name:string;quantity:number}[];provenance:{field:string;source:string;updated_at:string;current:boolean}[]};
type History={id:string;field:string;version:number;created_at:string;source:string}[];
type Offer=NonNullable<Product['offers']>[number];
const FIELDS:Record<string,string>={code:'Артикул',name:'Название',category:'Категория',brand:'Бренд',ean:'EAN',channels:'Связи с площадками'};
const PROVIDER=(p:string)=>p==='wb'?'WB':p==='ym'?'Яндекс Маркет':'Ozon';
export function ProductDetails({product:p}:{product:Product}){
 const params=useSearchParams(),period=usePeriod(),user=useSession(),audit=user.permissions.includes('audit.read');
 const [channels,setChannels]=useProductSection('channels'),[history,setHistory]=useProductSection('history',audit);
 const data=useQuery({queryKey:['product-tab',p.id,'data',period],queryFn:({signal})=>api<Data>('/v2/products/'+encodeURIComponent(p.id)+'/data?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>previousQuery?.queryKey[1]===p.id?previous:undefined});
 const offers=useQuery({queryKey:['product-tab',p.id,'channels',period],queryFn:({signal})=>api<NonNullable<Product['offers']>>('/v2/products/'+encodeURIComponent(p.id)+'/channels?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>previousQuery?.queryKey[1]===p.id?previous:undefined,enabled:channels});
 const log=useQuery({queryKey:['product-tab',p.id,'history',period],queryFn:({signal})=>api<History>('/v2/products/'+encodeURIComponent(p.id)+'/history?'+period.replace(/^&/,''),'GET',undefined,{signal}),enabled:history&&audit});
 const sources=Object.fromEntries((data.data?.provenance??[]).map(row=>[row.field,row.source+(row.current?'':' · требует актуализации')]));
 const columns:ColumnDef<Offer>[]=[
  {id:'provider',header:'Площадка',cell:({row:{original:o}})=><Badge tone={o.provider}>{PROVIDER(o.provider)}</Badge>},
  {id:'sku',header:'Артикул площадки',cell:({row:{original:o}})=><>{o.external_sku}{o.article&&o.article!==o.external_sku&&<small className={styles.muted}>наш артикул {o.article}</small>}</>},
  {id:'ean',header:'EAN',meta:{help:{id:'products-product-details.057d1674'}},cell:({row:{original:o}})=>o.barcodes.join(', ')||none},
  {id:'factor',header:'Единиц в упаковке',meta:{help:{id:'products-product-details.d1d7fbf8'}},cell:({row:{original:o}})=>o.unit_factor??<span className={styles.muted}>не подтверждено</span>},
  ...(p.status!=='archived'?[{id:'pack',header:()=><span className="fat-sr">Действие</span>,cell:({row:{original:o}})=><OfferPackaging offer={o} sku={p.id}/>} satisfies ColumnDef<Offer>]:[]),
 ];
 return <>
  <section className="fat-panel" data-help-anchor><div className={styles.head}><HelpHeading as="h2" help={{id:'products-product-details.935d0321'}}>Данные товара</HelpHeading><EditProduct product={p}/></div>{data.error&&<ErrorState error={data.error} retry={()=>void data.refetch()}/>}
   {data.isPending?<Skeleton/>:data.data&&<dl className={styles.fields}>{[['code','Артикул',p.code],['name','Название',p.name],['category','Категория',p.category],['brand','Бренд',p.brand],['ean','EAN',p.ean]].map(([key,label,value])=><div key={key}><dt>{label}</dt><dd>{value||none}</dd><dd className={styles.source}>Источник: {sources[key!]??'Не указан'}</dd></div>)}</dl>}
   <p className={styles.links}><Link className="fat-link" href={scopedHref('/products/attributes',p.id,params)}>Атрибуты и состав</Link><Link className="fat-link" href={scopedHref('/products/specs',p.id,params)}>КБЖУ и срок годности</Link></p>
  </section>
  {data.data&&<BundleEditor key={p.id} product={p} components={data.data.components}/>}
  <details id="channels" className={'fat-panel '+styles.section} open={channels} onToggle={event=>setChannels(event.currentTarget.open)}><summary>Маркетплейсы</summary>
   {offers.isPending?<Skeleton/>:offers.error?<ErrorState error={offers.error} retry={()=>void offers.refetch()}/>:offers.data?.length?<><DataTable data={offers.data} columns={columns} label="Предложения на площадках" rowId={o=>o.id} sortable={false} stickyHeader={false} mobileCards/><p className={styles.links}><Link className="fat-link" href="/products/quality">Управлять связями</Link></p></>:<EmptyState title="Предложения ещё не связаны" description="Сопоставьте артикулы WB и Ozon с этим товаром." href="/products/quality" label="Сопоставить"/>}
  </details>
  {audit&&<details id="history" className={'fat-panel '+styles.section} open={history} onToggle={event=>setHistory(event.currentTarget.open)}><summary>История источников</summary>
   {log.isPending?<Skeleton/>:log.error?<ErrorState error={log.error} retry={()=>void log.refetch()}/>:log.data?.length?<ExpandableList limit={8} className={'fat-list '+styles.history}>{log.data.map(row=><li key={row.id}><strong>{FIELDS[row.field]??row.field}</strong><small>{row.source} · {timestamp(row.created_at)} · версия {row.version}</small></li>)}</ExpandableList>:<p className={styles.muted}>Изменения ещё не зафиксированы.</p>}
  </details>}
 </>;
}
