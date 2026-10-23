'use client';
import {Receipt,CheckCheck,CircleHelp} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import {FinancialChart} from './FinancialChart';
import {money} from '../../lib/format';

type Result={totals:{registered:string;mapped:string;unmatched_registered:string}|null;items:{article_code:string;amount:string}[];unmatched:unknown[]};
const titles:Record<string,string>={revenue:'Выручка',returns:'Возвраты',commission:'Комиссия',logistics:'Логистика',storage:'Хранение',penalty:'Штрафы',ads:'Реклама',cost:'Себестоимость',compensation:'Компенсации',other:'Прочее'};
export function mappedArticles(items:Result['items']){
 const sums=new Map<string,number>();
 for(const item of items)sums.set(item.article_code,(sums.get(item.article_code)??0)+Number(item.amount));
 return [...sums].map(([key,amount])=>({name:titles[key]??key,amount})).sort((a,b)=>Math.abs(b.amount)-Math.abs(a.amount));
}
export function ExpenseAnalytics({result}:{result:Result}){
 if(!result.totals)return null;
 return <><MetricTiles label="Сводка разнесения выбранных источников" items={[
  {label:'Зарегистрировано',help:{id:'finance-expense-analytics.b55f5a2f',context:{value:result.totals.registered,unit:'money',rounding:true}} as const,value:money(result.totals.registered),icon:Receipt,tone:'blue',note:'Сумма выбранных финансовых строк со знаком'},
  {label:'Разнесено',help:{id:'finance-expense-analytics.b95e15ab',context:{value:result.totals.mapped,unit:'money',rounding:true}} as const,value:money(result.totals.mapped),icon:CheckCheck,tone:'mint',note:`${result.items.length} строк по явным правилам`},
  {label:'Без разнесения',help:{id:'finance-expense-analytics.12ecb434',context:{value:result.totals.unmatched_registered,unit:'money',rounding:true}} as const,value:money(result.totals.unmatched_registered),icon:CircleHelp,tone:result.unmatched.length?'amber':'mint',note:`${result.unmatched.length} строк требуют проверки`},
 ]} help={{id:'finance-expense-analytics.block'}}/><FinancialChart title="Разнесённые суммы по статьям" description="Предпросмотр по выбранным источникам и периоду" rows={mappedArticles(result.items)} empty="В выбранных источниках нет разнесённых статей." note="Суммы показаны со знаком источника: отрицательные — списания и возвраты выручки, положительные — начисления. Это предпросмотр; полнота расходов компании не подтверждена." help={{id:'finance-expense-analytics.7d8ffd93'}}/></>;
}
