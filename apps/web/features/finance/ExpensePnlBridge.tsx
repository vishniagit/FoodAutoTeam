'use client';
import Link from 'next/link';
import {Badge} from '../../ui';
import {helpMoney} from '../../lib/contextHelp';
import type {ExpenseStructureReport} from './expenseStructure';
import s from './LinkedFinanceSources.module.css';
type Bridge=NonNullable<ExpenseStructureReport['pnl_bridge']>;
const money=(value:string|null)=>value==null?'Не подтверждено':helpMoney(value);
export function ExpensePnlBridge({data}:{data:Bridge}){
 const closed=data.basis==='closed_pnl_snapshot';
 return <section className={s.panel} aria-label="Связь структуры с P&L"><div className={s.head}><h2>Связь с P&L</h2><Badge tone={closed?'neutral':data.complete?'success':'warning'}>{closed?'Закрытый снимок':data.complete?'Расчёт полный':'Нужна сверка'}</Badge></div>
  <p className={s.muted}>{data.note}</p><dl className={s.facts}><div><dt>{closed?'Сохранённая прибыль P&L':'Прибыль в P&L за месяц'}</dt><dd>{money(data.pnl_net_profit)}</dd></div><div><dt>{closed?'Итог снимка':'Текущий расчёт P&L'}</dt><dd>{money(data.draft_net_profit)}</dd></div></dl>
  {!closed&&<p className={s.notice}>Структура показывает начисления по общим источникам до ручных поправок P&L. Платёж сам по себе не подтверждает расход месяца.</p>}
  <details className={s.group}><summary>Сравнить статьи с P&L</summary><ul className={s.rows}>{data.rows.map(row=><li key={row.code} className={s.row}><strong>{row.label}</strong><dl className={s.facts}><div><dt>Общее автоматическое основание</dt><dd>{money(row.automatic_amount)}</dd></div><div><dt>В P&L</dt><dd>{money(row.pnl_amount)}</dd></div><div><dt>Ручная поправка</dt><dd>{money(row.manual_effect)}</dd></div></dl>{!row.complete&&<p className={s.muted}>Статья требует проверки.</p>}</li>)}</ul></details>
  <Link className="fat-link" href={data.href}>Открыть P&L за этот месяц</Link>
 </section>;
}
