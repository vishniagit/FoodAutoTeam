import {Package,Clock,Truck} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {number} from '../../lib/format';
import {orderSummary,type OrderSummaryRow} from './supplyAnalytics';

export function OrderSummary({rows,asOf}:{rows:OrderSummaryRow[];asOf:string}){
 const s=orderSummary(rows,asOf);
 return <MetricTiles label="Обязательства по текущей странице заказов" items={[
  {label:'Открытые заказы',help:{id:'workspace-order-summary.19fa1a2c',context:{value:s.open,unit:'number'}} as const,value:number(s.open),icon:Truck,tone:'blue',note:'Утверждённые и в пути · на текущей странице'},
  {label:'Осталось получить',help:{id:'workspace-order-summary.b2830d39'} as const,value:number(s.outstanding)+' шт.',icon:Package,tone:'violet',note:s.unknown?`${s.unknown} заказов без данных об остатке`:'По открытым заказам текущей страницы'},
  {label:'Просроченные поставки',help:{id:'workspace-order-summary.cd08828d',context:{value:s.overdue,unit:'number'}} as const,value:number(s.overdue),icon:Clock,tone:s.overdue?'rose':'mint',note:'По дате среза · на текущей странице'},
 ]} help={{id:'workspace-order-summary.block'}}/>;
}
