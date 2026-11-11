'use client';
import {useState,type ReactNode} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download,decimal} from '../../lib/csv';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import ops from './SupplyOperations.module.css';
import {SupplyChips} from './SupplyWorkspace';
import {responseHelpContext} from '../../lib/contextHelp';
export type Band='unknown'|'fast'|'normal'|'slow'|'stuck';
type Split={units:number|null;products:number;value:string|null};
export type BandRow={band:Band;name:string;units:number|null;products:number;value:string|null;channels:Record<'wb'|'ozon',Split>};
export type TurnItem={id:string;code:string;name:string;photo_url:string|null;provider:'wb'|'ozon'|'ym';available:number|null;daily:string|null;daily_own:string|null;days:number|null;band:Band;price:string|null;value:string|null;quantity_complete?:boolean;next_action?:{label:string;href:string}|null};
export type Turnover={sources:{provider:string;name:string}[];missing:string[];price_days:number;value_known:boolean;can_value?:boolean;quantity_complete?:boolean;known_value?:string|null;units:number|null;value:string|null;bands:BandRow[];items:TurnItem[]};
export const TONE:Record<Band,string>={unknown:'warning',fast:'success',normal:'neutral',slow:'warning',stuck:'error'};
/** Short band names for the table: a badge does not wrap on a phone. */
export const SHORT:Record<Band,string>={unknown:'Проверить',fast:'Быстро',normal:'Нормально',slow:'Медленно',stuck:'Стоит'};
const SHOPS={wb:'WB',ozon:'Ozon',ym:'Яндекс Маркет'};
/** Days of cover in words, short enough for a number column; none — no sales from the marketplace's warehouses. */
export function lasts(i:Pick<TurnItem,'days'|'quantity_complete'>){if(i.quantity_complete===false)return 'не подтверждено';if(i.days===null)return 'не продаётся';return i.days>365?'больше года':'на '+number(i.days)+' дн.';}
/** The share of the total, in whole percent. */
export const part=(v:string|number|null,total:string|number|null)=>v===null||total===null?'—':!v||!total||!Number(total)?'0 %':Math.round(Number(v)*100/Number(total))+' %';
/** The list as CSV rows. */
export function turnRows(items:TurnItem[],names:Record<Band,string>){return [['Артикул','Товар','Площадка','Запас, шт.','Продажи со складов площадки в день, шт.','Хватит, дней','Скорость','Цена продажи, ₽','По цене продажи, ₽'],
 ...items.map(i=>[i.code,i.name,SHOPS[i.provider],i.available===null?'':String(i.available),i.daily===null?'':decimal(i.daily),i.days===null?'':String(i.days),names[i.band],i.price??'',i.value??''])];}
const BAND_ORDER:Record<Band,number>={unknown:-1,fast:0,normal:1,slow:2,stuck:3};
/** Table columns; sorting by cover puts items that do not sell last. */
function turnColumns(valueKnown:boolean):ColumnDef<TurnItem>[]{return [
 {id:'name',header:'Товар',accessorFn:i=>i.name+' '+i.code,meta:{help:{id:'supply-turnover.638867d5'}},cell:({row:{original:i}})=><div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id+'/stock'}>{i.name}</Link><small>{i.code}</small></div></div>},
 {id:'provider',header:'Площадка',accessorFn:i=>SHOPS[i.provider],meta:{help:{id:'supply-turnover.bf4f87eb'}}},
 {id:'available',header:'Запас',accessorKey:'available',meta:{numeric:true,help:{id:'supply-turnover.702bb11f'}},cell:({row:{original:i}})=><>{number(i.available)} шт.</>},
 {id:'daily',header:'Продажи в день',accessorFn:i=>i.daily===null?undefined:Number(i.daily),meta:{numeric:true,help:{id:'supply-turnover.fef8e683'}},cell:({row:{original:i}})=><>{i.daily===null?'—':decimal(i.daily)}{i.daily_own!==null&&Number(i.daily_own)>0&&<><br/><small className="fat-muted">из них со своего склада {decimal(i.daily_own)}</small></>}</>},
 {id:'days',header:'Хватит',accessorFn:i=>i.days??Infinity,enableGlobalFilter:false,meta:{numeric:true,help:{id:'supply-turnover.5cb43d6b'}},cell:({row:{original:i}})=>lasts(i)},
 {id:'band',header:'Скорость',accessorFn:i=>BAND_ORDER[i.band],enableGlobalFilter:false,meta:{help:{id:'supply-turnover.09625bf0'}},cell:({row:{original:i}})=><><span className={ops.state} data-tone={TONE[i.band]}><i aria-hidden="true"/>{SHORT[i.band]}</span>{i.next_action&&<Link className="fat-link" href={i.next_action.href}>{i.next_action.label}</Link>}</>},
 ...(valueKnown?[{id:'value',header:'По цене продажи',accessorFn:(i:TurnItem)=>i.value?Number(i.value):-1,enableGlobalFilter:false,meta:{numeric:true,help:{id:'supply-turnover.7ba78d68'}},cell:({row:{original:i}}:{row:{original:TurnItem}})=>i.value?money(i.value):<span className="fat-muted">сумма неизвестна</span>} satisfies ColumnDef<TurnItem>]:[]),
];}
/** How fast marketplace stock turns and how much money sits in it, by band of days of cover. */
export function StockTurnover(){const user=useSession(),path=usePathname();const [band,setBand]=useState<Band|''>(''),[shop,setShop]=useState<'wb'|'ozon'|'ym'|''>('');
 const query=useQuery({queryKey:['supply-turnover'],queryFn:()=>api<Turnover>('/v2/supply/turnover')});
 const tabs=routes.filter(i=>(i.href==='/supply'||i.href.startsWith('/supply/'))&&allowed(i,user.permissions)).map(i=>i.href==='/supply'?{...i,label:'Что заказать'}:i);
 const head=(menu?:ReactNode)=><EntityHeader title="Оборачиваемость запаса" description="Как быстро уходит запас со складов площадок и сколько денег в нём лежит" menu={menu}/>,header=head();
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title="Запаса на складах площадок нет" description="Остатки WB и Ozon не загружены или на складах площадок ничего не лежит." href="/settings/integrations" label="Подключения"/></>;
 const names=Object.fromEntries(d.bands.map(b=>[b.band,b.name])) as Record<Band,string>,stuck=d.bands.find(b=>b.band==='stuck')!;
 const shown=d.items.filter(i=>(!band||i.band===band)&&(!shop||i.provider===shop));
 return <>{head(<Button variant="ghost" onClick={event=>{download('stock-turnover.csv',turnRows(shown,names));event.currentTarget.closest('details')?.removeAttribute('open');}}>Скачать CSV</Button>)}<Tabs active={path} items={tabs}/>
  {d.quantity_complete===false&&<p className="fat-notice">Итоги предварительные: проверьте комплектацию предложений. Неизвестные количества не включаются в подтверждённый итог.</p>}{d.can_value&&d.value===null&&<p className="fat-muted">Полная оценка неизвестна. По рассчитанным позициям: {money(d.known_value??null)}.</p>}{d.missing.length>0&&<p className="fat-notice">Остатки не загружаются: {d.missing.join(', ')} — их запаса здесь нет.</p>}
  <KpiRow items={[
   {label:'На складах площадок',help:{id:'supply-turnover.456ebe1a'} as const,value:number(d.units)+' шт.',note:d.value!==null?'≈ '+money(d.value)+' по цене продажи':`${number(d.items.length)} позиций`},
   ...d.bands.map(b=>({label:b.name,value:d.value!==null?money(b.value):number(b.units)+' шт.',note:`${d.value!==null?`${part(b.value,d.value)} денег в запасе · ${number(b.units)} шт.`:`${part(b.units,d.units)} запаса`} · ${number(b.products)} поз.`})),
  ]} help={{id:'supply-turnover.block',context:responseHelpContext(d)}}/>
  <div className="fat-split" aria-hidden="true">{d.bands.map(b=><span key={b.band} style={{flexGrow:Number(d.value!==null?b.value:b.units)||0,background:{fast:'var(--chart-2)',normal:'var(--chart-4)',slow:'var(--chart-3)',stuck:'var(--chart-5)',unknown:'var(--chart-3)'}[b.band]}}/>)}</div>
  {stuck.units!==null&&stuck.units>0&&<p className={ops.lead} data-help-anchor>{d.value!==null?`${money(stuck.value)} (${part(stuck.value,d.value)})`:`${number(stuck.units)} шт.`} — запас, которого хватит больше чем на 120 дней или который не продаётся{(stuck.channels.wb.units??0)>(stuck.channels.ozon.units??0)?', почти весь на WB':''}. Разобрать: {(stuck.channels.wb.units??0)>0&&<Link className="fat-link" href="/supply/wb">склады WB</Link>}{(stuck.channels.ozon.units??0)>0&&<>{(stuck.channels.wb.units??0)>0?' · ':''}<Link className="fat-link" href="/supply/stuck">проблемный запас Ozon</Link></>}<ContextHelp help={{id:'supply-turnover.50e0cff9'}}/></p>}
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'supply-turnover.5179979d'}}>Товары · {shown.length}</HelpHeading><div className="fat-row">
    <SupplyChips label="Скорость" value={band} onChange={setBand} options={[['','Все'],...d.bands.filter(b=>b.products).map(b=>[b.band,b.name+' · '+b.products] as const)]}/>
    <SupplyChips label="Площадка" value={shop} onChange={setShop} options={[['','Обе'],['wb','WB'],['ozon','Ozon'],['ym','Яндекс Маркет']]}/></div></div>
   {shown.length?<DataTable data={shown} columns={turnColumns(d.can_value??d.value_known)} label="Оборачиваемость по товарам" stickyColumn="name" cards="sales" search="Товар или артикул"/>
   :<EmptyState title="Товаров по фильтру нет" description="Измените площадку или скорость оборачиваемости." action={<Button variant="secondary" onClick={()=>{setBand('');setShop('');}}>Сбросить фильтры</Button>}/>}</section>
  <p className="fat-muted fat-footnote">Запас — на складах WB и Ozon (на WB одним числом по всем складам). «Хватит» — запас, делённый на продажи со складов площадки за последние 28 дней: продажи со своего склада этот запас не расходуют. {d.value_known?`Деньги — запас по средней цене продажи товара на этой площадке за ${d.price_days} дней с учётом возвратов: столько он принесёт, а не столько стоил. `:''}Свой склад здесь не учитывается: его остатков в системе нет. Медленный запас — кандидат на акцию или скидку, пока у товара не вышел срок годности, и повод не довозить его, пока он не продастся.</p>
 </>;}
