'use client';
import {ShoppingBag,Clock,Handshake} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {AnalyticsBarChart} from '../../ui/AnalyticsBarChart';
import {number} from '../../lib/format';
import {supplyAnalytics,type SupplyProduct} from './supplyAnalytics';

export function SupplyAnalytics({items}:{items:SupplyProduct[]}){
 const s=supplyAnalytics(items);
 return <><MetricTiles label="Приоритеты закупок" items={[
  {label:'Всего к закупке',help:{id:'workspace-supply-analytics.3cd9c5f3'} as const,value:number(s.quantity)+' шт.',icon:ShoppingBag,tone:'violet',note:'По товарам с рассчитанной рекомендацией'},
  {label:'Запас закончится к поставке',help:{id:'workspace-supply-analytics.3cd9ccf2',context:{value:s.urgent,unit:'number'}} as const,value:number(s.urgent),icon:Clock,tone:s.urgent?'rose':'mint',note:'Запас в днях не превышает срока поставки'},
  {label:'Нужен поставщик',help:{id:'workspace-supply-analytics.7de0fa24',context:{value:s.noSupplier,unit:'number'}} as const,value:number(s.noSupplier),icon:Handshake,tone:s.noSupplier?'amber':'mint',note:'Среди товаров, которые нужно заказать'},
 ]} help={{id:'workspace-supply-analytics.block'}}/><AnalyticsBarChart title="Запас и срок поставки" description="До 6 товаров к закупке с наименьшим запасом времени до поставки" rows={s.ranking} unit="days" valueLabel="Хватит запаса" comparisonLabel="Срок поставки" empty="Нет товаров к закупке с известным запасом в днях." note="Красным отмечен запас, который закончится к сроку поставки. Товары без расчёта запаса не включены. График показывает все рекомендации; список ниже можно отфильтровать." help={{id:'workspace-supply-analytics.3498feaf'}}/></>;
}
