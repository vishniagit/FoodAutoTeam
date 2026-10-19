'use client';
import {AnalyticsBarChart} from '../../ui/AnalyticsBarChart';

export type ChartRow={name:string;amount:number;color?:string};
export function FinancialChart({title,description,rows,empty='Нет данных для графика.',note,precision=0}:{title:string;description:string;rows:ChartRow[];empty?:string;note?:string;precision?:number}){
 return <AnalyticsBarChart title={title} description={description} rows={rows.map(p=>({name:p.name,value:p.amount,color:p.color}))} unit="money" valueLabel="Сумма" empty={empty} note={note} moneyFractionDigits={precision}/>;
}
