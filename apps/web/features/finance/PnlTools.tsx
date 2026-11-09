'use client';
import {useRef,useState} from 'react';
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
import {fromCents} from './pnlMath';
export {fromCents} from './pnlMath';

export const shiftMonth=(month:string,delta:number)=>{const [year,value]=month.split('-').map(Number),index=year*12+value-1+delta;return Math.floor(index/12)+'-'+String(index%12+1).padStart(2,'0')};
export function monthsBetween(since:string,until:string){const result:string[]=[];for(let month=since;month<=until&&result.length<=12;month=shiftMonth(month,1))result.push(month);return result}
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
 if(text.length>1024*1024||text.split('\n').length>5000)return [{line:1,text:'Слишком большой диапазон',note:'',error:'Не больше 5000 строк и 1 МБ за раз'}];
 const names=new Map<string,{code:string}|{article:PnlArticle}>();
 const ambiguous=new Set<string>(),identity=(target:{code:string}|{article:PnlArticle})=>'code' in target?target.code:'custom:'+target.article.id;
 const register=(name:string,target:{code:string}|{article:PnlArticle})=>{const key=normal(name),previous=names.get(key);if(previous&&identity(previous)!==identity(target))ambiguous.add(key);names.set(key,target)};
 for(const row of data.rows.filter(row=>!row.custom))for(const name of [row.code,row.label,short[row.code]])if(name)register(name,{code:row.code});
 for(const article of catalog.filter(item=>item.active)){register(article.name,{article});register('custom:'+article.id,{article})}
 const lines=text.split(/\r?\n/);
 return lines.flatMap((source,index)=>{
  if(!source.trim())return [];
  const delimiter=source.includes('\t')?'\t':source.includes(';')?';':',';
  const cells:string[]=[];let part='',quoted=false;
  for(let pos=0;pos<source.length;pos++){const char=source[pos];if(char==='"'){if(quoted&&source[pos+1]==='"'){part+='"';pos++}else quoted=!quoted}else if(char===delimiter&&!quoted){cells.push(part.trim());part=''}else part+=char}cells.push(part.trim());
  const [name='',amount='',...rest]=cells;
  const value=exactInput(amount.replace(/₽|руб\.?/gi,'').replace(/ /g,'').replace('−','-'));
  if(index===0&&/^(статья|article)$/i.test(name)&&cents(value)===null)return [];
  const target=names.get(normal(name));
  const parsed:Parsed={line:index+1,text:name,target,amount:value,note:rest.join(' ').trim(),label:target?'code' in target?data.rows.find(row=>row.code===target.code)?.label:target.article.name:undefined};
  if(quoted)parsed.error='Незакрытая кавычка в строке';
  else if(ambiguous.has(normal(name)))parsed.error='Название неоднозначно. Укажите код статьи.';
  else if(!target)parsed.error='Статья не найдена';
  else if(cents(value)===null)parsed.error='Сумма не распознана';
  return [parsed];
 });
}

/** Preview files on the server; applying a preview only changes the local draft. */
export function PnlImport({data,editor,short}:{data:PnlReport;editor:PnlEditor;short:Record<string,string>}){
 const [open,setOpen]=useState(false),[text,setText]=useState(''),[catalog,setCatalog]=useState<PnlArticle[]|null>(null),[error,setError]=useState<unknown>(null),[source,setSource]=useState('вставка из таблицы'),[fileRows,setFileRows]=useState<Parsed[]|null>(null),[fileErrors,setFileErrors]=useState<string[]>([]),[busy,setBusy]=useState(false),[replace,setReplace]=useState(false);
 const request=useRef(0);
 const load=async()=>{setOpen(true);setError(null);try{setCatalog((await api<PnlCatalog>('/pnl/articles')).items)}catch(failure){setError(failure);setCatalog([])}};
 const parsed=fileRows??(catalog?parsePnlTable(text,data,catalog,short):[]);
 const counts=new Map<string,number>();for(const row of parsed){const code=row.target?('code' in row.target?row.target.code:'custom:'+row.target.article.id):'';if(code)counts.set(code,(counts.get(code)??0)+1)}
 const rows=parsed.map(row=>{const code=row.target?('code' in row.target?row.target.code:'custom:'+row.target.article.id):'';return (counts.get(code)??0)>1?{...row,error:'Статья повторяется. Оставьте одну строку.'}:row});
 const valid=rows.filter(row=>!row.error&&row.target&&row.amount!=null);
 const overwrites=valid.some(row=>{const code='code' in row.target!?row.target!.code:'custom:'+(row.target as {article:PnlArticle}).article.id;return code.startsWith('custom:')?editor.form.custom_articles.some(item=>'custom:'+item.article_id===code):editor.form.lines.find(item=>item.code===code)?.mode!=='auto'});
 const file=async(chosen?:File)=>{
  if(!chosen)return;const token=++request.current;setError(null);setFileErrors([]);setFileRows([]);setReplace(false);
  if(chosen.size>5*1024*1024){setBusy(false);setError(new Error('Файл больше 5 МБ'));return}setBusy(true);setSource('файл '+chosen.name);
  try{
   const content=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]??'');reader.onerror=()=>reject(reader.error);reader.readAsDataURL(chosen)});
   const preview=await api<{rows:{code:string;label:string;amount:string;source_note:string;error:string|null}[];errors:string[];file_name:string}>('/pnl/'+data.month+'/import-preview','POST',{file_name:chosen.name,content_base64:content});
   if(token!==request.current)return;
   setFileErrors(preview.errors??[]);setFileRows(preview.rows.map((row,index)=>{const attached=data.rows.find(item=>item.code===row.code),article=catalog?.find(item=>'custom:'+item.id===row.code&&item.active);return {line:index+1,text:row.label,label:row.label,amount:row.amount,note:row.source_note??'',target:attached?{code:row.code}:article?{article}:undefined,error:row.error??(!attached&&!article?'Статья не найдена':cents(row.amount)==null?'Сумма не распознана':undefined)}}));
  }catch(failure){if(token===request.current)setError(failure)}finally{if(token===request.current)setBusy(false)}
 };
 const apply=()=>{
  if(busy||!valid.length||overwrites&&!replace)return;
  const note=(row:Parsed)=>row.note.length>=3?row.note:'Импорт: '+source;
  editor.bulk(valid.filter(row=>row.target&&'code' in row.target).map(row=>({code:(row.target as {code:string}).code,values:{mode:'replace',amount:row.amount!,source_note:note(row),allocation:null}})),
   valid.filter(row=>row.target&&'article' in row.target).map(row=>({article:(row.target as {article:PnlArticle}).article,values:{amount:row.amount!,source_note:note(row)}})));
  setOpen(false);setText('');setFileRows(null);setReplace(false);
 };
 return <><Button type="button" variant="secondary" size="small" disabled={editor.readonly||editor.save.isPending} onClick={()=>void load()}>Вставить из Excel</Button>
 <GuardedDialog open={open} onOpenChange={value=>{if(!value)request.current++;setOpen(value);setBusy(false)}} title="Вставка сумм из таблицы" side><div className={styles.articleManager}>
  <p>Вставьте колонки: статья, сумма за месяц, документ или основание. Можно загрузить XLSX, CSV или TSV. Сначала проверьте строки; перенос в черновик не сохраняет месяц и снимает отметки проверки.</p>
  <label>Строки таблицы<textarea rows={8} maxLength={1024*1024} value={text} onChange={event=>{request.current++;setBusy(false);setError(null);setFileRows(null);setFileErrors([]);setReplace(false);setSource('вставка из таблицы');setText(event.target.value)}} placeholder={'Амортизация\t12 500,00\tРасчёт бухгалтера за месяц\nНачисленные налоги\t48 000\tДекларация УСН'}/></label>
  <label>Или файл XLSX / CSV<input type="file" accept=".xlsx,.csv,.txt,.tsv" disabled={catalog===null||busy} onChange={event=>{void file(event.target.files?.[0]);event.target.value=''}}/></label>
  {busy&&<p role="status">Проверка файла…</p>}{error!=null&&<ErrorState error={error as Error}/>}{fileErrors.length>0&&<ul className={styles.issues}>{fileErrors.map((message,index)=><li key={index}>{message}</li>)}</ul>}
  {rows.length>0&&<DataTable data={rows} columns={previewColumns(source)} label="Предпросмотр вставки" sortable={false} stickyHeader={false} frameClassName={styles.tableViewport} rowId={row=>String(row.line)}/>}
  {overwrites&&<label className={styles.check}><input type="checkbox" checked={replace} onChange={event=>setReplace(event.target.checked)}/>Я проверил замену существующих ручных сумм</label>}
  <div className={styles.rowActions}><Button type="button" disabled={busy||!valid.length||overwrites&&!replace} onClick={apply}>Перенести в форму: {valid.length}</Button>{rows.length>valid.length&&<small>Строки с ошибками пропускаются: {rows.length-valid.length}</small>}</div>
 </div></GuardedDialog></>;
}

type Outcome={month:string;state:'pending'|'ready'|'saved'|'skipped'|'failed'|'unknown';message?:string};
type PreparedMonth={report:PnlReport;amount:string;note:string};

/** Read and review every month first, then save each observed version independently. */
export function PnlMultiMonth({data,editor,short}:{data:PnlReport;editor:PnlEditor;short:Record<string,string>}){
 const client=useQueryClient(),lock=useRef(false);
 const [open,setOpen]=useState(false),[code,setCode]=useState('taxes'),[since,setSince]=useState(shiftMonth(data.month,-2)),[until,setUntil]=useState(data.month),
  [split,setSplit]=useState<'each'|'divide'>('each'),[amount,setAmount]=useState(''),[note,setNote]=useState(''),[outcomes,setOutcomes]=useState<Outcome[]>([]),[busy,setBusy]=useState(false),[prepared,setPrepared]=useState<PreparedMonth[]|null>(null),[replace,setReplace]=useState(false);
 const months=since&&until&&since<=until?monthsBetween(since,until):[],total=cents(amount);
 const problem=!months.length?'Выберите период':months.length>12?'Не больше 12 месяцев':total===null?'Укажите сумму до копеек':note.trim().length<3?'Укажите документ или основание':editor.dirty?'Сначала сохраните или отмените изменения текущего месяца':'';
 const amounts=()=>{if(total===null)return [];if(split==='each')return months.map(()=>fromCents(total));const part=total/BigInt(months.length),rest=total-part*BigInt(months.length);return months.map((_,index)=>fromCents(index===months.length-1?part+rest:part))};
 const unknown=outcomes.some(item=>item.state==='unknown'),overwrites=prepared?.some(item=>item.report.rows.find(row=>row.code===code)?.manual.mode!=='auto');
 const edit=(change:()=>void)=>{if(busy||unknown)return;change();setPrepared(null);setOutcomes([]);setReplace(false)};
 const review=async()=>{
  if(problem||lock.current||unknown)return;lock.current=true;setBusy(true);const values=amounts(),ready:PreparedMonth[]=[];setOutcomes(months.map(month=>({month,state:'pending'})));
  for(const [index,month] of months.entries()){
   const update=(outcome:Omit<Outcome,'month'>)=>setOutcomes(current=>current.map(item=>item.month===month?{month,...outcome}:item));
   try{const report=await api<PnlReport>('/pnl/'+month);
    if(report.status==='closed'){update({state:'skipped',message:'месяц закрыт'});continue}
    if(!report.can_write){update({state:'failed',message:'нет права на изменение'});continue}
    if(!report.rows.some(row=>row.code===code&&!row.custom)){update({state:'failed',message:'статья не найдена'});continue}
    ready.push({report,amount:values[index],note:note.trim()});const before=report.rows.find(row=>row.code===code)!.manual;
    update({state:'ready',message:(before.mode==='auto'?'из системы':helpMoney(before.amount))+' → '+helpMoney(values[index])});
   }catch(error){update({state:'failed',message:error instanceof Error?error.message:'ошибка чтения'})}
  }
  setPrepared(ready);setBusy(false);lock.current=false;
 };
 const run=async()=>{
  if(!prepared?.length||lock.current||unknown||overwrites&&!replace)return;lock.current=true;setBusy(true);
  for(const item of prepared){
   if(outcomes.find(outcome=>outcome.month===item.report.month)?.state!=='ready')continue;
   const report=item.report,month=report.month,update=(outcome:Omit<Outcome,'month'>)=>setOutcomes(current=>current.map(row=>row.month===month?{month,...outcome}:row));
   try{
    const draft=pnlDraft(report);draft.lines=draft.lines.map(line=>line.code===code?{...line,mode:'replace',amount:item.amount,source_note:item.note,verified:false,source_proof:null,allocation:null}:line);
    const saved=await api<PnlReport>('/pnl/'+month,'PUT',{...pnlPayload(draft,report.version,report.source_hash),custom_articles:null});
    client.setQueryData(['pnl',month],saved);update({state:'saved',message:helpMoney(item.amount)});
   }catch(error){const status=(error as {status?:number}).status,uncertain=!status||status===408||status>=500;update({state:uncertain?'unknown':'failed',message:error instanceof Error?error.message:'ошибка сохранения'});if(uncertain)break}
  }
  setBusy(false);lock.current=false;
 };
 return <><Button type="button" variant="secondary" size="small" disabled={editor.readonly||editor.save.isPending} onClick={()=>setOpen(true)}>За несколько месяцев</Button>
 <GuardedDialog open={open} onOpenChange={value=>{if(!busy)setOpen(value)}} title="Сумма за несколько месяцев" side><div className={styles.articleManager}>
  <p>Каждый месяц читается и проверяется перед записью. Закрытые месяцы пропускаются; новые суммы сохраняются без отметки проверки. Успех и ошибки показываются отдельно по каждому месяцу.</p>
  <Select label="Статья" disabled={busy||unknown} value={code} onChange={event=>edit(()=>setCode(event.target.value))}>{data.rows.filter(row=>!row.custom).map(row=><option key={row.code} value={row.code}>{short[row.code]??row.label}</option>)}</Select>
  <div className={styles.fieldPair}><DateInput label="С месяца" disabled={busy||unknown} type="month" value={since} onChange={event=>edit(()=>setSince(event.target.value))}/><DateInput label="По месяц" disabled={busy||unknown} type="month" value={until} onChange={event=>edit(()=>setUntil(event.target.value))}/></div>
  <Select label="Как вносить сумму" disabled={busy||unknown} value={split} onChange={event=>edit(()=>setSplit(event.target.value as 'each'|'divide'))}><option value="each">Одна и та же сумма в каждый месяц</option><option value="divide">Разделить общую сумму поровну</option></Select>
  <label>{split==='each'?'Сумма за каждый месяц, ₽':'Общая сумма за период, ₽'}<input inputMode="decimal" disabled={busy||unknown} value={amount} onChange={event=>edit(()=>setAmount(event.target.value))}/></label>
  <label>Документ или основание<input disabled={busy||unknown} value={note} maxLength={1000} onChange={event=>edit(()=>setNote(event.target.value))}/></label>
  {total!==null&&months.length>0&&<p className={styles.muted}>{months.length} мес. · {amounts().map((value,index)=>monthName(months[index],true)+': '+helpMoney(value)).join(' · ')}{split==='divide'?' · остаток копеек — в последний месяц':''}</p>}
  {problem&&<p className={styles.muted} role="status">{problem}</p>}
  {overwrites&&<label className={styles.check}><input type="checkbox" disabled={busy||unknown} checked={replace} onChange={event=>setReplace(event.target.checked)}/>Я проверил замену существующих ручных сумм</label>}
  <div className={styles.rowActions}><Button type="button" variant="secondary" disabled={!!problem||busy||unknown} onClick={()=>void review()}>{busy&&!prepared?'Проверка…':'Проверить месяцы'}</Button>{prepared&&<Button type="button" disabled={!prepared.length||busy||unknown||overwrites&&!replace||!outcomes.some(item=>item.state==='ready')} onClick={()=>void run()}>{busy?'Сохранение…':'Сохранить в '+prepared.length+' мес.'}</Button>}</div>
  {unknown&&<p className={styles.notice} role="status">Результат записи одного месяца неизвестен. Повторная отправка остановлена; проверьте этот месяц отдельно. Уже сохранённые месяцы повторно не отправляются.</p>}
  {outcomes.length>0&&<ul className={styles.checklist} aria-label="Результат по месяцам">{outcomes.map(item=><li key={item.month}><span>{item.month}</span><span>{{pending:'Ожидает',ready:'Проверен',saved:'Сохранено',skipped:'Пропущен',failed:'Ошибка',unknown:'Результат неизвестен'}[item.state]}{item.message?' · '+item.message:''}</span>{item.state==='unknown'&&<a className="fat-link" href={'/finance/pnl/manual?month='+item.month} target="_blank" rel="noopener noreferrer">Проверить месяц {item.month}</a>}</li>)}</ul>}
 </div></GuardedDialog></>;
}
