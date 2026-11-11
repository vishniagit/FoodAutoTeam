'use client';
import {createContext,useContext,type ReactNode} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {Package,ShoppingBag,Boxes,CalendarDays,Wallet,Percent} from 'lucide-react';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {catalogHref,productHref} from '../../lib/productContext';
import {PRODUCT_TABS} from '../../lib/productTabs';
import {number,money,percent,timestamp} from '../../lib/format';
import {EntityHeader,KpiRow,Badge,Tabs,ErrorState,Skeleton,type KpiItem} from '../../ui';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import type {Product} from './types';
import {ProductSales,ProductStock,ProductEconomics,ProductOverview} from './ProductTabs';
import {ProductDetails} from './ProductDetails';
import {useProductSection} from './useProductSection';
import {ProductReach} from '../sales/ProductReach';
import {ProductStuck} from '../supply/Stuck';
import {ProductWb} from '../supply/WbStock';
import {ProductFocus} from './ProductFocus';
import {ProductPrice} from '../sales/PriceEffect';
import {ProductContent,ProductDocuments} from './ProductContent';
import {ProductSupply} from './ProductSupply';
import styles from './ProductCard.module.css';
import {useModuleVisibility} from '../../ui/ModuleVisibilityContext';
const ProductContext=createContext<Product|null>(null);
const known=(value:string)=>value==='—'?<span className={styles.unknown}>—</span>:value;
function useProduct(){const product=useContext(ProductContext);if(!product)throw new Error('Product layout missing');return product;}
export function ProductLayout({id,children}:{id:string;children:ReactNode}){
 const {visible}=useModuleVisibility();
 const period=usePeriod(),path=usePathname(),params=useSearchParams(),user=useSession();
 const query=useQuery({queryKey:['product',id,period],queryFn:({signal})=>api<Product>('/v2/products/'+encodeURIComponent(id)+'/summary?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:previous=>previous?.id===id?previous:undefined});
 if(query.isPending)return <Skeleton/>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const p=query.data,finance=user.permissions.includes('finance.read');
 const metrics:KpiItem[]=[{label:'Продажи, шт.',help:{id:'products-product-card.6738f365',context:{value:p.units,unit:'number'}} as const,value:known(number(p.units)),icon:ShoppingBag,href:productHref(id,params,'sales'),note:!p.sales_complete?'Загружено не всё':'За выбранный период'},
  ...(finance?[{label:'Выручка',help:{id:'products-product-card.84a44d44',context:{value:p.revenue,unit:'money',rounding:true}} as const,value:known(money(p.revenue)),icon:Wallet,href:productHref(id,params,'sales')}]:[{label:'Запас, шт.',help:{id:'products-product-card.e61a21e2',context:{value:p.stock,unit:'number'}} as const,value:known(number(p.stock)),icon:Boxes,href:productHref(id,params,'stock')}]),
  {label:'Дней запаса',help:{id:'products-product-card.0d0c8853',context:{value:p.days_stock,unit:'number'}} as const,value:known(number(p.days_stock)),icon:CalendarDays,href:productHref(id,params,'stock'),note:number(p.stock)+' шт. · '+(!p.stock_complete?'источники неполны':p.days_stock!=null?'по остаткам площадок':!p.sales_complete?'продажи ещё загружаются':'нет продаж за период')},
  ...(finance?[{label:'Маржа по базовой цене',help:{id:'products-product-card.20ca552c',context:{value:p.margin,unit:'percent'}} as const,value:known(percent(p.margin)),icon:Percent,href:productHref(id,params,'economics'),note:p.margin!=null?'При указанной себестоимости':!p.cost?'Укажите себестоимость':!p.price?'Укажите базовую цену':'Нет данных для расчёта'}]:[])];
 return <ProductContext.Provider key={id} value={p}>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <div data-ui="product-header" className={styles.header} data-subpage={path.split('/').filter(Boolean).length>2||undefined}>
   <div className={styles.top}><div className={styles.photo}>{p.photo_url?<Image src={p.photo_url} alt="" width={72} height={72} unoptimized/>:<Package size={28} aria-hidden="true"/>}</div><div className={styles.identity}>
    <EntityHeader title={p.name} description={p.code+(p.brand?' · '+p.brand:'')} period={<PeriodPicker/>} menu={<Link className="fat-link" href={catalogHref(params)}>Товары</Link>}/>
    <div className={styles.meta}><span className={styles.status} data-status={p.status}><i aria-hidden="true"/>{p.status==='active'?'В работе':p.status==='archived'?'Архив':'Черновик'}</span>{Object.keys(p.channels).map(provider=><Badge key={provider} tone={provider}>{provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon'}</Badge>)}<small className={styles.updated} role="status">{query.isFetching?'Обновляем показатели выбранного периода…':p.updated_at?'Обновлено '+timestamp(p.updated_at):'Ещё не загружено'}</small></div>
   </div></div>
   <KpiRow items={metrics} label="Показатели товара" help={{id:'products-product-card.block'}}/>
  </div>
  <Tabs active={path} items={PRODUCT_TABS.filter(([tab])=>tab!=='content'||user.permissions.includes('content.read')).map(([tab,label])=>({label,href:productHref(id,params,tab)}))}/>
  {!p.sales_complete&&<div className="fat-notice">Продажи {Object.entries(p.channels).filter(([,channel])=>!channel.sales_complete).map(([provider])=>provider==='wb'?'WB':provider==='ym'?'Яндекс Маркет':'Ozon').join(', ')} за период ещё загружаются; цифры ниже — по остальным площадкам. {visible('/settings/integrations')&&<Link className="fat-link" href="/settings/integrations">Состояние загрузок</Link>}</div>}
  {!p.unit_factor_confirmed&&<details className="fat-notice"><summary>Уточните единицы продажи</summary><p>Коэффициенты упаковок ещё не подтверждены. Количество в учётных единицах неизвестно. Проверьте комплектацию предложений.</p></details>}
  <div className={styles.body} data-ui="product-content" data-sku={id} key={id}>{children}</div>
 </ProductContext.Provider>;
}
function ProductSection({id,label,children}:{id:string;label:string;children:ReactNode}){
 const [open,setOpen]=useProductSection(id);
 return <details id={id} data-ui="panel" className={styles.section} open={open} onToggle={event=>setOpen(event.currentTarget.open)}><summary>{label}</summary>{open&&<div className={styles.sectionBody}>{children}</div>}</details>;
}
export function ProductTab({tab='overview'}:{tab?:string}){
 const p=useProduct(),period=usePeriod(),user=useSession(),supported=tab==='sales'||tab==='stock';
 const query=useQuery({queryKey:['product-tab',p.id,tab,period],queryFn:({signal})=>api<unknown>('/v2/products/'+encodeURIComponent(p.id)+'/'+tab+'?'+period.replace(/^&/,''),'GET',undefined,{signal}),placeholderData:(previous,previousQuery)=>previousQuery?.queryKey[1]===p.id&&previousQuery.queryKey[2]===tab?previous:undefined,enabled:supported});
 if(tab==='overview')return <><ProductFocus id={p.id}/><ProductOverview p={p}/></>;
 if(tab==='data')return <ProductDetails key={p.id} product={p}/>;
 if(tab==='content')return <ProductContent id={p.id}/>;
 if(tab==='documents')return <ProductDocuments id={p.id}/>;
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 if(tab==='sales'){
  const data=query.data as {weeks:Parameters<typeof ProductSales>[0]['weeks'];funnel?:Parameters<typeof ProductSales>[0]['funnel']};
  return <><ProductSales id={p.id} weeks={data.weeks} funnel={data.funnel}/><ProductReach id={p.id}/><ProductPrice id={p.id}/>{user.permissions.includes('finance.read')&&<ProductSection id="economics" label="Экономика и себестоимость"><ProductEconomics id={p.id}/></ProductSection>}</>;
 }
 return <><ProductStock id={p.id} data={query.data as Parameters<typeof ProductStock>[0]['data']}/><ProductWb id={p.id}/><ProductStuck id={p.id}/>{(user.permissions.includes('procurement.read')||user.permissions.includes('suppliers.read'))&&<ProductSection id="supply" label="Закупка и поставщики"><ProductSupply id={p.id}/></ProductSection>}</>;
}
