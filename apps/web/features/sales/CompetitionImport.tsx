'use client';
import {useState,type ChangeEvent} from 'react';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,timestamp} from '../../lib/format';
import {marketplaceName} from '../../lib/marketplaces';
import {Button,ErrorState,Select} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {useNotice} from '../../ui/Toast';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import styles from './Competition.module.css';

type FileBody={file_name:string;content_base64:string;timezone:string};
type Preview={preview_hash:string;rows:{sheet:string;row:number;name:string;own_provider:string;own_sku:string;seller:string;price:string;observed_at?:string;status:string;errors:string[]}[];summary:{ready:number;existing:number;duplicate:number;error:number};skipped:number;can_apply:boolean};
const status:Record<string,string>={ready:'Готово к загрузке',existing:'Уже загружено',duplicate:'Повтор в файле',error:'Исправьте строку'};
const rowColumns:ColumnDef<Preview['rows'][number]>[]=[
 {id:'row',header:'Строка',cell:({row:{original:row}})=><>{row.sheet} · {row.row}</>},
 {id:'own',header:'Наш товар',cell:({row:{original:row}})=><>{row.name||row.own_sku}<small className="fat-row-note">{marketplaceName(row.own_provider)} · {row.own_sku}</small></>},
 {id:'seller',header:'Конкурент и цена',cell:({row:{original:row}})=><>{row.seller} · {money(row.status==='error'?null:row.price)}</>},
 {id:'observed_at',header:'Дата проверки',cell:({row:{original:row}})=>timestamp(row.observed_at)},
 {id:'status',header:'Результат',cell:({row:{original:row}})=><>{status[row.status]}{row.errors.map((message,i)=><small className="fat-row-note" key={i}>{message}</small>)}</>},
];

export function CompetitionImport({changed,offerId}:{changed:()=>void;offerId?:string}){
 const [notice,inline]=useNotice(),[body,setBody]=useState<FileBody|null>(null),[zone,setZone]=useState('Europe/Moscow'),[reading,setReading]=useState(false),[error,setError]=useState<Error|null>(null);
 const preview=useMutation({mutationFn:()=>api<Preview>('/competition/imports/preview','POST',body)});
 const apply=useMutation({mutationFn:()=>api<{created:number;existing:number}>('/competition/imports/apply','POST',{...body,preview_hash:preview.data?.preview_hash}),onSuccess:r=>{notice(`Загружено наблюдений: ${r.created}. Уже существовало: ${r.existing}.`);changed()}});
 const busy=reading||preview.isPending||apply.isPending;
 async function select(event:ChangeEvent<HTMLInputElement>){
  const file=event.target.files?.[0];setError(null);setBody(null);preview.reset();apply.reset();notice('');if(!file)return;
  if(file.size>2*1024*1024){setError(new Error('Файл больше 2 МБ'));return}
  setReading(true);
  try{
   const encoded=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(new Error('Не удалось прочитать файл'));reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(file)});
   setBody({file_name:file.name,content_base64:encoded,timezone:zone});
  }catch(value){setError(value instanceof Error?value:new Error('Не удалось прочитать файл'))}finally{setReading(false)}
 }
 const ready=!!preview.data?.can_apply&&preview.data.summary.ready>0&&!apply.isSuccess;
 return <GuardedForm className={styles.importForm} draft={body} busy={busy} clean={apply.isSuccess} error={apply.error} onSubmit={()=>ready?apply.mutateAsync():undefined}>
 <p>Загрузите наблюдения из Excel или CSV. Шаблон содержит ваши площадки и SKU; заполните данные выбранных конкурентов. Пустые строки шаблона пропускаются.</p>
 <a className="fat-button fat-button-secondary" href={'/api/competition/import-template'+(offerId?'?offer_id='+encodeURIComponent(offerId):'')} download>Скачать шаблон CSV</a>
 <label>Файл с ценами конкурентов<input type="file" accept=".csv,.xlsx" onChange={event=>void select(event)}/></label>
 <Select label="Часовой пояс дат файла" value={zone} onChange={e=>{setZone(e.target.value);if(body)setBody({...body,timezone:e.target.value});preview.reset();apply.reset();notice('')}}><option value="Europe/Moscow">Москва</option><option value="UTC">UTC</option></Select>
 <p className="fat-muted">До 2 МБ и 500 наблюдений. Количество — в кг, л или шт.; для 500 г укажите 0,5 кг. Дату проверки запишите текстом: 24.10.2026 12:30 или ISO с часовым поясом. Укажите, общедоступна ли цена. Формулы замените значениями.</p>
 <Button type="button" variant="secondary" disabled={!body||busy} onClick={()=>{apply.reset();notice('');preview.mutate()}}>Проверить файл</Button>
 {error&&<ErrorState error={error}/>} {preview.error&&<ErrorState error={preview.error}/>}
 {preview.data&&<section><h3>Проверка файла</h3><p role="status">Готово: {preview.data.summary.ready} · уже загружено: {preview.data.summary.existing} · повторов: {preview.data.summary.duplicate} · ошибок: {preview.data.summary.error}.</p>{preview.data.skipped>0&&<p className="fat-muted">Пропущено пустых строк шаблона: {preview.data.skipped}.</p>}
 <DataTable data={preview.data.rows} columns={rowColumns} label="Проверка файла" stickyHeader={false} sortable={false} rowId={row=>row.sheet+':'+row.row} empty="В файле нет строк с наблюдениями."/>
 {!preview.data.can_apply&&<p className="fat-notice">Исправьте строки с ошибками и проверьте файл заново. Данные из файла пока не сохранены.</p>}
 {ready&&<Button type="submit" disabled={busy}>Загрузить {preview.data.summary.ready} новых наблюдений</Button>}
 {!preview.data.summary.ready&&preview.data.can_apply&&<p>Все наблюдения из файла уже загружены.</p>}</section>}
 {apply.error&&<ErrorState error={apply.error}/>} {inline}
 </GuardedForm>;
}
