'use client';
import {ChartNoAxesCombined,TrendingDown,Percent} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {FinancialChart} from './FinancialChart';
import {number} from '../../lib/format';

type UnitRow={id:string;name:string;provider:string;profit?:string|null;margin?:number|null;includes_logistics:boolean};
export function unitSummary(items:UnitRow[]){
 const known=items.filter(p=>p.profit!=null);
 const margins=known.filter(p=>p.margin!=null);
 return {known,unknown:items.length-known.length,profitable:known.filter(p=>Number(p.profit)>0).length,losses:known.filter(p=>Number(p.profit)<0).length,lowMargin:margins.filter(p=>p.margin!<10).length,
  ranking:[...margins].sort((a,b)=>a.margin!-b.margin!).slice(0,6).map(p=>({name:`${p.name} · ${p.provider==='wb'?'WB':p.provider==='ozon'?'Ozon':p.provider}`,amount:Number(p.profit)}))};
}
export function UnitAnalytics({items}:{items:UnitRow[]}){
 const s=unitSummary(items);
 return <><MetricTiles label="Рентабельность товаров по фильтру" items={[
  {label:'Прибыльные предложения',value:number(s.profitable),icon:ChartNoAxesCombined,tone:'mint',note:`из ${s.known.length} с рассчитанной прибылью · ${s.unknown} без расчёта`},
  {label:'Убыточные предложения',value:number(s.losses),icon:TrendingDown,tone:s.losses?'rose':'mint',note:'Прибыль с одной единицы ниже нуля'},
  {label:'Маржа ниже 10 %',value:number(s.lowMargin),icon:Percent,tone:s.lowMargin?'amber':'mint',note:'Включая убыточные предложения'},
 ]}/><FinancialChart title="Товары с самой низкой маржой" description="До 6 предложений по возрастанию маржи · на графике прибыль с одной единицы, ₽" rows={s.ranking} empty="Нет предложений с рассчитанной маржой. Укажите себестоимость и загрузите продажи." note={'Показатели учитывают фильтр площадки и поиск ниже. Один товар на разных площадках — отдельные предложения.'+(items.some(p=>!p.includes_logistics)?' Для части предложений логистика не загружена; прибыль предварительная.':'')}/></>;
}
