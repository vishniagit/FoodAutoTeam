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
 const state=pnlState(row),label=row.manual.mode!=='auto'&&!row.manual.verified?'Не проверено':{missing:'Нет данных',partial:'Частичные данные',complete:'Подтверждено',confirmed_zero:'Ноль подтверждён'}[state];
 // A quiet dot and label: status supports the figures instead of competing with them.
 return <span className={styles.state} data-tone={row.manual.mode!=='auto'&&!row.manual.verified?'info':state==='missing'?'danger':state==='partial'?'warning':'success'}>{label}</span>;
}
export function PnlIssues({issues,data,code}:{issues?:PnlIssue[];data:PnlReport;code?:string}){
 return issues?.length?<ul className={styles.issues}>{issues.map(issue=><li key={issue.code}>{issue.title} <Link className="fat-link" href={pnlHref(issue.href,data,code)}>Проверить</Link></li>)}</ul>:null;
}
export function PnlExplain({data,row,total,children,stale=false}:{data:PnlReport;row?:PnlRow;total?:PnlTotal;children?:ReactNode;stale?:boolean}){
 const [open,setOpen]=useState(false),label=row?.label??total!.label;
 return <><button type="button" className={styles.valueButton} aria-label={'Выкладка: '+label} onClick={()=>setOpen(true)}>{children??'Выкладка'}</button><Dialog open={open} onOpenChange={setOpen} title={'Выкладка: '+label} side><div className={styles.evidence}>{stale&&<p className={styles.notice}>В строке есть несохранённые правки. Здесь показан последний сохранённый результат.</p>}<p>{data.since} — {data.until} · данные на {data.as_of}{data.status==='closed'?' · зафиксированный срез':''}</p>{row?<RowEvidence data={data} row={row}/>:<TotalEvidence data={data} total={total!}/>}</div></Dialog></>;
}
function RowEvidence({data,row}:{data:PnlReport;row:PnlRow}){
 const mode=row.manual.mode;
 return <><div className={styles.result}><span>{row.contributing===false?'В том числе — уже учтено':'Входит в P&L'}</span><strong>{row.amount===null?'Нет данных':helpMoney(row.amount)}</strong><PnlState row={row}/><span>{row.contributing===false?'Не изменяет прибыль повторно':row.sign<0?'Вычитается из результата':'Прибавляется к результату'}</span></div>
 <section><h3>Расчёт</h3><p className={styles.equation}>{mode==='replace'?<>Итог вручную: {helpMoney(row.manual.amount)}</>:mode==='add'?<>{row.auto.amount===null?'Нет суммы из системы':helpMoney(row.auto.amount)} + {helpMoney(row.manual.amount)} вручную = {row.amount===null?'неизвестно':helpMoney(row.amount)}</>:<>Из системы: {row.auto.amount===null?'нет данных':helpMoney(row.auto.amount)}</>}</p>{mode!=='auto'&&<p>{row.custom?row.custom.effect==='detail'?'Расшифровка уже включена в основную статью. В слагаемые прибыли повторно не входит.':'Дополнительная сумма учитывается отдельно от основной статьи. Убедитесь, что её ещё нет в источнике.':mode==='replace'?'Ручная сумма заменяет итог статьи. Автоматическая сумма не прибавляется.':'Дополнение прибавляется к сумме автоматического источника.'}</p>}</section>

 {mode!=='auto'&&<section><h3>Ручное основание</h3><p>{row.manual.source_note||'Основание не указано'}</p><Badge tone={row.manual.verified?'success':'warning'}>{row.manual.verified?'Проверка подтверждена':'Ручная сумма ещё не проверена'}</Badge><p><Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Открыть ручную статью</Link></p></section>}
 {row.parent_code&&<section><h3>Основная статья</h3><p>{data.rows.find(parent=>parent.code===row.parent_code)?.label}</p><Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.parent_code)}>Проверить основной итог</Link></section>}
 {row.breakdown&&<section><h3>В том числе — уже учтено</h3><ul>{row.breakdown.codes.map(code=>{const detail=data.rows.find(row=>row.code===code);return detail?<li key={code}>{detail.label}: {detail.amount===null?'нет данных':helpMoney(detail.amount)}</li>:null})}</ul><p>Расшифровано: {helpMoney(row.breakdown.known_amount)}. Нераспределённый остаток: {row.breakdown.remainder===null?'неизвестен':helpMoney(row.breakdown.remainder)}.</p>{row.breakdown.warning&&<p className={styles.notice}>{row.breakdown.warning}</p>}<p>Расшифровка не меняет прибыль. Непроверенные строки препятствуют закрытию месяца.</p></section>}
 <section><h3>{row.custom?'Основание учёта':'Автоматический источник'}</h3><p>{row.auto.source}</p><p>{row.auto.calculation}</p>{!row.custom&&<p>Сумма источника: <strong>{row.auto.amount===null?'Нет данных':helpMoney(row.auto.amount)}</strong> · {row.auto.complete?'данные подтверждены':'источник неполный'}</p>}<Link className="fat-link" href={pnlHref(row.auto.href,data,row.code)}>Открыть исходные данные за период</Link></section>
 <PnlIssues issues={[...new Map([...(row.issues??[]),...(row.auto.issues??[])].map(issue=>[issue.code,issue])).values()]} data={data} code={row.code}/>
 {!!row.auto.details?.length&&<section><h3>Состав суммы из системы</h3><div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Источник / статья</th><th>Сумма</th></tr></thead><tbody>{row.auto.details.map((part,i)=><tr key={i} data-state={part.amount===null?'missing':undefined}><th>{part.href?<Link className="fat-link" href={pnlHref(part.href,data)}>{part.label}</Link>:part.label}{part.note&&<small className="fat-row-note">{part.note}</small>}</th><td>{part.amount===null?'Нет данных':helpMoney(part.amount)}</td></tr>)}</tbody></table></div></section>}{row.auto.details_note&&<p className="fat-muted">{row.auto.details_note}</p>}
 </>;
}
export function TotalEvidence({data,total}:{data:PnlReport;total:PnlTotal}){
 const terms=total.row_codes?.map(code=>data.rows.find(row=>row.code===code)).filter((row):row is PnlRow=>!!row)??[];
 return <><p>{total.formula}</p>{terms.length>0&&<div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Слагаемое</th><th>Направление</th><th>Сумма</th><th>Данные</th></tr></thead><tbody>{terms.map(row=><tr key={row.code} data-state={pnlState(row)}><th>{row.label}<small className="fat-row-note">{row.manual.mode==='replace'?'Ручной итог':row.manual.mode==='add'?'Система + ручное дополнение':'Из системы'}</small></th><td>{row.sign<0?'−':'+'}</td><td>{row.amount===null?'Нет данных':helpMoney(row.amount)}</td><td><PnlState row={row}/>{!row.complete&&<Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Заполнить</Link>}</td></tr>)}</tbody></table></div>}
 <p><strong>{total.label}: {total.amount===null?'не подтверждено':helpMoney(total.amount)}</strong></p>{!total.complete&&<p className="fat-notice">{total.known_count===0?'Нет сумм для предварительного подсчёта.':<>Арифметика только по заполненным строкам: {helpMoney(total.draft_amount)}.</>} Недостающие строки не считаются нулями. Полный результат появится после их заполнения и проверки.</p>}</>;
}
