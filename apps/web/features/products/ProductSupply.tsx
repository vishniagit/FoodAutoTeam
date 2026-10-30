'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {ErrorState,Skeleton} from '../../ui';
import {StateDot} from './ProductList';
import t from './ProductTabs.module.css';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
type Binding={supplier_id:string;supplier:string;supplier_blocked:boolean;assignment:'primary'|'reserve'|'unassigned';role:string;state:'active'|'suspended';lead_days:number|null;moq:number|null;pack_units:number|null;price:string|null};
type Sourcing={items:{sku_id:string;state_name:string;bindings:Binding[]}[];suppliers:{id:string;name:string;lead_days:number;moq:number;pack_size:number}[]};
type Line={stock:number|null;days_stock:string|null;quantity:number|null;reason:string|null;note:string|null;supplier_id:string|null;supplier_name:string|null;lead_days:number|null;moq:number|null;pack_size:number|null;parameters_complete?:boolean;estimate_quantity?:number|null;
 enough:boolean;units_30:number|null;target_days:number;primary_outdated:boolean;status?:string};
/** Why the recommended quantity is what it is, in words a buyer checks against reality. */
export function explain(l:Line){const out:string[]=[];
 if(l.units_30!==null)out.push(`за 30 дней продано ${number(l.units_30)} шт.`);
 if(l.stock!==null)out.push(`на площадках ${number(l.stock)} шт.${l.days_stock!==null?` — хватит примерно на ${Number(l.days_stock).toLocaleString('ru-RU')} дн.`:''}`);
 out.push(l.lead_days!==null&&(l.supplier_id||l.lead_days)?`держим запас на ${l.target_days} дн. плюс ${l.lead_days} дн. на поставку`:`держим запас на ${l.target_days} дн.; срок поставки неизвестен${!l.supplier_id?' — нет основного поставщика':''}`);
 if((l.moq??0)>1||(l.pack_size??0)>1)out.push(`минимум ${number(l.moq)} шт., кратно ${number(l.pack_size)}`);
 const text=out.join('; ');return text.charAt(0).toUpperCase()+text.slice(1)+'.';}
/** Product supply: how much to order now and why — the same count as the order list and rule S1 — and who supplies it. */
export function ProductSupply({id}:{id:string}){const user=useSession();const can=user.permissions.includes('procurement.read'),sees=user.permissions.includes('suppliers.read');
 const sourcing=useQuery({queryKey:['sourcing'],queryFn:()=>api<Sourcing>('/v2/supply/sourcing'),enabled:sees});
 const item=sourcing.data?.items.find(i=>i.sku_id===id);
 const primary=item?.bindings.find(b=>b.assignment==='primary'&&b.state==='active'&&!b.supplier_blocked);
 const line=useQuery({queryKey:['product-supply',id],enabled:can,queryFn:()=>api<Line>('/v2/products/'+id+'/supply')});
 if(!can&&!sees)return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-supply.c651ee47'}}>Закупка</HelpHeading><p className="fat-muted">Закупки и поставщики вам не видны.</p></section>;
 return <>
  {can&&<section className={t.sub} data-help-anchor><HelpHeading as="h3" help={{id:'products-product-supply.2a1348c0'}}>Сколько заказать</HelpHeading>
   {line.isPending?<Skeleton/>:line.error||!line.data?<ErrorState error={line.error} retry={()=>void line.refetch()}/>:<Advice l={line.data} id={id} assign={sees&&!primary}/>}
  </section>}
  {sees&&<section className={t.sub} data-help-anchor><HelpHeading as="h3" help={{id:'products-product-supply.f0a58f67'}}>Кто поставляет</HelpHeading>{sourcing.isPending?<Skeleton/>:sourcing.error?<ErrorState error={sourcing.error} retry={()=>void sourcing.refetch()}/>
   :item&&item.bindings.length?<ul className="fat-list">{item.bindings.map(b=>{const s=sourcing.data!.suppliers.find(x=>x.id===b.supplier_id);const lead=b.lead_days??s?.lead_days;
    return <li key={b.supplier_id}><Link className="fat-link" href={'/supply/suppliers/'+b.supplier_id}>{b.supplier}</Link><small>{b.role}{b.state!=='active'?' · приостановлен':''}{b.supplier_blocked?' · заблокирован':''}{lead!=null?` · ${lead} дн.`:''}{b.price?` · по КП ${Number(b.price).toLocaleString('ru-RU')} ₽/шт.`:''}</small></li>;})}</ul>
   :<p className="fat-muted">Поставщики не назначены.</p>}
   <p><Link className="fat-link" href={'/supply/sourcing?sku='+id}>Изменить поставщиков</Link> · <Link className="fat-link" href={'/supply/orders?sku='+id}>Заказы товара</Link> · <Link className="fat-link" href={'/supply/lots?sku='+id}>Партии и сроки</Link></p></section>}
 </>;}
function Advice({l,id,assign}:{l:Line;id:string;assign:boolean}){return <>
 {l.parameters_complete===false&&<p><Link className="fat-link" href="/supply/parameters">Заполнить параметры закупки</Link>{l.estimate_quantity!=null&&<> · ориентир по запасу {number(l.estimate_quantity)} шт., без подтверждённых условий</>}</p>}
 {l.status&&l.status!=='active'?<p>Товар ещё не в продаже — заказ посчитаем, когда он появится на площадках.</p>
  :l.reason?<p><StateDot tone="warning">Не посчитать</StateDot> {l.reason}.</p>
  :l.enough?<p>Запаса хватает — заказывать пока не нужно.</p>
  :<p>Заказать <b>{number(l.quantity??0)} шт.</b>{l.supplier_name?<> у {l.supplier_name}</>:<> — основной поставщик не назначен</>}</p>}
 <p className="fat-muted">{explain(l)}{l.note?' '+l.note+'.':''}</p>
 {l.primary_outdated&&<p className="fat-muted">Условия основного поставщика устарели: товар или поставщик изменились после записи. <Link className="fat-link" href={'/supply/sourcing?sku='+id}>Проверить в «Кто поставляет»</Link></p>}
 {assign&&<p><Link className="fat-link" href={'/supply/sourcing?sku='+id}>Назначить поставщика</Link></p>}
 {!l.reason&&!l.enough&&(l.quantity??0)>0&&<Link className="fat-button" href={'/supply/orders?sku='+id}>Оформить заказ</Link>}</>;}
