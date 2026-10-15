'use client';
import {createContext,useContext,type ReactNode} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,money,percent,timestamp} from '../../lib/format';
import {EntityHeader,KpiTile,Badge,Tabs,EmptyState,ErrorState,Skeleton} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {EditProduct,OfferPackaging,BundleEditor} from './ProductEditors';
import {ProductSales,ProductStock,ProductEconomics,ProductOverview} from './ProductTabs';
import {ProductReach} from '../sales/ProductReach';
import {ProductStuck} from '../supply/Stuck';
import {ProductWb} from '../supply/WbStock';
import {ProductFocus} from './ProductFocus';
import {ProductPrice} from '../sales/PriceEffect';
import {ProductContent,ProductDocuments} from './ProductContent';
import {ProductSupply} from './ProductSupply';
const ProductContext=createContext<Product|null>(null);
function useProduct(){const p=useContext(ProductContext);if(!p)throw new Error('Product layout missing');return p;}
const tabs=[['','Обзор'],['data','Данные'],['channels','Маркетплейсы'],['sales','Продажи'],['stock','Запас'],['content','Контент'],['supply','Закупка'],['economics','Экономика'],['documents','Документы'],['history','История']];
export function ProductLayout({id,children}:{id:string;children:ReactNode}){const period=usePeriod(),path=usePathname(),params=useSearchParams(),user=useSession();const query=useQuery({queryKey:['product',id,period],queryFn:()=>api<Product>('/v2/products/'+encodeURIComponent(id)+'/summary?'+period.replace(/^&/,''))});if(query.isPending)return <Skeleton/>;if(query.error)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;const p=query.data;
 return <ProductContext.Provider value={p}><Link className="fat-back" href="/products">← Товары</Link><div className="fat-product-head">{p.photo_url&&<div className="fat-product-photo"><Image src={p.photo_url} alt={p.name} width={96} height={96} unoptimized/></div>}<div><EntityHeader title={p.name} description={p.code+(p.brand?' · '+p.brand:'')}/><div className="fat-row"><Badge tone={p.status==='active'?'success':'neutral'}>{p.status==='active'?'В работе':p.status==='archived'?'Архив':'Черновик'}</Badge>{Object.keys(p.channels).map(k=><Badge key={k} tone={k}>{k==='wb'?'WB':'Ozon'}</Badge>)}<small className="fat-muted">Обновлено: {timestamp(p.updated_at)}</small><PeriodPicker/></div></div></div>{!p.sales_complete&&<div className="fat-notice">Продажи {Object.entries(p.channels).filter(([,c])=>!c.sales_complete).map(([k])=>k==='wb'?'WB':'Ozon').join(', ')} за период ещё загружаются; цифры ниже — по остальным площадкам. <Link href="/settings/integrations">Состояние загрузок</Link></div>}{!p.unit_factor_confirmed&&<details className="fat-notice"><summary>Уточните единицы продажи</summary><p>Коэффициенты упаковок ещё не подтверждены. Пока количество показано в единицах площадки.</p></details>}<div className="fat-kpis"><KpiTile label="Продажи, шт." value={number(p.units)}/><KpiTile label="Запас, шт." value={number(p.stock)} note={!p.stock_complete?'Источники неполны или устарели':undefined}/><KpiTile label="Дней запаса" value={number(p.days_stock)}/>{user.permissions.includes('finance.read')&&<><KpiTile label="Выручка" value={money(p.revenue)}/><KpiTile label="Маржа по базовой цене" value={percent(p.margin)}/></>}</div><Tabs active={path} items={tabs.filter(([tab])=>tab!=='economics'||user.permissions.includes('finance.read')).map(([tab,label])=>({label,href:'/products/'+id+(tab?'/'+tab:'')+(params.toString()?'?'+params.toString():'')})).map(i=>({...i,href:i.href}))}/>{children}</ProductContext.Provider>;
}
export function ProductTab({tab='overview'}:{tab?:string}){const p=useProduct(),period=usePeriod();const supported=['data','channels','sales','stock','history'].includes(tab);const query=useQuery({queryKey:['product-tab',p.id,tab,period],queryFn:()=>api<unknown>('/v2/products/'+p.id+'/'+tab+'?'+period.replace(/^&/,'')),enabled:supported});
 if(tab==='economics')return <ProductEconomics id={p.id}/>;
 if(tab==='overview')return <><ProductFocus id={p.id}/><ProductOverview p={p}/></>;
 if(tab==='content')return <ProductContent id={p.id}/>;
 if(tab==='documents')return <ProductDocuments id={p.id}/>;
 if(tab==='supply')return <ProductSupply id={p.id}/>;
 if(!supported){const targets:Record<string,{label:string;href:string}[]>={supply:[{label:'Условия поставщиков',href:'/supply/sourcing'},{label:'Заказы',href:'/supply/orders'},{label:'Партии и сроки',href:'/supply/lots'}],economics:[{label:'Юнит-экономика',href:'/finance/unit'},{label:'Предпросмотр изменения цены',href:'/sales/prices'}]};return <section className="fat-panel"><h2>{tabs.find(([key])=>key===tab)?.[1]}</h2><ul className="fat-list">{targets[tab]?.map(t=><li key={t.href}><Link href={t.href+'?sku='+p.id}>{t.label} →</Link></li>)}</ul></section>;}
 if(query.isPending)return <Skeleton/>;if(query.error)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 if(tab==='data'){const data=query.data as {components:{component_id:string;name:string;quantity:number}[];provenance:{field:string;source:string;updated_at:string;current:boolean}[]};const sources=Object.fromEntries(data.provenance.map(x=>[x.field,x.source+(x.current?'':' · требует актуализации')]));return <><section className="fat-panel"><h2>Данные товара</h2><EditProduct product={p}/><dl className="fat-detail">{[['code','Артикул',p.code],['name','Название',p.name],['category','Категория',p.category],['brand','Бренд',p.brand||'Не заполнен'],['ean','EAN',p.ean||'Не заполнен']].map(([key,label,value])=><div key={key}><dt>{label}</dt><dd>{value}</dd><small>Источник: {sources[key]??'Не указан'}</small></div>)}</dl><div className="fat-row"><Link href={'/products/attributes?sku='+p.id}>Атрибуты и состав</Link><Link href={'/products/specs?sku='+p.id}>КБЖУ и срок годности</Link></div></section>{p.is_bundle&&<BundleEditor key={p.version} product={p} components={data.components}/>}</>;}
 if(tab==='channels'){const offers=query.data as NonNullable<Product['offers']>;return offers.length?<section className="fat-panel"><h2>Предложения маркетплейсов</h2><ul className="fat-list">{offers.map(o=><li key={o.id}><Badge tone={o.provider}>{o.provider==='wb'?'WB':'Ozon'}</Badge> {o.article} · {o.external_sku}<br/><small>EAN: {o.barcodes.join(', ')||'Не указан'} · упаковка: {o.unit_factor??'Не подтверждена'}</small><OfferPackaging offer={o} sku={p.id}/></li>)}</ul><Link href="/products/quality">Управлять связями →</Link></section>:<EmptyState title="Предложения ещё не связаны" description="Сопоставьте артикулы WB и Ozon с этим товаром." href="/products/quality" label="Сопоставить"/>;}
 if(tab==='history'){const rows=query.data as {id:string;field:string;version:number;created_at:string;source:string}[];return <section className="fat-panel"><h2>История источников</h2><ul className="fat-list">{rows.map(r=><li key={r.id}>{r.field} · {r.source} · версия {r.version}<br/><small>{timestamp(r.created_at)}</small></li>)}</ul>{!rows.length&&<p>Изменения ещё не зафиксированы.</p>}</section>;}
 if(tab==='sales'){const data=query.data as {weeks:Parameters<typeof ProductSales>[0]['weeks'];funnel?:Parameters<typeof ProductSales>[0]['funnel']};return <><ProductSales id={p.id} weeks={data.weeks} funnel={data.funnel}/><ProductReach id={p.id}/><ProductPrice id={p.id}/></>;}
 return <><ProductStock id={p.id} data={query.data as Parameters<typeof ProductStock>[0]['data']}/><ProductWb id={p.id}/><ProductStuck id={p.id}/></>;
}
