'use client';
import Link from 'next/link';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import {calculationRoot,currency,type CalculationProduct,type ImportBatch,type ImportPayload,type SourceRow} from './calculations';
import s from './CalculationCenter.module.css';

const kinds:Record<string,string>={cost:'Себестоимость',procurement:'Пополнение',candidate:'Кандидаты',launch:'План запуска',portfolio:'Портфель',analytics:'Аналитика',budget:'Бюджет и ДДС',evidence:'Другие сведения'};
const states:Record<string,string>={review:'Нужна сверка',linked:'Связь подтверждена',applied:'Стоимость сохранена',rejected:'Отклонено',development:'В разработке'};
export function CalculationSources({products,write}:{products:CalculationProduct[];write:boolean}){
 const client=useQueryClient(),session=useSession();
 const [batch,setBatch]=useState(''),[kind,setKind]=useState('cost'),[status,setStatus]=useState(''),[search,setSearch]=useState(''),[offset,setOffset]=useState(0),[upload,setUpload]=useState(false),[selected,setSelected]=useState<SourceRow|null>(null),[notice,setNotice]=useState('');
 const imports=useQuery({queryKey:['calculation-imports'],queryFn:()=>api<{items:ImportBatch[]}>(calculationRoot+'/imports')});
 const params=new URLSearchParams({kind,q:search,offset:String(offset),...(batch?{import_id:batch}:{}),...(status?{status}:{} )});
 const rows=useQuery({queryKey:['calculation-source-rows',params.toString()],queryFn:()=>api<{total:number;items:SourceRow[]}>(calculationRoot+'/rows?'+params)});
 const refresh=()=>{void client.invalidateQueries({queryKey:['calculation-source-rows']});void client.invalidateQueries({queryKey:['calculation-imports']})};
 return <div className={s.workspace}>
  <div className={s.actions}>{write&&<Button onClick={()=>setUpload(true)}>Загрузить XLSX / CSV</Button>}<span className={s.muted}>Исходная строка сохраняется вместе с листом, номером и результатом сверки.</span></div>
  {notice&&<p role="status" className={s.notice}>{notice}</p>}
  {imports.error&&<ErrorState error={imports.error} retry={()=>void imports.refetch()}/>}
  <div className={s.grid+' '+s.documents}>{imports.data?.items.map(item=><button className={s.metric} key={item.id} onClick={()=>{setBatch(item.id);setOffset(0)}} aria-pressed={batch===item.id}><span>{item.name}</span><strong>{item.metadata.rows}</strong><span>строк · {new Date(item.created_at).toLocaleDateString('ru-RU')}</span></button>)}</div>
  <section className={s.panel}><div className={s.toolbar}>
   <label>Документ<select value={batch} onChange={e=>{setBatch(e.target.value);setOffset(0)}}><option value="">Все документы</option>{imports.data?.items.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
   <label>Блок<select value={kind} onChange={e=>{setKind(e.target.value);setOffset(0)}}>{Object.entries(kinds).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
   <label>Состояние<select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0)}}><option value="">Все</option>{Object.entries(states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
   <label>Найти строку<input value={search} onChange={e=>{setSearch(e.target.value);setOffset(0)}} placeholder="Код или название"/></label>
  </div></section>
  {rows.isPending?<Skeleton/>:rows.error?<ErrorState error={rows.error} retry={()=>void rows.refetch()}/>:<>
   <p className={s.muted}>Найдено строк: {rows.data?.total??0}</p><div className={s.rowList}>{rows.data?.items.map(row=><article className={s.source} key={row.id}>
    <div className={s.sourceHead}><div><strong>{row.payload.name||'Без названия'}</strong><p className={s.muted}>{row.sheet} · строка {row.source_line} · {row.payload.code||'Без кода'}</p></div><span className={s.badge}>{states[row.status]??row.status}</span></div>
    {row.kind==='cost'&&<span>Стоимость источника: <b>{currency(row.payload.cost)}</b></span>}
    {!!row.issues.length&&<ul className={s.issue}>{row.issues.map((issue,i)=><li key={i}>{issue}</li>)}</ul>}
    <div className={s.actions}>{write&&<Button variant="secondary" onClick={()=>setSelected(row)}>Сверить строку</Button>}{row.status==='linked'&&row.sku_id&&row.kind==='cost'&&<Link className="fat-button fat-button-secondary" href={'/finance/calculations/costs?sku='+encodeURIComponent(row.sku_id)+'&source_row='+row.id}>Составить стоимость</Link>}{row.status==='linked'&&row.sku_id&&row.kind==='procurement'&&<Link className="fat-button fat-button-secondary" href={'/finance/calculations/procurement?sku='+encodeURIComponent(row.sku_id)+'&source_row='+row.id}>Рассчитать по снимку</Link>}{row.status==='development'&&<Link href="/products/development">Открыть разработку</Link>}</div>
    <details><summary>Исходные ячейки и решение</summary><pre className={s.raw} tabIndex={0} role="region" aria-label="Исходные данные строки">{JSON.stringify({ячейки:row.payload.raw,решение:row.resolution},null,2)}</pre></details>
   </article>)}</div>
   {!rows.data?.items.length&&<p className={s.empty}>Строк с такими фильтрами нет. Выберите другой блок или загрузите документ.</p>}
   <nav className={s.pager} aria-label="Страницы источников"><Button variant="secondary" disabled={offset===0||rows.isFetching} onClick={()=>setOffset(Math.max(0,offset-50))}>Назад</Button><span>Страница {Math.floor(offset/50)+1}</span><Button variant="secondary" disabled={offset+50>=(rows.data?.total??0)||rows.isFetching} onClick={()=>setOffset(offset+50)}>Далее</Button></nav>
  </>}
  {write&&<GuardedDialog open={upload} onOpenChange={setUpload} title="Загрузка документов команды">{upload&&<ImportForm done={()=>{setUpload(false);setNotice('Документ загружен в очередь сверки. Стоимость товаров пока не изменена.');refresh()}}/>}</GuardedDialog>}
  {selected&&<GuardedDialog open onOpenChange={open=>{if(!open)setSelected(null)}} title="Сверка строки источника"><ResolveForm key={selected.id+':'+selected.version} row={selected} products={products} promote={session.permissions.includes('ideas.write')} done={()=>{setSelected(null);setNotice('Решение по строке сохранено.');refresh()}}/></GuardedDialog>}
 </div>;
}

function ImportForm({done}:{done:()=>void}){
 const [document,setDocument]=useState<ImportPayload|null>(null),[source,setSource]=useState(''),[fileError,setFileError]=useState(''),[reading,setReading]=useState(false),[attempt,setAttempt]=useState<ImportPayload|null>(null);
 const preview=useMutation({mutationFn:(body:ImportPayload)=>api<{total:number;matched:number;kinds:Record<string,number>}>(calculationRoot+'/imports/preview','POST',body)});
 const save=useMutation({mutationFn:(body:ImportPayload)=>api(calculationRoot+'/imports','POST',body),onSuccess:done});
 async function read(file:File){setReading(true);setFileError('');setDocument(null);preview.reset();try{
  if(file.size>10*1024*1024)throw new Error('Файл больше 10 МБ. Сохраните нужные листы без изображений или экспортируйте CSV.');
  const response=await fetch('/api'+calculationRoot+'/read-file?filename='+encodeURIComponent(file.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file});
  const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Не удалось прочитать файл');
  setDocument({...data,source_ref:source});
 }catch(error){setFileError((error as Error).message)}finally{setReading(false)}}
 const body=document?{...document,source_ref:source}:null;
 return <GuardedForm draft={{document:document?.name,source}} busy={reading||save.isPending} error={save.error} uncertainResult={!!attempt&&!!save.error} className={s.form} onSubmit={e=>{e.preventDefault();if(body){const value=attempt??body;setAttempt(value);return save.mutateAsync(value)}}}>
  <fieldset disabled={reading||save.isPending||!!attempt}><label>Файл XLSX или CSV<input type="file" accept=".xlsx,.csv" onChange={e=>{const file=e.target.files?.[0];if(file)void read(file)}}/></label><label>Источник или ссылка на документ<input required minLength={3} maxLength={1000} value={source} onChange={e=>{setSource(e.target.value);preview.reset()}} placeholder="Документ команды, период или Google-таблица"/></label></fieldset>
  {reading&&<p role="status">Читаем листы и ячейки…</p>}{fileError&&<p role="alert">{fileError}</p>}
  {body&&<Button type="button" variant="secondary" disabled={source.length<3||preview.isPending||!!attempt} onClick={()=>preview.mutate(body)}>Проверить сопоставление</Button>}
  {preview.error&&<ErrorState error={preview.error}/>} {preview.data&&<div className={s.notice}>Строк: {preview.data.total} · точных совпадений: {preview.data.matched}.<ul>{Object.entries(preview.data.kinds).map(([key,value])=><li key={key}>{kinds[key]??key}: {value}</li>)}</ul>Все строки будут сохранены для проверки. Изменения каталога выполняются отдельным решением.</div>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={!preview.data||save.isPending}>{save.isPending?'Сохраняем…':attempt?'Повторить тот же импорт':'Сохранить документ для сверки'}</Button>
 </GuardedForm>;
}

function ResolveForm({row,products,promote,done}:{row:SourceRow;products:CalculationProduct[];promote:boolean;done:()=>void}){
 const [sku,setSku]=useState(row.sku_id??''),[note,setNote]=useState('');
 const save=useMutation({mutationFn:(action:'link'|'reject')=>api(calculationRoot+'/rows/'+row.id+'/resolve','POST',{version:row.version,sku_id:sku||null,action,note}),onSuccess:done});
 const develop=useMutation({mutationFn:()=>api(calculationRoot+'/rows/'+row.id+'/development','POST',{version:row.version,note}),onSuccess:done});
 const closed=['applied','development'].includes(row.status),busy=save.isPending||develop.isPending,conflict=(save.error as {status?:number})?.status===409;
 return <GuardedForm draft={{sku,note}} busy={busy} error={save.error??develop.error} className={s.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync('link')}}>
  <p>{row.payload.name} · {row.sheet}, строка {row.source_line}</p><ul className={s.issue}>{row.issues.map((issue,i)=><li key={i}>{issue}</li>)}</ul>
  <fieldset disabled={busy||closed||conflict}><label>Товар каталога<select value={sku} onChange={e=>setSku(e.target.value)}><option value="">Не выбран</option>{products.map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</select></label>{sku&&<p className={s.selection}>{products.find(product=>product.id===sku)?.name}</p>}{!!row.payload.suggestions?.length&&<p className={s.muted}>Возможные совпадения по названию: {row.payload.suggestions.map(p=>p.code+' — '+p.name).join('; ')}. Проверьте вес, вкус и состав набора.</p>}<label>Основание решения<textarea required minLength={3} maxLength={1000} value={note} onChange={e=>setNote(e.target.value)} placeholder="Что сверено: код, вес, вкус, число упаковок, источник"/></label></fieldset>
  {(save.error||develop.error)&&<ErrorState error={save.error??develop.error}/>}
  {!closed&&<div className={s.actions}><Button type="submit" disabled={!sku||note.trim().length<3||busy||conflict}>Подтвердить связь</Button><Button type="button" variant="secondary" disabled={note.trim().length<3||busy||conflict} onClick={()=>save.mutate('reject')}>Отклонить строку</Button>{promote&&['candidate','portfolio','launch'].includes(row.kind)&&<Button type="button" variant="secondary" disabled={note.trim().length<3||busy} onClick={()=>develop.mutate()}>Создать разработку новинки</Button>}</div>}
 </GuardedForm>;
}
