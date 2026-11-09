'use client';
import type {CSSProperties} from 'react';
import Link from 'next/link';
import {Badge} from '../../ui';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {helpMoney} from '../../lib/contextHelp';
import {shareLabel,structureHelp,type ExpenseStructureReport} from './expenseStructure';
import s from './ExpenseStructure.module.css';
export function ExpenseStructureMonths({data}:{data:ExpenseStructureReport}){
 const months=data.months??[],rows=new Map(months.flatMap(m=>m.rows.map(row=>[row.key,row] as const)));
 const qualityHref=(item:{key:string;href?:string})=>item.href??(item.key==='access:wb'?'/finance/wb':undefined);
 const incomplete=months.filter(month=>month.partial||month.quality.length>0);
 return <section className={s.panel} aria-label="Расходы по месяцам"><HelpHeading as="h2" help={{id:'finance-structure.months'}}>По календарным месяцам</HelpHeading><p>Шкала цвета своя у каждой статьи. Число в ячейке — доля выручки месяца; сумма указана ниже. Разные строки по цвету не сравниваются.</p>
  {incomplete.length>0&&<aside className={s.monthQuality} aria-label="Полнота данных по месяцам"><h3>Полнота данных по месяцам</h3><ul>{incomplete.map(month=><li key={month.since}><strong>{month.since.slice(0,7)}</strong>{month.partial&&<Badge tone="warning">неполный месяц</Badge>}<ul>{[...new Map(month.quality.map(item=>[item.key,item])).values()].map(item=><li key={item.key}>{qualityHref(item)?<Link className="fat-link" href={qualityHref(item)!}>{item.title}</Link>:item.title}</li>)}</ul></li>)}</ul></aside>}
  <div className={s.tableWrap}><table className={s.matrix}><thead><tr><th>Статья</th>{months.map(m=><th key={m.since}>{m.since.slice(0,7)}</th>)}</tr></thead><tbody>{[...rows.values()].map(row=>{
   const values=months.flatMap(m=>{const v=m.rows.find(r=>r.key===row.key)?.share;return v==null?[]:[Number(v)]}),min=Math.min(...values),max=Math.max(...values);
   return <tr key={row.key}><th>{row.label}<ContextHelp help={structureHelp(data,row)}/></th>{months.map(m=>{const cell=m.rows.find(r=>r.key===row.key),value=cell?.share;const intensity=value==null?0:max===min?12:6+(Number(value)-min)*22/(max-min);
    return <td key={m.since} data-month={m.since.slice(0,7)} data-partial={m.partial} className={cell?.complete?s.heat:s.estimate} style={{'--heat':intensity+'%'} as CSSProperties}>
     <strong>{shareLabel(value)}</strong><small>{cell?.amount==null?'нет данных':helpMoney(cell.amount)}</small>{cell&&!cell.complete&&<small>оценка</small>}</td>})}</tr>
  })}</tbody></table></div>
 </section>;
}
