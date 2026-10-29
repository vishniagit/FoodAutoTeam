'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {dayRange,money,number,timestamp} from '../../lib/format';
import {Badge,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {KpiRow} from '../../ui/KpiRow';
type State={updated_at:string|null;enabled:boolean;error:string|null};
type Period={since:string;until:string}|null;
type YmProduct=Data['products'][number];
const known=(v:number|string|null)=>v===null?undefined:Number(v);
/** Product columns; values not yet received sort last. */
const ymColumns:ColumnDef<YmProduct>[]=[
 {id:'name',header:'Товар',accessorFn:r=>`${r.name} ${r.offer_id}`,cell:({row:{original:row}})=><>{row.sku_id?<Link className="fat-link" href={'/products/'+row.sku_id}>{row.name||row.offer_id}</Link>:row.name||row.offer_id}<small className="fat-row-note">{row.offer_id}{!row.unit_factor_confirmed&&' · единица учёта требует проверки'}</small></>},
 {id:'ordered',header:'Заказано, шт.',accessorKey:'ordered_units',enableGlobalFilter:false,meta:{numeric:true},cell:({row:{original:row}})=>number(row.ordered_units)},
 {id:'available',header:'Доступно, шт.',accessorFn:r=>known(r.available),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true},cell:({row:{original:row}})=>row.available===null?'—':number(row.available)},
 {id:'price',header:'Цена, ₽',accessorFn:r=>known(r.price),sortUndefined:'last',enableGlobalFilter:false,meta:{numeric:true},cell:({row:{original:row}})=>row.price===null?'—':money(row.price)},
];
function modelColumns(stocks:boolean):ColumnDef<Data['models'][number]>[]{return [
 {id:'model',header:'Модель',accessorKey:'model',cell:({row:{original:row}})=><Badge tone="ym">{row.model}</Badge>},
 {id:'orders',header:'Заказы',accessorKey:'orders',enableGlobalFilter:false,cell:({row:{original:row}})=>number(row.orders)},
 {id:'ordered_units',header:'Заказано, шт.',accessorKey:'ordered_units',enableGlobalFilter:false,cell:({row:{original:row}})=>number(row.ordered_units)},
 {id:'cancelled_units',header:'Отменено, шт.',accessorKey:'cancelled_units',enableGlobalFilter:false,cell:({row:{original:row}})=>number(row.cancelled_units)},
 {id:'available',header:'Доступно, шт.',accessorKey:'available',enableGlobalFilter:false,enableSorting:stocks,cell:({row:{original:row}})=>stocks?number(row.available):'—'},
];}
type Data={connected:boolean;business_id:string;account_id:string;shops:{id:number;model:string;name:string}[];
 catalog:State&{offers:number;mapped:number};orders:State&{period:Period;orders:number;ordered_units:number;cancelled_units:number};
 stocks:State&{available:number|null;unknown_rows:number|null;reserve_conflicts:number|null};prices:State&{priced:number;without_price:number|null};
 sales:State&{period:Period;complete:boolean;known_net_amount:string|null;missing_reports:{_model:string;_report_month:string}[]};
 finance?:State&{period:Period;service_cost:string|null;operations:number;settlement_verified:boolean};
 models:{model:string;orders:number;ordered_units:number;cancelled_units:number;available:number}[];
 products:{offer_id:string;name:string;sku_id:string|null;available:number|null;price:string|null;ordered_units:number;unit_factor_confirmed:boolean}[]};
const span=(period:Period)=>period?dayRange(period.since,period.until):'Период ещё не загружен';
export function YandexMarket({embedded=false}:{embedded?:boolean}={}){const query=useQuery({queryKey:['yandex-market-overview'],queryFn:()=>api<Data>('/marketplace-work/yandex/overview'),refetchInterval:60000});
 const header=embedded?<h2>Кабинет Яндекс Маркета · FBS и FBY</h2>:<EntityHeader title="Яндекс Маркет" description="Каталог, заказы, цены и запасы магазинов FBS и FBY" action={<Link className="fat-button fat-button-secondary" href="/tools/marketplace-sources">Управление загрузкой</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;if(query.error)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;if(!d?.connected)return <>{header}<p className="fat-notice">Подготовьте кабинет в управлении загрузкой и проверьте серверные настройки Яндекс Маркета.</p></>;
 return <>{header}<p className="fat-muted">{d.shops.map(shop=>shop.name+' · '+shop.model).join(' / ')} · кабинет {d.business_id}</p>
 <KpiRow items={[
  {label:'Товары кабинета',value:number(d.catalog.offers),note:`Связано с каталогом ${d.catalog.mapped} · обновлено ${timestamp(d.catalog.updated_at)}`},
  {label:'Заказы',value:d.orders.updated_at?number(d.orders.orders):'Нет данных',note:span(d.orders.period)},
  {label:'Доступный запас',value:d.stocks.available===null?'Нет данных':number(d.stocks.available)+' шт.',note:'Резерв, брак и неопределённые остатки исключены',href:'/supply/stock?provider=ym'},
  {label:'Товары с ценой',value:d.prices.updated_at?number(d.prices.priced):'Нет данных',note:`Без установленной цены: ${d.prices.without_price??'нет данных'}`,href:'/sales/prices?provider=ym'},
 ]}/>
 <section className="fat-panel"><h2>Заказы и запасы по модели работы</h2><p className="fat-muted">Заказы за {span(d.orders.period)}. Отмены не включены в заказанные единицы. Заказы не считаются продажами.</p><DataTable data={d.models} columns={modelColumns(!!d.stocks.updated_at)} label="Заказы и запасы по модели работы" stickyHeader={false} rowId={row=>row.model} empty="Заказов и запасов по моделям нет."/></section>
 {(!!d.stocks.reserve_conflicts||!!d.stocks.unknown_rows||d.catalog.mapped<d.catalog.offers)&&<section className="fat-panel"><h2>Проверка данных</h2>{!!d.stocks.reserve_conflicts&&<p>У {d.stocks.reserve_conflicts} складских строк резерв превышает годный запас. Доступность по ним не определена.</p>}{!!d.stocks.unknown_rows&&<p>Источник не подтвердил доступное количество в {d.stocks.unknown_rows} складских строках; они не включены в сумму доступного запаса.</p>}{d.catalog.mapped<d.catalog.offers&&<p>Не сопоставлено товаров: {d.catalog.offers-d.catalog.mapped}. <Link className="fat-link" href="/tools/marketplace-offers">Проверить сопоставление</Link></p>}</section>}
 <section className="fat-panel"><h2>Реализация и услуги</h2><p>Реализация за {span(d.sales.period)}: {d.sales.known_net_amount===null?'отчёт ещё не получен':money(d.sales.known_net_amount)}{d.sales.known_net_amount!==null&&!d.sales.complete&&' — только полученная часть'}.</p>{d.sales.error&&<p className="fat-notice">{d.sales.error}</p>}{d.sales.missing_reports.length>0&&<p>Без подтверждённого отчёта: {d.sales.missing_reports.map(row=>row._model+' '+row._report_month).join(', ')}.</p>}{d.finance&&<><p>Услуги Маркета за {span(d.finance.period)}: {d.finance.service_cost===null?'нет данных':money(d.finance.service_cost)} · операций {number(d.finance.operations)}.</p><p className="fat-muted">Сумма услуг сверена с исходным отчётом. Выплата и прибыль требуют отдельной сверки.</p></>}<Link className="fat-link" href={'/sales/report?provider=ym'+(d.sales.period?'&from='+d.sales.period.since+'&to='+d.sales.period.until:'')}>Открыть отчёт реализации</Link></section>
 <section className="fat-panel"><h2>Товары Яндекс Маркета</h2><p className="fat-muted">Заказанные единицы — за указанный выше период; остаток и цена — последние полученные значения. «—» означает отсутствие подтверждённых данных.</p><DataTable data={d.products} columns={ymColumns} label="Товары Яндекс Маркета" stickyColumn="name" cards="sales" search="Товар или артикул" rowId={r=>r.offer_id}/></section>
 </>;
}
