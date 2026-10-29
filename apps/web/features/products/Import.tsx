'use client';
import {ProductGuide} from './ProductGuide';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import {invalidateProductFacts} from '../../lib/productQueries';
import {number} from '../../lib/format';
import {Badge,Button,EntityHeader,ErrorState,Select,ErrorNote} from '../../ui';
import {useSession} from '../workspace/AppShell';
import list from './Pipeline.module.css';
import own from '../tasks/TaskTime.module.css';
import styles from './Import.module.css';
import {Upload} from 'lucide-react';
import {HelpHeading} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
type Field='code'|'name'|'category'|'brand'|'ean'|'price'|'cost'|'stock'|'ingredients'|'allergens'|'energy_kcal'|'protein_g'|'fat_g'|'carbs_g'|'net_weight_g'|'shelf_life_days'|'storage'|'manufacturer_name'|'manufacturer_address'|'source_note'|'dispatch_lead_days'|'sale_pack_units'|'pallet_capacity_units'|'fragile_handling'|'handling_note'|'visual_brief'|'positioning_note'|'document_kind'|'document_number'|'document_from'|'document_until'|'document_url';
type Inspect={source_sha256:string;sheets:string[];headers:string[];sample_rows:{row:number;cells:Record<string,string>}[];maximum_rows:number};
/** The first rows of the file as they are, under the file's own headers. */
function sampleColumns(headers:string[]):ColumnDef<Inspect['sample_rows'][number]>[]{return [
 {id:'row',header:'Строка',meta:{help:{id:'products-import.9f0ad4c8'}},cell:({row:{original:r}})=>r.row},
 ...headers.map((h):ColumnDef<Inspect['sample_rows'][number]>=>({id:'header:'+h,header:h,cell:({row:{original:r}})=>r.cells[h]})),
];}
type Account={id:string;system:'onec'|'wb'|'ozon';name:string};
type Candidate={sku_id:string;sku_version:number;code:string;name:string;ean:string|null;reasons:string[];changes?:{field:string;before:string|null;after:string}[]};
type Row={row:number;facts:Partial<Record<Field,string>>;candidates:Candidate[];links:{system:string;account_name:string;external_id:string;existing_sku_id:string|null}[];
 defects:{field:string;message:string}[];new_product_errors:{field:string;message:string}[]};
type Preview={source_sha256:string;catalog_hash:string;rows:Row[]};
type Choice={mode:'create'|'existing'|'skip'|'update';sku_id?:string;sku_version?:number};
type Result={created:number;existing:number;updated?:number;failed?:number;suggested:number;skipped:number;rows?:{row:number;mode?:Choice['mode'];status?:string;message?:string;sku_id?:string}[]};
const FIELDS:[Field,string,RegExp][]=[['code','Артикул',/артикул|код|sku|vendor/i],['name','Название',/наимен|назван|name|товар/i],['category','Категория',/категор|группа|category/i],['brand','Бренд',/бренд|марка|brand|торгов/i],
 ['ean','Штрихкод',/ean|штрих|barcode|шк/i],['price','Цена',/^цена|розн|price/i],['cost','Себестоимость',/себест|закуп|cost/i],['stock','Остаток',/^остат|^stock$/i],
 ['ingredients','Состав',/^состав$|^ingredients$/i],['allergens','Аллергены (через ; или нет)',/^аллерген|^allergens$/i],['energy_kcal','Энергия, ккал на 100 г',/^энерг|ккал|^energy_kcal$/i],['protein_g','Белки, г на 100 г',/^белки|^protein_g$/i],['fat_g','Жиры, г на 100 г',/^жиры|^fat_g$/i],['carbs_g','Углеводы, г на 100 г',/^углевод|^carbs_g$/i],['net_weight_g','Вес нетто, г',/^вес|^net_weight_g$/i],['shelf_life_days','Срок годности, дней',/^срок годност|^shelf_life_days$/i],['storage','Условия хранения',/^условия хран|^storage$/i],['manufacturer_name','Производитель',/^производитель$|^manufacturer_name$/i],['manufacturer_address','Адрес производителя',/^адрес производ|^manufacturer_address$/i],['source_note','Источник пищевых данных',/^источник пищ|^source_note$/i],
 ['dispatch_lead_days','Подготовка к отправке, дней',/^подготовка к|^dispatch_lead_days$/i],['sale_pack_units','Штук в комплекте',/^штук в комплект|^sale_pack_units$/i],['pallet_capacity_units','Штук на паллете',/^штук на паллет|^pallet_capacity_units$/i],['fragile_handling','Хрупкий товар (да/нет)',/^хрупкий|^fragile_handling$/i],['handling_note','Обращение с товаром',/^обращение с|^handling_note$/i],['visual_brief','Для дизайнера',/^для дизайнер|^visual_brief$/i],['positioning_note','Позиционирование',/^позиционир|^positioning_note$/i],
 ['document_kind','Тип документа',/^тип документ|^document_kind$/i],['document_number','Номер документа',/^номер документ|^document_number$/i],['document_from','Документ действует с',/^документ действует с|^document_from$/i],['document_until','Документ действует до',/^документ действует до|^document_until$/i],['document_url','Ссылка на документ',/^ссылка на документ|^document_url$/i]];
const SYSTEM:Record<Account['system'],string>={onec:'1С',wb:'Wildberries',ozon:'Ozon'};
const LABEL:Record<string,string>=Object.fromEntries(FIELDS.map(([k,l])=>[k,l]));
/** First header that looks like each field; a header is used once. */
export function guess(headers:string[]){const used=new Set<string>(),out:Partial<Record<Field,string>>={};
 for(const [key,,re] of FIELDS){const h=headers.find(x=>!used.has(x)&&re.test(x.trim()));if(h){out[key]=h;used.add(h);}}return out;}
/** What to do with a row by default: link to a product found by barcode or article, create a new one when the row is complete, otherwise leave it out. */
export function initial(r:Row):Choice{if(r.defects.length)return {mode:'skip'};const exact=r.candidates.filter(c=>c.reasons.some(x=>x==='exact_ean'||x==='exact_internal_code'));
 if(exact.length>1)return {mode:'skip'};if(exact.length===1)return {mode:'existing',sku_id:exact[0].sku_id,sku_version:exact[0].sku_version};return r.new_product_errors.length?{mode:'skip'}:{mode:'create'};}
/** Why a row can't become a new product, in words. */
export function problems(r:Row){return [...r.defects.map(d=>d.message),...r.new_product_errors.map(e=>`${LABEL[e.field]??e.field}: ${says(e.message,r.facts[e.field as Field])}`)];}
function says(m:string,value?:string){if(!value?.trim()||/required|missing/i.test(m))return 'не заполнено';if(/^Value error, /.test(m))return m.replace(/^Value error, /,'');
 if(/decimal|number|integer/i.test(m))return 'нужно число';if(/greater than 0/i.test(m))return 'должно быть больше нуля';if(/greater than or equal/i.test(m))return 'не может быть меньше нуля';
 if(/at least/i.test(m))return 'слишком коротко';if(/at most/i.test(m))return 'слишком длинно';if(/pattern/i.test(m))return 'только буквы, цифры, точка, дефис и подчёркивание';return m;}
const base64=(f:File)=>new Promise<string>((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]??'');r.onerror=()=>fail(r.error);r.readAsDataURL(f);});
/** Loading products from an Excel price list or matrix: check rows against the catalogue, then add new products and link existing ones. */
export function Import(){
 const confirm=useConfirm();const user=useSession();const write=user.permissions.includes('catalog.write');
 const [rowFilter,setRowFilter]=useState('all');const [visibleRows,setVisibleRows]=useState(30);const [fileError,setFileError]=useState('');const [reading,setReading]=useState(false);const [file,setFile]=useState<{name:string;data:string}|null>(null);const [sheet,setSheet]=useState('');const [headerRow,setHeaderRow]=useState(1);const [inspectedRow,setInspectedRow]=useState(1);
 const [mapping,setMapping]=useState<Partial<Record<Field,string>>>({});const [links,setLinks]=useState<Record<string,string>>({});
 const [preview,setPreview]=useState<Preview|null>(null);const [choice,setChoice]=useState<Record<number,Choice>>({});const [reason,setReason]=useState('');const [key,setKey]=useState(()=>crypto.randomUUID());
 const cache=useQueryClient(),alive=useRef(true),sending=useRef(false),frozen=useRef<ApplyBody|null>(null);const [submitting,setSubmitting]=useState(false),[uncertain,setUncertain]=useState(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[]);
 const accounts=useQuery({queryKey:['sku-matrix-accounts'],queryFn:()=>api<Account[]>('/sku-matrix/accounts'),enabled:write});
 const inspect=useMutation({mutationFn:(x:{data:string;sheet?:string;row:number})=>api<Inspect>('/sku-matrix/inspect','POST',{xlsx_base64:x.data,sheet_name:x.sheet||null,header_row:x.row}),
  onSuccess:(d,x)=>{if(!alive.current)return;if(!x.sheet&&d.sheets[0]){setSheet(d.sheets[0]);inspect.mutate({...x,sheet:d.sheets[0]});return;}setInspectedRow(x.row);setMapping(guess(d.headers));setLinks({});setPreview(null);}});
 const body=()=>({xlsx_base64:file!.data,sheet_name:sheet,header_row:headerRow,mapping:Object.fromEntries(Object.entries(mapping).filter(([,v])=>v)),
  links:Object.entries(links).filter(([,c])=>c).map(([id,column])=>({system:accounts.data!.find(a=>a.id===id)!.system,account_id:id,column}))});
 const check=useMutation({mutationFn:()=>api<Preview>('/sku-matrix/preview','POST',body()),onSuccess:p=>{if(!alive.current)return;apply.reset();frozen.current=null;setUncertain(false);setPreview(p);setChoice(Object.fromEntries(p.rows.map(r=>[r.row,initial(r)])));setKey(crypto.randomUUID());setVisibleRows(30);setRowFilter('all');}});
 type ApplyBody=ReturnType<typeof body>&{source_sha256:string;catalog_hash:string;idempotency_key:string;selections:{row:number;mode:Choice['mode'];sku_id:string|null;sku_version:number|null;reason:string}[]};
 const apply=useMutation({mutationFn:(payload:ApplyBody)=>api<Result>('/sku-matrix/apply','POST',payload),onSuccess:result=>{
  invalidateProductFacts(cache,'');for(const row of result.rows??[])if(row.sku_id)invalidateProductFacts(cache,row.sku_id);
 }});
 const busy=reading||inspect.isPending||check.isPending||apply.isPending||submitting;
 useFormGuard({file:file?.name,sheet,headerRow,mapping,links,choice,reason},busy,!!apply.data,uncertain);
 const changed=()=>{if(apply.error){apply.reset();setKey(crypto.randomUUID());frozen.current=null;}};
 const execute=async(retry=false)=>{
  if(sending.current||busy||!preview||!file||fileError||(!retry&&uncertain))return;
  const payload=retry?frozen.current:{...body(),source_sha256:preview.source_sha256,catalog_hash:preview.catalog_hash,idempotency_key:key,
   selections:preview.rows.map(r=>({row:r.row,mode:choice[r.row].mode,sku_id:choice[r.row].sku_id??null,sku_version:choice[r.row].sku_version??null,reason:reason.trim()}))};
  if(!payload)return;frozen.current=payload;sending.current=true;setSubmitting(true);
  try{await apply.mutateAsync(payload);if(alive.current)setUncertain(false)}catch(error){const status=(error as {status?:number}).status;if(alive.current)setUncertain(!status||status===408||status>=500)}
  finally{sending.current=false;if(alive.current)setSubmitting(false)}
 };
 const restart=()=>{setFile(null);setSheet('');setHeaderRow(1);setInspectedRow(1);setMapping({});setLinks({});setPreview(null);setChoice({});setReason('');setFileError('');setUncertain(false);frozen.current=null;setKey(crypto.randomUUID());setRowFilter('all');setVisibleRows(30);inspect.reset();check.reset();apply.reset()};
 const header=<EntityHeader title="Загрузка из Excel" description="Новые товары и связи из прайса или матрицы: сначала сверяем строки со справочником, потом вы решаете, что добавить" action={<Link className="fat-button fat-button-secondary" href="/products">Все товары</Link>}/>;
 if(!write)return <>{header}<ProductGuide section="import"/><p className="fat-muted">Загружать товары может только тот, кто ведёт справочник.</p></>;
 const d=inspect.data;
 const downloadReport=()=>{const labels:Record<string,string>={create:'Создан',update:'Обновлён',existing:'Связан',skip:'Пропущен'};
  const cell=(v:unknown)=>{const value=String(v??'');return '"'+(/^[=+@-]/.test(value.trimStart())?"'":'')+value.replaceAll('"','""')+'"';};
  const rows=preview?.rows.map(r=>{const result=apply.data?.rows?.find(x=>x.row===r.row);return [r.row,result?.status==='error'?'Ошибка':result?labels[result.mode??'']??'Обработан':choice[r.row]?.mode==='skip'?'Пропущен':'Нет результата',r.facts.name??r.facts.code,result?.message??''];})??[];
  const report='\uFEFF'+[['Строка','Результат','Товар','Подробности'],...rows].map(row=>row.map(cell).join(';')).join('\r\n');const url=URL.createObjectURL(new Blob([report],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='import-report.csv';a.click();URL.revokeObjectURL(url);};
 const pick=async(f:File|undefined)=>{if(!f||busy||uncertain)return;setFileError('');if(!f.name.toLowerCase().endsWith('.xlsx')||f.size>5*1024*1024){setFileError('Выберите файл .xlsx до 5 МБ');return;}
  if(file&&!await confirm({title:'Заменить файл?',description:'Выбранные действия будут сброшены.',confirmLabel:'Заменить'}))return;
  restart();setReading(true);try{const data=await base64(f);if(!alive.current)return;setFile({name:f.name,data});inspect.mutate({data,row:1});}catch{if(alive.current)setFileError('Не удалось прочитать файл. Выберите его повторно.');}finally{if(alive.current)setReading(false);}};
 const counts=preview?{create:preview.rows.filter(r=>choice[r.row]?.mode==='create').length,existing:preview.rows.filter(r=>choice[r.row]?.mode==='existing').length,update:preview.rows.filter(r=>choice[r.row]?.mode==='update').length}:null;
 if(apply.data)return <>{header}<ProductGuide section="import"/><section className="fat-panel"><h2>{apply.data.failed?'Импорт завершён с ошибками':'Импорт завершён'}</h2><p>Новых товаров: <b>{number(apply.data.created)}</b>, связано с существующими: <b>{number(apply.data.existing)}</b>, обновлено: {apply.data.updated??0}, ошибок: {apply.data.failed??0}, пропущено строк: {number(apply.data.skipped)}.{apply.data.suggested?` Предложено связей с площадками и 1С: ${number(apply.data.suggested)} — подтвердите их в «Качестве данных».`:''}</p>
  <div className="fat-row"><Button variant="secondary" onClick={downloadReport}>Скачать отчёт</Button><Link className="fat-button" href="/products/fill">Дозаполнить товары</Link>{apply.data.suggested>0&&<Link className="fat-button fat-button-secondary" href="/products/quality">Подтвердить связи</Link>}
   <Button variant="secondary" onClick={restart}>Загрузить ещё файл</Button></div>{apply.data.rows?.map(r=><p key={r.row} role={r.status==='error'?'alert':undefined}>Строка {r.row}: {r.status==='error'?r.message:({create:'Создан',update:'Обновлён',existing:'Связан',skip:'Пропущен'}[r.mode??'skip'])}{r.sku_id&&<> · <Link className="fat-inline-link" href={'/products/'+encodeURIComponent(r.sku_id)}>Открыть товар</Link></>}</p>)}</section></>;
 return <>{header}<ProductGuide section="import"/>
  <fieldset disabled={busy||uncertain} className={styles.workspace} aria-busy={busy}>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-import.df2e2690'}}>1. Файл</HelpHeading><a className="fat-button fat-button-secondary" href="/api/sku-matrix/template" download>Скачать шаблон Excel</a>
   <label className="fat-upload">Файл Excel (.xlsx, до 5 МБ, до 500 строк)<span className="fat-button fat-button-secondary"><Upload size={16} aria-hidden="true"/>Выбрать файл</span><input className="fat-sr" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" disabled={reading||inspect.isPending||check.isPending||apply.isPending} onChange={e=>{const selected=e.target.files?.[0];e.target.value='';void pick(selected)}}/></label>
   {fileError&&<ErrorNote>{fileError}</ErrorNote>}{reading&&<p role="status">Читаем файл…</p>}{inspect.isPending&&<p className="fat-muted">Читаем файл…</p>}{inspect.error&&<ErrorState error={inspect.error} retry={()=>file&&inspect.mutate({data:file.data,sheet,row:headerRow})}/>}
   {file&&<p>Файл: {file.name}</p>}{d&&file&&<div className={own.pair}>
    <Select label="Лист" disabled={inspect.isPending||check.isPending||apply.isPending} value={sheet} onChange={e=>{setSheet(e.target.value);inspect.mutate({data:file.data,sheet:e.target.value,row:headerRow});}}>{d.sheets.map(s=><option key={s}>{s}</option>)}</Select>
    <label>Заголовки в строке<input type="number" min={1} max={1000} value={headerRow} onChange={e=>{const n=Number(e.target.value);setHeaderRow(n);setPreview(null);}}/></label><Button disabled={inspect.isPending||!Number.isInteger(headerRow)||headerRow<1||headerRow>1000} variant="secondary" onClick={()=>inspect.mutate({data:file.data,sheet,row:headerRow})}>Прочитать заголовки</Button></div>}
  </section>
  {d&&file&&sheet&&!inspect.isPending&&inspectedRow===headerRow&&<section className="fat-panel"><HelpHeading as="h2" help={{id:'products-import.a4a2a7ef'}}>2. Колонки</HelpHeading>
   {d.headers.length?<><p className="fat-muted">Мы угадали колонки по заголовкам — проверьте. Для новых товаров нужны артикул, название, категория, цена и себестоимость.</p>
    {[[0,8,'Основные данные'],[8,21,'Пищевая информация'],[21,28,'Особенности товара'],[28,FIELDS.length,'Документы качества']].map(([start,end,title],index)=><details key={title} open={index===0?true:undefined}><summary>{title} · сопоставлено {FIELDS.slice(Number(start),Number(end)).filter(([k])=>mapping[k]).length}</summary><div className={styles.mapping}>{FIELDS.slice(Number(start),Number(end)).map(([k,l])=><Select key={k} label={l} disabled={check.isPending||apply.isPending} value={mapping[k]??''} onChange={e=>{setMapping({...mapping,[k]:e.target.value});setPreview(null);}}><option value="">— нет в файле —</option>{d.headers.map(h=><option key={h}>{h}</option>)}</Select>)}</div></details>)}
    {accounts.error&&<ErrorState error={accounts.error} retry={()=>void accounts.refetch()}/>}
    {(accounts.data??[]).length>0&&<details><summary>Колонки с кодами площадок и 1С</summary><div className={styles.mapping}>{accounts.data!.map(a=><Select key={a.id} label={`${SYSTEM[a.system]} · ${a.name}`} value={links[a.id]??''} onChange={e=>{setLinks({...links,[a.id]:e.target.value});setPreview(null);}}><option value="">— нет —</option>{d.headers.map(h=><option key={h}>{h}</option>)}</Select>)}</div></details>}
    {d.sample_rows.length>0&&<details><summary>Первые строки файла</summary><DataTable data={d.sample_rows} columns={sampleColumns(d.headers)} label="Первые строки файла" stickyHeader={false} sortable={false} rowHeader="row" rowId={r=>String(r.row)}/></details>}
    {check.error&&<ErrorState error={check.error}/>}
    <Button disabled={check.isPending||!!fileError||accounts.isPending||!!accounts.error||!(mapping.code||mapping.name||mapping.ean)} onClick={()=>check.mutate()}>{check.isPending?'Сверяем…':'Сверить со справочником'}</Button></>
   :<p className="fat-muted">В этой строке нет заголовков — укажите другую строку или лист.</p>}</section>}
  {preview&&counts&&<section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-import.3f52e67b'}}>3. Что сделать со строками</HelpHeading>
   <p>Строк: {preview.rows.length} · добавим новых: <b>{counts.create}</b> · обновим: <b>{counts.update}</b> · свяжем с существующими: <b>{counts.existing}</b> · пропустим: {preview.rows.length-counts.create-counts.existing-counts.update}</p>
   <div className="fat-row"><Select label="Показать строки" value={rowFilter} onChange={e=>{setRowFilter(e.target.value);setVisibleRows(30);}}><option value="all">Все</option><option value="errors">С ошибками</option><option value="selected">Выбранные</option></Select></div>
   <ul className={list.list}>{preview.rows.filter(r=>rowFilter==='errors'?problems(r).length>0:rowFilter==='selected'?choice[r.row].mode!=='skip':true).slice(0,visibleRows).map(r=>{const c=choice[r.row],bad=problems(r);return <li key={r.row} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{r.facts.name||r.facts.code||r.facts.ean||'Без названия'}</strong><small>строка {r.row}{r.facts.code?` · ${r.facts.code}`:''}{r.facts.ean?` · ${r.facts.ean}`:''}</small>
     {c.mode==='create'?<Badge tone="success">Новый товар</Badge>:c.mode==='update'?<Badge tone="warning">Обновить</Badge>:c.mode==='existing'?<Badge tone="neutral">Связать</Badge>:<Badge tone="warning">Пропустить</Badge>}</div>
    {bad.length>0&&<small className={list.meta}><span>{bad.join('; ')}</span></small>}
    {r.links.length>0&&<small className={list.meta}>{r.links.map(l=><span key={l.account_name}>{l.account_name}: {l.external_id}{l.existing_sku_id?' (уже связан с другим товаром)':''}</span>)}</small>}</div>
    <div className={list.actions}><Select hideLabel label={'Действие для строки '+r.row} disabled={apply.isPending} value={c.mode==='existing'?'id:'+c.sku_id:c.mode==='update'?'update:'+c.sku_id:c.mode} onChange={e=>{const v=e.target.value,update=v.startsWith('update:'),x=r.candidates.find(k=>(update?'update:':'id:')+k.sku_id===v);changed();setChoice({...choice,[r.row]:x?{mode:update?'update':'existing',sku_id:x.sku_id,sku_version:x.sku_version}:{mode:v as 'create'|'skip'}});}}>

      <option value="skip">Пропустить</option>{!r.defects.length&&!r.new_product_errors.length&&<option value="create">Добавить новым товаром</option>}
      {!r.defects.length&&r.candidates.map(k=><option key={k.sku_id} value={'id:'+k.sku_id}>Это {k.code} · {k.name}{k.reasons.includes('exact_ean')?' (тот же штрихкод)':k.reasons.includes('exact_internal_code')?' (тот же артикул)':' (похожее название)'}</option>)}{!r.defects.length&&r.candidates.map(k=><option key={'update:'+k.sku_id} value={'update:'+k.sku_id}>Обновить {k.code} · {k.name}</option>)}</Select>{c.mode==='update'&&<details open><summary>Изменения товара</summary>{r.candidates.find(k=>k.sku_id===c.sku_id)?.changes?.map(x=><p key={x.field}>{LABEL[x.field]??x.field}: {x.before??'не заполнено'} → {x.after}</p>)}<small>Пустые ячейки сохраняют прежние значения.</small></details>}</div></li>;})}</ul>
   {visibleRows<preview.rows.length&&<Button variant="secondary" onClick={()=>setVisibleRows(n=>n+30)}>Показать ещё строки</Button>}
   <label>Откуда файл<input value={reason} onChange={e=>{changed();setReason(e.target.value)}} maxLength={2000} placeholder="Например: прайс поставщика «Вкусный край» от 15.10"/></label>
   {apply.error&&<ErrorState error={apply.error}/>}
   <Button disabled={reason.trim().length<3||!!fileError||apply.isPending||!(counts.create+counts.existing+counts.update)} onClick={()=>void execute()}>Применить: создать {counts.create}, обновить {counts.update}, связать {counts.existing}</Button>
   <p className="fat-muted fat-footnote">При «Связать» сведения существующего товара сохраняются. При «Обновить» заменяются только заполненные поля файла; пищевая информация требует повторного подтверждения. Связи с площадками приходят как предложения: их подтверждают в «Качестве данных». На площадки ничего не отправляется.</p></section>}
 </fieldset>
 {busy&&<p role="status">Обрабатываем файл… Дождитесь результата.</p>}
 {uncertain&&<section className="fat-panel" role="status" data-help-anchor><HelpHeading as="h2" help={{id:'products-import.08767f69'}}>Результат запроса пока неизвестен</HelpHeading><p>Сервер мог обработать строки. Повторить можно только тот же запрос: выбранные действия и ключ сохранены.</p><div className="fat-row"><Button disabled={busy} onClick={()=>void execute(true)}>Повторить тот же запрос</Button><a className="fat-button fat-button-secondary" href="/products" target="_blank" rel="noopener noreferrer">Проверить товары</a><Button variant="secondary" disabled={busy} onClick={async()=>{if(await confirm({title:'Начать новую сверку?',description:'Уже обработанные строки останутся в каталоге. Убедитесь, что проверили результат.',confirmLabel:'Начать заново'}))restart()}}>Проверил результат — начать заново</Button></div></section>}
 {!uncertain&&(apply.error as {status?:number}|null)?.status===409&&<section className="fat-panel"><p>Каталог изменился после предпросмотра. Повторите сверку и проверьте выбор строк перед применением.</p><Button disabled={busy} onClick={()=>check.mutate()}>Повторить сверку</Button></section>}
 </>;}
