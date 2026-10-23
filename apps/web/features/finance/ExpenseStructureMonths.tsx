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
 return <section className={s.panel} aria-label="Расходы по месяцам"><HelpHeading as="h2" help={{id:'finance-structure.months'}}>По календарным месяцам</HelpHeading><p>Шкала цвета своя у каждой статьи. Число в ячейке — доля выручки месяца; сумма указана ниже. Разные строки по цвету не сравниваются.</p>
  <div className={s.tableWrap}><table className={s.matrix}><thead><tr><th>Статья</th>{months.map(m=><th key={m.since}>{m.since.slice(0,7)}{m.partial&&<Badge tone="warning">неполный месяц</Badge>}{m.quality.some(q=>q.key==='access:wb')&&<Link className="fat-link" href="/finance/wb">Нет отчёта WB</Link>}</th>)}</tr></thead><tbody>{[...rows.values()].map(row=>{
   const values=months.flatMap(m=>{const v=m.rows.find(r=>r.key===row.key)?.share;return v==null?[]:[Number(v)]}),min=Math.min(...values),max=Math.max(...values);
   return <tr key={row.key}><th>{row.label}<ContextHelp help={structureHelp(data,row)}/></th>{months.map(m=>{const cell=m.rows.find(r=>r.key===row.key),value=cell?.share;const intensity=value==null?0:max===min?12:6+(Number(value)-min)*22/(max-min);
    return <td key={m.since} data-month={m.since.slice(0,7)} data-partial={m.partial} className={cell?.complete?s.heat:s.estimate} style={{'--heat':intensity+'%'} as CSSProperties}>
     <strong>{shareLabel(value)}</strong><small>{cell?.amount==null?'нет данных':helpMoney(cell.amount)}</small>{cell&&!cell.complete&&<small>оценка</small>}{m.partial&&<small>неполный месяц</small>}{m.quality.some(q=>q.key==='access:wb')&&<small><Link className="fat-link" href="/finance/wb">Нет отчёта WB</Link></small>}</td>})}</tr>
  })}</tbody></table></div>
 </section>;
}
