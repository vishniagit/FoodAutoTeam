'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Badge,Button,EntityHeader,Tabs,ErrorState,EmptyState,Skeleton,KpiRow} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
import {download} from '../../lib/csv';
import {HelpHeading} from '../../ui/ContextHelp';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {responseHelpContext} from '../../lib/contextHelp';
export type ChannelStatus='no_card'|'no_stock'|'weaker'|'even'|'few';
export type Side={provider:string;name:string;card:boolean;units:number;revenue:string;price:string|null;buyer_price:string|null;stock:number|null;out:boolean};
export type ChannelItem={id:string;code:string;name:string;photo_url:string|null;status:ChannelStatus;lead:string;lag:string;ratio:number|null;gap_units:number;gap_revenue:string;dearer:number|null;channels:Side[]};
export type Channels={connected:boolean;since:string;until:string;weeks:number;min_units:number;ratio:number;dearer:number;providers:{key:string;name:string}[];statuses:{key:ChannelStatus;name:string;count:number}[];gap_revenue:string;items:ChannelItem[]};
export const TONE:Record<ChannelStatus,string>={no_card:'error',no_stock:'warning',weaker:'warning',even:'neutral',few:'neutral'};
export const MAIN:ChannelStatus[]=['no_card','no_stock','weaker'];
const day=(v:string)=>v.slice(8,10)+'.'+v.slice(5,7);
/** «в 2 раза», «в 2,6 раза», «в 5 раз». */
export const times=(r:number)=>{const n=Math.round(r*10)/10,t=n%10,h=n%100;return number(n)+'\u00a0'+(Number.isInteger(n)&&!(t>=2&&t<=4&&(h<12||h>14))?'раз':'раза');};
/** Table columns, one per marketplace; a marketplace column sorts by units sold there. */
function channelColumns(providers:Channels['providers'],names:Record<string,string>):ColumnDef<ChannelItem>[]{return [
 {id:'name',header:'Товар',accessorFn:i=>i.name+' '+i.code,meta:{help:{id:'sales-channels.638867d5'}},cell:({row:{original:i}})=>{const note=channelNote(i);return <div className="fat-product-cell">{i.photo_url?<Image src={i.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+i.id+'/sales'}>{i.name}</Link><small><Badge tone={TONE[i.status]}>{names[i.status]}</Badge>{note&&<> {note}</>}</small></div></div>;}},
 ...providers.map(p=>({id:'p-'+p.key,header:p.name,accessorFn:(i:ChannelItem)=>i.channels.find(x=>x.provider===p.key)?.units??-1,enableGlobalFilter:false,
  cell:({row:{original:i}}:{row:{original:ChannelItem}})=>{const c=i.channels.find(x=>x.provider===p.key);return c?<span className={c.provider===i.lag&&MAIN.includes(i.status)?'fat-negative':undefined}>{sideLine(c)}</span>:'—';}}) satisfies ColumnDef<ChannelItem>),
 {id:'gap',header:'Разрыв',accessorKey:'gap_units',enableGlobalFilter:false,meta:{numeric:true,help:{id:'sales-channels.3fa8b3cd'}},cell:({row:{original:i}})=>i.gap_units?<>{number(i.gap_units)} шт.<br/><small className="fat-muted">{money(i.gap_revenue)}</small></>:'—'},
];}
/** What lags on the weaker marketplace and what to check there, in words. */
export function channelNote(i:Pick<ChannelItem,'status'|'lead'|'lag'|'ratio'|'dearer'|'channels'>){
 const lead=i.channels.find(c=>c.provider===i.lead),lag=i.channels.find(c=>c.provider===i.lag);if(!lead||!lag)return '';
 if(i.status==='no_card')return `Нет карточки на ${lag.name} — на ${lead.name} ${number(lead.units)} шт. за 4 недели`;
 if(i.status==='no_stock')return `На складах ${lag.name} нет запаса — на ${lead.name} ${number(lead.units)} шт., на ${lag.name} ${number(lag.units)}`;
 if(i.status==='weaker')return (i.ratio?`На ${lag.name} продаж в ${times(i.ratio)} меньше`:`На ${lag.name} продаж нет`)+(i.dearer?` — покупатель платит там на ${number(i.dearer)} % больше`:'');
 return '';}
/** One marketplace's side: units, the buyer price and stock on its warehouses. */
export function sideLine(c:Side){if(!c.card)return 'нет карточки';
 return `${number(c.units)} шт.`+(c.buyer_price?` · ${money(c.buyer_price)}`:'')+(c.stock===0&&!c.out?' · со своего склада':c.stock!==null?` · запас ${number(c.stock)}`:'');}
/** The list as CSV rows. */
export function channelRows(items:ChannelItem[],providers:{key:string;name:string}[],names:Record<string,string>){return [['Артикул','Товар','Сравнение',...providers.flatMap(p=>[p.name+', шт.',p.name+', цена для покупателя',p.name+', запас на складах']),'Разрыв, шт.','Разрыв, ₽','Что проверить'],
 ...items.map(i=>[i.code,i.name,names[i.status],...providers.flatMap(p=>{const c=i.channels.find(x=>x.provider===p.key);return c?[c.card?String(c.units):'нет карточки',c.buyer_price??'',c.stock===null?'':String(c.stock)]:['','',''];}),String(i.gap_units),i.gap_revenue,channelNote(i)])];}
/** How each product sells on WB against Ozon: where it lags and what to check there. */
export function SalesChannels(){const user=useSession(),path=usePathname();const [shown,setShown]=useState<ChannelStatus|'main'|'all'>('main');
 const query=useQuery({queryKey:['sales-channels'],queryFn:()=>api<Channels>('/v2/sales/channels')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Сравнение площадок" description="Где товар продаётся заметно хуже, чем на другой площадке, и что проверить там: карточку, запас, цену"/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.connected||!d.items.length)return <>{header}<Tabs active={path} items={tabs}/><EmptyState title={d.connected?'Продаж за 4 недели нет':'Подключена одна площадка'} description={d.connected?'Продажи WB и Ozon не загружены или товары не связаны с карточками площадок.':'Сравнение появится, когда будут подключены и WB, и Ozon.'} href="/settings/integrations" label="Подключения"/></>;
 const names=Object.fromEntries(d.statuses.map(s=>[s.key,s.name])) as Record<ChannelStatus,string>,count=Object.fromEntries(d.statuses.map(s=>[s.key,s.count])) as Record<ChannelStatus,number>;
 const list=d.items.filter(i=>shown==='all'||(shown==='main'?MAIN.includes(i.status):i.status===shown));
 const NOTE:Record<string,string>={no_card:'продаётся на одной площадке, на другой карточки нет',no_stock:'на складах отстающей площадки пусто',weaker:`на другой площадке продаж в ${d.ratio} раза больше или ещё сильнее`};
 return <>{header}<Tabs active={path} items={tabs}/>
  <KpiRow items={[
   ...MAIN.map(k=>({label:names[k],value:k==='no_card'&&count[k]?<span className="fat-negative">{number(count[k])}</span>:number(count[k]),note:NOTE[k]})),
   {label:`Разрыв за ${d.weeks} недели`,value:money(d.gap_revenue),note:'недостающие штуки на отстающей площадке по её цене'},
  ]} help={{id:'sales-channels.block',context:responseHelpContext(d)}}/>
  <section className="fat-panel fat-flush"><div className="fat-panel-head"><HelpHeading as="h2" help={{id:'sales-channels.5179979d'}}>Товары · {list.length}</HelpHeading><div className="fat-row">
    <div className="fat-chips" role="group" aria-label="Сравнение площадок"><button className="fat-control" aria-pressed={shown==='main'} onClick={()=>setShown('main')}>Заметные</button>{MAIN.filter(k=>count[k]).map(k=><button key={k} className="fat-control" aria-pressed={shown===k} onClick={()=>setShown(k)}>{names[k]} · {count[k]}</button>)}<button className="fat-control" aria-pressed={shown==='all'} onClick={()=>setShown('all')}>Все · {d.items.length}</button></div>
    <Button variant="secondary" onClick={()=>download('sales-channels.csv',channelRows(list,d.providers,names))}>Скачать CSV</Button></div></div>
   {list.length?<DataTable data={list} columns={channelColumns(d.providers,names)} label="Продажи по площадкам" stickyColumn="name" cards="sales" search="Товар или артикул"/>
   :<p className="fat-muted fat-pad">Под этот отбор товаров нет.</p>}</section>
  <p className="fat-muted fat-footnote">Проданные штуки с {day(d.since)} по {day(d.until)} — {d.weeks} полные недели. Цена — сколько в среднем заплатил покупатель за штуку. Запас — сейчас, на складах площадки; товар, который продаётся со своего склада, не считается оставшимся без запаса. «Продаётся хуже» — на другой площадке продаж в {d.ratio} раза больше или ещё сильнее, от {d.min_units} шт.; цена отмечена, если на отстающей площадке она выше на {d.dearer} % и больше. Разрыв в рублях — недостающие штуки по цене продавца на отстающей площадке. Аудитории площадок разные, продажи двигают реклама, акции и рейтинг — это подсказка, а не обещание.</p>
 </>;}
