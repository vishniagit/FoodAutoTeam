'use client';
import {useState,type FormEvent} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import type {ColumnDef} from '@tanstack/react-table';
import {Button,EmptyState,ErrorState,Select,Skeleton} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {DataTable} from '../../ui/DataTable';
import {useFormGuard} from '../../ui/FormGuard';
import {cents,exactInput} from './pnlEditor';
import {fromCents,shiftMonth} from './PnlTools';
import {monthName,monthRange,periodLayout,short,stageLabel,type PnlChannels as Channels,type PnlPeriod,type PnlPeriodValue,type PnlReport} from './pnl';
import styles from './Pnl.module.css';

const percent=(value:number)=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1,signDisplay:'exceptZero'}).format(value).replace('-','−')+' %';
export const periodValue=(value?:PnlPeriodValue|null)=>!value?null:value.amount??(value.known_count?value.draft_amount??null:null);
/** Exact difference of two decimal strings; null when either is unknown. */
export const minus=(a:string|null|undefined,b:string|null|undefined)=>{const x=a==null?null:cents(a),y=b==null?null:cents(b);return x===null||y===null?null:fromCents(x-y)};

type ChannelItem={kind:'row';row:Channels['rows'][number]}|{kind:'result'};
/** Marketplace columns for the rows that have a split; company rows stay in "Не распределено". */
export function PnlChannels({data}:{data:PnlReport}){
 const channels=data.channels;
 if(!channels?.accounts.length||!channels.rows.length)return null;
 const money=(value:string|null|undefined)=>value==null?'—':helpMoney(value);
 const columns:ColumnDef<ChannelItem>[]=[
  {id:'label',header:'Статья',cell:({row:{original:item}})=>item.kind==='result'?'Результат распределённых строк':<>{item.row.sign<0?'− ':''}{item.row.label}</>},
  ...channels.accounts.map((account):ColumnDef<ChannelItem>=>({id:'account-'+account.id,header:()=><>{account.label}{!account.complete&&<small>загружено не полностью</small>}</>,meta:{className:styles.number},cell:({row:{original:item}})=>item.kind==='result'?helpMoney(channels.result[account.id]??'0'):money(item.row.values[account.id])})),
  {id:'unallocated',header:'Не распределено',meta:{className:styles.number},cell:({row:{original:item}})=>item.kind==='row'?money(item.row.unallocated):null},
  {id:'amount',header:'Итого',meta:{className:styles.number},cell:({row:{original:item}})=>item.kind==='row'?money(item.row.amount):null},
 ];
 const items:ChannelItem[]=[...channels.rows.map(row=>({kind:'row' as const,row})),{kind:'result'}];
 return <details className={styles.panel}><summary>По площадкам <span className={styles.muted}>· {channels.accounts.length} кабинета</span></summary>
  <p className={styles.muted}>{channels.note}{channels.missing.length?' Без разбивки: '+channels.missing.join(', ')+'. Разделите ручную сумму по площадкам в «Заполнении».':''}</p>
  <DataTable data={items} columns={columns} label="P&L по площадкам" sortable={false} stickyHeader={false} rowHeader="label" className={styles.channelTable} frameClassName={styles.tableViewport} rowId={item=>item.kind==='row'?item.row.code:'result'} rowClassName={item=>item.kind==='result'?styles.subtotal:undefined}/></details>;
}

const presets=[['3','3 месяца'],['6','6 месяцев'],['12','12 месяцев'],['ytd','С начала года'],['year','Прошлый год']] as const;
function range(month:string,preset:string):[string,string]{
 const year=Number(month.slice(0,4));
 if(preset==='ytd')return [year+'-01',month];
 if(preset==='year')return [(year-1)+'-01',(year-1)+'-12'];
 return [shiftMonth(month,1-Number(preset)),month];
}

type PeriodItem={kind:'row';row:PnlPeriod['rows'][number]}|{kind:'stage';stage:PnlPeriod['stages'][number]};
type PeriodValues={rows:Record<string,PnlPeriodValue>;totals:Record<string,PnlPeriodValue>};
const pick=(values:PeriodValues|undefined,item:PeriodItem)=>item.kind==='stage'?values?.totals[item.stage.key]:values?.rows[item.row.code];
const cell=(value:string|null,preliminary:boolean)=>value==null?<span className={styles.none}>—</span>:<span className={preliminary?styles.draft:undefined}>{preliminary?'≈ ':''}{helpMoney(value)}</span>;
const change=(now:string|null,old:string|null)=>{if(now==null||old==null||Number(old)===0)return '—';return percent((Number(now)-Number(old))/Math.abs(Number(old))*100)};
/** A month's article sums are shown as entered; results and period totals mark preliminary values with «≈». */
function periodCell(values:PeriodValues|undefined,item:PeriodItem,sum=false){
 const value=pick(values,item);
 if(item.kind==='stage'||sum)return cell(periodValue(value),sum?!value?.complete:!!value&&!value.complete);
 return value&&!value.complete?<span className={styles.draft} title="Не подтверждено">{cell(value.amount,false)}</span>:cell(value?.amount??null,false);
}
function periodColumns(data:PnlPeriod,compare:boolean,before:PnlPeriod|undefined,loading:boolean):ColumnDef<PeriodItem>[]{
 return [
  {id:'label',header:'Статья',cell:({row:{original:item}})=>item.kind==='stage'?<span title={item.stage.label}>{stageLabel(item.stage.key,item.stage.label)}</span>:<span title={item.row.label}>{item.row.sign<0?'− ':''}{short[item.row.code]??item.row.label}</span>},
  ...data.months.map((month):ColumnDef<PeriodItem>=>({id:month.month,header:()=><><Link className="fat-link" href={'/finance/pnl?month='+month.month} aria-label={'Открыть '+monthName(month.month)}>{monthName(month.month,true)}</Link>{month.status==='closed'?<small>закрыт</small>:<small>черновик</small>}</>,meta:{className:styles.number},cell:({row:{original:item}})=>periodCell(month,item)})),
  {id:'total',header:'Итого',meta:{className:styles.number},cell:({row:{original:item}})=>periodCell(data.total,item,true)},
  ...(compare?[
   {id:'before',header:'Год назад',meta:{className:styles.number},cell:({row:{original:item}})=>loading?'…':periodCell(before?.total,item,true)},
   {id:'change',header:'Изменение',meta:{className:styles.number},cell:({row:{original:item}})=>change(periodValue(pick(data.total,item)),periodValue(pick(before?.total,item)))},
  ] satisfies ColumnDef<PeriodItem>[]:[]),
 ];
}

/** Several months side by side, with an optional comparison against the same span a year earlier. */
export function PnlPeriodView({month}:{month:string}){
 const [preset,setPreset]=useState('3'),[compare,setCompare]=useState(false);
 const [since,until]=range(month,preset);
 const query=useQuery({queryKey:['pnl-period',since,until],queryFn:()=>api<PnlPeriod>('/pnl/period?since='+since+'&until='+until),refetchOnWindowFocus:false});
 const before=useQuery({queryKey:['pnl-period',shiftMonth(since,-12),shiftMonth(until,-12)],enabled:compare,queryFn:()=>api<PnlPeriod>('/pnl/period?since='+shiftMonth(since,-12)+'&until='+shiftMonth(until,-12)),refetchOnWindowFocus:false});
 const data=query.data;
 return <section className={styles.tablePanel} aria-label="P&L по месяцам"><div className={styles.tableTools}><div><h2>Динамика по месяцам</h2><span className={styles.muted}>{monthRange(since,until)} · закрытые месяцы — из зафиксированных срезов</span></div>
  <Select label="Период" hideLabel value={preset} onChange={event=>setPreset(event.target.value)}>{presets.map(([value,label])=><option key={value} value={value}>{label}</option>)}</Select>
  <label className={styles.check}><input type="checkbox" checked={compare} onChange={event=>setCompare(event.target.checked)}/>Сравнить с прошлым годом</label>
  <a className="fat-button fat-button-secondary" href={'/api/pnl/period/export.xlsx?since='+since+'&until='+until} download>Скачать Excel</a></div>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!data?null:<DataTable data={periodLayout(data.rows,data.stages)} columns={periodColumns(data,compare,before.data,before.isPending)} label="Статьи по месяцам" sortable={false} stickyHeader={false} rowHeader="label" className={styles.periodTable} frameClassName={styles.tableViewport} fullHeight rowId={item=>item.kind==='stage'?'stage-'+item.stage.key:item.row.code} rowClassName={item=>item.kind==='stage'?item.stage.key==='net_profit'?styles.finalTotal:styles.subtotal:undefined}/>}
  {before.error&&<ErrorState error={before.error} retry={()=>void before.refetch()}/>}
  <p className={styles.filterNote}>«≈» — предварительная сумма только по заполненным строкам; недостающие строки не считаются нулями. Итого за период подтверждено, только если подтверждены все месяцы.</p>
 </section>;
}

type PlanItem={kind:'row';row:PnlReport['rows'][number];plan:string;invalid:boolean;disabled:boolean;set:(value:string)=>void}|{kind:'total';total:PnlReport['totals'][number]&{draft:string|null}};
// Rows carry the form state, so the columns stay the same objects and an input keeps focus while typing.
const planColumns:ColumnDef<PlanItem>[]=[
 {id:'label',header:'Статья',cell:({row:{original:item}})=>item.kind==='total'?item.total.label:<label htmlFor={'pnl-plan-'+item.row.code}>{item.row.sign<0?'− ':''}{item.row.label}</label>},
 {id:'plan',header:'План, ₽',meta:{className:styles.manualCell},cell:({row:{original:item}})=>item.kind==='total'?<div className={styles.number}>{helpMoney(item.total.draft!)}</div>:<input id={'pnl-plan-'+item.row.code} inputMode="decimal" disabled={item.disabled} value={item.plan} aria-invalid={item.invalid||undefined} onChange={event=>item.set(event.target.value)}/>},
 {id:'fact',header:'Факт',meta:{className:styles.number},cell:({row:{original:item}})=>{if(item.kind==='row')return item.row.amount==null?'—':helpMoney(item.row.amount);const total=item.total;return total.amount!=null?helpMoney(total.amount):total.known_count?'≈ '+helpMoney(total.draft_amount):'—'}},
 {id:'diff',header:'Отклонение',meta:{className:styles.number},cell:({row:{original:item}})=>{if(item.kind==='total')return null;const diff=item.plan.trim()?minus(item.row.amount,item.plan):null;return diff==null?'—':helpMoney(diff)}},
];

/** Plan per base article. Amounts are entered like the report shows them: expenses as positive numbers. */
export function PnlPlan({data,saved}:{data:PnlReport;saved:(value:PnlReport)=>void}){
 const baseOf=(report:PnlReport)=>Object.fromEntries(report.rows.filter(row=>!row.custom).map(row=>[row.code,report.budget?.lines[row.code]??''])),base=baseOf(data);
 const [form,setForm]=useState<Record<string,string>>(base),[copy,setCopy]=useState<string|null>(null),[notice,inline]=useNotice();
 const dirty=JSON.stringify(form)!==JSON.stringify(base);
 const invalid=Object.entries(form).filter(([,value])=>value.trim()&&cents(value)===null).map(([code])=>code);
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/budget','PUT',{budget_version:data.budget?.version??0,lines:Object.entries(form).filter(([,value])=>value.trim()).map(([code,value])=>({code,amount:exactInput(value)}))}),onSuccess:value=>{saved(value);setForm(baseOf(value));notice('План сохранён.')}});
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
  <DataTable data={[...data.rows.filter(row=>!row.custom).map((row):PlanItem=>({kind:'row',row,plan:form[row.code]??'',invalid:invalid.includes(row.code),disabled:!canWrite||save.isPending,set:value=>setForm({...form,[row.code]:value})})),...totals.filter(total=>total.draft!=null).map((total):PlanItem=>({kind:'total',total}))]} columns={planColumns} label="План по статьям" sortable={false} stickyHeader={false} rowHeader="label" className={styles.planTable} frameClassName={styles.tableViewport} fullHeight rowId={item=>item.kind==='row'?item.row.code:'total-'+item.total.key} rowClassName={item=>item.kind==='total'?styles.subtotal:undefined}/>
  {invalid.length>0&&<p className={styles.fieldError} role="alert">Суммы плана — с точностью до копеек.</p>}
  {save.error&&<ErrorState error={save.error}/>}{inline}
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
