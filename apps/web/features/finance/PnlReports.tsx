'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import type {ColumnDef} from '@tanstack/react-table';
import {ErrorState,Select,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {cents} from './pnlMath';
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
 return <details open className={styles.panel}><summary>По площадкам <span className={styles.muted}>· {channels.accounts.length} кабинета</span></summary>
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
type PeriodMeasure='preview'|'fact'|'plan'|'forecast';
const measured=(value:PnlPeriodValue|undefined,measure:PeriodMeasure)=>measure==='preview'?periodValue(value):measure==='fact'?value?.complete?value.amount:null:value?.[measure]??null;
function periodCell(values:PeriodValues|undefined,item:PeriodItem,sum=false,measure:PeriodMeasure='preview'){
 const value=pick(values,item);
 if(measure!=='preview')return cell(measured(value,measure),false);
 if(item.kind==='stage'||sum)return cell(periodValue(value),sum?!value?.complete:!!value&&!value.complete);
 return value&&!value.complete?<span className={styles.draft} title="Не подтверждено">{cell(value.amount,false)}</span>:cell(value?.amount??null,false);
}
function periodColumns(data:PnlPeriod,compare:boolean,before:PnlPeriod|undefined,loading:boolean,measure:PeriodMeasure):ColumnDef<PeriodItem>[]{
 return [
  {id:'label',header:'Статья',cell:({row:{original:item}})=>item.kind==='stage'?<span title={item.stage.label}>{stageLabel(item.stage.key,item.stage.label)}</span>:<span title={item.row.label}>{item.row.sign<0?'− ':''}{short[item.row.code]??item.row.label}</span>},
  ...data.months.map((month):ColumnDef<PeriodItem>=>({id:month.month,header:()=><><Link className="fat-link" href={'/finance/pnl?month='+month.month} aria-label={'Открыть '+monthName(month.month)}>{monthName(month.month,true)}</Link>{month.status==='closed'?<small>закрыт</small>:<small>черновик</small>}</>,meta:{className:styles.number},cell:({row:{original:item}})=>periodCell(month,item,false,measure)})),
  {id:'total',header:'Итого',meta:{className:styles.number},cell:({row:{original:item}})=>periodCell(data.total,item,true,measure)},
  ...(compare?[
   {id:'before',header:'Год назад',meta:{className:styles.number},cell:({row:{original:item}})=>loading?'…':periodCell(before?.total,item,true,measure)},
   {id:'change',header:'Изменение',meta:{className:styles.number},cell:({row:{original:item}})=>change(measured(pick(data.total,item),measure),measured(pick(before?.total,item),measure))},
  ] satisfies ColumnDef<PeriodItem>[]:[]),
 ];
}

/** Several months side by side, with an optional comparison against the same span a year earlier. */
export function PnlPeriodView({month}:{month:string}){
 const [preset,setPreset]=useState('3'),[compare,setCompare]=useState(false),[measure,setMeasure]=useState<PeriodMeasure>('preview');
 const [since,until]=range(month,preset);
 const query=useQuery({queryKey:['pnl-period',since,until],queryFn:()=>api<PnlPeriod>('/pnl/period?since='+since+'&until='+until),refetchOnWindowFocus:false});
 const before=useQuery({queryKey:['pnl-period',shiftMonth(since,-12),shiftMonth(until,-12)],enabled:compare,queryFn:()=>api<PnlPeriod>('/pnl/period?since='+shiftMonth(since,-12)+'&until='+shiftMonth(until,-12)),refetchOnWindowFocus:false});
 const data=query.data;
 return <section className={styles.tablePanel} aria-label="P&L по месяцам"><div className={styles.tableTools}><div><h2>Динамика по месяцам</h2><span className={styles.muted}>{monthRange(since,until)} · закрытые месяцы — из зафиксированных срезов</span></div>
  <Select label="Период" hideLabel value={preset} onChange={event=>setPreset(event.target.value)}>{presets.map(([value,label])=><option key={value} value={value}>{label}</option>)}</Select>
  <Select label="Показатель динамики" value={measure} onChange={event=>setMeasure(event.target.value as PeriodMeasure)}><option value="preview">С учётом заполненных</option><option value="fact">Подтверждённый факт</option><option value="plan">Базовый план</option><option value="forecast">Прогноз</option></Select>
  <label className={styles.check}><input type="checkbox" checked={compare} onChange={event=>setCompare(event.target.checked)}/>Сравнить с прошлым годом</label>
  <a className="fat-button fat-button-secondary" href={'/api/pnl/period/export.xlsx?since='+since+'&until='+until} download>Скачать факт Excel</a></div>
  {query.isPending?<Skeleton label="Загрузка динамики P&L" retry={()=>void query.refetch()}/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!data?null:<DataTable data={periodLayout(data.rows,data.stages)} columns={periodColumns(data,compare,before.data,before.isPending,measure)} label="Статьи по месяцам" sortable={false} stickyHeader={false} rowHeader="label" className={styles.periodTable} frameClassName={styles.tableViewport} fullHeight rowId={item=>item.kind==='stage'?'stage-'+item.stage.key:item.row.code} rowClassName={item=>item.kind==='stage'?item.stage.key==='net_profit'?styles.finalTotal:styles.subtotal:undefined}/>}
  {before.error&&<ErrorState error={before.error} retry={()=>void before.refetch()}/>}
  <p className={styles.filterNote}>«≈» — предварительная сумма только по заполненным строкам; недостающие строки не считаются нулями. Расчёт за период полон, только если полны все месяцы. Внешняя сверка отражается отдельно в отчёте каждого месяца.</p>
 </section>;
}

export {PnlPlanning as PnlPlan} from './PnlPlanning';

export function deviation(row:{amount:string|null;plan?:string|null}){return minus(row.amount,row.plan)}
/** Deviation is coloured by effect on profit: more income or less expense than planned is favourable. */
export function PlanCell({amount,plan,sign=1,comparisonLabel='Отклонение от плана'}:{amount:string|null;plan?:string|null;sign?:number;comparisonLabel?:string}){
 if(plan==null)return <span className={styles.none}>—</span>;const diff=deviation({amount,plan}),value=diff==null?0:Number(diff)*sign;
 return <>{helpMoney(plan)}{diff!=null&&<small title={comparisonLabel} className={value>0?styles.good:value<0?styles.bad:undefined}>{Number(diff)>0?'+':''}{helpMoney(diff)}</small>}</>;
}
/** Articles show their size; results keep the sign, so a loss never reads as a positive margin. */
export function ShareCell({value,revenue,signed=false}:{value:string|null;revenue:string|null;signed?:boolean}){
 if(value==null||revenue==null||!(Number(revenue)>0))return <>—</>;
 const share=(signed?Number(value):Math.abs(Number(value)))/Number(revenue)*100;
 return <>{new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(share).replace('-','−')} %</>;
}
export const monthDelta=(now:string|null,previous:string|null)=>now==null||previous==null||Number(previous)===0?'':percent((Number(now)-Number(previous))/Math.abs(Number(previous))*100)+' к пред. мес.';
