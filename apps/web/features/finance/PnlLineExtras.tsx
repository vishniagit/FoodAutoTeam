'use client';
import {useState} from 'react';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {ErrorState} from '../../ui';
import {cents} from './pnlEditor';
import {fromCents} from './PnlTools';
import type {PnlEditor} from './pnlEditor';
import type {PnlReport} from './pnl';
import styles from './Pnl.module.css';

/** Optional split of a manual amount by marketplace account; the parts must add up exactly. */
export function PnlAllocation({data,editor,code,readonly}:{data:PnlReport;editor:PnlEditor;code:string;readonly:boolean}){
 const accounts=data.channels?.accounts??[],input=editor.form.lines.find(line=>line.code===code);
 if(!accounts.length||!input)return null;
 const parts=input.allocation,total=cents(input.amount);
 const used=parts?Object.values(parts).reduce<bigint|null>((sum,value)=>{const part=value.trim()?cents(value):0n;return sum===null||part===null?null:sum+part},0n):null;
 const rest=total!==null&&used!==null?total-used:null;
 return <fieldset className={styles.allocation}><legend><label className={styles.check}><input type="checkbox" disabled={readonly} checked={!!parts} onChange={event=>editor.line(code,{allocation:event.target.checked?Object.fromEntries(accounts.map((account,index)=>[account.id,index===0?input.amount:''])):null,verified:false})}/>Разделить по площадкам</label></legend>
  {parts&&<>{accounts.map(account=><label key={account.id}>{account.label}<input inputMode="decimal" disabled={readonly} value={parts[account.id]??''} onChange={event=>editor.line(code,{allocation:{...parts,[account.id]:event.target.value},verified:false})}/></label>)}
  <small role="status">{rest===null?'Проверьте суммы: до копеек':rest===0n?'Распределено полностью':'Осталось распределить: '+helpMoney(fromCents(rest))}</small></>}
 </fieldset>;
}

const TYPES:Record<string,string>={pdf:'application/pdf',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',txt:'text/plain'};
const base64=(file:File)=>new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]??'');reader.onerror=()=>reject(reader.error);reader.readAsDataURL(file)});

/** Scans and calculations attached to the month, tagged with the article; they never change the figures. */
export function PnlDocuments({data,code,label,refresh}:{data:PnlReport;code:string;label:string;refresh?:()=>void}){
 const [busy,setBusy]=useState(false),[error,setError]=useState<unknown>(null),[note,setNote]=useState('');
 const files=(data.attachments??[]).filter(file=>file.code===code);
 const canUpload=data.can_write&&data.status!=='closed'&&!!data.id;
 const upload=async(file?:File)=>{
  if(!file||!data.id)return;setError(null);setNote('');
  const type=TYPES[file.name.split('.').pop()?.toLowerCase()??''];
  if(!type){setError(new Error('Подойдут PDF, PNG, JPEG или TXT'));return}
  if(file.size>5*1024*1024){setError(new Error('Файл больше 5 МБ'));return}
  setBusy(true);
  try{const result=await api<{duplicate:boolean}>('/attachments/pnl_month/'+data.id,'POST',{object_version:data.version,file_name:file.name,mime_type:type,content_base64:await base64(file),note:'line:'+code});
   if(result.duplicate)setNote('Этот файл уже прикреплён к месяцу.');refresh?.()}
  catch(failure){setError(failure)}finally{setBusy(false)}
 };
 if(!files.length&&!canUpload)return data.id?null:<p className={styles.muted}>Документы можно прикрепить после первого сохранения месяца.</p>;
 return <div className={styles.documents}><strong>Документы</strong>{files.length?<ul>{files.map(file=><li key={file.id}><a className="fat-link" href={'/api/attachments/'+file.id+'/download'} download>{file.file_name}</a> <small>{Math.max(1,Math.round(file.size/1024))} КБ</small></li>)}</ul>:<small>Нет прикреплённых документов</small>}
  {canUpload&&<label className={styles.upload}>{busy?'Загружаем…':'Прикрепить документ'}<input type="file" aria-label={label+' — прикрепить документ'} accept=".pdf,.png,.jpg,.jpeg,.txt" disabled={busy} onChange={event=>{void upload(event.target.files?.[0]);event.target.value=''}}/></label>}
  {note&&<small role="status">{note}</small>}{error!=null&&<ErrorState error={error as Error}/>}</div>;
}
