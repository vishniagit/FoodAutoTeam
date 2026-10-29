'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,Skeleton,DateInput} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {calculationRoot,currency} from './calculations';
import s from './CalculationCenter.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

type FileRow={line:number;code:string;name:string;status:string;cost:string|null;source_cost:string|null};
type Sheet={name:string;header_line:number;columns:Record<string,string>;rows:FileRow[]};
type State='new'|'changed'|'same'|'unmatched'|'conflict'|'repeat'|'invalid';
type Item={line:number;code:string;name:string;cost:string|null;sku_id:string|null;sku_name:string|null;sku_status:string|null;expected_version:number;current:string|null;later:{effective_on:string;cost:string}[];unit:string;state:State};
type Report={effective_on:string;history_start:string;today:string;items:Item[];summary:Partial<Record<State,number>>;fingerprint:string};
type Payload={sheet:string;rows:FileRow[];effective_on:string;name:string;source_ref:string;note:string;fingerprint:string;request_key:string;codes:string[]};

const labels:Record<State,string>={new:'Новая себестоимость',changed:'Изменится',same:'Без изменений',unmatched:'Товар не найден',conflict:'Разные цены у одного кода',repeat:'Повтор строки',invalid:'Нет положительной цены'};
const applicable=(item:Item)=>item.state==='new'||item.state==='changed';
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU');
const change=(item:Item)=>item.current&&item.cost?((Number(item.cost)/Number(item.current)-1)*100).toLocaleString('ru-RU',{maximumFractionDigits:1,signDisplay:'always'})+'%':null;

/** The team unit economics workbook (or a corrected copy) → confirmed COGS. */
export function CalculationUnitCosts({write}:{write:boolean}){
 const client=useQueryClient();
 const [file,setFile]=useState(''),[sheets,setSheets]=useState<Sheet[]>([]),[sheetName,setSheetName]=useState(''),[reading,setReading]=useState(false),[fileError,setFileError]=useState('');
 const [mode,setMode]=useState<'history'|'date'>('history'),[date,setDate]=useState(''),[filter,setFilter]=useState<'apply'|'attention'|'all'>('apply'),[visible,setVisible]=useState(15);
 const [skipped,setSkipped]=useState<Set<string>>(new Set()),[source,setSource]=useState(''),[attempt,setAttempt]=useState<Payload|null>(null);
 const sheet=sheets.find(item=>item.name===sheetName);
 const effective=mode==='date'?date:null;
 const report=useQuery({queryKey:['unit-costs-preview',file,sheetName,effective],enabled:!!sheet&&(mode==='history'||!!date),
  queryFn:()=>api<Report>(calculationRoot+'/unit-costs/preview','POST',{sheet:sheet!.name,rows:sheet!.rows,effective_on:effective})});
 const save=useMutation({mutationFn:(body:Payload)=>api<{applied:number;effective_on:string;unchanged:boolean}>(calculationRoot+'/unit-costs','POST',body),
  onSuccess:()=>{for(const key of ['unit-costs-preview','calculation-overview','calculation-costs','calculation-source-rows','calculation-cost-candidates','calculation-imports','products-costs','finance-overview'])void client.invalidateQueries({queryKey:[key]})}});
 async function read(input:File){setReading(true);setFileError('');setSheets([]);setSkipped(new Set());setAttempt(null);save.reset();try{
  if(input.size>10*1024*1024)throw new Error('Файл больше 10 МБ. Сохраните лист юнит-экономики без изображений или экспортируйте CSV.');
  const response=await fetch('/api'+calculationRoot+'/unit-costs/read-file?filename='+encodeURIComponent(input.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:input});
  const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Не удалось прочитать файл');
  setFile(input.name+':'+input.lastModified);setSheets(data.sheets);setSheetName(data.sheets[0]?.name??'');setSource(current=>current||input.name);
 }catch(error){setFileError((error as Error).message)}finally{setReading(false)}}
 const items=report.data?.items??[];
 const chosen=items.filter(item=>applicable(item)&&!skipped.has(item.code));
 const shown=items.filter(item=>filter==='all'||(filter==='apply'?applicable(item):!applicable(item)&&item.state!=='same'));
 const locked=save.isPending||!!attempt;
 function toggle(code:string){setSkipped(previous=>{const next=new Set(previous);if(next.has(code))next.delete(code);else next.add(code);return next})}
 return <section className={s.panel}><HelpHeading as="h2" help={{id:'finance-calculation-unit-costs.5c3c4bc8'}}>Себестоимость из файла юнит-экономики</HelpHeading>
  <p className={s.muted}>Загрузите таблицу юнит-экономики или её исправленную копию: лист с колонками «Код SKU» и «Себестоимость». Перед сохранением видно, что изменится. Подтверждённая себестоимость сразу попадает в прибыль, карточку товара и расчёты. Прежние значения остаются в истории версий.</p>
  {!write?<p className={s.warning}>Загрузка доступна сотрудникам с правом изменения финансов.</p>:<>
  <div className={s.fieldGrid}><label>Файл XLSX или CSV<input type="file" accept=".xlsx,.csv" disabled={reading||locked} onChange={event=>{const input=event.target.files?.[0];if(input)void read(input)}}/></label>
   {sheets.length>1&&<Select label="Лист с себестоимостью" value={sheetName} disabled={locked} onChange={event=>{setSheetName(event.target.value);setSkipped(new Set())}}>{sheets.map(item=><option key={item.name} value={item.name}>{item.name} · {item.rows.length} строк</option>)}</Select>}</div>
  {reading&&<p role="status">Читаем файл…</p>}{fileError&&<p role="alert" className={s.warning}>{fileError}</p>}
  {sheet&&<GuardedForm draft={{file,sheetName,mode,date,skipped:[...skipped],source}} busy={save.isPending} error={save.error} uncertainResult={!!attempt&&!!save.error} className={s.form} onSubmit={event=>{event.preventDefault();if(!report.data||(!chosen.length&&!attempt))return;
    const body=attempt??{sheet:sheet.name,rows:sheet.rows,effective_on:report.data.effective_on,name:'Юнит-экономика · '+sheet.name,source_ref:source,note:'',fingerprint:report.data.fingerprint,request_key:crypto.randomUUID(),codes:chosen.map(item=>item.code)};
    setAttempt(body);return save.mutateAsync(body)}}>
   <fieldset disabled={locked}>
    <div className={s.fieldGrid}>
     <label className={s.check}><input type="radio" name="unit-cost-date" checked={mode==='history'} onChange={()=>setMode('history')}/>Для всей истории продаж{report.data?' — с '+day(report.data.history_start):''}</label>
     <label className={s.check}><input type="radio" name="unit-cost-date" checked={mode==='date'} onChange={()=>setMode('date')}/>Только с выбранной даты</label>
     {mode==='date'&&<DateInput label="Действует с" type="date" required max={report.data?.today} value={date} onChange={event=>setDate(event.target.value)}/>}
     <label>Источник<input required minLength={3} maxLength={1000} value={source} onChange={event=>setSource(event.target.value)} placeholder="Файл, версия или ссылка на таблицу"/></label>
    </div>
    <p className={s.muted}>«Вся история» нужна, если себестоимость ещё не была подтверждена: иначе прошлые продажи останутся без неё. Для исправления цены, которая изменилась с какого-то дня, выберите дату.</p>
   </fieldset>
   {report.isPending?<Skeleton/>:report.error?<ErrorState error={report.error} retry={()=>void report.refetch()}/>:report.data&&<>
    <div className={s.grid}>{(['new','changed','same'] as State[]).map(state=><div className={s.metric} key={state}><span>{labels[state]}</span><strong>{report.data.summary[state]??0}</strong></div>)}<div className={s.metric} data-help-anchor><span>Требуют внимания<ContextHelp help={{id:'finance-calculation-unit-costs.fact-1a25c7b2',context:{...responseHelpContext(report),value:items.filter(item=>!applicable(item)&&item.state!=='same').length,unit:'number'}}}/></span><strong className={items.some(item=>!applicable(item)&&item.state!=='same')?s.negative:undefined}>{items.filter(item=>!applicable(item)&&item.state!=='same').length}</strong></div></div>
    <div className={s.toolbar}><Select label="Показать" value={filter} onChange={event=>{setFilter(event.target.value as typeof filter);setVisible(15)}}><option value="apply">К применению</option><option value="attention">Требуют внимания</option><option value="all">Все строки файла</option></Select><p className={s.muted}>Показано {Math.min(visible,shown.length)} из {shown.length} · выбрано к сохранению {chosen.length}</p></div>
    <div className={s.tableWrap} tabIndex={0} role="region" aria-label="Себестоимость из файла"><table className={s.table}><thead><tr><th>Товар<ContextHelp help={{id:'finance-calculation-unit-costs.638867d5'}}/></th><th>В файле<ContextHelp help={{id:'finance-calculation-unit-costs.b5962758'}}/></th><th>Сейчас<ContextHelp help={{id:'finance-calculation-unit-costs.88be20fd'}}/></th><th>Статус<ContextHelp help={{id:'finance-calculation-unit-costs.f7f293b5'}}/></th></tr></thead><tbody>{shown.slice(0,visible).map(item=><tr key={item.line} data-ui="record-card">
     <td data-label="Товар">{applicable(item)?<label className={s.check}><input type="checkbox" disabled={locked} checked={!skipped.has(item.code)} onChange={()=>toggle(item.code)} aria-label={'Сохранить себестоимость '+item.code}/>{item.sku_name??item.name}</label>:<>{item.sku_name??(item.name||'Без названия')}</>}<small>{item.code} · строка {item.line}{item.sku_status==='archived'?' · товар в архиве':''}</small><span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-unit-costs.638867d5'}}/></span></td>
     <td data-label="В файле">{currency(item.cost)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-unit-costs.b5962758'}}/></span></td>
     <td data-label="Сейчас">{item.current?currency(item.current):'Не подтверждена'}{change(item)&&item.state==='changed'&&<small>{change(item)}</small>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-unit-costs.88be20fd'}}/></span></td>
     <td data-label="Статус">{labels[item.state]}{item.state==='unmatched'&&<small>Сверьте код в каталоге или на вкладке «Документы и сверка»</small>}{item.state==='conflict'&&<small>Оставьте в файле одну цену для кода</small>}{item.later.map(later=><small key={later.effective_on}>С {day(later.effective_on)} действует {currency(later.cost)}: после этой даты останется она</small>)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-unit-costs.f7f293b5'}}/></span></td>
    </tr>)}</tbody></table></div>
    {shown.length>visible&&<Button type="button" variant="secondary" onClick={()=>setVisible(count=>count+15)}>Показать ещё 15</Button>}
    {!shown.length&&<p className={s.empty}>{filter==='apply'?'Нет новых или изменённых цен: себестоимость уже совпадает с файлом.':'Строк с таким статусом нет.'}</p>}
   </>}
   {save.error&&<ErrorState error={save.error}/>}
   {save.isSuccess?<p role="status" className={s.notice}>Сохранено товаров: {save.data.applied}. Себестоимость действует с {day(save.data.effective_on)} и уже учитывается в прибыли.</p>
    :<Button type="submit" disabled={!report.data||save.isPending||source.trim().length<3||(!chosen.length&&!attempt)}>{save.isPending?'Сохраняем…':attempt?'Повторить тот же запрос':'Сохранить себестоимость для '+chosen.length+' товаров'}</Button>}
   {attempt&&!save.isPending&&<Button type="button" variant="secondary" onClick={()=>{setAttempt(null);setSkipped(new Set());save.reset();void report.refetch()}}>Проверить файл заново</Button>}
  </GuardedForm>}
  </>}
 </section>;
}
