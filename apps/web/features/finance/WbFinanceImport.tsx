'use client';
import {useState,useRef} from 'react';
import Link from 'next/link';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,DateInput,ErrorState,Select} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import type {WbOverview} from './wbFinance';
import {wbMoney} from './wbFinance';
import styles from './WbFinance.module.css';
type Preview={job_id?:string;preview_hash:string;file_sha256:string;rows:number;payout:string;currency:string;report_id:string};
export function WbFinanceImport({data}:{data:WbOverview}){const user=useSession(),[open,setOpen]=useState(false);if(!user.permissions.includes('finance.write'))return null;return <><Button variant="secondary" disabled={!data.accounts.length} onClick={()=>setOpen(true)}>Загрузить полный отчёт из файла</Button><GuardedDialog open={open} onOpenChange={setOpen} title="Импорт полного отчёта WB">{open&&<ImportForm data={data}/>}</GuardedDialog></>}
function ImportForm({data}:{data:WbOverview}){
 const fileVersion=useRef(0);
 const client=useQueryClient(),[manifest,setManifest]=useState({account_id:data.accounts[0]?.id??'',report_id:'',since:data.since,until:data.until,currency:data.currency,report_type:1,expected_rows:0,expected_payout:'',source_ref:'',full_report_confirmed:false}),[file,setFile]=useState<{filename:string;content:string}|null>(null),[fileError,setFileError]=useState<Error|null>(null),[preview,setPreview]=useState<Preview|null>(null);
 const check=useMutation({mutationFn:()=>api<Preview>('/v2/finance/wb/import/preview','POST',{manifest,...file}),onSuccess:setPreview});
 const save=useMutation({mutationFn:()=>api<Preview>('/v2/finance/wb/import','POST',{manifest,...file,preview_hash:preview?.preview_hash}),onSuccess:()=>{void client.invalidateQueries({queryKey:['wb-finance']});}});
 const busy=check.isPending||save.isPending;
 const update=(patch:Partial<typeof manifest>)=>{setManifest(old=>({...old,...patch}));setPreview(null);check.reset();save.reset();};
 const choose=async(value:File|undefined)=>{const version=++fileVersion.current;setPreview(null);setFile(null);setFileError(null);check.reset();save.reset();if(!value)return;if(value.size>8*1024*1024){setFileError(new Error('Файл больше 8 МБ.'));return;}try{const bytes=new Uint8Array(await value.arrayBuffer());if(version!==fileVersion.current)return;let binary='';for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));setFile({filename:value.name,content:btoa(binary)});setManifest(old=>({...old,source_ref:old.source_ref||value.name}));}catch{setFileError(new Error('Не удалось прочитать файл.'));}};
 if(save.isSuccess&&preview)return <div><p role="status">Полный отчёт № {preview.report_id} сохранён: {preview.rows} строк, начислено {wbMoney(preview.payout,preview.currency)}.</p><p>Один отчёт не подтверждает полноту всех отчётов кабинета за период.</p><Link className="fat-button fat-button-primary" href={'/finance/wb?'+new URLSearchParams({report:manifest.account_id+':'+manifest.report_id,from:manifest.since,to:manifest.until,currency:manifest.currency})}>Открыть загруженный отчёт</Link>{save.data?.job_id&&<p><a className="fat-link" href={'/api/v2/finance/wb/import/source/'+encodeURIComponent(save.data.job_id)} download>Скачать сохранённый исходный файл</a></p>}</div>;
 return <GuardedForm draft={{manifest,filename:file?.filename}} busy={busy} error={save.error??check.error} reviewHref="/finance/wb/reports" onSubmit={event=>{event.preventDefault();return check.mutateAsync();}}>
 <p>Загрузите весь исходный отчёт с идентификаторами rrdId. Укажите число строк и начисление из кабинета для независимой сверки. Неполный файл не публикуется.</p>
 <div className={styles.toolbar}><Select label="Кабинет WB" value={manifest.account_id} disabled={busy} onChange={e=>update({account_id:e.target.value})}>{data.accounts.map(a=><option key={a.id} value={a.id}>{a.label}</option>)}</Select><label>Номер отчёта<input value={manifest.report_id} pattern="[1-9][0-9]{0,19}" required disabled={busy} onChange={e=>update({report_id:e.target.value})}/></label><Select label="Тип отчёта" value={manifest.report_type} disabled={busy} onChange={e=>update({report_type:Number(e.target.value)})}><option value={1}>Основной</option><option value={2}>Выкуп</option></Select>
 <DateInput label="Начало отчёта" value={manifest.since} required disabled={busy} onChange={e=>update({since:e.target.value})}/><DateInput label="Конец отчёта" value={manifest.until} required disabled={busy} onChange={e=>update({until:e.target.value})}/><label>Валюта<input value={manifest.currency} pattern="[A-Z]{3}" maxLength={3} required disabled={busy} onChange={e=>update({currency:e.target.value.toUpperCase()})}/></label>
 <label>Строк по данным кабинета<input type="number" min={1} max={100000} required value={manifest.expected_rows||''} disabled={busy} onChange={e=>update({expected_rows:Number(e.target.value)})}/></label><label>Начислено по данным кабинета<input inputMode="decimal" value={manifest.expected_payout} required pattern="-?[0-9]+([.,][0-9]{1,2})?" disabled={busy} onChange={e=>update({expected_payout:e.target.value.replace(',','.')})}/></label></div>
 <label>Источник отчёта<input maxLength={500} minLength={8} required disabled={busy} value={manifest.source_ref} onChange={e=>update({source_ref:e.target.value})} placeholder="Название выгрузки и основание сверки"/></label>
 <label>Файл отчёта · до 8 МБ<input type="file" accept=".json,.csv,.xlsx" disabled={busy} required onChange={e=>void choose(e.target.files?.[0])}/></label>
 <p className="fat-muted">CSV UTF-8, XLSX или JSON с именами полей WB API. Формулы, изменённые номера строк и файл без rrdId не принимаются. Если кабинет выгрузил другие столбцы, нужен проверенный образец для сопоставления. <a className="fat-link" href="/api/v2/finance/wb/import/template" download>Скачать шаблон колонок</a></p>
 <label><input type="checkbox" checked={manifest.full_report_confirmed} disabled={busy} required onChange={e=>update({full_report_confirmed:e.target.checked})}/> Файл содержит весь отчёт; контрольные значения сверены с кабинетом.</label>
 {(fileError||check.error||save.error)&&<ErrorState error={fileError??check.error??save.error}/>}
 <div className={styles.tableActions}><Button type="submit" disabled={!file||busy}>Проверить файл</Button>{preview&&<Button type="button" disabled={busy} onClick={()=>save.mutate()}>Подтвердить импорт · строк: {preview.rows}</Button>}</div>
 {preview&&<p role="status">Контрольные значения совпали: {preview.rows} строк, начислено {wbMoney(preview.payout,preview.currency)}. Импорт сохранит исходные строки и источник.</p>}
 </GuardedForm>;
}
