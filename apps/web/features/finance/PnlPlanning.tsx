'use client';
import {useLayoutEffect,useRef,useState,type FormEvent,type MutableRefObject} from 'react';
import {useMutation} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Badge,Button,ErrorState} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {GuardedDialog,GuardedForm,useFormGuard} from '../../ui/FormGuard';
import {cents,exactInput,fromCents,planningTotal} from './pnlMath';
import {shiftMonth} from './PnlTools';
import {monthName,type PnlReport,type PnlRow,type PnlTotal} from './pnl';
import styles from './Pnl.module.css';
import {keepPnlInputVisible} from './pnlFocus';
import {PnlSalesBudgetImport} from './PnlSalesBudgetImport';

type Kind='budget'|'forecast';
type PlanningItem={kind:'row';row:PnlRow;value:string;automatic?:string;invalid:boolean;disabled:boolean;set:(value:string)=>void}|{kind:'total';total:PnlTotal;value:string|null};
const difference=(a:string|null,b:string)=>{const x=a==null?null:cents(a),y=cents(b);return x===null||y===null?null:x-y};
const columns:ColumnDef<PlanningItem>[]=[
 {id:'label',header:'Статья',cell:({row:{original:item}})=>item.kind==='total'?item.total.label:<label htmlFor={'pnl-planning-'+item.row.code}>{item.row.sign<0?'− ':''}{item.row.label}{item.row.contributing===false&&<small>В том числе · не суммируется повторно</small>}</label>},
 {id:'value',header:'Сумма, ₽',meta:{className:styles.manualCell},cell:({row:{original:item}})=>item.kind==='total'?<div className={styles.number}>{item.value==null?'—':helpMoney(item.value)}</div>:<><input id={'pnl-planning-'+item.row.code} inputMode="decimal" onFocus={event=>{const input=event.currentTarget;requestAnimationFrame(()=>keepPnlInputVisible(input))}} disabled={item.disabled} value={item.value} aria-invalid={item.invalid||undefined} onChange={event=>item.set(event.target.value)}/>{item.automatic!=null&&<small>Автоматическая основа: {helpMoney(item.automatic)}</small>}</>},
 {id:'fact',header:'Факт',meta:{className:styles.number},cell:({row:{original:item}})=>item.kind==='row'?item.row.amount==null?'—':helpMoney(item.row.amount):item.total.amount!=null?helpMoney(item.total.amount):item.total.known_count?'≈ '+helpMoney(item.total.draft_amount):'—'},
 {id:'difference',header:'Факт − сумма',meta:{className:styles.number},cell:({row:{original:item}})=>{if(item.kind!=='row')return null;const value=difference(item.row.amount,item.value);return value===null?'—':helpMoney(fromCents(value))}},
];
const valuesOf=(data:PnlReport,kind:Kind)=>Object.fromEntries(data.rows.map(row=>[row.code,(kind==='budget'?data.budget?.lines:data.forecast?.lines)?.[row.code]??'']));
const versionOf=(data:PnlReport,kind:Kind)=>kind==='budget'?data.budget?.version??0:data.forecast?.version??0;

export function PnlPlanning({data,saved}:{data:PnlReport;saved:(value:PnlReport)=>void}){
 const [kind,setKind]=useState<Kind>('budget');
 const beforeSwitchRef=useRef<()=>boolean>(()=>true),select=(next:Kind)=>{if(next!==kind&&beforeSwitchRef.current())setKind(next)};
 return <><div className={styles.planningActions} role="group" aria-label="Тип планирования"><Button type="button" variant={kind==='budget'?'primary':'secondary'} aria-pressed={kind==='budget'} onClick={()=>select('budget')}>Фиксированный план</Button><Button type="button" variant={kind==='forecast'?'primary':'secondary'} aria-pressed={kind==='forecast'} onClick={()=>select('forecast')}>Актуальный прогноз</Button></div><PlanningForm key={data.month+kind} data={data} saved={saved} kind={kind} beforeSwitchRef={beforeSwitchRef}/></>;
}
function PlanningForm({data,saved,kind,beforeSwitchRef}:{data:PnlReport;saved:(value:PnlReport)=>void;kind:Kind;beforeSwitchRef:MutableRefObject<()=>boolean>}){
 const initial=()=>({base:valuesOf(data,kind),form:valuesOf(data,kind),version:versionOf(data,kind),source_proof:data.forecast?.current_source_proof??null});
 const [state,setState]=useState(initial),[reason,setReason]=useState(''),[message,setMessage]=useState(''),[copying,setCopying]=useState(false),[approveOpen,setApproveOpen]=useState(false),[approvalReason,setApprovalReason]=useState('');
 const [reviewed,setReviewed]=useState(false);
 const locked=useRef(false),dirty=JSON.stringify(state.form)!==JSON.stringify(state.base),versionStale=state.version!==versionOf(data,kind),sourcesStale=kind==='forecast'&&state.source_proof!==(data.forecast?.current_source_proof??null),stale=versionStale||sourcesStale;
 if(!dirty&&!reviewed&&versionStale)setState(initial());
 const reviewRequired=kind==='forecast'&&!!data.forecast?.stale&&!reviewed;
 const invalid=Object.entries(state.form).filter(([,value])=>value.trim()&&cents(value)===null).map(([code])=>code);
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/'+kind,'PUT',kind==='budget'?{budget_version:state.version,lines:Object.entries(state.form).filter(([,value])=>value.trim()).map(([code,value])=>({code,amount:exactInput(value)}))}:{version:state.version,source_proof:state.source_proof,reason,lines:Object.entries(state.form).filter(([,value])=>value.trim()).map(([code,value])=>({code,amount:exactInput(value)}))}),onSuccess:value=>{saved(value);setState({base:valuesOf(value,kind),form:valuesOf(value,kind),version:versionOf(value,kind),source_proof:value.forecast?.current_source_proof??null});setReason('');setReviewed(false);setMessage(kind==='budget'?'План сохранён.':'Прогноз сохранён.')}});
 const approval=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/budget/approve','POST',{budget_version:state.version,reason:approvalReason}),onSuccess:value=>{saved(value);setApproveOpen(false);setApprovalReason('');setMessage('Базовый план утверждён.')}});
 const status=(save.error as {status?:number}|null)?.status,uncertain=!!save.error&&(!status||status===408||status>=500);
 const approvalStatus=(approval.error as {status?:number}|null)?.status,approvalUnknown=!!approval.error&&(!approvalStatus||approvalStatus===408||approvalStatus>=500);
 const busy=save.isPending||approval.isPending||copying,disabled=!data.can_write||busy||uncertain||approvalUnknown;
 const leave=useFormGuard({form:state.form,reason,reviewed},busy,!dirty&&!reason&&!reviewed,uncertain||approvalUnknown);
 useLayoutEffect(()=>{beforeSwitchRef.current=leave;return()=>{beforeSwitchRef.current=()=>true}},[beforeSwitchRef,leave]);
 const update=(code:string,value:string)=>{if(disabled)return;save.reset();setMessage('');setState(current=>({...current,form:{...current.form,[code]:value}}))};
 const refresh=async()=>{try{saved(await api<PnlReport>('/pnl/'+data.month));setMessage('Актуальные данные загружены. Ваш ввод оставлен в форме.')}catch(error){setMessage(error instanceof Error?error.message:'Не удалось обновить данные')}};
 const reset=()=>{if(busy||!leave())return;save.reset();approval.reset();setState(initial());setReason('');setReviewed(false);setMessage('Форма перечитана.')};
 const reviewSources=(fillAutomatic:boolean)=>{if(disabled||versionStale)return;save.reset();setState(current=>({...current,source_proof:data.forecast?.current_source_proof??null,...(fillAutomatic?{form:Object.fromEntries(Object.keys(current.form).map(code=>[code,data.forecast?.automatic_lines?.[code]??current.form[code]]))}:{})}));setReviewed(true);setReason(value=>value||(fillAutomatic?'Факт и согласованные заявки':'Сверка обновлённых оснований прогноза'));setMessage(fillAutomatic?'Автоматические суммы перенесены в черновик. Проверьте и сохраните.':'Основания сверены. Ваши суммы оставлены в черновике; сохраните новую версию.')};
 const fill=async(source:'plan'|'fact')=>{
  if(disabled)return;setCopying(true);
  try{const report=await api<PnlReport>('/pnl/'+shiftMonth(data.month,-1));setState(current=>({...current,form:Object.fromEntries(Object.keys(current.form).map(code=>[code,(source==='fact'?report.rows.find(row=>row.code===code)?.amount:report.budget?.approved?.lines[code]??report.budget?.lines[code])??current.form[code]]))}));setMessage((source==='fact'?'Факт':'План')+' месяца «'+monthName(report.month)+'» перенесён. Проверьте и сохраните.')}
  catch(error){setMessage(error instanceof Error?error.message:'Не удалось перенести суммы')}finally{setCopying(false)}
 };
 const submit=async(event:FormEvent)=>{event.preventDefault();if(locked.current||disabled||stale||reviewRequired||!dirty&&!reviewed||invalid.length||kind==='forecast'&&(reason.trim().length<3||!state.source_proof))return;locked.current=true;try{await save.mutateAsync()}catch{/* Preserve observed version and exact inputs. */}finally{locked.current=false}};
 const approved=data.budget?.approved;
 const effectiveForm=kind==='forecast'?{...data.forecast?.automatic_lines,...Object.fromEntries(Object.entries(state.form).filter(([,value])=>value.trim()))}:state.form;
 const totals=data.totals.map(total=>({kind:'total' as const,total,value:planningTotal(total,data.rows,effectiveForm)}));
 return <><form onSubmit={event=>void submit(event)} className={styles.tablePanel} aria-label={kind==='budget'?'План P&L':'Прогноз P&L'}><div className={styles.tableTools}><div><h2>{kind==='budget'?'План на месяц':'Прогноз на полный месяц'}</h2><span className={styles.muted}>{kind==='budget'?'Рабочие суммы не меняют утверждённую базу. Расходы вводятся положительными числами.':'Отдельная версия ожидания на весь месяц, включая уже известный факт. Факт и базовый план сохраняются.'}</span></div>{data.can_write&&<><Button type="button" variant="secondary" size="small" disabled={disabled} onClick={()=>void fill('plan')}>План прошлого месяца</Button><Button type="button" variant="secondary" size="small" disabled={disabled} onClick={()=>void fill('fact')}>Факт прошлого месяца</Button></>}</div>
  <p className={styles.filterNote}>Версия {versionOf(data,kind)}{kind==='forecast'?' · сохранённых изменений: '+(data.forecast?.history_count??0):''}</p>
  {kind==='budget'&&<p className={styles.filterNote}>{approved?<>Утверждённый план: версия {approved.version} · {new Date(approved.approved_at).toLocaleDateString('ru-RU')} · {approved.reason}</>:<>Базовый план пока не утверждён. Сравнение использует рабочий план.</>}</p>}
  {kind==='budget'&&<PnlSalesBudgetImport month={data.month} currentValue={state.form.sales??''} disabled={disabled||versionStale} onUse={amount=>{update('sales',amount);setMessage('Выручка из таблицы перенесена в черновик плана. Проверьте и сохраните.')}}/>}
  {kind==='forecast'&&<section className={styles.notice} aria-label="Основания прогноза"><p>Автоматическая основа — известный факт и ещё не признанные согласованные расходы месяца. Платежи по датам сюда не добавляются.</p><ul className={styles.checklist}>{Object.entries(data.forecast?.commitments??{}).map(([code,value])=><li key={code}><span>{data.rows.find(row=>row.code===code)?.label??code}</span><strong>{helpMoney(value)}</strong></li>)}</ul>{!Object.keys(data.forecast?.commitments??{}).length&&<p>Неучтённых согласованных расходов пока нет.</p>}{(data.forecast?.stale||sourcesStale)&&<p role="status">Основания прогноза изменились. Сохранённые суммы оставлены; сверьте их с актуальным фактом и заявками.</p>}<div className={styles.rowActions}><Button type="button" variant="secondary" disabled={disabled||versionStale||!data.forecast?.automatic_lines} onClick={()=>reviewSources(true)}>Подставить факт и согласованные заявки</Button>{(reviewRequired||sourcesStale)&&<Button type="button" variant="secondary" disabled={disabled||versionStale} onClick={()=>reviewSources(false)}>Сверил, оставить мой прогноз</Button>}</div></section>}
  <DataTable data={[...data.rows.map((row):PlanningItem=>({kind:'row',row,value:state.form[row.code]??'',automatic:kind==='forecast'?data.forecast?.automatic_lines?.[row.code]:undefined,invalid:invalid.includes(row.code),disabled,set:value=>update(row.code,value)})),...totals]} columns={columns} label={kind==='budget'?'План по статьям':'Прогноз по статьям'} sortable={false} stickyHeader={false} rowHeader="label" className={styles.planTable+' '+styles.mobileMoneyTable} fullHeight frameClassName={styles.tableViewport} rowId={item=>item.kind==='row'?item.row.code:'total-'+item.total.key} rowClassName={item=>item.kind==='total'?styles.subtotal:undefined}/>
  {kind==='forecast'&&<label className={styles.planningReason}>Причина изменения прогноза<textarea maxLength={1000} disabled={disabled} value={reason} onChange={event=>setReason(event.target.value)}/></label>}
  {!!invalid.length&&<p role="alert" className={styles.fieldError}>Суммы плана — с точностью до копеек.</p>}
  {message&&<p role="status" className={styles.filterNote}>{message}</p>}{save.error&&<ErrorState error={save.error}/>}
  {(stale||uncertain||approvalUnknown)&&<div className={styles.notice} role="status"><p>{uncertain||approvalUnknown?'Результат записи неизвестен. Повторная запись остановлена.':'Версия на сервере изменилась. Ваши правки сохранены в форме.'}</p><Button type="button" variant="secondary" onClick={()=>void refresh()}>Обновить данные планирования</Button><Button type="button" variant="secondary" onClick={reset}>Перечитать форму планирования</Button></div>}
  {data.can_write&&<div className={styles.planningActions}><Button type="button" variant="secondary" disabled={busy||!dirty&&!reason&&!reviewed} onClick={reset}>Отменить</Button><Button type="submit" disabled={disabled||stale||reviewRequired||!dirty&&!reviewed||!!invalid.length||kind==='forecast'&&(reason.trim().length<3||!state.source_proof)}>{save.isPending?'Сохранение…':kind==='budget'?'Сохранить план':'Сохранить прогноз'}</Button>{kind==='budget'&&data.can_transition&&<Button type="button" variant="secondary" disabled={busy||dirty||stale||uncertain||approvalUnknown||!Object.keys(data.budget?.lines??{}).length} onClick={()=>{approval.reset();setApproveOpen(true)}}>Утвердить базовый план</Button>}</div>}
  {!data.can_write&&<p className={styles.filterNote}>Планирование доступно для просмотра.</p>}
  <p className={styles.filterNote}>{kind==='budget'?'Пустая сумма означает отсутствие плана.':'Пустая сумма использует автоматическую основу, если она известна. Ручная сумма заменяет полный прогноз статьи.'} Итог заполненных строк предварительный. Закрытый факт не изменяется.</p>
 </form>
 {kind==='budget'&&approved&&<details open className={styles.panel}><summary>Зафиксированная база <Badge tone="success">Утверждена</Badge></summary><ul className={styles.checklist}>{Object.entries(approved.lines).map(([code,amount])=><li key={code}><span>{data.rows.find(row=>row.code===code)?.label??code}</span><strong>{helpMoney(amount)}</strong></li>)}</ul></details>}
 <GuardedDialog open={approveOpen} onOpenChange={setApproveOpen} title="Утверждение базового плана"><GuardedForm draft={approvalReason} busy={approval.isPending} error={approval.error} uncertainResult={approvalUnknown} onSubmit={()=>{if(data.can_transition&&!dirty&&!stale&&approvalReason.trim().length>=3&&!approvalUnknown)return approval.mutateAsync()}}><p>Версия рабочего плана {state.version} станет фиксированной базой сравнения. Последующие изменения рабочего плана не перепишут её.</p><label>Основание утверждения<textarea required minLength={3} maxLength={1000} value={approvalReason} onChange={event=>setApprovalReason(event.target.value)}/></label><Button disabled={approval.isPending||approvalUnknown||approvalReason.trim().length<3}>Подтвердить утверждение плана</Button>{approval.error&&<ErrorState error={approval.error}/>}</GuardedForm></GuardedDialog>
 </>;
}
