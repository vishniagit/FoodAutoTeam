'use client';
import {useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {cashMoney} from './cash';
import styles from './Pnl.module.css';
type SalesRow={month:string;code:string;amount:string|null;source_note:string;error:string|null;column:string;period_issue?:string|null;cached_formula?:boolean};
type Preview={rows:SalesRow[];months?:SalesRow[];errors:string[];skipped_columns?:{column:string;code:string}[]};
export function PnlSalesBudgetImport({month,currentValue,disabled,onUse}:{month:string;currentValue:string;disabled:boolean;onUse:(amount:string)=>void}){
 const [open,setOpen]=useState(false),[source,setSource]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState<Error|null>(null),[preview,setPreview]=useState<Preview|null>(null),[replace,setReplace]=useState(false);
 const request=useRef(0);
 const sources=useQuery({queryKey:['pnl-sales-import-sources'],queryFn:()=>api<{items:{id:string;name:string}[]}>('/pnl/budget-import-sources'),enabled:open,retry:false});
 const row=preview?.rows.find(r=>r.code==='sales'),overwrite=!!currentValue.trim()&&currentValue!==row?.amount;
 async function load(body:unknown){const token=++request.current;setBusy(true);setPreview(null);setError(null);setReplace(false);try{const result=await api<Preview>('/pnl/'+month+'/import-preview','POST',body);if(request.current===token)setPreview(result)}catch(e){if(request.current===token)setError(e as Error)}finally{if(request.current===token)setBusy(false)}}
 async function file(chosen?:File){if(!chosen)return;if(chosen.size>10*1024*1024){setError(Error('Файл превышает 10 МБ'));return}try{const content=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('Не удалось прочитать файл'));reader.readAsDataURL(chosen)});await load({target:'budget',file_name:chosen.name,content_base64:content})}catch(e){setError(e as Error)}}
 return <><Button type="button" variant="secondary" disabled={disabled} onClick={()=>setOpen(true)}>Бюджет продаж из таблицы</Button>
  <GuardedDialog open={open} onOpenChange={setOpen} title="Бюджет продаж из таблицы"><div className={styles.stack}>
   <p>Из листа «план затрат» берётся только строка «ОБЩИЕ ПРОДАЖИ факт/прогноз» и колонки «ПРОГНОЗ». Платёжный план и фактическая выручка при этом не меняются.</p>
   <Select label="Сохранённый план затрат" value={source} disabled={busy} onChange={e=>{setSource(e.target.value);setPreview(null)}}><option value="">Выберите документ</option>{sources.data?.items.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</Select>
   <Button type="button" variant="secondary" disabled={busy||!source} onClick={()=>void load({target:'budget',source_import_id:source})}>Предпросмотр сохранённого плана</Button>
   {sources.error&&<ErrorState error={sources.error}/>}
   <label>Или файл XLSX / CSV<input type="file" accept=".xlsx,.csv" disabled={busy} onChange={e=>void file(e.target.files?.[0])}/></label>
   {busy&&<p role="status">Читаем план…</p>}{error&&<ErrorState error={error}/>}
   {preview&&<><ul>{(preview.months??preview.rows).map(r=><li key={r.month+':'+r.column}>{r.month}: {r.error??cashMoney(r.amount)}{r.month===month?' · выбранный месяц':''}{r.period_issue==='year_corrected'?' · год исправлен по порядку колонок':r.period_issue==='year_inferred'?' · год определён по порядку колонок':''}</li>)}</ul>
    {!!preview.skipped_columns?.length&&<p>Пропущены колонки с повтором или неясным месяцем: {preview.skipped_columns.map(c=>c.column).join(', ')}.</p>}
    {preview.errors.map(message=><p role="alert" key={message}>{message}</p>)}
    {row?.cached_formula&&<p>Используется сохранённое числовое значение ячейки. Формула не исполнялась.</p>}
    {row?.source_note&&<p>{row.source_note}</p>}
    {overwrite&&<label><input type="checkbox" checked={replace} onChange={e=>setReplace(e.target.checked)}/>Заменить введённую выручку {cashMoney(currentValue)} суммой из файла</label>}
    <Button type="button" disabled={busy||!!preview.errors.length||!row?.amount||!!row.error||overwrite&&!replace} onClick={()=>{if(row?.amount){onUse(row.amount);setOpen(false)}}}>Перенести выручку в план {month}</Button>
    <p>После переноса проверьте весь план месяца и нажмите «Сохранить план».</p>
   </>}
  </div></GuardedDialog>
 </>;
}
