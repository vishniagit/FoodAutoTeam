'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Badge,Button,ErrorState,Select,Skeleton} from '../../ui';
import {PnlAllocation,PnlDocuments} from './PnlLineExtras';
import {PnlIssues,PnlState,pnlHref} from './PnlEvidence';
import type {PnlEditor} from './pnlEditor';
import {short,type PnlChanges,type PnlReport,type PnlRow} from './pnl';
import styles from './Pnl.module.css';

const snapshotText=(value:unknown):string=>{
 if(value==null)return 'Не заполнено';
 if(typeof value!=='object')return String(value);
 const row=value as Record<string,unknown>;
 if('mode' in row)return [row.mode==='auto'?'Из системы':row.mode==='add'?'Поправка':'Итог вручную',row.amount==null?'':helpMoney(String(row.amount)),row.source_note, row.verified?'Проверено':'Не проверено'].filter(Boolean).join(' · ');
 return JSON.stringify(value).slice(0,1200);
};
export function PnlChangeHistory({data,code}:{data:PnlReport;code?:string}){
 const [open,setOpen]=useState(false);
 const query=useQuery({queryKey:['pnl-changes',data.month,data.version],enabled:open,queryFn:()=>api<PnlChanges>('/pnl/'+data.month+'/changes')});
 const items=(query.data?.items??[]).map(item=>({...item,changes:(item.changes??[]).filter(change=>!code||change.code===code)})).filter(item=>item.changes.length);
 return <details className={styles.history} open={open} onToggle={event=>setOpen(event.currentTarget.open)}><summary>{code?'История статьи':'История ручных изменений'}</summary>{open&&(query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!items.length?<p className={styles.muted}>Изменений пока нет.</p>:items.map(item=><article key={item.id} className={styles.history}><strong>Версия {item.version}</strong><p>{new Intl.DateTimeFormat('ru-RU',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Moscow'}).format(new Date(item.created_at))} · {item.actor}</p>{item.reason&&<p>{item.reason}</p>}{item.changes.map((change,index)=><div key={change.code+index}>{!code&&<strong>{data.rows.find(row=>row.code===change.code)?.label??(change.code==='@settings'?'Параметры учёта':change.code)}</strong>}<p>Было: {snapshotText(change.before)}</p><p>Стало: {snapshotText(change.after)}</p></div>)}</article>))}</details>;
}

export function PnlLineCard({data,row,editor,editing,refresh,close}:{data:PnlReport;row:PnlRow;editor:PnlEditor;editing:boolean;refresh?:()=>void;close:()=>void}){
 const code=row.code,input=row.custom?{...row.custom,mode:'replace' as const,amount:row.custom.amount??''}:editor.form.lines.find(line=>line.code===code)!;
 const readonly=!editing||editor.readonly||editor.save.isPending,error=editor.errors[code];
 const parentChanged=!!row.custom&&!!row.parent_code&&editor.changedCodes.has(row.parent_code);
 const stale=!!row.manual_stale,canVerify=!!input.amount&&input.source_note.trim().length>=3&&!parentChanged;
 return <aside id={'pnl-details-'+code} aria-label={'Статья: '+row.label} className={styles.lineCard} data-ui="pnl-line-card"><div className={styles.sectionHead}><div><span className={styles.muted}>Карточка статьи</span><h3>{row.label}</h3></div><Button type="button" variant="ghost" size="small" aria-label="Закрыть карточку статьи" onClick={close}>Закрыть</Button></div>
  <div className={styles.cardMetrics}><div><span>Из системы</span><strong>{row.auto.amount===null?'—':helpMoney(row.auto.amount)}</strong></div><div><span>Итог P&L{editor.changedCodes.has(code)?' · черновик':''}</span><strong>{row.amount===null?'—':helpMoney(row.amount)}</strong></div></div><PnlState row={row}/>
  <section><h4>Источник</h4><p>{row.auto.source}</p>{row.auto.calculation&&<p>{row.auto.calculation}</p>}<Link className="fat-link" href={pnlHref(row.auto.href,data,code)}>Исходные данные</Link>{row.auto.amount!==null&&!row.auto.complete&&<p className={styles.muted}>Автоматические данные неполные.</p>}</section>
  <PnlIssues issues={[...new Map([...(row.issues??[]),...(row.auto.issues??[])].map(issue=>[issue.code,issue])).values()]} data={data} code={code}/>
  {parentChanged&&<p className={styles.notice}>Основная статья изменена в черновике. Сначала сохраните месяц, затем сверьте и подтвердите эту статью с новым основанием.</p>}
  {stale&&<section className={styles.notice} role="status"><Badge tone="warning">Нужна сверка источника</Badge><p>Источник изменился. Ручная сумма сохранена и не заменена автоматически. Сравните основание и подтвердите выбранный способ учёта.</p>{input.mode!=='auto'&&<div className={styles.rowActions}><Button type="button" variant="secondary" disabled={readonly||!canVerify} onClick={()=>editor.line(code,{verified:true})}>{input.mode==='add'?'Оставить поправку и подтвердить':'Оставить итог и подтвердить'}</Button>{!row.custom&&<Button type="button" variant="secondary" disabled={readonly} onClick={()=>editor.line(code,{mode:'auto',amount:'',source_proof:null,verified:false,allocation:null})}>Использовать источник</Button>}</div>}</section>}
  {!row.custom&&<Select id={'pnl-mode-'+code} disabled={readonly} label="Способ заполнения" aria-label={row.label+' — способ заполнения'} value={input.mode} onChange={event=>editor.line(code,{mode:event.target.value as typeof input.mode,amount:event.target.value==='auto'?'':input.amount,verified:false,...(event.target.value==='auto'?{allocation:null,source_proof:null}:{})})}><option value="auto">Из системы</option><option value="add" disabled={row.auto.amount===null}>Дополнить сумму системы</option><option value="replace">Заменить итог своей суммой</option></Select>}
  {row.custom&&<><Select label={row.label+' — учёт суммы'} value={row.custom.effect} disabled={readonly} onChange={event=>editor.custom(row.custom!.article_id,{effect:event.target.value as 'additional'|'detail'})}><option value="additional">Дополнительная сумма</option><option value="detail">В том числе — уже учтено</option></Select><p className={styles.muted}>{row.custom.effect==='detail'?'Расшифровка уже включена в основную статью и не меняет прибыль повторно.':'Дополнительная сумма входит в результат сверх основной статьи.'}</p><Button type="button" variant="ghost" size="small" disabled={readonly} onClick={()=>{editor.remove(row.custom!.article_id);close()}}>Убрать из месяца: {row.label}</Button></>}
  {input.mode!=='auto'&&<div className={styles.inlineFields}><label htmlFor={'pnl-source_note-'+code}>Документ или основание<textarea id={'pnl-source_note-'+code} aria-label={row.label+' — документ или основание'} maxLength={1000} disabled={readonly} aria-invalid={error?.field==='source_note'||undefined} value={input.source_note} onChange={event=>editor.line(code,{source_note:event.target.value,verified:false})}/></label><label className={styles.check}><input type="checkbox" disabled={readonly||!canVerify||stale} checked={input.verified&&!stale} onChange={event=>editor.line(code,{verified:event.target.checked})}/>{row.custom?row.custom.effect==='additional'?'Сумма проверена и не включена в основной итог':'Сумма проверена и уже включена в основной итог':'Сумма проверена по указанному источнику'}</label>{stale&&<small className={styles.muted}>Для сверки используйте явное подтверждение выше.</small>}</div>}
  {!row.custom&&<Button type="button" variant="ghost" size="small" disabled={readonly} onClick={()=>editor.line(code,{mode:'replace',amount:'0.00',source_note:'Отсутствие суммы за выбранный месяц подтверждено ответственным',verified:true})}>Подтвердить ноль: {short[code]??row.label}</Button>}
  {input.mode!=='auto'&&!row.custom&&<PnlAllocation data={data} editor={editor} code={code} readonly={readonly}/>}
  <PnlDocuments data={data} code={code} label={row.label} refresh={refresh}/>
  {!!row.auto.details?.length&&<details><summary>Состав источника</summary><ul>{row.auto.details.map((part,index)=><li key={index}>{part.label}: {part.amount===null?'нет данных':helpMoney(part.amount)}{part.note&&<small>{part.note}</small>}</li>)}</ul></details>}
  {error&&<p id={'pnl-error-'+code} role="alert" className={styles.fieldError}>{error.message}</p>}
  <PnlChangeHistory key={code} data={data} code={code}/>
 </aside>;
}
