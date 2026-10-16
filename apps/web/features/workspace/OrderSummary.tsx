import {Package,Clock,Truck} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {number} from '../../lib/format';
import {orderSummary,type OrderSummaryRow} from './supplyAnalytics';

export function OrderSummary({rows,asOf}:{rows:OrderSummaryRow[];asOf:string}){
 const s=orderSummary(rows,asOf);
 return <MetricTiles label="Обязательства по текущей странице заказов" items={[
  {label:'Открытые заказы',value:number(s.open),icon:Truck,tone:'blue',note:'Утверждённые и в пути · на текущей странице'},
  {label:'Осталось получить',value:number(s.outstanding)+' шт.',icon:Package,tone:'violet',note:s.unknown?`${s.unknown} заказов без данных об остатке`:'По открытым заказам текущей страницы'},
  {label:'Просроченные поставки',value:number(s.overdue),icon:Clock,tone:s.overdue?'rose':'mint',note:'По дате среза · на текущей странице'},
 ]}/>;
}
