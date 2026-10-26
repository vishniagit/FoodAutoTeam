'use client';
import {useState,type FormEvent} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Button,EmptyState,ErrorState,Select,Skeleton} from '../../ui';
import {useFormGuard} from '../../ui/FormGuard';
import {cents,exactInput} from './pnlEditor';
import {fromCents,shiftMonth} from './PnlTools';
import {monthName,monthRange,periodLayout,short,stageLabel,type PnlPeriod,type PnlPeriodValue,type PnlReport} from './pnl';
import styles from './Pnl.module.css';

const percent=(value:number)=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1,signDisplay:'exceptZero'}).format(value).replace('-','−')+' %';
export const periodValue=(value?:PnlPeriodValue|null)=>!value?null:value.amount??(value.known_count?value.draft_amount??null:null);
/** Exact difference of two decimal strings; null when either is unknown. */
export const minus=(a:string|null|undefined,b:string|null|undefined)=>{const x=a==null?null:cents(a),y=b==null?null:cents(b);return x===null||y===null?null:fromCents(x-y)};

/** Marketplace columns for the rows that have a split; company rows stay in "Не распределено". */
export function PnlChannels({data}:{data:PnlReport}){
 const channels=data.channels;
 if(!channels?.accounts.length||!channels.rows.length)return null;
 return <details className={styles.panel}><summary>По площадкам <span className={styles.muted}>· {channels.accounts.length} кабинета</span></summary>
  <p className={styles.muted}>{channels.note}{channels.missing.length?' Без разбивки: '+channels.missing.join(', ')+'. Разделите ручную сумму по площадкам в «Заполнении».':''}</p>
  <div className={styles.tableViewport} role="region" aria-label="P&L по площадкам" tabIndex={0}><table className={'fat-table '+styles.channelTable}><thead><tr><th scope="col">Статья</th>{channels.accounts.map(account=><th key={account.id} scope="col">{account.label}{!account.complete&&<small>загружено не полностью</small>}</th>)}<th scope="col">Не распределено</th><th scope="col">Итого</th></tr></thead>
  <tbody>{channels.rows.map(row=><tr key={row.code}><th scope="row">{row.sign<0?'− ':''}{row.label}</th>{channels.accounts.map(account=><td key={account.id} className={styles.number}>{row.values[account.id]==null?'—':helpMoney(row.values[account.id]!)}</td>)}<td className={styles.number}>{row.unallocated==null?'—':helpMoney(row.unallocated)}</td><td className={styles.number}>{row.amount==null?'—':helpMoney(row.amount)}</td></tr>)}
  <tr className={styles.subtotal}><th scope="row">Результат распределённых строк</th>{channels.accounts.map(account=><td key={account.id} className={styles.number}>{helpMoney(channels.result[account.id]??'0')}</td>)}<td/><td/></tr></tbody></table></div></details>;
}

const presets=[['3','3 месяца'],['6','6 месяцев'],['12','12 месяцев'],['ytd','С начала года'],['year','Прошлый год']] as const;
function range(month:string,preset:string):[string,string]{
 const year=Number(month.slice(0,4));
 if(preset==='ytd')return [year+'-01',month];
 if(preset==='year')return [(year-1)+'-01',(year-1)+'-12'];
 return [shiftMonth(month,1-Number(preset)),month];
}

/** Several months side by side, with an optional comparison against the same span a year earlier. */
export function PnlPeriodView({month}:{month:string}){
 const [preset,setPreset]=useState('3'),[compare,setCompare]=useState(false);
 const [since,until]=range(month,preset);
 const query=useQuery({queryKey:['pnl-period',since,until],queryFn:()=>api<PnlPeriod>('/pnl/period?since='+since+'&until='+until),refetchOnWindowFocus:false});
 const before=useQuery({queryKey:['pnl-period',shiftMonth(since,-12),shiftMonth(until,-12)],enabled:compare,queryFn:()=>api<PnlPeriod>('/pnl/period?since='+shiftMonth(since,-12)+'&until='+shiftMonth(until,-12)),refetchOnWindowFocus:false});
 const data=query.data;
 const cell=(value:string|null,preliminary:boolean)=>value==null?<span className={styles.none}>—</span>:<span className={preliminary?styles.draft:undefined}>{preliminary?'≈ ':''}{helpMoney(value)}</span>;
 const change=(now:string|null,old:string|null)=>{if(now==null||old==null||Number(old)===0)return '—';return percent((Number(now)-Number(old))/Math.abs(Number(old))*100)};
 return <section className={styles.tablePanel} aria-label="P&L по месяцам"><div className={styles.tableTools}><div><h2>Динамика по месяцам</h2><span className={styles.muted}>{monthRange(since,until)} · закрытые месяцы — из зафиксированных срезов</span></div>
  <Select label="Период" hideLabel value={preset} onChange={event=>setPreset(event.target.value)}>{presets.map(([value,label])=><option key={value} value={value}>{label}</option>)}</Select>
  <label className={styles.check}><input type="checkbox" checked={compare} onChange={event=>setCompare(event.target.checked)}/>Сравнить с прошлым годом</label>
  <a className="fat-button fat-button-secondary" href={'/api/pnl/period/export.xlsx?since='+since+'&until='+until} download>Скачать Excel</a></div>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!data?null:<div className={styles.tableViewport+' '+styles.fullViewport} role="region" aria-label="Статьи по месяцам" tabIndex={0}><table className={'fat-table '+styles.periodTable}><thead><tr><th scope="col">Статья</th>{data.months.map(item=><th key={item.month} scope="col"><Link className="fat-link" href={'/finance/pnl?month='+item.month} aria-label={'Открыть '+monthName(item.month)}>{monthName(item.month,true)}</Link>{item.status==='closed'?<small>закрыт</small>:<small>черновик</small>}</th>)}<th scope="col">Итого</th>{compare&&<><th scope="col">Год назад</th><th scope="col">Изменение</th></>}</tr></thead>
  <tbody>{periodLayout(data.rows,data.stages).map(item=>{if(item.kind==='stage'){const stage=item.stage,total=data.total.totals[stage.key],old=before.data?.total.totals[stage.key];return <tr key={stage.key} className={stage.key==='net_profit'?styles.finalTotal:styles.subtotal}><th scope="row" title={stage.label}>{stageLabel(stage.key,stage.label)}</th>{data.months.map(month=>{const value=month.totals[stage.key];return <td key={month.month} className={styles.number}>{cell(periodValue(value),!!value&&!value.complete)}</td>})}<td className={styles.number}>{cell(periodValue(total),!total?.complete)}</td>{compare&&<><td className={styles.number}>{before.isPending?'…':cell(periodValue(old),!old?.complete)}</td><td className={styles.number}>{change(periodValue(total),periodValue(old))}</td></>}</tr>}
   const row=item.row,total=data.total.rows[row.code],old=before.data?.total.rows[row.code];return <tr key={row.code}><th scope="row" title={row.label}>{row.sign<0?'− ':''}{short[row.code]??row.label}</th>{data.months.map(item=>{const value=item.rows[row.code];return <td key={item.month} className={styles.number+(value&&!value.complete?' '+styles.draft:'')} title={value&&!value.complete?'Не подтверждено':undefined}>{cell(value?.amount??null,false)}</td>})}<td className={styles.number}>{cell(periodValue(total),!total?.complete)}</td>{compare&&<><td className={styles.number}>{before.isPending?'…':cell(periodValue(old),!old?.complete)}</td><td className={styles.number}>{change(periodValue(total),periodValue(old))}</td></>}</tr>})}
</tbody></table></div>}
  {before.error&&<ErrorState error={before.error} retry={()=>void before.refetch()}/>}
  <p className={styles.filterNote}>«≈» — предварительная сумма только по заполненным строкам; недостающие строки не считаются нулями. Итого за период подтверждено, только если подтверждены все месяцы.</p>
 </section>;
}

/** Plan per base article. Amounts are entered like the report shows them: expenses as positive numbers. */
export function PnlPlan({data,saved}:{data:PnlReport;saved:(value:PnlReport)=>void}){
 const baseOf=(report:PnlReport)=>Object.fromEntries(report.rows.filter(row=>!row.custom).map(row=>[row.code,report.budget?.lines[row.code]??''])),base=baseOf(data);
 const [form,setForm]=useState<Record<string,string>>(base),[copy,setCopy]=useState<string|null>(null);
 const dirty=JSON.stringify(form)!==JSON.stringify(base);
 const invalid=Object.entries(form).filter(([,value])=>value.trim()&&cents(value)===null).map(([code])=>code);
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/budget','PUT',{budget_version:data.budget?.version??0,lines:Object.entries(form).filter(([,value])=>value.trim()).map(([code,value])=>({code,amount:exactInput(value)}))}),onSuccess:value=>{saved(value);setForm(baseOf(value))}});
 useFormGuard(form,save.isPending,!dirty,false);
 const fill=async(kind:'plan'|'fact')=>{
  const previous=shiftMonth(data.month,-1);setCopy('Загрузка: '+monthName(previous)+'…');
  try{const source=await api<PnlReport>('/pnl/'+previous);const next={...form};let count=0;
   for(const row of source.rows.filter(row=>!row.custom)){const value=kind==='plan'?source.budget?.lines[row.code]:row.amount;if(value!=null&&value!==''){next[row.code]=value;count++}}
   setForm(next);setCopy(count?(kind==='plan'?'План':'Факт')+' месяца «'+monthName(previous)+'» перенесён: '+count+' статей. Проверьте и сохраните.':'В месяце «'+monthName(previous)+'» нет сумм для переноса.')}
  catch(error){setCopy(error instanceof Error?error.message:'Не удалось загрузить прошлый месяц')}
 };
 const canWrite=data.can_write,submit=(event:FormEvent)=>{event.preventDefault();if(!invalid.length&&dirty)save.mutate()};
 const totals=data.totals.map(total=>{const codes=total.row_codes??[],rows=data.rows.filter(row=>codes.includes(row.code)&&!row.custom&&form[row.code]?.trim()&&cents(form[row.code])!==null);
  return {...total,draft:rows.length?fromCents(rows.reduce((sum,row)=>sum+cents(form[row.code])!*BigInt(row.sign),0n)):null}});
 return <form className={styles.tablePanel} onSubmit={submit} aria-label="План P&L"><div className={styles.tableTools}><div><h2>План на месяц</h2><span className={styles.muted}>Суммы как в отчёте: расходы — положительными числами. Пустая статья — без плана.</span></div>
  {canWrite&&<><Button type="button" variant="secondary" size="small" onClick={()=>void fill('plan')}>План прошлого месяца</Button><Button type="button" variant="secondary" size="small" onClick={()=>void fill('fact')}>Факт прошлого месяца</Button></>}</div>
  {copy&&<p className={styles.filterNote} role="status">{copy}</p>}
  <div className={styles.tableViewport+' '+styles.fullViewport}><table className={'fat-table '+styles.planTable}><thead><tr><th scope="col">Статья</th><th scope="col">План, ₽</th><th scope="col">Факт</th><th scope="col">Отклонение</th></tr></thead><tbody>
  {data.rows.filter(row=>!row.custom).map(row=>{const plan=form[row.code],fact=row.amount,diff=plan?.trim()?minus(fact,plan):null;
   return <tr key={row.code}><th scope="row"><label htmlFor={'pnl-plan-'+row.code}>{row.sign<0?'− ':''}{row.label}</label></th><td className={styles.manualCell}><input id={'pnl-plan-'+row.code} inputMode="decimal" disabled={!canWrite||save.isPending} value={plan} aria-invalid={invalid.includes(row.code)||undefined} onChange={event=>setForm({...form,[row.code]:event.target.value})}/></td><td className={styles.number}>{fact==null?'—':helpMoney(fact)}</td><td className={styles.number}>{diff==null?'—':helpMoney(diff)}</td></tr>})}
  {totals.filter(total=>total.draft!=null).map(total=><tr key={total.key} className={styles.subtotal}><th scope="row">{total.label}</th><td className={styles.number}>{helpMoney(total.draft!)}</td><td className={styles.number}>{total.amount!=null?helpMoney(total.amount):total.known_count?'≈ '+helpMoney(total.draft_amount):'—'}</td><td/></tr>)}
  </tbody></table></div>
  {invalid.length>0&&<p className={styles.fieldError} role="alert">Суммы плана — с точностью до копеек.</p>}
  {save.error&&<ErrorState error={save.error}/>}{save.isSuccess&&!dirty&&<p className={styles.saved} role="status">План сохранён.</p>}
  {canWrite?<div className={styles.saveBar} role="region" aria-label="Сохранение плана"><div><strong>{dirty?'Есть несохранённые изменения плана':'План сохранён'}</strong><small>План не меняет факт и доступен и для закрытого месяца</small></div><Button type="button" variant="secondary" disabled={!dirty||save.isPending} onClick={()=>setForm(base)}>Отменить</Button><Button type="submit" disabled={!dirty||!!invalid.length||save.isPending}>{save.isPending?'Сохранение…':'Сохранить план'}</Button></div>:<EmptyState title="План доступен для просмотра" description="Изменять план может сотрудник с правом записи финансов."/>}
 </form>;
}

export function deviation(row:{amount:string|null;plan?:string|null}){return minus(row.amount,row.plan)}
/** Deviation is coloured by effect on profit: more income or less expense than planned is favourable. */
export function PlanCell({amount,plan,sign=1}:{amount:string|null;plan?:string|null;sign?:number}){
 if(plan==null)return <span className={styles.none}>—</span>;const diff=deviation({amount,plan}),value=diff==null?0:Number(diff)*sign;
 return <>{helpMoney(plan)}{diff!=null&&<small title="Отклонение от плана" className={value>0?styles.good:value<0?styles.bad:undefined}>{Number(diff)>0?'+':''}{helpMoney(diff)}</small>}</>;
}
/** Articles show their size; results keep the sign, so a loss never reads as a positive margin. */
export function ShareCell({value,revenue,signed=false}:{value:string|null;revenue:string|null;signed?:boolean}){
 if(value==null||revenue==null||!(Number(revenue)>0))return <>—</>;
 const share=(signed?Number(value):Math.abs(Number(value)))/Number(revenue)*100;
 return <>{new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(share).replace('-','−')} %</>;
}
export const monthDelta=(now:string|null,previous:string|null)=>now==null||previous==null||Number(previous)===0?'':percent((Number(now)-Number(previous))/Math.abs(Number(previous))*100)+' к пред. мес.';
