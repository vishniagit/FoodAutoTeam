'use client';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {scopedHref} from '../../lib/productContext';
import {timestamp} from '../../lib/format';
import {Badge,EmptyState,ErrorState,ExpandableList,Skeleton} from '../../ui';
import {usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import {BundleEditor,EditProduct,OfferPackaging} from './ProductEditors';
import type {Product} from './types';
import {useProductSection} from './useProductSection';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
type Data={components:{component_id:string;name:string;quantity:number}[];provenance:{field:string;source:string;updated_at:string;current:boolean}[]};
type History={id:string;field:string;version:number;created_at:string;source:string}[];
export function ProductDetails({product:p}:{product:Product}){
 const params=useSearchParams(),period=usePeriod(),user=useSession(),audit=user.permissions.includes('audit.read');
 const [channels,setChannels]=useProductSection('channels'),[history,setHistory]=useProductSection('history',audit);
 const data=useQuery({queryKey:['product-tab',p.id,'data',period],queryFn:({signal})=>api<Data>('/v2/products/'+encodeURIComponent(p.id)+'/data?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>previousQuery?.queryKey[1]===p.id?previous:undefined});
 const offers=useQuery({queryKey:['product-tab',p.id,'channels',period],queryFn:({signal})=>api<NonNullable<Product['offers']>>('/v2/products/'+encodeURIComponent(p.id)+'/channels?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>previousQuery?.queryKey[1]===p.id?previous:undefined,enabled:channels});
 const log=useQuery({queryKey:['product-tab',p.id,'history',period],queryFn:({signal})=>api<History>('/v2/products/'+encodeURIComponent(p.id)+'/history?'+period.replace(/^&/,''),'GET',undefined,{signal}),enabled:history&&audit});
 const sources=Object.fromEntries((data.data?.provenance??[]).map(row=>[row.field,row.source+(row.current?'':' · требует актуализации')]));
 return <>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-details.935d0321'}}>Данные товара</HelpHeading><EditProduct product={p}/>{data.error&&<ErrorState error={data.error} retry={()=>void data.refetch()}/>}
   {data.isPending?<Skeleton/>:data.data&&<dl className="fat-detail fat-data-grid">{[['code','Артикул',p.code],['name','Название',p.name],['category','Категория',p.category],['brand','Бренд',p.brand||'Не заполнен'],['ean','EAN',p.ean||'Не заполнен']].map(([key,label,value])=><div key={key}><dt>{label}</dt><dd>{value}<small>Источник: {sources[key]??'Не указан'}</small></dd></div>)}</dl>}
   <div className="fat-row"><Link className="fat-button fat-button-secondary" href={scopedHref('/products/attributes',p.id,params)}>Атрибуты и состав</Link><Link className="fat-button fat-button-secondary" href={scopedHref('/products/specs',p.id,params)}>КБЖУ и срок годности</Link></div>
  </section>
  {data.data&&<BundleEditor key={p.id} product={p} components={data.data.components}/>}
  <details id="channels" className="fat-panel" open={channels} onToggle={event=>setChannels(event.currentTarget.open)}><summary>Маркетплейсы</summary>
   {offers.isPending?<Skeleton/>:offers.error?<ErrorState error={offers.error} retry={()=>void offers.refetch()}/>:offers.data?.length?<><ExpandableList className="fat-list fat-offer-list">{offers.data.map(offer=><li key={offer.id}><div className="fat-record-line"><strong>{offer.article}</strong><Badge tone={offer.provider}>{offer.provider==='wb'?'WB':offer.provider==='ym'?'Яндекс Маркет':'Ozon'}</Badge></div><p className="fat-row-note">Артикул площадки: {offer.external_sku}</p><dl className="fat-info-grid"><div><dt>EAN<ContextHelp help={{id:'products-product-details.057d1674'}}/></dt><dd>{offer.barcodes.join(', ')||'Не указан'}</dd></div><div><dt>Единиц в упаковке<ContextHelp help={{id:'products-product-details.d1d7fbf8'}}/></dt><dd>{offer.unit_factor??'Не подтверждена'}</dd></div></dl>{p.status!=='archived'&&<OfferPackaging offer={offer} sku={p.id}/>}</li>)}</ExpandableList><Link className="fat-button fat-button-secondary" href="/products/quality">Управлять связями</Link></>:<EmptyState title="Предложения ещё не связаны" description="Сопоставьте артикулы WB и Ozon с этим товаром." href="/products/quality" label="Сопоставить"/>}
  </details>
  {audit&&<details id="history" className="fat-panel" open={history} onToggle={event=>setHistory(event.currentTarget.open)}><summary>История источников</summary>
   {log.isPending?<Skeleton/>:log.error?<ErrorState error={log.error} retry={()=>void log.refetch()}/>:log.data?.length?<ExpandableList limit={8}>{log.data.map(row=><li key={row.id}><div className="fat-record-line"><div><strong>{row.field}</strong><small className="fat-row-note">{row.source} · {timestamp(row.created_at)}</small></div><Badge>Версия {row.version}</Badge></div></li>)}</ExpandableList>:<p>Изменения ещё не зафиксированы.</p>}
  </details>}
 </>;
}
