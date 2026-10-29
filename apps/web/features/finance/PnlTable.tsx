'use client';
import {useEffect,useMemo,useState,type Dispatch,type SetStateAction} from 'react';
import Link from 'next/link';
import {ChevronDown,ChevronRight} from 'lucide-react';
import type {ColumnDef} from '@tanstack/react-table';
import {Badge,Button,EmptyState,Select} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {helpMoney} from '../../lib/contextHelp';
import {PnlArticles} from './PnlArticles';
import {PnlCopyPrevious,PnlImport,PnlMultiMonth} from './PnlTools';
import {PlanCell,ShareCell} from './PnlReports';
import {PnlAllocation,PnlDocuments} from './PnlLineExtras';
import {PnlExplain,PnlState,pnlHref} from './PnlEvidence';
import {short,stageLabel,type PnlReport,type PnlRow,type PnlTotal} from './pnl';
import type {PnlEditor,PnlInput} from './pnlEditor';
import styles from './Pnl.module.css';

export {short};
export function draftNote(total:PnlTotal){const missing=(total.row_codes?.length??0)-(total.known_count??0);return total.known_count?missing>0?'Предварительно · без сумм: '+missing:'Предварительно · не всё проверено':'Не хватает данных'}
export const totalKnown=(total?:PnlTotal)=>total?total.amount??(total.known_count?total.draft_amount:null):null;
export function revenueShare(total:PnlTotal,revenue?:PnlTotal){const value=totalKnown(total),base=totalKnown(revenue);if(value===null||base===null||!(Number(base)>0))return '';return new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(Number(value)/Number(base)*100).replace('-','−')+' % выручки'}
// Incomplete totals keep the server's arithmetic over filled rows, marked as preliminary.
export function PnlTotalAmount({total,approx=true}:{total:PnlTotal;approx?:boolean}){return total.amount!==null?<>{helpMoney(total.amount)}</>:total.known_count?<span className={styles.draft} title="Предварительно: только заполненные строки, недостающие не считаются нулями">{approx?'≈\u00a0':''}{helpMoney(total.draft_amount)}</span>:<>—</>}
export function totalChanged(total:PnlTotal,editor:PnlEditor){return editor.settingsChanged||editor.compositionChanged||!!total.row_codes?.some(code=>editor.changedCodes.has(code))}
const source=(row:PnlRow)=>row.custom?(row.custom.effect==='detail'?'В том числе — уже учтено':'Дополнительная сумма'):row.manual.mode==='replace'?'Итог вручную':row.manual.mode==='add'?'Дополнение':'Из системы';
type LineInput=Pick<PnlInput,'mode'|'amount'|'source_note'|'verified'>;
type MonthCtx={data:PnlReport;editor:PnlEditor;editing:boolean;readonly:boolean;revenue:string|null;toggle:(code:string)=>void;setExpanded:Dispatch<SetStateAction<Set<string>>>};
// Rows carry the month and the editor, so the columns stay the same objects and an amount input keeps focus while typing.
type MonthItem={kind:'total';total:PnlTotal;changed:boolean;ctx:MonthCtx}|{kind:'row';row:PnlRow;input:LineInput;changed:boolean;open:boolean;ctx:MonthCtx};
const stateLabel=(item:Extract<MonthItem,{kind:'total'}>)=>item.changed?'До правок':item.total.complete?'Подтверждено':item.total.known_count?'Предварительно':'Не подтверждено';
function monthColumns(editing:boolean,hasPlan:boolean,manualShown:boolean):ColumnDef<MonthItem>[]{
 const label:ColumnDef<MonthItem>={id:'label',header:'Статья',cell:({row:{original:item}})=>{
  if(item.kind==='total')return <span title={item.total.label}>{stageLabel(item.total.key,item.total.label)}</span>;
  const {row,open,ctx}=item,code=row.code,name=<span title={row.label}>{row.sign<0?'−\u00a0':''}{short[code]??row.label}</span>;
  return <><div className={styles.articleTitle}>{editing?<button type="button" className={styles.articleToggle} aria-label={'Основание: '+row.label} aria-expanded={open} aria-controls={open?'pnl-details-'+code:undefined} onClick={()=>ctx.toggle(code)}>{open?<ChevronDown size={16} aria-hidden="true"/>:<ChevronRight size={16} aria-hidden="true"/>}{name}</button>:name}</div>{row.custom&&<small>{source(row)} · {ctx.data.rows.find(parent=>parent.code===row.parent_code)?.label}</small>}{row.breakdown&&<small>В том числе: {helpMoney(row.breakdown.known_amount)} · остаток: {row.breakdown.remainder===null?'неизвестен':helpMoney(row.breakdown.remainder)}{row.breakdown.warning&&<span className={styles.fieldError}>{row.breakdown.warning}</span>}</small>}</>}};
 const auto:ColumnDef<MonthItem>={id:'auto',header:'Из системы',meta:{className:styles.colAuto+' '+styles.number},cell:({row:{original:item}})=>item.kind==='total'?<span className="fat-sr">Слагаемые в строках выше</span>:<>{item.row.auto.amount===null?<span className={styles.none}>—</span>:helpMoney(item.row.auto.amount)}{editing&&!item.row.auto.complete&&item.row.auto.amount!==null&&<small>Частично</small>}</>};
 const manual:ColumnDef<MonthItem>={id:'manual',header:'Вручную',meta:{className:styles.colManual+' '+styles.manualCell+' '+styles.number},cell:({row:{original:item}})=>{
  if(item.kind==='total')return null;
  const {row,input,ctx}=item,code=row.code,error=ctx.editor.errors[code];
  if(!editing)return row.custom||row.manual.mode!=='auto'?<>{row.manual.amount===null?'—':helpMoney(row.manual.amount)}<small>{source(row)}</small></>:null;
  return <><label className="fat-sr" htmlFor={'pnl-amount-'+code}>{row.label} — ручная сумма, ₽ за месяц</label><input id={'pnl-amount-'+code} disabled={ctx.readonly} inputMode="decimal" maxLength={22} placeholder={input.mode==='auto'?'Своя сумма':undefined} value={input.amount} aria-invalid={error?.field==='amount'||undefined} aria-describedby={error?.field==='amount'?'pnl-error-'+code:undefined} onChange={event=>{const value=event.target.value;
     // Typing a sum is the intent to enter it manually; clearing an untouched entry returns to the source.
     if(!row.custom&&input.mode==='auto'&&value.trim()){ctx.editor.line(code,{mode:'replace',amount:value,verified:false});ctx.setExpanded(current=>new Set(current).add(code))}
     else if(!row.custom&&input.mode!=='auto'&&!value.trim()&&!input.source_note.trim())ctx.editor.line(code,{mode:'auto',amount:'',verified:false,allocation:null})
     else ctx.editor.line(code,{amount:value,verified:false})}}/>{!row.custom&&input.mode!=='auto'&&<small>{input.mode==='add'?'Дополняет систему':'Заменяет итог'}</small>}</>}};
 const result:ColumnDef<MonthItem>={id:'result',header:'Итог P&L',meta:{className:styles.number},cell:({row:{original:item}})=>item.kind==='total'?<PnlExplain data={item.ctx.data} total={item.total} stale={item.changed}><PnlTotalAmount total={item.total}/></PnlExplain>:<><PnlExplain data={item.ctx.data} row={item.row} stale={item.changed||item.ctx.editor.settingsChanged}>{item.row.amount===null?<span className={styles.none}>—</span>:helpMoney(item.row.amount)}</PnlExplain>{item.changed&&<small>До правок</small>}</>};
 const share:ColumnDef<MonthItem>={id:'share',header:'% выручки',meta:{className:styles.colShare+' '+styles.number},cell:({row:{original:item}})=>item.kind==='total'?item.total.key==='net_revenue'?'100 %':<ShareCell value={totalKnown(item.total)} revenue={item.ctx.revenue} signed/>:item.row.custom?.effect==='detail'?'':<ShareCell value={item.row.amount} revenue={item.ctx.revenue}/>};
 const plan:ColumnDef<MonthItem>={id:'plan',header:'План',meta:{className:styles.colPlan+' '+styles.number},cell:({row:{original:item}})=>item.kind==='total'?<PlanCell amount={totalKnown(item.total)} plan={item.total.plan} sign={1}/>:item.row.custom?'':<PlanCell amount={item.row.amount} plan={item.row.plan} sign={item.row.sign}/>};
 const state:ColumnDef<MonthItem>={id:'state',header:'Статус',meta:{className:styles.stateCell},cell:({row:{original:item}})=>item.kind==='total'?<small>{stateLabel(item)}</small>:item.changed?<Badge tone="info">Не сохранено</Badge>:<PnlState row={item.row}/>};
 return [label,auto,...(manualShown?[manual]:[]),result,...(editing?[]:[share,...(hasPlan?[plan]:[])]),state];
}

export function PnlTable({data,editor,editing,view='report',revealCode,refresh}:{data:PnlReport;editor:PnlEditor;editing:boolean;view?:'report'|'manual';revealCode?:string;refresh?:()=>void}){
 const [search,setSearch]=useState(''),[filter,setFilter]=useState(view==='manual'&&!editor.readonly?'attention':'all'),[expanded,setExpanded]=useState<Set<string>>(new Set());
 const reveal=(code:string,focus=true)=>{setSearch('');setFilter('all');setExpanded(current=>new Set(current).add(code));requestAnimationFrame(()=>{const el=document.getElementById('pnl-field-'+code);el?.scrollIntoView?.({block:'center'});if(focus)(document.getElementById('pnl-'+(editor.errors[code]?.field??'amount')+'-'+code)??document.getElementById('pnl-mode-'+code))?.focus({preventScroll:true})})};
 useEffect(()=>{
  const fromHash=()=>{const hash=window.location.hash;const code=data.rows.find(row=>hash==='#pnl-field-'+row.code||hash==='#pnl-field-'+encodeURIComponent(row.code))?.code;if(code&&data.rows.some(row=>row.code===code))reveal(code)};
  const frame=requestAnimationFrame(fromHash);window.addEventListener('hashchange',fromHash);return()=>{cancelAnimationFrame(frame);window.removeEventListener('hashchange',fromHash)};
 // Hash changes are navigation events; expanding a field never changes its value.
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[data.month]);
 useEffect(()=>{if(revealCode){const frame=requestAnimationFrame(()=>reveal(revealCode));return()=>cancelAnimationFrame(frame)}
 // Validation asks this view to reveal the failing field, including hidden rows.
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[revealCode,editor.errors]);
 const allRows=editor.rows;
 const baseLayout=data.layout??data.totals.flatMap((total,index)=>[...data.rows.filter(row=>!row.parent_code&&!data.totals.slice(0,index).some(previous=>previous.row_codes?.includes(row.code))&&total.row_codes?.includes(row.code)).map(row=>({kind:'row' as const,code:row.code})),{kind:'total' as const,code:total.key}]);
 const layout=baseLayout.filter(item=>item.kind==='total'||!data.rows.find(row=>row.code===item.code)?.parent_code).flatMap(item=>item.kind==='total'?[item]:[item,...allRows.filter(row=>row.parent_code===item.code).map(row=>({kind:'row' as const,code:row.code}))]);
 const visible=allRows.filter(row=>(!search||(row.label+' '+row.code).toLocaleLowerCase('ru').includes(search.toLocaleLowerCase('ru')))&&(filter==='all'||filter==='attention'&&(!row.complete||editor.changedCodes.has(row.code))||filter==='manual'&&(!!row.custom||editor.form.lines.find(line=>line.code===row.code)?.mode!=='auto')));
 const codes=new Set(visible.map(row=>row.code)),filtered=!!search||filter!=='all';
 const readonly=editor.readonly||editor.save.isPending;
 const toggle=(code:string)=>setExpanded(current=>{const next=new Set(current);if(next.has(code))next.delete(code);else next.add(code);return next});
 const revenue=totalKnown(data.totals.find(total=>total.key==='net_revenue')),hasPlan=!!data.budget&&Object.keys(data.budget.lines).length>0;
 const manualShown=editing||data.rows.some(row=>row.custom||row.manual.mode!=='auto');
 const columns=useMemo(()=>monthColumns(editing,hasPlan,manualShown),[editing,hasPlan,manualShown]);
 const ctx:MonthCtx={data,editor,editing,readonly,revenue,toggle,setExpanded};
 const details=(item:Extract<MonthItem,{kind:'row'}>,span:number)=>{const {row,input}=item,code=row.code,error=editor.errors[code];
  return <tr id={'pnl-details-'+code} className={styles.detailsRow}><td colSpan={span}><div className={styles.inlineDetails}><div><h3>{row.label}</h3><p>{row.issues?.[0]?.title??row.auto.issues?.[0]?.title??row.auto.source}</p>{!row.custom&&<div className={styles.modeField}><Select id={'pnl-mode-'+code} disabled={readonly} label="Способ заполнения" aria-label={row.label+' — способ заполнения'} value={input.mode} onChange={event=>{editor.line(code,{mode:event.target.value as typeof input.mode,amount:event.target.value==='auto'?'':input.amount,verified:false,...(event.target.value==='auto'?{allocation:null}:{})});if(event.target.value!=='auto')setExpanded(current=>new Set(current).add(code))}}><option value="auto">Из системы</option><option value="add" disabled={row.auto.amount===null}>Дополнить сумму системы</option><option value="replace">Заменить итог своей суммой</option></Select></div>}<div className={styles.rowActions}><Link className="fat-link" href={pnlHref(row.auto.href,data,code)}>Исходные данные</Link>{!row.custom&&<Button type="button" variant="ghost" size="small" disabled={readonly} onClick={()=>editor.line(code,{mode:'replace',amount:'0.00',source_note:'Отсутствие суммы за выбранный месяц подтверждено ответственным',verified:true})}>Подтвердить ноль: {short[code]??row.label}</Button>}{row.custom&&<><Select label={row.label+' — учёт суммы'} value={row.custom.effect} disabled={readonly} onChange={event=>editor.custom(row.custom!.article_id,{effect:event.target.value as 'additional'|'detail'})}><option value="additional">Дополнительная сумма</option><option value="detail">В том числе — уже учтено</option></Select><Button type="button" variant="ghost" size="small" disabled={readonly} onClick={()=>editor.remove(row.custom!.article_id)}>Убрать из месяца: {row.label}</Button><p>Удаление строки сохранится вместе с месяцем. В справочнике статья останется.</p></>}</div></div>{input.mode!=='auto'&&<div className={styles.inlineFields}><label htmlFor={'pnl-source_note-'+code}>Документ или основание<textarea id={'pnl-source_note-'+code} aria-label={row.label+' — документ или основание'} maxLength={1000} disabled={readonly} aria-invalid={error?.field==='source_note'||undefined} aria-describedby={error?.field==='source_note'?'pnl-error-'+code:undefined} value={input.source_note} onChange={event=>editor.line(code,{source_note:event.target.value,verified:false})}/></label><label className={styles.check}><input type="checkbox" disabled={readonly||!!row.custom&&(!input.amount||input.source_note.trim().length<3)} checked={input.verified} onChange={event=>editor.line(code,{verified:event.target.checked})}/>{row.custom?row.custom.effect==='additional'?'Сумма проверена и не включена в основной итог':'Сумма проверена и уже включена в основной итог':'Сумма проверена по указанному источнику'}</label></div>}{input.mode!=='auto'&&!row.custom&&<PnlAllocation data={data} editor={editor} code={code} readonly={readonly}/>}<PnlDocuments data={data} code={code} label={row.label} refresh={refresh}/>{error&&<p id={'pnl-error-'+code} role="alert" className={styles.fieldError}>{error.message}</p>}</div></td></tr>};
 return <section className={styles.tablePanel} aria-label="Финансовая таблица P&L"><div className={styles.tableTools}><div><h2>Отчёт за месяц</h2><span className={styles.muted}>{filtered?'Статей: '+visible.length+' из '+allRows.length:'Все '+allRows.length+' статей'} · итоги по всему месяцу</span></div>{editing&&!editor.readonly&&<PnlArticles editor={editor}/>}<SearchInput label="Поиск статьи P&L" placeholder="Найти статью" value={search} onValueChange={setSearch}/><Select label="Статус статей" hideLabel value={filter} onChange={event=>setFilter(event.target.value)}><option value="all">Все статьи</option><option value="attention">Требуют внимания</option><option value="manual">Ручные</option></Select></div>
 {editing&&!editor.readonly&&<div className={styles.toolRow} aria-label="Быстрый ввод"><PnlCopyPrevious data={data} editor={editor}/><PnlImport data={data} editor={editor} short={short}/><PnlMultiMonth data={data} editor={editor} short={short}/></div>}
 {filtered&&<div className={styles.filterNote}>Фильтр меняет строки, итог месяца остаётся общим. <Button type="button" variant="ghost" size="small" onClick={()=>{setSearch('');setFilter('all')}}>Сбросить фильтры</Button></div>}
 {!visible.length?<EmptyState title={filter==='attention'&&!search?'Все статьи проверены':'Статьи не найдены'} description="Измените поиск или покажите все статьи месяца." action={<Button type="button" variant="secondary" onClick={()=>{setSearch('');setFilter('all')}}>Показать все статьи</Button>}/>:<DataTable data={layout.flatMap((item):MonthItem[]=>{if(item.kind==='total'){const total=data.totals.find(total=>total.key===item.code);return total?[{kind:'total',total,changed:totalChanged(total,editor),ctx}]:[]}
  const row=allRows.find(row=>row.code===item.code);if(!row||!codes.has(item.code))return [];
  const input=row.custom?{...row.custom,amount:row.custom.amount??'',mode:'replace' as const}:editor.form.lines.find(line=>line.code===item.code)!;
  return [{kind:'row',row,input,changed:editor.changedCodes.has(item.code),open:expanded.has(item.code),ctx}]})} columns={columns} label="Статьи и итоги P&L" sortable={false} stickyHeader={false} rowHeader="label" className={styles.table+' '+(editing?styles.editingTable:styles.readingTable)} frameClassName={styles.tableViewport} fullHeight={!editing} rowId={item=>item.kind==='total'?'total-'+item.total.key:item.row.code}
  rowProps={item=>item.kind==='total'?{className:item.total.key==='net_profit'?styles.finalTotal:styles.subtotal,'data-pnl-total':item.total.key}:{id:'pnl-field-'+item.row.code,className:styles.article+(item.row.custom?.effect==='detail'?' '+styles.detailArticle:''),'data-pnl-code':item.row.code,'data-invalid':!!editor.errors[item.row.code]||undefined}}
  rowAfter={(item,span)=>item.kind==='row'&&editing&&item.open?details(item,span):null}/>}
 </section>;
}
