'use client';
import {useState,type ReactNode} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import ops from './SupplyOperations.module.css';
import {SupplyChips} from './SupplyWorkspace';
import {responseHelpContext} from '../../lib/contextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
export type Kind='expiring'|'return'|'blocked'|'defect'|'docs'|'excess'|'other';
export type StuckItem={id:string;code:string;name:string;photo_url:string|null;units:number|null;kinds:Partial<Record<Kind,number|null>>;kind:Kind;available:number|null;markable:boolean;price:string|null;value:string|null;next_action?:{label:string;href:string}|null;quantity_complete?:boolean;warehouses:{name:string;kind:Kind;units:number|null}[]};
type Total={kind:Kind;name:string;advice:string;units:number|null;products:number;value:string|null};
export type Stuck={connected:boolean;loaded:boolean;updated_at:string|null;value_known:boolean;price_days:number;units:number|null;unlinked_units:number;kinds:Total[];items:StuckItem[]};
export const KIND_NAME:Record<Kind,string>={expiring:'Истекает срок годности',return:'Ждёт вывоза',blocked:'Недоступно к продаже',defect:'Брак',docs:'Ждёт документов',excess:'Излишки',other:'Другой запас'};
export const KIND_TONE:Record<Kind,string>={expiring:'error',return:'warning',blocked:'warning',defect:'error',docs:'warning',excess:'neutral',other:'neutral'};
const ORDER:Kind[]=['expiring','return','blocked','defect','docs','excess','other'];
/** Ozon warehouse name for people: «ДОМОДЕДОВО_РФЦ» → «ДОМОДЕДОВО РФЦ». */
export const place=(name:string)=>name.replace(/_/g,' ');
/** The product's problem stock in words, most urgent first: «истекает срок годности — 52 шт., ждёт вывоза — 3 шт.». */
export function kindsNote(kinds:StuckItem['kinds']){return ORDER.filter(k=>kinds[k]).map(k=>KIND_NAME[k].toLowerCase()+' — '+number(kinds[k]!)+' шт.').join(', ');}
/** The list as CSV rows, one per product and warehouse. */
export function stuckRows(items:StuckItem[]){return [['Артикул','Товар','Склад Ozon','Что с запасом','Штук','Доступно к продаже, шт.','Цена продажи, ₽','Маркировка'],
 ...items.flatMap(i=>i.warehouses.map(w=>[i.code,i.name,place(w.name),KIND_NAME[w.kind],w.units===null?'':String(w.units),i.available===null?'':String(i.available),i.price??'',i.markable?'да':'']))];}
const URGENCY:Record<Kind,number>=Object.fromEntries(ORDER.map((k,i)=>[k,i])) as Record<Kind,number>;
/** Table columns; «Что с запасом» sorts by the most urgent kind, then by units. */
function stuckColumns(valueKnown:boolean):ColumnDef<StuckItem>[]{return [
 {id:'name',header:'Товар',accessorFn:i=>i.name+' '+i.code,meta:{help:{id:'supply-stuck.638867d5'}},cell:({row:{original:i}})=><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link><small>{i.code}{i.markable?' · товар с обязательной маркировкой':''}</small>{i.next_action&&<Link className="fat-link" href={i.next_action.href}>{i.next_action.label}</Link>}</div></div>},
 {id:'kinds',header:'Что с запасом',accessorFn:i=>-URGENCY[i.kind]*1e9+(i.units??0),enableGlobalFilter:false,meta:{help:{id:'supply-stuck.1037d3f4'}},cell:({row:{original:i}})=>ORDER.filter(k=>i.kinds[k]!==undefined).map(k=><div key={k}><span className={ops.state} data-tone={KIND_TONE[k]}><i aria-hidden="true"/>{KIND_NAME[k]}</span> <span className="fat-muted">{number(i.kinds[k]!)} шт.</span></div>)},
 {id:'warehouses',header:'Склады Ozon',accessorFn:i=>i.warehouses.map(w=>place(w.name)).join(' '),enableSorting:false,meta:{help:{id:'supply-stuck.abe71dea'}},cell:({row:{original:i}})=><small>{i.warehouses.slice(0,4).map(w=>place(w.name)+' — '+number(w.units)+' шт.'+(Object.keys(i.kinds).length>1?' ('+KIND_NAME[w.kind].toLowerCase()+')':'')).join(' · ')}{i.warehouses.length>4?` · ещё ${i.warehouses.length-4}`:''}</small>},
 {id:'available',header:'Доступно к продаже',accessorKey:'available',enableGlobalFilter:false,meta:{numeric:true,help:{id:'supply-stuck.ca042ac9'}},cell:({row:{original:i}})=>i.available===null?<span className="fat-muted">неизвестно</span>:i.available?number(i.available)+' шт.':<span className="fat-negative">нет</span>},
 ...(valueKnown?[{id:'value',header:'По цене продажи',accessorFn:(i:StuckItem)=>i.value!==null?Number(i.value):-1,enableGlobalFilter:false,meta:{numeric:true,help:{id:'supply-stuck.7ba78d68'}},cell:({row:{original:i}}:{row:{original:StuckItem}})=>i.value!==null?money(i.value):<span className="fat-muted">сумма неизвестна</span>} satisfies ColumnDef<StuckItem>]:[]),
];}
/** Ozon stock that cannot be sold as it is: what it is, where, and what to do. */
export function StuckStock(){const user=useSession(),path=usePathname();const [kind,setKind]=useState<Kind|''>('');
 const query=useQuery({queryKey:['supply-stuck'],queryFn:()=>api<Stuck>('/v2/supply/stuck')});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const head=(menu?:ReactNode)=><EntityHeader title="Проблемный запас Ozon" description="Товар на складах Ozon, который нельзя продать как есть: истекает срок, ждёт вывоза, брак или не продаётся" menu={menu}/>,header=head();
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.connected)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Ozon не подключён" description="Разбивку запаса по состояниям присылает только Ozon. Подключите кабинет, и здесь появится проблемный запас." href="/settings/integrations" label="Подключения"/></>;
 if(!d.loaded)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Остатки Ozon ещё не загружены" description="Как только загрузка остатков пройдёт, здесь появится запас, который нельзя продать." href="/settings/integrations" label="Подключения"/></>;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Проблемного запаса нет" description={`По остаткам Ozon на ${timestamp(d.updated_at)} весь запас на складах доступен к продаже.`}/></>;
 const shown=d.items.filter(i=>!kind||i.kinds[kind]);
 return <>{head(<Button variant="ghost" onClick={event=>{download('ozon-problem-stock.csv',stuckRows(shown));event.currentTarget.closest('details')?.removeAttribute('open');}}>Скачать CSV</Button>)}<Tabs active={path} items={tabs}/>
  <KpiRow items={d.kinds.map(k=>({label:k.name,value:number(k.units)+' шт.',note:`${number(k.products)} ${k.products%10===1&&k.products%100!==11?'товар':k.products%10>=2&&k.products%10<=4&&(k.products%100<12||k.products%100>14)?'товара':'товаров'}${k.value!==null&&Number(k.value)>0?' · ≈ '+money(k.value):''}`}))} help={{id:'supply-stuck.block',context:responseHelpContext(d)}}/>
  <details className={ops.why} data-help-anchor><summary>Что делать с каждым видом запаса</summary><ContextHelp help={{id:'supply-stuck.d7b9db3a'}}/><ul className={ops.advice}>{d.kinds.map(k=><li key={k.kind}><span className={ops.state} data-tone={KIND_TONE[k.kind]}><i aria-hidden="true"/><b>{k.name}</b></span> — {k.advice}</li>)}</ul>
   <p className="fat-muted">Сайт ничего не меняет в кабинете Ozon: вывоз, утилизацию и документы оформляют там.</p></details>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'supply-stuck.5179979d'}}>Товары · {shown.length}</HelpHeading><div className="fat-row"><SupplyChips label="Что с запасом" value={kind} onChange={setKind} options={[['','Все'],...d.kinds.map(k=>[k.kind,k.name+' · '+k.products] as const)]}/></div></div>
   <DataTable data={shown} columns={stuckColumns(d.value_known)} label="Проблемный запас по товарам" stickyColumn="name" cards="sales" search="Товар, артикул или склад"/></section>
  <p className="fat-muted fat-footnote">По остаткам Ozon на {timestamp(d.updated_at)}. Состояние запаса — как его называет Ozon. {d.value_known?`Сумма — штуки по средней цене продажи товара на Ozon за ${d.price_days} дней с учётом возвратов, это не себестоимость. `:''}{d.unlinked_units>0?`Ещё ${number(d.unlinked_units)} шт. — по предложениям Ozon, не связанным с товарами. `:''}Правило S16 в разделе «Автоматизация» может ставить логисту задачу по каждому товару и закрывать её, когда запас уйдёт.</p>
 </>;}
/** The product's problem stock on Ozon, for its stock tab; nothing when there is none. */
export function ProductStuck({id}:{id:string}){const query=useQuery({queryKey:['supply-stuck'],queryFn:()=>api<Stuck>('/v2/supply/stuck')});
 const item=query.data?.items.find(i=>i.id===id);
 if(!item)return null;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'supply-stuck.988f33cc'}}>Проблемный запас на Ozon</HelpHeading><p><span className="fat-negative">{kindsNote(item.kinds).replace(/^./,c=>c.toUpperCase())}</span> {query.data!.kinds.find(k=>k.kind===item.kind)?.advice}</p>
  <p className="fat-muted">{item.warehouses.map(w=>place(w.name)+' — '+number(w.units)+' шт.').join(' · ')} <Link className="fat-link" href="/supply/stuck">Весь проблемный запас</Link></p></section>;}
