'use client';
import {useState} from 'react';
import Link from 'next/link';
import {Badge,Button,Select} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {PnlReadinessSummary} from './PnlReadiness';
import {monthName,type PnlReport} from './pnl';
import s from './PnlSheet.module.css';

export function PnlSheetReadiness({reports,dirtyMonths}:{reports:PnlReport[];dirtyMonths:Set<string>}){
 const [open,setOpen]=useState(false),[month,setMonth]=useState(reports.at(-1)?.month??'');
 const selected=reports.find(report=>report.month===month)??reports.at(-1);
 const incomplete=reports.filter(report=>!report.totals.find(total=>total.key==='net_profit')?.complete).length;
 return <><div className={s.notice} role="region" aria-label="Контроль финансовых данных"><div className={s.actions}>
  <Badge tone={incomplete?'warning':'info'}>{incomplete?'Неполные итоги: '+incomplete+' из '+reports.length+' месяцев':'Итоги заполнены: '+reports.length+' месяцев'}</Badge>
  <Button type="button" variant="secondary" onClick={()=>setOpen(true)}>Источники, заполнение и сверка</Button>
 </div><p className={s.muted}>По сохранённым данным: для каждого месяца доступны состояния загрузок, проверки заполнения, сверки и закрытия.</p></div>
 <GuardedDialog open={open} side title="Достоверность данных P&L" onOpenChange={setOpen}><div className={s.inspector}>
  <Select label="Месяц проверки P&L" value={selected?.month??''} onChange={event=>setMonth(event.target.value)}>{reports.map(report=><option key={report.month} value={report.month}>{monthName(report.month)}</option>)}</Select>
  {selected&&<>{selected.readiness?<PnlReadinessSummary data={selected} dirty={dirtyMonths.has(selected.month)}/>:<p>Состояние проверки для этого месяца не получено. Обновите источники таблицы.</p>}
   <Link className="fat-link" href={'/finance/pnl/readiness?month='+selected.month}>Открыть проверку и закрытие месяца</Link>
  </>}
 </div></GuardedDialog></>;
}
