'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,Skeleton,DateInput} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {DataTable} from '../../ui/DataTable';
import {calculationRoot,currency,decimal} from './calculations';
import s from './CalculationCenter.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {UnitCostWorkbookReview,type WorkbookReview} from './UnitCostWorkbookReview';
import {UnitCostRowEditor,type UnitCostFileRow} from './UnitCostRowEditor';

type FileRow=UnitCostFileRow;
type Sheet={name:string;header_line:number;columns:Record<string,string>;rows:FileRow[];warnings?:string[];cost_basis?:'total_cost'|'purchase_component'};
type State='new'|'changed'|'same'|'unmatched'|'conflict'|'repeat'|'invalid';
type Item={line:number;code:string;name:string;cost:string|null;cost_basis?:'total_cost'|'purchase_component';purchase_price?:string|null;sku_id:string|null;sku_name:string|null;sku_status:string|null;expected_version:number;current:string|null;later:{effective_on:string;cost:string}[];unit:string;state:State;cost_cell?:string;issues?:string[];edited?:boolean};
type Report={effective_on:string;history_start:string;today:string;items:Item[];summary:Partial<Record<State,number>>;fingerprint:string};
type Payload={sheet:string;rows:FileRow[];effective_on:string;name:string;source_ref:string;note:string;fingerprint:string;request_key:string;codes:string[]};
type ReviewPayload={sheet:string;rows:FileRow[];name:string;source_ref:string;note:string};

const labels:Record<State,string>={new:'Новая себестоимость',changed:'Изменится',same:'Без изменений',unmatched:'Товар не найден',conflict:'Конфликт цены или комплектации',repeat:'Повтор строки',invalid:'Нет положительной цены'};
const applicable=(item:Item)=>item.state==='new'||item.state==='changed';
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU');
const change=(item:Item)=>item.current&&item.cost?((Number(item.cost)/Number(item.current)-1)*100).toLocaleString('ru-RU',{maximumFractionDigits:1,signDisplay:'always'})+'%':null;
type Line=Item&{skip:boolean;locked:boolean;toggle:(code:string)=>void;edit:(line:number)=>void};
const columns:ColumnDef<Line>[]=[
 {id:'name',header:'Товар',meta:{help:{id:'finance-calculation-unit-costs.638867d5'}},cell:({row:{original:item}})=><>{applicable(item)?<label className={s.check}><input type="checkbox" disabled={item.locked} checked={!item.skip} onChange={()=>item.toggle(item.code)} aria-label={'Сохранить себестоимость '+item.code}/>{item.sku_name??item.name}</label>:<>{item.sku_name??(item.name||'Без названия')}</>}<small>{item.code} · строка {item.line}{item.sku_status==='archived'?' · товар в архиве':''}</small></>},
 {id:'cost',header:'В файле / правка',meta:{help:{id:'finance-calculation-unit-costs.b5962758'}},cell:({row:{original:item}})=><>{currency(item.cost_basis==='purchase_component'?item.purchase_price??null:item.cost)}{item.cost_basis==='purchase_component'&&<small>Закупочная цена · компонент</small>}{item.edited&&<small>Ручная правка</small>}{item.cost_cell&&<small>Ячейка {item.cost_cell}</small>}<Button type="button" variant="ghost" disabled={item.locked} aria-label={'Правка строки '+item.line} onClick={()=>item.edit(item.line)}>Исправить</Button></>},
 {id:'current',header:'Сейчас',meta:{help:{id:'finance-calculation-unit-costs.88be20fd'}},cell:({row:{original:item}})=><>{item.current?currency(item.current):'Не подтверждена'}{change(item)&&item.state==='changed'&&<small>{change(item)}</small>}</>},
 {id:'state',header:'Статус',meta:{help:{id:'finance-calculation-unit-costs.f7f293b5'}},cell:({row:{original:item}})=><>{item.cost_basis==='purchase_component'?'Компонент для сверки':labels[item.state]}{item.state==='unmatched'&&<small>Сверьте код в каталоге или на вкладке «Документы и сверка»</small>}{item.state==='conflict'&&<small>Сверьте название и комплектацию; оставьте одну строку для кода</small>}{item.issues?.map(issue=><small key={issue}>{issue}</small>)}{item.later.map(later=><small key={later.effective_on}>С {day(later.effective_on)} действует {currency(later.cost)}: после этой даты останется она</small>)}</>}];
const card=()=>({'data-ui':'record-card'});

/** The team unit economics workbook (or a corrected copy) → confirmed COGS. */
export function CalculationUnitCosts({write}:{write:boolean}){
 const client=useQueryClient();
 const [file,setFile]=useState(''),[sheets,setSheets]=useState<Sheet[]>([]),[sheetName,setSheetName]=useState(''),[reading,setReading]=useState(false),[fileError,setFileError]=useState('');
 const [paste,setPaste]=useState(''),[workbookReview,setWorkbookReview]=useState<WorkbookReview|null>(null);
 const [mode,setMode]=useState<'history'|'date'>('date'),[date,setDate]=useState(''),[filter,setFilter]=useState<'apply'|'attention'|'all'|'edited'>('apply'),[visible,setVisible]=useState(15);
 const [skipped,setSkipped]=useState<Set<string>>(new Set()),[source,setSource]=useState(''),[attempt,setAttempt]=useState<Payload|null>(null);
 const [editor,setEditor]=useState<FileRow|null>(null),[revision,setRevision]=useState(0),[reviewAttempt,setReviewAttempt]=useState<ReviewPayload|null>(null);
 const sheet=sheets.find(item=>item.name===sheetName);
 const effective=mode==='date'?(date||null):null;
 const report=useQuery({queryKey:['unit-costs-preview',file,sheetName,effective,mode,revision],enabled:!!sheet?.rows.length,
  queryFn:()=>api<Report>(calculationRoot+'/unit-costs/preview','POST',{sheet:sheet!.name,rows:sheet!.rows,effective_on:effective,whole_history:mode==='history'})});
 const save=useMutation({mutationFn:(body:Payload)=>api<{applied:number;effective_on:string;unchanged:boolean}>(calculationRoot+'/unit-costs','POST',body),
  onSuccess:()=>{setAttempt(null);for(const key of ['unit-costs-preview','calculation-overview','calculation-costs','calculation-source-rows','calculation-cost-candidates','calculation-imports','products-costs','finance-overview','offer-economics','pnl'])void client.invalidateQueries({queryKey:[key]})}});
 const reviewSave=useMutation({mutationFn:(body:ReviewPayload)=>api(calculationRoot+'/unit-costs/review','POST',body),onSuccess:()=>{setReviewAttempt(null);for(const key of ['calculation-imports','calculation-source-rows','calculation-cost-candidates'])void client.invalidateQueries({queryKey:[key]})}});
 function changed(){setRevision(v=>v+1);setSkipped(new Set());setAttempt(null);setReviewAttempt(null);save.reset();reviewSave.reset()}
 async function read(input:File){setReading(true);setFileError('');setSheets([]);setWorkbookReview(null);setMode('date');setDate('');changed();try{
  if(input.size>10*1024*1024)throw new Error('Файл больше 10 МБ. Сохраните лист юнит-экономики без изображений или экспортируйте CSV.');
  const response=await fetch('/api'+calculationRoot+'/unit-costs/read-file?filename='+encodeURIComponent(input.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:input});
  const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Не удалось прочитать файл');
  setFile(input.name+':'+input.lastModified);setSheets(data.sheets);setSheetName(data.sheets[0]?.name??'');setSource(input.name);setWorkbookReview(data.review??null);
 }catch(error){setFileError((error as Error).message)}finally{setReading(false)}}
 const items=report.data?.items??[];
 const chosen=items.filter(item=>applicable(item)&&!skipped.has(item.code));
 const shown=items.filter(item=>filter==='all'||(filter==='edited'?item.edited:filter==='apply'?applicable(item):!applicable(item)&&item.state!=='same'));
 const locked=save.isPending||!!attempt||reviewSave.isPending||!!reviewAttempt;
 function toggle(code:string){setSkipped(previous=>{const next=new Set(previous);if(next.has(code))next.delete(code);else next.add(code);return next})}
 function edit(line:number){setEditor(sheet?.rows.find(row=>row.line===line)??null)}
 function add(){setEditor({line:Math.max(0,...(sheet?.rows.map(r=>r.line)??[]))+1,code:'',name:'',status:'',cost:null,source_cost:null})}
 function update(row:FileRow,restored=false){
  if(sheet)setSheets(values=>values.map(value=>value.name===sheet.name?{...value,rows:value.rows.some(r=>r.line===row.line)?value.rows.map(r=>r.line===row.line?row:r):[...value.rows,row]}:value));
  else{const name='Ручные правки';setSheets([{name,header_line:0,columns:{},rows:[row]}]);setSheetName(name);setFile(name+':'+Date.now());setSource('Оперативный ручной ввод')}
  setEditor(null);setFilter(restored?'all':'edited');changed();
 }
 function remove(line:number){setSheets(values=>values.map(value=>value.name===sheetName?{...value,rows:value.rows.filter(r=>r.line!==line)}:value));setEditor(null);changed()}
 return <section className={s.panel}><HelpHeading as="h2" help={{id:'finance-calculation-unit-costs.5c3c4bc8'}}>Себестоимость из файла юнит-экономики</HelpHeading>
  <p className={s.muted}>Загрузите таблицу или добавьте товары вручную. Код и сумму можно исправить прямо в предпросмотре. Правки можно сохранить для сверки или применить с выбранной даты; прежние значения остаются в истории.</p>
  {!write?<p className={s.warning}>Загрузка доступна сотрудникам с правом изменения финансов.</p>:<>
  <Button type="button" variant="secondary" disabled={locked||reading||(sheet?.rows.length??0)>=5000} onClick={add}>Добавить товар вручную</Button>
  <details open><summary>Вставить «артикул — стоимость»</summary><label>Строки себестоимости<textarea aria-label="Артикул — стоимость" value={paste} disabled={reading||locked} onChange={event=>setPaste(event.target.value)} placeholder={'ST-001\t120,50\nST-002 — 240'}/></label><Button type="button" variant="secondary" disabled={!paste.trim()||locked} onClick={()=>{const rows=paste.trim().split(/\r?\n/).map((value,i)=>{const match=value.trim().match(/^(.+?)(?:\t+|\s*[;—–]\s*|\s+-\s+|\s{2,})([\d\s.,]+)$/);return {line:i+1,code:match?.[1]?.trim()??value.trim(),name:'',status:'',cost:match?.[2]?decimal(match[2]):null,source_cost:match?.[2]??null,source_code:match?.[1]?.trim()??value.trim()}});const name='Вставленные строки';setSheets([{name,header_line:0,columns:{},rows}]);setSheetName(name);setFile(name+':'+Date.now());setSource('Ручная таблица себестоимости');setWorkbookReview(null);setMode('date');setDate('');changed()}}>Показать различия</Button></details>
  <div className={s.fieldGrid}><label>Файл XLSX или CSV<input type="file" accept=".xlsx,.csv" disabled={reading||locked} onChange={event=>{const input=event.target.files?.[0];if(input)void read(input)}}/></label>
   {sheets.length>1&&<Select label="Лист с себестоимостью" value={sheetName} disabled={locked} onChange={event=>{setSheetName(event.target.value);setSkipped(new Set())}}>{sheets.map(item=><option key={item.name} value={item.name}>{item.name} · {item.rows.length} строк</option>)}</Select>}</div>
  {reading&&<p role="status">Читаем файл…</p>}{fileError&&<p role="alert" className={s.warning}>{fileError}</p>}
  {sheet&&<p className={s.muted}>Выбраны колонки: код SKU — {sheet.columns.code??'вставленный код'}, название — {sheet.columns.name??'не задано'}, {sheet.cost_basis==='purchase_component'?'закупочная цена':'себестоимость'} — {sheet.columns.cost??'вставленная стоимость'}. {sheet.warnings?.join(' ')}</p>}
  {workbookReview&&<UnitCostWorkbookReview key={file} review={workbookReview}/>}
  {items.some(item=>item.edited)&&<p className={s.muted}>Предпросмотр учитывает ручные правки. Сводка всей книги относится к исходному файлу.</p>}
  {sheet&&!sheet.rows.length&&<p>В загрузке нет строк. Добавьте товар вручную или загрузите файл.</p>}
  {sheet&&sheet.rows.length>0&&<GuardedForm draft={{file,sheetName,mode,date,revision,skipped:[...skipped],source}} busy={save.isPending||reviewSave.isPending} error={save.error??reviewSave.error} uncertainResult={!!attempt&&!!save.error||!!reviewAttempt&&!!reviewSave.error} className={s.form} onSubmit={event=>{event.preventDefault();if(!report.data||(!chosen.length&&!attempt)||(mode==='date'&&!date)||!!reviewAttempt)return;
    const body=attempt??{sheet:sheet.name,rows:sheet.rows,effective_on:report.data.effective_on,name:'Юнит-экономика · '+sheet.name,source_ref:source,note:'',fingerprint:report.data.fingerprint,request_key:crypto.randomUUID(),codes:chosen.map(item=>item.code)};
    setAttempt(body);return save.mutateAsync(body)}}>
   <fieldset disabled={locked}>
    <div className={s.fieldGrid}>
     <label className={s.check}><input type="radio" name="unit-cost-date" checked={mode==='history'} onChange={()=>setMode('history')}/>Для всей истории продаж{report.data?' — с '+day(report.data.history_start):''}</label>
     <label className={s.check}><input type="radio" name="unit-cost-date" checked={mode==='date'} onChange={()=>setMode('date')}/>Только с выбранной даты</label>
     {mode==='date'&&<DateInput label="Действует с" type="date" required max={report.data?.today} value={date} onChange={event=>setDate(event.target.value)}/>}
     <label>Источник<input required minLength={3} maxLength={1000} value={source} onChange={event=>setSource(event.target.value)} placeholder="Файл, версия или ссылка на таблицу"/></label>
    </div>
    <p className={s.muted}>До подтверждения значения остаются кандидатами. Укажите дату по документу и проверьте состав затрат. «Вся история» пересчитает прошлые продажи; выбирайте её только при подтверждённом основании.</p>
   </fieldset>
   {report.isPending?<Skeleton/>:report.error?<ErrorState error={report.error} retry={()=>void report.refetch()}/>:report.data&&<>
    <div className={s.grid}>{(['new','changed','same'] as State[]).map(state=><div className={s.metric} key={state}><span>{labels[state]}</span><strong>{report.data.summary[state]??0}</strong></div>)}<div className={s.metric} data-help-anchor><span>Требуют внимания<ContextHelp help={{id:'finance-calculation-unit-costs.fact-1a25c7b2',context:{...responseHelpContext(report),value:items.filter(item=>!applicable(item)&&item.state!=='same').length,unit:'number'}}}/></span><strong className={items.some(item=>!applicable(item)&&item.state!=='same')?s.negative:undefined}>{items.filter(item=>!applicable(item)&&item.state!=='same').length}</strong></div></div>
    <div className={s.toolbar}><Select label="Показать" value={filter} onChange={event=>{setFilter(event.target.value as typeof filter);setVisible(15)}}><option value="apply">К применению</option><option value="attention">Требуют внимания</option><option value="edited">Ручные правки</option><option value="all">Все строки файла</option></Select><p className={s.muted}>Показано {Math.min(visible,shown.length)} из {shown.length} · выбрано к сохранению {chosen.length}</p></div>
    <DataTable data={shown.slice(0,visible).map(item=>({...item,skip:skipped.has(item.code),locked,toggle,edit}))} columns={columns} label="Себестоимость из файла" mobileCards sortable={false} rowId={item=>String(item.line)} rowProps={card} empty={filter==='apply'?'Нет новых или изменённых цен: себестоимость уже совпадает с файлом.':'Строк с таким статусом нет.'}/>
    {shown.length>visible&&<Button type="button" variant="secondary" onClick={()=>setVisible(count=>count+15)}>Показать ещё 15</Button>}
   </>}
   {save.error&&<ErrorState error={save.error}/>}
   <Button type="button" variant="secondary" disabled={save.isPending||!!attempt||reviewSave.isPending||reviewSave.isSuccess||source.trim().length<3} onClick={()=>{const body=reviewAttempt??{sheet:sheet.name,rows:sheet.rows,name:'Правки себестоимости · '+sheet.name,source_ref:source,note:'Оперативные правки в предпросмотре'};setReviewAttempt(body);reviewSave.mutate(body)}}>{reviewSave.isPending?'Сохраняем…':reviewAttempt?'Повторить сохранение для сверки':'Сохранить для сверки'}</Button>
   {reviewSave.error&&<ErrorState error={reviewSave.error}/>}{reviewSave.isSuccess&&<p role="status">Правки сохранены для сверки. Себестоимость в расчётах не изменилась.</p>}
   {reviewAttempt&&!reviewSave.isPending&&<Button type="button" variant="secondary" onClick={()=>{setReviewAttempt(null);reviewSave.reset()}}>Вернуться к правкам</Button>}
   {save.isSuccess?<p role="status" className={s.notice}>Сохранено товаров: {save.data.applied}. Себестоимость действует с {day(save.data.effective_on)} и уже учитывается в прибыли.</p>
    :<Button type="submit" disabled={!report.data||save.isPending||!!reviewAttempt||source.trim().length<3||(mode==='date'&&!date)||(!chosen.length&&!attempt)}>{save.isPending?'Сохраняем…':attempt?'Повторить тот же запрос':'Сохранить себестоимость для '+chosen.length+' товаров'}</Button>}
   {attempt&&!save.isPending&&<Button type="button" variant="secondary" onClick={()=>{setAttempt(null);setSkipped(new Set());save.reset();void report.refetch()}}>Проверить файл заново</Button>}
  </GuardedForm>}
  {editor&&<UnitCostRowEditor row={editor} existing={!!sheet?.rows.some(r=>r.line===editor.line)} onSave={update} onRemove={()=>remove(editor.line)} onClose={()=>setEditor(null)}/>}
  </>}
 </section>;
}
