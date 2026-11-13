'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {PnlChangeHistory} from './PnlLineCard';
import {pnlHref} from './PnlEvidence';
import {monthName,type PnlReport,type PnlRow} from './pnl';
import {cents,fromCents} from './pnlMath';
import {sheetChanged,sheetInput,type PnlSheetMode,type PnlSheetMonthDraft} from './pnlSheetModel';
import s from './PnlSheet.module.css';

type Item={id:string;type:'cash'|'expense_request'|'aggregate';label:string;amount:string|null;paid_on?:string;period?:string;href?:string;source_note?:string};
type Category={code:string;label:string;amount:string|null;items:Item[];count?:number|null;has_more?:boolean;displayed_amount?:string|null;truncated?:boolean};
type Breakdown={month:string;code:string;label:string;amount:string|null;automatic_amount:string|null;manual_amount:string|null;manual_mode:string;complete:boolean;source_hash:string;version:number;frozen:boolean;detail_available:boolean;notice:string|null;categories:Category[];custom_children:{code:string;label:string;amount:string|null;effect:'detail'|'additional';included_in_parent:boolean}[];reconciliation:{known_amount:string|null;remainder:string|null;complete:boolean}};
const money=(value:string|null|undefined)=>value==null?'Неизвестно':helpMoney(value);

export function PnlSheetInspector({report,row,draft,mode,disabled,onPatch,close}:{report:PnlReport;row:PnlRow;draft:PnlSheetMonthDraft;mode:PnlSheetMode;disabled:boolean;onPatch:(values:Record<string,unknown>)=>void;close:()=>void}){
 const query=useQuery({queryKey:['pnl-sheet-breakdown',report.month,row.code,report.version,report.source_hash],queryFn:async()=>{const response=await api<Breakdown>('/pnl/'+report.month+'/breakdown?code='+encodeURIComponent(row.code));if(response.version!==report.version||response.source_hash!==report.source_hash)throw new Error('Состав или версия месяца изменились. Обновите источники таблицы и сверьте версии. Ваш черновик сохранён.');return response},refetchOnWindowFocus:false});
 const [extra,setExtra]=useState<Record<string,Item[]>>({}),[moreError,setMoreError]=useState<Error|null>(null),[busy,setBusy]=useState<string|null>(null);
 const input=sheetInput(report,draft,row.code),manual=input&&('mode'in input?input.mode!=='auto':true),readOnly=disabled||mode!=='actual';
 const note=input?.source_note??'',amount=input?.amount??'',stale=!!row.manual_stale;
 const parentChanged=!!row.parent_code&&sheetChanged(report,draft,'actual',row.parent_code);
 const valid=cents(amount)!==null&&note.trim().length>=3&&!parentChanged;
 const accounts=report.channels?.accounts??[],allocation=input&&'allocation'in input?input.allocation:null;
 const allocationSum=allocation?Object.values(allocation).reduce<bigint|null>((sum,value)=>{const next=value.trim()?cents(value):0n;return sum===null||next===null?null:sum+next},0n):null;
 const total=cents(amount),rest=allocationSum!==null&&total!==null?total-allocationSum:null;
 const loadMore=async(category:Category)=>{
  if(busy)return;setBusy(category.code);setMoreError(null);
  try{const offset=category.items.length+(extra[category.code]?.length??0),response=await api<Breakdown>('/pnl/'+report.month+'/breakdown?code='+encodeURIComponent(row.code)+'&category='+encodeURIComponent(category.code)+'&offset='+offset+'&limit=50');if(response.version!==report.version||response.source_hash!==report.source_hash||response.version!==query.data?.version||response.source_hash!==query.data?.source_hash)throw new Error('Состав изменился во время просмотра. Обновите источники таблицы; новые операции не добавлены к прежней расшифровке.');const next=response.categories.find(item=>item.code===category.code);if(next)setExtra(current=>({...current,[category.code]:[...(current[category.code]??[]),...next.items]}))}
  catch(error){setMoreError(error as Error)}finally{setBusy(null)}
 };
 return <GuardedDialog open title={'Статья P&L: '+row.label} side onOpenChange={open=>{if(!open)close()}}><div className={s.inspector}>
  <p className={s.muted}>{monthName(report.month)} · версия {report.version} · суммы за месяц, ₽</p>
  <div className={s.metrics}><div><span>Из системы</span><strong>{money(row.auto.amount)}</strong></div><div><span>В P&L</span><strong>{money(row.amount)}</strong></div></div>
  <p>{row.auto.source}</p><Link className="fat-link" href={pnlHref(row.auto.href,report,row.code)}>Открыть источник статьи</Link>
  {input&&mode==='actual'&&<section className={s.fields} aria-label="Способ заполнения ячейки">
   {!row.custom&&'mode'in input&&<Select label="Способ заполнения ячейки" value={input.mode} disabled={readOnly} onChange={event=>onPatch({mode:event.target.value,amount:event.target.value==='auto'?'':input.amount,verified:false,...(event.target.value==='auto'?{allocation:null,source_proof:null}:{})})}><option value="auto">Из системы</option><option value="replace">Заменить итог своей суммой</option><option value="add" disabled={row.auto.amount===null}>Дополнить сумму системы</option></Select>}
   {row.custom&&<Select label="Назначение дочерней суммы" value={'effect'in input?input.effect:row.custom.effect} disabled={readOnly} onChange={event=>onPatch({effect:event.target.value,verified:false})}><option value="detail">В том числе — уже учтено</option><option value="additional">Дополнительная сумма</option></Select>}
   {manual&&<><label>{'mode'in input&&input.mode==='add'?'Поправка к системной сумме, ₽':'Ручная сумма, ₽'}<input inputMode="decimal" maxLength={22} value={amount} disabled={readOnly} onChange={event=>onPatch({amount:event.target.value,verified:false})}/></label><label>Документ или основание<textarea maxLength={1000} value={note} disabled={readOnly} onChange={event=>onPatch({source_note:event.target.value,verified:false})}/></label>
    <label className={s.check}><input type="checkbox" checked={input.verified&&!stale} disabled={readOnly||!valid||!!allocation&&rest!==0n} onChange={event=>onPatch({verified:event.target.checked,source_proof:event.target.checked?(row.custom?report.rows.find(parent=>parent.code===row.parent_code)?.source_proof:row.auto.basis_hash)??null:input.source_proof})}/>Сумма проверена по указанному основанию</label>
    {stale&&<p className={s.notice}>Источник изменился. Ручная сумма сохранена; подтверждение относится к текущему основанию.</p>}
    {parentChanged&&<p className={s.notice}>Основная статья изменена. Сохраните её и затем подтвердите дочернюю расшифровку.</p>}
    {!row.custom&&accounts.length>0&&<fieldset className={s.fields}><legend><label className={s.check}><input type="checkbox" disabled={readOnly} checked={!!allocation} onChange={event=>onPatch({allocation:event.target.checked?Object.fromEntries(accounts.map((account,index)=>[account.id,index===0?amount:''])):null,verified:false})}/>Разделить ручную сумму по площадкам</label></legend>{allocation&&<>{accounts.map(account=><label key={account.id}>{account.label}<input inputMode="decimal" value={allocation[account.id]??''} disabled={readOnly} onChange={event=>onPatch({allocation:{...allocation,[account.id]:event.target.value},verified:false})}/></label>)}<p role="status">{rest===null?'Проверьте суммы распределения':rest===0n?'Распределено полностью':'Осталось: '+money(fromCents(rest))}</p></>}</fieldset>}
   </>}
  </section>}
  <section aria-label="Состав системной суммы"><h3>Состав системной суммы</h3>{query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {query.data.notice&&<p className={s.notice}>{query.data.notice}</p>}
   {query.data.categories.map(category=>{const items=[...category.items,...(extra[category.code]??[])],more=!!category.has_more&&(category.count==null||items.length<category.count);return <details className={s.category} key={category.code} open><summary>{category.label}<strong>{money(category.amount)}</strong></summary><ul>{items.map((item,index)=><li key={item.type+item.id+index}><div>{item.href?<Link className="fat-link" href={item.href}>{item.label}</Link>:<span>{item.label}</span>}<strong>{money(item.amount)}</strong></div>{item.period&&<small>Начисление: {item.period.slice(0,7)}</small>}{item.paid_on&&<small>Оплата: {item.paid_on}</small>}{item.source_note&&<p>{item.source_note}</p>}</li>)}</ul>{more&&<Button type="button" variant="secondary" disabled={!!busy} onClick={()=>void loadMore(category)}>{busy===category.code?'Загрузка…':'Показать ещё: '+category.label}</Button>}</details>})}
   {!query.data.categories.length&&query.data.detail_available&&<p className={s.muted}>Отдельных операций в основании пока нет.</p>}
   <dl className={s.metrics}><div><dt>Расшифровано</dt><dd>{money(query.data.reconciliation.known_amount)}</dd></div><div><dt>Остаток системной суммы</dt><dd>{money(query.data.reconciliation.remainder)}</dd></div></dl>
   {query.data.custom_children.length>0&&<><h4>Статьи месяца</h4><ul>{query.data.custom_children.map(child=><li key={child.code}>{child.label}: {money(child.amount)}<small>{child.included_in_parent?'В том числе — уже включено в основную сумму':'Дополнительная сумма — входит в результат отдельно'}</small></li>)}</ul></>}
  </>}{moreError&&<ErrorState error={moreError}/>}</section>
  <PnlChangeHistory data={report} code={row.code}/>
 </div></GuardedDialog>;
}
