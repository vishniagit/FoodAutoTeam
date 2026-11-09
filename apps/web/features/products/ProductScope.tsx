'use client';
import Link from 'next/link';
import {useEffect,useRef} from 'react';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {Package} from 'lucide-react';
import {api} from '../../lib/api';
import {productHref,scopedHref} from '../../lib/productContext';
import {useSession} from '../workspace/AppShell';
import {useModuleVisibility} from '../../ui/ModuleVisibilityContext';
import {productWorkspaceScope} from './productWorkspace';
import {ErrorState} from '../../ui';
import styles from './ProductScope.module.css';
const LINKS=[['/products/readiness','Готовность','catalog.read'],['/products/specs','Пищевая информация','catalog.read'],['/products/attributes','Особенности','catalog.read'],['/products/documents','Документы','compliance.read'],['/products/content','Материалы товара','content.read'],['/products/samples','Образцы','samples.read'],['/products/cards','Карточки с ИИ','design.read'],['/products/design','Упаковка','design.read'],['/products/editor','Изображения','design.read'],['/supply/sourcing','Поставщики','suppliers.read'],['/supply/lots','Партии','procurement.read'],['/finance/lot-costs','Себестоимость партий','finance.read']];
/** An explicit product boundary for workspaces that also have an all-catalog mode. */
export function ProductScope({sku,name,code,compact=false,embedded=false}:{sku:string;name?:string;code?:string;compact?:boolean;embedded?:boolean}){
 const {visible}=useModuleVisibility();
 const user=useSession(),path=usePathname(),params=useSearchParams();
 const nav=useRef<HTMLElement>(null);
 useEffect(()=>{const element=nav.current;if(!element)return;const reveal=()=>{const active=element.querySelector<HTMLElement>('[aria-current=page]');if(!active)return;if(active.offsetLeft<element.scrollLeft)element.scrollLeft=active.offsetLeft;else if(active.offsetLeft+active.offsetWidth>element.scrollLeft+element.clientWidth)element.scrollLeft=active.offsetLeft+active.offsetWidth-element.clientWidth;};reveal();const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(reveal);observer?.observe(element);return()=>observer?.disconnect()},[path,sku]);
 const query=useQuery({queryKey:['product-identity',productWorkspaceScope(user),sku],queryFn:({signal})=>api<{id:string;name:string;code:string}>('/catalog-options/'+encodeURIComponent(sku),'GET',undefined,{signal}),enabled:!name});
 const identity=name?{name,code}:query.data;
 return <section className={styles.scope} data-ui="product-scope" data-sku={sku} data-compact={compact||undefined} data-embedded={embedded||undefined} aria-label="Выбранный товар"><div className={styles.identity}><span className={styles.icon}><Package size={18} aria-hidden="true"/></span><div><small>Выбранный товар</small><strong>{identity?.name??(query.isPending?'Загружаем товар…':'Товар недоступен')}</strong><span>{identity?.code??sku}</span></div>{visible(productHref(sku,params))&&<Link className="fat-button fat-button-secondary" href={productHref(sku,params)}>Карточка товара</Link>}</div>
 {query.error&&!name&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 {!compact&&<nav ref={nav} className={styles.nav} aria-label="Разделы выбранного товара">{LINKS.filter(([href, ,permission])=>user.permissions.includes(permission)&&visible(href)).map(([href,label])=><Link key={href} scroll={false} className={styles.link} href={scopedHref(href,sku,params)} aria-current={path===href?'page':undefined}>{label}</Link>)}</nav>}</section>;
}
