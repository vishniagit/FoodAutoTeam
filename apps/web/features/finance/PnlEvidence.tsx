'use client';
import {useState,type ReactNode} from 'react';
import Link from 'next/link';
import {Badge,Dialog} from '../../ui';
import {helpMoney} from '../../lib/contextHelp';
import type {PnlReport,PnlRow,PnlTotal,PnlIssue} from './pnl';
import styles from './Pnl.module.css';

export function pnlHref(href:string,data:PnlReport,code?:string){
 const url=new URL(href,'https://pnl.local');
 if(url.pathname==='/finance/pnl'||url.pathname.startsWith('/finance/pnl/'))url.searchParams.set('month',data.month);
 if(url.pathname==='/finance/pnl/manual'&&code)url.hash='pnl-field-'+code;
 return url.pathname+url.search+url.hash;
}
export function pnlState(row:PnlRow){return row.status??(row.complete?/^-?0(?:\.0+)?$/.test(row.amount??'')?'confirmed_zero':'complete':row.amount===null?'missing':'partial')}
export function PnlState({row}:{row:PnlRow}){
 const state=pnlState(row),label={missing:'Нет данных',partial:'Частичные данные',complete:'Подтверждено',confirmed_zero:'Ноль подтверждён'}[state];
 return <Badge tone={state==='missing'?'danger':state==='partial'?'warning':'success'}>{label}</Badge>;
}
export function PnlIssues({issues,data,code}:{issues?:PnlIssue[];data:PnlReport;code?:string}){
 return issues?.length?<ul className={styles.issues}>{issues.map(issue=><li key={issue.code}>{issue.title} <Link className="fat-link" href={pnlHref(issue.href,data,code)}>Проверить</Link></li>)}</ul>:null;
}
export function PnlMissing({data}:{data:PnlReport}){
 const missing=data.rows.filter(row=>!row.complete),empty=missing.filter(row=>row.amount===null),partial=missing.length-empty.length;
 const manual=data.rows.filter(row=>row.complete&&row.manual.mode!=='auto'&&!row.auto.complete).length;
 if(!missing.length)return <div className={styles.coverage}><Badge tone="success">Все статьи P&L подтверждены</Badge>{manual>0&&<span>Ручным итогом или дополнением: {manual}. Неполные автоматические источники показаны на вкладке «Из системы».</span>}</div>;
 const first=missing.slice(0,4),remaining=missing.slice(4);
 const item=(row:PnlRow)=><li key={row.code} className={styles.gap} data-state={pnlState(row)}><div><strong>{row.label}</strong><PnlState row={row}/><p>{row.issues?.[0]?.title??row.auto.issues?.[0]?.title??row.auto.source}</p></div><Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Заполнить</Link></li>;
 return <section className={'fat-panel '+styles.missing} aria-label="Недостающие данные P&L"><h2>Чего не хватает для полного расчёта</h2><p>По сохранённым данным подтверждено статей: {data.rows.length-missing.length} из {data.rows.length}. <span>Нет данных: {empty.length}. Частичные данные: {partial}.</span></p><p className="fat-muted">Пустая сумма означает, что данных ещё нет. Ноль означает отсутствие операции только после подтверждения. Откройте выкладку суммы, чтобы увидеть источник и причину пробела.</p><ul className={styles.gaps}>{first.map(item)}</ul>{remaining.length>0&&<details><summary>Остальные статьи для проверки: {remaining.length}</summary><ul className={styles.gaps}>{remaining.map(item)}</ul></details>}</section>;
}
export function PnlExplain({data,row,total,children}:{data:PnlReport;row?:PnlRow;total?:PnlTotal;children?:ReactNode}){
 const [open,setOpen]=useState(false),label=row?.label??total!.label;
 return <><button type="button" className={styles.valueButton} aria-label={'Выкладка: '+label} onClick={()=>setOpen(true)}>{children??'Выкладка'}</button><Dialog open={open} onOpenChange={setOpen} title={'Выкладка: '+label} side><div className={styles.evidence}><p>{data.since} — {data.until} · данные на {data.as_of}{data.status==='closed'?' · зафиксированный срез':''}</p>{row?<RowEvidence data={data} row={row}/>:<TotalEvidence data={data} total={total!}/>}</div></Dialog></>;
}
function RowEvidence({data,row}:{data:PnlReport;row:PnlRow}){
 const mode=row.manual.mode;
 return <><div className={styles.result}><span>Входит в P&L</span><strong>{row.amount===null?'Нет данных':helpMoney(row.amount)}</strong><PnlState row={row}/><span>{row.sign<0?'Вычитается из результата':'Прибавляется к результату'}</span></div><PnlIssues issues={row.issues} data={data} code={row.code}/>
 <h3>Как получен итог</h3><p className={styles.equation}>{mode==='replace'?<>Итог вручную {helpMoney(row.manual.amount)} = {row.amount===null?'неизвестно':helpMoney(row.amount)}</>:<>{row.auto.amount===null?'Нет суммы из системы':helpMoney(row.auto.amount)}{mode==='add'&&<> + {helpMoney(row.manual.amount)} вручную</>} = {row.amount===null?'неизвестно':helpMoney(row.amount)}</>}</p><p>{mode==='replace'?'Ручная сумма заменяет итог статьи. Значение автоматического источника не прибавляется.':mode==='add'?'Добавлена только сумма, которой ещё нет в автоматическом источнике.':'Использована сумма автоматического источника.'}</p>
 {mode!=='auto'&&<section><h3>Ручное основание</h3><p>{row.manual.source_note||'Основание не указано'}</p><Badge tone={row.manual.verified?'success':'warning'}>{row.manual.verified?'Проверка подтверждена':'Ручная сумма ещё не проверена'}</Badge><p><Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Открыть ручную статью</Link></p></section>}
 <section><h3>Автоматический источник</h3><p>{row.auto.source}</p><p>{row.auto.calculation}</p><p>Сумма источника: <strong>{row.auto.amount===null?'Нет данных':helpMoney(row.auto.amount)}</strong> · {row.auto.complete?'данные подтверждены':'источник неполный'}</p><PnlIssues issues={row.auto.issues} data={data} code={row.code}/><Link className="fat-link" href={pnlHref(row.auto.href,data,row.code)}>Открыть исходные данные за период</Link></section>
 {!!row.auto.details?.length&&<section><h3>Состав суммы из системы</h3><div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Источник / статья</th><th>Сумма</th></tr></thead><tbody>{row.auto.details.map((part,i)=><tr key={i} data-state={part.amount===null?'missing':undefined}><th>{part.href?<Link className="fat-link" href={pnlHref(part.href,data)}>{part.label}</Link>:part.label}{part.note&&<small className="fat-row-note">{part.note}</small>}</th><td>{part.amount===null?'Нет данных':helpMoney(part.amount)}</td></tr>)}</tbody></table></div></section>}{row.auto.details_note&&<p className="fat-muted">{row.auto.details_note}</p>}
 </>;
}
export function TotalEvidence({data,total}:{data:PnlReport;total:PnlTotal}){
 const terms=total.row_codes?.map(code=>data.rows.find(row=>row.code===code)).filter((row):row is PnlRow=>!!row)??[];
 return <><p>{total.formula}</p>{terms.length>0&&<div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Слагаемое</th><th>Направление</th><th>Сумма</th><th>Данные</th></tr></thead><tbody>{terms.map(row=><tr key={row.code} data-state={pnlState(row)}><th>{row.label}<small className="fat-row-note">{row.manual.mode==='replace'?'Ручной итог':row.manual.mode==='add'?'Система + ручное дополнение':'Из системы'}</small></th><td>{row.sign<0?'−':'+'}</td><td>{row.amount===null?'Нет данных':helpMoney(row.amount)}</td><td><PnlState row={row}/>{!row.complete&&<Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Заполнить</Link>}</td></tr>)}</tbody></table></div>}
 <p><strong>{total.label}: {total.amount===null?'не подтверждено':helpMoney(total.amount)}</strong></p>{!total.complete&&<p className="fat-notice">{total.known_count===0?'Нет сумм для предварительного подсчёта.':<>Арифметика только по заполненным строкам: {helpMoney(total.draft_amount)}.</>} Недостающие строки не считаются нулями. Полный результат появится после их заполнения и проверки.</p>}</>;
}
