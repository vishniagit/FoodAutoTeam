'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {Badge,ErrorState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
type Binding={supplier_id:string;supplier:string;supplier_blocked:boolean;assignment:'primary'|'reserve'|'unassigned';role:string;state:'active'|'suspended';lead_days:number|null;moq:number|null;pack_units:number|null;price:string|null};
type Sourcing={items:{sku_id:string;state_name:string;bindings:Binding[]}[];suppliers:{id:string;name:string;lead_days:number;moq:number;pack_size:number}[]};
type Plan={forecast:{daily:string|null;reliable:boolean;observed_days:number};available_stock:number|null;in_transit:number|null;history_days:number;excluded_stockout_days:number;
 parameters:{lead_days:number;safety_days:number|null;shelf_life_days:number|null;moq:number;pack_size:number};recommendation:{quantity:number;blocked:boolean;reason:string}};
/** Why the recommended quantity is what it is, in words a buyer checks against reality. */
export function explain(p:Plan){const x=p.parameters,out:string[]=[];
 if(p.forecast.daily!==null)out.push(`Продаётся около ${Number(p.forecast.daily).toLocaleString('ru-RU',{maximumFractionDigits:1})} шт. в день — по ${p.forecast.observed_days} дн. продаж, когда товар был в наличии`);
 out.push(`на складе доступно ${p.available_stock===null?'неизвестно сколько':number(p.available_stock)+' шт.'}${p.in_transit?`, в пути ${number(p.in_transit)} шт.`:''}`);
 out.push(`поставка идёт ${x.lead_days} дн.${x.safety_days!==null?`, страховой запас на ${x.safety_days} дн.`:''}`);
 if(x.moq>1||x.pack_size>1)out.push(`минимум ${number(x.moq)} шт., кратно ${number(x.pack_size)}`);
 return out.join('; ')+'.';}
/** What blocks a recommendation, said plainly. */
export function blocked(reason:string){if(/срок годности и страховой запас/.test(reason))return 'Для товара не заданы страховой запас и срок годности для закупки.';
 if(/14 наблюдаемых дней/.test(reason))return 'Мало истории продаж: нужно хотя бы 14 дней, когда товар был в наличии.';
 if(/заблокирован/.test(reason))return 'Основной поставщик заблокирован — назначьте другого.';
 if(/сверка/.test(reason))return 'Остаток по партиям больше, чем на складе, — сначала сверьте остатки.';
 if(/срок/.test(reason))return 'Минимальная партия не успеет продаться до конца срока годности.';return reason;}
/** Product supply: who supplies it, how much to order now and why, open orders. */
export function ProductSupply({id}:{id:string}){const user=useSession();const can=user.permissions.includes('procurement.read'),sees=user.permissions.includes('suppliers.read');
 const sourcing=useQuery({queryKey:['sourcing'],queryFn:()=>api<Sourcing>('/v2/supply/sourcing'),enabled:sees});
 const item=sourcing.data?.items.find(i=>i.sku_id===id);
 const primary=item?.bindings.find(b=>b.assignment==='primary'&&b.state==='active'&&!b.supplier_blocked);
 const plan=useQuery({queryKey:['product-plan',id,primary?.supplier_id,primary?.lead_days,primary?.moq,primary?.pack_units],enabled:can&&!!primary,retry:false,
  queryFn:()=>api<Plan>('/planning/preview','POST',{sku_id:id,supplier_id:primary!.supplier_id,...(primary!.lead_days!=null?{lead_days:primary!.lead_days}:{}),...(primary!.moq!=null?{moq:primary!.moq}:{}),...(primary!.pack_units!=null?{pack_size:primary!.pack_units}:{})})});
 if(!can&&!sees)return <section className="fat-panel"><h2>Закупка</h2><p className="fat-muted">Закупки и поставщики вам не видны.</p></section>;
 return <>
  {can&&<section className="fat-panel"><h2>Сколько заказать</h2>
   {!sees||sourcing.isPending?(sees?<Skeleton/>:<p className="fat-muted">Рекомендация считается по основному поставщику, а поставщики вам не видны.</p>)
    :!primary?<p>Нет основного поставщика — рекомендацию не посчитать. <Link className="fat-link" href={'/supply/sourcing?sku='+id}>Назначить поставщика</Link></p>
    :plan.isPending?<Skeleton/>:plan.error||!plan.data?<ErrorState error={plan.error} retry={()=>void plan.refetch()}/>
    :plan.data.recommendation.blocked?<><p><Badge tone="warning">Не посчитать</Badge> {blocked(plan.data.recommendation.reason)}</p><p className="fat-muted">{explain(plan.data)}</p></>
    :<><p>{plan.data.recommendation.quantity>0?<>Заказать <b>{number(plan.data.recommendation.quantity)} шт.</b> у {primary.supplier}</>:<>Запаса хватает — заказывать пока не нужно</>}</p>
     <p className="fat-muted">{explain(plan.data)}</p>
     {plan.data.recommendation.quantity>0&&<Link className="fat-button" href={'/supply/orders?sku='+id}>Оформить заказ</Link>}</>}
  </section>}
  {sees&&<section className="fat-panel"><h2>Кто поставляет</h2>{sourcing.isPending?<Skeleton/>:sourcing.error?<ErrorState error={sourcing.error} retry={()=>void sourcing.refetch()}/>
   :item&&item.bindings.length?<ul className="fat-list">{item.bindings.map(b=>{const s=sourcing.data!.suppliers.find(x=>x.id===b.supplier_id);const lead=b.lead_days??s?.lead_days;
    return <li key={b.supplier_id}><Link href={'/supply/suppliers/'+b.supplier_id}>{b.supplier}</Link><small>{b.role}{b.state!=='active'?' · приостановлен':''}{b.supplier_blocked?' · заблокирован':''}{lead!=null?` · ${lead} дн.`:''}{b.price?` · по КП ${Number(b.price).toLocaleString('ru-RU')} ₽/шт.`:''}</small></li>;})}</ul>
   :<p className="fat-muted">Поставщики не назначены.</p>}
   <p><Link className="fat-link" href={'/supply/sourcing?sku='+id}>Изменить поставщиков</Link> · <Link className="fat-link" href={'/supply/orders?sku='+id}>Заказы товара</Link> · <Link className="fat-link" href={'/supply/lots?sku='+id}>Партии и сроки</Link></p></section>}
 </>;}
