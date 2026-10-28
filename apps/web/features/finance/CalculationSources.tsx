'use client';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useState} from 'react';
import {useInfiniteQuery,useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton,Select,ErrorNote} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import {calculationRoot,currency,type CalculationProduct,type ImportBatch,type ImportPayload,type SourceRow} from './calculations';
import s from './CalculationCenter.module.css';

const kinds:Record<string,string>={cost:'Себестоимость',procurement:'Пополнение',candidate:'Кандидаты',launch:'План запуска',portfolio:'Портфель',analytics:'Аналитика',budget:'Бюджет и ДДС',evidence:'Другие сведения'};
// Proposals from the team document review; selecting one still requires an explicit CAS decision.
const reviewedCodes:Record<string,string>={'1201019135':'1201019142','1205011106':'1205011105','1201010226':'1201010233','201008141':'1201008141','201008142':'1201008142','1204010209':'1214010203','1204010207':'1214010201','1204010208':'1214010202'};
const states:Record<string,string>={review:'Нужна сверка',linked:'Связь подтверждена',applied:'Стоимость сохранена',rejected:'Отклонено',development:'В разработке'};
export function CalculationSources({products,write}:{products:CalculationProduct[];write:boolean}){
 const client=useQueryClient(),session=useSession(),navigation=useSearchParams();
 const [batch,setBatch]=useState(''),[kind,setKind]=useState('cost'),[status,setStatus]=useState(''),[search,setSearch]=useState(''),[unmatched,setUnmatched]=useState(navigation.get('unmatched')==='1'),[upload,setUpload]=useState(false),[selected,setSelected]=useState<SourceRow|null>(null),[notice,setNotice]=useState('');
 const linkedRow=navigation.get('source_row');
 const [dismissed,setDismissed]=useState<string|null>(null);
 const requested=useQuery({queryKey:['calculation-requested-row',linkedRow],enabled:!!linkedRow&&write,queryFn:()=>api<SourceRow>(calculationRoot+'/rows/'+encodeURIComponent(linkedRow!))});
 const reviewing=selected??(linkedRow!==dismissed&&write?requested.data:null);
 function closeReview(){setSelected(null);setDismissed(linkedRow)}
 const imports=useQuery({queryKey:['calculation-imports'],queryFn:()=>api<{items:ImportBatch[]}>(calculationRoot+'/imports')});
 const params=new URLSearchParams({kind,q:search,limit:'15',...(unmatched?{unmatched_codes:'true'}:{}),...(batch?{import_id:batch}:{}),...(status?{status}:{} )});
 type Page={total:number;offset:number;limit:number;issues_summary?:{issue:string;count:number}[];items:SourceRow[]};
 const rows=useInfiniteQuery({queryKey:['calculation-source-rows',params.toString()],initialPageParam:0,queryFn:({pageParam})=>api<Page>(calculationRoot+'/rows?'+params+'&offset='+pageParam),getNextPageParam:last=>{const next=(last.offset??0)+(last.limit??15);return next<last.total?next:undefined}});
 const page=rows.data?.pages[0],items=rows.data?.pages.flatMap(item=>item.items)??[];
 const common=page?.issues_summary?.filter(item=>item.count>1)??[],commonNames=new Set(common.map(item=>item.issue));
 const refresh=()=>{void client.invalidateQueries({queryKey:['calculation-source-rows']});void client.invalidateQueries({queryKey:['calculation-imports']})};
 return <div className={s.workspace}>
  <div className={s.actions}>{write&&<Button onClick={()=>setUpload(true)}>Загрузить XLSX / CSV</Button>}<span className={s.muted}>Исходная строка сохраняется вместе с листом, номером и результатом сверки.</span></div>
  {notice&&<p role="status" className={s.notice}>{notice}</p>}
  {requested.error&&<ErrorState error={requested.error}/>}
  {imports.error&&<ErrorState error={imports.error} retry={()=>void imports.refetch()}/>}
  <div className={s.grid+' '+s.documents}>{imports.data?.items.map(item=><button className={s.metric} key={item.id} onClick={()=>{setBatch(item.id)}} aria-pressed={batch===item.id}><span>{item.name}</span><strong>{item.metadata.rows}</strong><span>строк · {new Date(item.created_at).toLocaleDateString('ru-RU')}</span></button>)}</div>
  <section className={s.panel}><div className={s.toolbar}>
   <Select label="Документ" value={batch} onChange={e=>{setBatch(e.target.value)}}><option value="">Все документы</option>{imports.data?.items.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</Select>
   <Select label="Блок" value={kind} onChange={e=>{setKind(e.target.value)}}>{Object.entries(kinds).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
   <Select help={{id:'calculation.source-row'}} label="Состояние" value={status} onChange={e=>{setStatus(e.target.value)}}><option value="">Все</option>{Object.entries(states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select>
   <label>Найти строку<input value={search} onChange={e=>{setSearch(e.target.value)}} placeholder="Код или название"/></label>
  </div><label className={s.check}><input type="checkbox" checked={unmatched} onChange={event=>setUnmatched(event.target.checked)}/>Только несопоставленные коды</label></section>
  {rows.isPending?<Skeleton/>:rows.error?<ErrorState error={rows.error} retry={()=>void rows.refetch()}/>:<>
   <p className={s.muted}>Показано {items.length} из {page?.total??0} строк</p>{!!common.length&&<div className={s.warning}><strong>Общие вопросы сверки</strong><ul className={s.issue}>{common.map(item=><li key={item.issue}>{item.issue} — {item.count} строк</li>)}</ul></div>}<div className={s.rowList}>{items.map(row=><article className={s.source} key={row.id} data-ui="record-card">
    <div className={s.sourceHead}><div><strong>{row.payload.name||'Без названия'}</strong><p className={s.muted}>{row.sheet} · строка {row.source_line} · {row.payload.code||'Без кода'}</p></div><span className={s.badge}>{states[row.status]??row.status}<ContextHelp help={{id:'calculation.source-row',context:{source:row.sheet+' · строка '+row.source_line,warnings:row.issues}}}/></span></div>
    {row.kind==='cost'&&<span>Стоимость источника: <b>{currency(row.payload.cost)}</b></span>}
    {!!row.issues.filter(issue=>!commonNames.has(issue)).length&&<ul className={s.issue}>{row.issues.filter(issue=>!commonNames.has(issue)).map((issue,i)=><li key={i}>{issue}</li>)}</ul>}
    <div className={s.actions}>{write&&<Button variant="secondary" onClick={()=>setSelected(row)}>Сверить строку</Button>}{row.status==='linked'&&row.sku_id&&row.kind==='cost'&&<Link className="fat-button fat-button-secondary" href={'/finance/calculations/costs?sku='+encodeURIComponent(row.sku_id)+'&source_row='+row.id}>Составить стоимость</Link>}{row.status==='linked'&&row.sku_id&&row.kind==='procurement'&&<Link className="fat-button fat-button-secondary" href={'/finance/calculations/procurement?sku='+encodeURIComponent(row.sku_id)+'&source_row='+row.id}>Рассчитать по снимку</Link>}{row.status==='development'&&<Link href="/products/development">Открыть разработку</Link>}</div>
    <details><summary>Исходные ячейки и решение</summary><pre className={s.raw} tabIndex={0} role="region" aria-label="Исходные данные строки">{JSON.stringify({ячейки:row.payload.raw,решение:row.resolution},null,2)}</pre></details>
   </article>)}</div>
   {!items.length&&<p className={s.empty}>Строк с такими фильтрами нет. Выберите другой блок или загрузите документ.</p>}
   {rows.hasNextPage&&<Button variant="secondary" disabled={rows.isFetchingNextPage} onClick={()=>void rows.fetchNextPage()}>{rows.isFetchingNextPage?'Загружаем…':'Показать ещё 15'}</Button>}

  </>}
  {write&&<GuardedDialog open={upload} onOpenChange={setUpload} title="Загрузка документов команды">{upload&&<ImportForm done={()=>{setUpload(false);setNotice('Документ загружен в очередь сверки. Стоимость товаров пока не изменена.');refresh()}}/>}</GuardedDialog>}
  {reviewing&&<GuardedDialog open onOpenChange={open=>{if(!open)closeReview()}} title="Сверка строки источника"><ResolveForm key={reviewing.id+':'+reviewing.version} row={reviewing} products={products} promote={session.permissions.includes('ideas.write')} done={()=>{closeReview();setNotice('Решение по строке сохранено.');refresh()}}/></GuardedDialog>}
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
  {reading&&<p role="status">Читаем листы и ячейки…</p>}{fileError&&<ErrorNote>{fileError}</ErrorNote>}
  {body&&<Button type="button" variant="secondary" disabled={source.length<3||preview.isPending||!!attempt} onClick={()=>preview.mutate(body)}>Проверить сопоставление</Button>}
  {preview.error&&<ErrorState error={preview.error}/>} {preview.data&&<div className={s.notice}>Строк: {preview.data.total} · точных совпадений: {preview.data.matched}.<ul>{Object.entries(preview.data.kinds).map(([key,value])=><li key={key}>{kinds[key]??key}: {value}</li>)}</ul>Все строки будут сохранены для проверки. Изменения каталога выполняются отдельным решением.</div>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={!preview.data||save.isPending}>{save.isPending?'Сохраняем…':attempt?'Повторить тот же импорт':'Сохранить документ для сверки'}</Button>
 </GuardedForm>;
}

function ResolveForm({row,products,promote,done}:{row:SourceRow;products:CalculationProduct[];promote:boolean;done:()=>void}){
 const [sku,setSku]=useState(row.sku_id??''),[note,setNote]=useState('');
 const proposed=products.find(product=>product.code===reviewedCodes[row.payload.code??'']);
 const save=useMutation({mutationFn:(action:'link'|'reject')=>api(calculationRoot+'/rows/'+row.id+'/resolve','POST',{version:row.version,sku_id:sku||null,action,note}),onSuccess:done});
 const develop=useMutation({mutationFn:()=>api(calculationRoot+'/rows/'+row.id+'/development','POST',{version:row.version,note}),onSuccess:done});
 const comparison=useQuery({queryKey:['calculation-identity-comparison',row.id,sku],enabled:!!sku,queryFn:()=>api<{source:IdentityFacts;catalog:IdentityFacts}>(calculationRoot+'/rows/'+row.id+'/comparison?sku_id='+encodeURIComponent(sku))});
 const closed=['applied','development'].includes(row.status),busy=save.isPending||develop.isPending,conflict=(save.error as {status?:number})?.status===409;
 return <GuardedForm draft={{sku,note}} busy={busy} error={save.error??develop.error} className={s.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync('link')}}>
  <p>{row.payload.name} · {row.sheet}, строка {row.source_line}</p><ul className={s.issue}>{row.issues.map((issue,i)=><li key={i}>{issue}</li>)}</ul>
  {proposed&&<div className={s.warning}>Предложенная связь: {row.payload.code} → {proposed.code} · {proposed.name}. Это предложение для сверки.<Button type="button" variant="secondary" disabled={busy||closed||conflict} onClick={()=>setSku(proposed.id)}>Проверить предложенный товар</Button></div>}
  <fieldset disabled={busy||closed||conflict}><Select label="Товар каталога" value={sku} onChange={e=>setSku(e.target.value)}><option value="">Не выбран</option>{products.map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</Select>{sku&&<p className={s.selection}>{products.find(product=>product.id===sku)?.name}</p>}{!!row.payload.suggestions?.length&&<p className={s.muted}>Возможные совпадения по названию: {row.payload.suggestions.map(p=>p.code+' — '+p.name).join('; ')}. Проверьте вес, вкус и состав набора.</p>}<HelpField help={{id:'calculation.source-ref'}}>Основание решения<textarea required minLength={3} maxLength={1000} value={note} onChange={e=>setNote(e.target.value)} placeholder="Что сверено: код, вес, вкус, число упаковок, источник"/></HelpField></fieldset>
  {sku&&<div>{comparison.isPending?<Skeleton/>:comparison.error?<ErrorState error={comparison.error}/>:comparison.data&&<div className={s.comparison}><IdentityCard title="Источник" facts={comparison.data.source}/><IdentityCard title="Каталог" facts={comparison.data.catalog}/></div>}</div>}
  {(save.error||develop.error)&&<ErrorState error={save.error??develop.error}/>}
  {!closed&&<div className={s.actions}><Button type="submit" disabled={!sku||!comparison.data||!!comparison.error||note.trim().length<3||busy||conflict}>Подтвердить связь</Button><Button type="button" variant="secondary" disabled={note.trim().length<3||busy||conflict} onClick={()=>save.mutate('reject')}>Отклонить строку</Button>{promote&&['candidate','portfolio','launch'].includes(row.kind)&&<Button type="button" variant="secondary" disabled={note.trim().length<3||busy} onClick={()=>develop.mutate()}>Создать разработку новинки</Button>}</div>}
 </GuardedForm>;
}


type IdentityFacts={name:string|null;code:string|null;ingredients:string|null;weight:string|null;barcodes:string[]};
function IdentityCard({title,facts}:{title:string;facts:IdentityFacts}){return <div><strong>{title}</strong><p>{facts.name} · {facts.code||'Код не указан'}</p><p>Состав: {facts.ingredients||'Нет в источнике'}</p><p>Вес, г: {facts.weight??'Нет в источнике'}</p><p>Штрихкод: {facts.barcodes.length?facts.barcodes.join(', '):'Нет в источнике'}</p></div>}

import {ContextHelp,HelpField} from '../../ui/ContextHelp';
