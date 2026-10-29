'use client';
import {useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Button,DateInput,ErrorState,Select} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {GuardedDialog} from '../../ui/FormGuard';
import {cents,exactInput,pnlDraft,pnlPayload} from './pnlEditor';
import type {PnlEditor,PnlInput} from './pnlEditor';
import {monthName,type PnlArticle,type PnlCatalog,type PnlCustom,type PnlReport} from './pnl';
import styles from './Pnl.module.css';

export const shiftMonth=(month:string,delta:number)=>{const [year,value]=month.split('-').map(Number),index=year*12+value-1+delta;return Math.floor(index/12)+'-'+String(index%12+1).padStart(2,'0')};
export function monthsBetween(since:string,until:string){const result:string[]=[];for(let month=since;month<=until&&result.length<=12;month=shiftMonth(month,1))result.push(month);return result}
export const fromCents=(value:bigint)=>{const negative=value<0n,abs=negative?-value:value;return (negative?'-':'')+(abs/100n).toString()+'.'+(abs%100n).toString().padStart(2,'0')};
const normal=(value:string)=>value.toLocaleLowerCase('ru').replace(/ё/g,'е').replace(/[«»"']/g,'').replace(/\s+/g,' ').trim();

/** Fills empty rows of this month with the manual inputs of the previous one; everything stays unverified. */
export function PnlCopyPrevious({data,editor}:{data:PnlReport;editor:PnlEditor}){
 const [state,setState]=useState<{busy?:boolean;message?:string;error?:unknown}>({});
 const previous=shiftMonth(data.month,-1);
 const run=async()=>{
  setState({busy:true});
  try{
   const [source,catalog]=await Promise.all([api<PnlReport>('/pnl/'+previous),api<PnlCatalog>('/pnl/articles')]);
   const lines=source.rows.filter(row=>!row.custom&&row.manual.mode!=='auto'&&editor.form.lines.find(line=>line.code===row.code)?.mode==='auto')
    .map(row=>({code:row.code,values:{mode:row.manual.mode,amount:row.manual.amount??'',source_note:row.manual.source_note,allocation:row.allocation??null} as Partial<PnlInput>}));
   const attached=new Set(editor.form.custom_articles.map(row=>row.article_id));
   const articles=source.rows.flatMap(row=>{const article=row.custom&&catalog.items.find(item=>item.id===row.custom!.article_id&&item.active);
    return article&&!attached.has(article.id)?[{article,values:{effect:row.custom!.effect,amount:row.custom!.amount??'',source_note:row.custom!.source_note} as Partial<PnlCustom>}]:[]});
   if(!lines.length&&!articles.length){setState({message:'В месяце «'+monthName(previous)+'» нет ручных сумм для пустых статей этого месяца.'});return}
   editor.bulk(lines,articles);
   setState({message:'Перенесено из месяца «'+monthName(previous)+'»: '+(lines.length+articles.length)+'. Проверьте суммы и отметьте проверку перед сохранением.'});
  }catch(error){setState({error})}
 };
 return <span className={styles.toolGroup}><Button type="button" variant="secondary" size="small" disabled={editor.readonly||editor.save.isPending||state.busy} onClick={()=>void run()}>{state.busy?'Перенос…':'Перенести из прошлого месяца'}</Button>{state.message&&<small role="status">{state.message}</small>}{state.error!=null&&<ErrorState error={state.error as Error}/>}</span>;
}

type Parsed={line:number;text:string;label?:string;target?:{code:string}|{article:PnlArticle};amount?:string;note:string;error?:string};
const previewColumns=(source:string):ColumnDef<Parsed>[]=>[
 {id:'line',header:'Строка',cell:({row:{original:row}})=>row.line},
 {id:'label',header:'Статья',cell:({row:{original:row}})=><>{row.label??row.text}{row.error&&<small className={styles.fieldError}>{row.error}</small>}</>},
 {id:'amount',header:'Сумма',meta:{className:styles.number},cell:({row:{original:row}})=>row.error?'—':helpMoney(row.amount!)},
 {id:'note',header:'Основание',cell:({row:{original:row}})=>row.note||<small>будет «Импорт: {source}»</small>},
];

export function parsePnlTable(text:string,data:PnlReport,catalog:PnlArticle[],short:Record<string,string>):Parsed[]{
 const names=new Map<string,{code:string}|{article:PnlArticle}>();
 for(const row of data.rows.filter(row=>!row.custom))for(const name of [row.code,row.label,short[row.code]])if(name)names.set(normal(name),{code:row.code});
 for(const article of catalog.filter(item=>item.active))names.set(normal(article.name),{article});
 const lines=text.split(/\r?\n/);
 return lines.flatMap((source,index)=>{
  if(!source.trim())return [];
  const delimiter=source.includes('\t')?'\t':source.includes(';')?';':',';
  const [name='',amount='',...rest]=source.split(delimiter).map(cell=>cell.trim().replace(/^"(.*)"$/,'$1'));
  const value=exactInput(amount.replace(/₽|руб\.?/gi,'').replace(/ /g,'').replace('−','-'));
  if(index===0&&cents(value)===null&&!names.has(normal(name)))return [];
  const target=names.get(normal(name));
  const parsed:Parsed={line:index+1,text:name,target,amount:value,note:rest.join(' ').trim(),label:target?'code' in target?data.rows.find(row=>row.code===target.code)?.label:target.article.name:undefined};
  if(!target)parsed.error='Статья не найдена';
  else if(cents(value)===null)parsed.error='Сумма не распознана';
  return [parsed];
 });
}

/** Paste rows from Excel or load a CSV: article, amount, document. Preview first; the draft is saved explicitly. */
export function PnlImport({data,editor,short}:{data:PnlReport;editor:PnlEditor;short:Record<string,string>}){
 const [open,setOpen]=useState(false),[text,setText]=useState(''),[catalog,setCatalog]=useState<PnlArticle[]|null>(null),[error,setError]=useState<unknown>(null),[source,setSource]=useState('вставка из таблицы');
 const load=async()=>{setOpen(true);try{setCatalog((await api<PnlCatalog>('/pnl/articles')).items)}catch(failure){setError(failure);setCatalog([])}};
 const rows=catalog?parsePnlTable(text,data,catalog,short):[],valid=rows.filter(row=>!row.error);
 const file=async(chosen?:File)=>{if(!chosen)return;if(chosen.size>1024*1024){setError(new Error('Файл больше 1 МБ'));return}setSource('файл '+chosen.name);setText(await chosen.text())};
 const apply=()=>{
  const note=(row:Parsed)=>row.note.length>=3?row.note:'Импорт: '+source;
  editor.bulk(valid.filter(row=>row.target&&'code' in row.target).map(row=>({code:(row.target as {code:string}).code,values:{mode:'replace',amount:row.amount!,source_note:note(row),allocation:null}})),
   valid.filter(row=>row.target&&'article' in row.target).map(row=>({article:(row.target as {article:PnlArticle}).article,values:{amount:row.amount!,source_note:note(row)}})));
  setOpen(false);setText('');
 };
 return <><Button type="button" variant="secondary" size="small" disabled={editor.readonly||editor.save.isPending} onClick={()=>void load()}>Вставить из Excel</Button>
 <GuardedDialog open={open} onOpenChange={setOpen} title="Вставка сумм из таблицы" side><div className={styles.articleManager}>
  <p>Скопируйте из Excel три колонки: статья, сумма за месяц, документ или основание. Подойдёт и файл CSV с разделителем «;». Суммы попадут в форму как «Итог вручную» без отметки о проверке — сохраните их отдельно.</p>
  <label>Строки таблицы<textarea rows={8} value={text} onChange={event=>{setSource('вставка из таблицы');setText(event.target.value)}} placeholder={'Амортизация\t12 500,00\tРасчёт бухгалтера за месяц\nНачисленные налоги\t48 000\tДекларация УСН'}/></label>
  <label>Или файл CSV<input type="file" accept=".csv,.txt,.tsv,text/csv,text/plain" onChange={event=>void file(event.target.files?.[0])}/></label>
  {error!=null&&<ErrorState error={error as Error}/>}
  {rows.length>0&&<DataTable data={rows} columns={previewColumns(source)} label="Предпросмотр вставки" sortable={false} stickyHeader={false} frameClassName={styles.tableViewport} rowId={row=>String(row.line)}/>}
  <div className={styles.rowActions}><Button type="button" disabled={!valid.length} onClick={apply}>Перенести в форму: {valid.length}</Button>{rows.length>valid.length&&<small>Строки с ошибками пропускаются: {rows.length-valid.length}</small>}</div>
 </div></GuardedDialog></>;
}

type Outcome={month:string;state:'pending'|'saved'|'skipped'|'failed';message?:string};

/** One article for several months: each month is read and saved separately with its own version. */
export function PnlMultiMonth({data,editor,short}:{data:PnlReport;editor:PnlEditor;short:Record<string,string>}){
 const client=useQueryClient();
 const [open,setOpen]=useState(false),[code,setCode]=useState('taxes'),[since,setSince]=useState(shiftMonth(data.month,-2)),[until,setUntil]=useState(data.month),
  [split,setSplit]=useState<'each'|'divide'>('each'),[amount,setAmount]=useState(''),[note,setNote]=useState(''),[outcomes,setOutcomes]=useState<Outcome[]>([]),[busy,setBusy]=useState(false);
 const months=since&&until&&since<=until?monthsBetween(since,until):[],total=cents(amount);
 const problem=!months.length?'Выберите период':months.length>12?'Не больше 12 месяцев':total===null?'Укажите сумму до копеек':note.trim().length<3?'Укажите документ или основание':editor.dirty?'Сначала сохраните или отмените изменения текущего месяца':'';
 const amounts=()=>{if(total===null)return [];if(split==='each')return months.map(()=>fromCents(total));const part=total/BigInt(months.length),rest=total-part*BigInt(months.length);return months.map((_,index)=>fromCents(index===months.length-1?part+rest:part))};
 const run=async()=>{
  if(problem||busy)return;setBusy(true);const values=amounts();setOutcomes(months.map(month=>({month,state:'pending'})));
  for(const [index,month] of months.entries()){
   const update=(outcome:Omit<Outcome,'month'>)=>setOutcomes(current=>current.map(item=>item.month===month?{month,...outcome}:item));
   try{
    const report=await api<PnlReport>('/pnl/'+month);
    if(report.status==='closed'){update({state:'skipped',message:'месяц закрыт'});continue}
    if(!report.can_write){update({state:'failed',message:'нет права на изменение'});continue}
    const draft=pnlDraft(report);draft.lines=draft.lines.map(line=>line.code===code?{...line,mode:'replace',amount:values[index],source_note:note.trim(),verified:false,allocation:null}:line);
    const saved=await api<PnlReport>('/pnl/'+month,'PUT',{...pnlPayload(draft,report.version,report.source_hash),custom_articles:null});
    client.setQueryData(['pnl',month],saved);update({state:'saved',message:helpMoney(values[index])});
   }catch(error){update({state:'failed',message:error instanceof Error?error.message:'ошибка сохранения'})}
  }
  setBusy(false);
 };
 return <><Button type="button" variant="secondary" size="small" disabled={editor.readonly} onClick={()=>{setOutcomes([]);setOpen(true)}}>За несколько месяцев</Button>
 <GuardedDialog open={open} onOpenChange={value=>{if(!busy)setOpen(value)}} title="Сумма за несколько месяцев" side><div className={styles.articleManager}>
  <p>Например, налог или амортизация за квартал. Каждый месяц сохраняется отдельно: закрытые месяцы пропускаются, сумма вносится как «Итог вручную» без отметки о проверке.</p>
  <Select label="Статья" value={code} onChange={event=>setCode(event.target.value)}>{data.rows.filter(row=>!row.custom).map(row=><option key={row.code} value={row.code}>{short[row.code]??row.label}</option>)}</Select>
  <div className={styles.fieldPair}><DateInput label="С месяца" type="month" value={since} onChange={event=>setSince(event.target.value)}/><DateInput label="По месяц" type="month" value={until} onChange={event=>setUntil(event.target.value)}/></div>
  <Select label="Как вносить сумму" value={split} onChange={event=>setSplit(event.target.value as 'each'|'divide')}><option value="each">Одна и та же сумма в каждый месяц</option><option value="divide">Разделить общую сумму поровну</option></Select>
  <label>{split==='each'?'Сумма за каждый месяц, ₽':'Общая сумма за период, ₽'}<input inputMode="decimal" value={amount} onChange={event=>setAmount(event.target.value)}/></label>
  <label>Документ или основание<input value={note} maxLength={1000} onChange={event=>setNote(event.target.value)}/></label>
  {total!==null&&months.length>0&&<p className={styles.muted}>{months.length} мес. · {amounts().map((value,index)=>monthName(months[index],true)+': '+helpMoney(value)).join(' · ')}{split==='divide'?' · остаток копеек — в последний месяц':''}</p>}
  {problem&&<p className={styles.muted} role="status">{problem}</p>}
  <div className={styles.rowActions}><Button type="button" disabled={!!problem||busy} onClick={()=>void run()}>{busy?'Сохранение…':'Сохранить в '+months.length+' мес.'}</Button></div>
  {outcomes.length>0&&<ul className={styles.checklist} aria-label="Результат по месяцам">{outcomes.map(item=><li key={item.month}><span>{item.month}</span><span>{{pending:'Ожидает',saved:'Сохранено',skipped:'Пропущен',failed:'Ошибка'}[item.state]}{item.message?' · '+item.message:''}</span></li>)}</ul>}
 </div></GuardedDialog></>;
}
