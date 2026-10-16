'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number} from '../../lib/format';
import {Badge,Button,EntityHeader,ErrorState} from '../../ui';
import {useSession} from '../workspace/AppShell';
import list from './Pipeline.module.css';
import own from '../tasks/TaskTime.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
import {Upload} from 'lucide-react';
type Field='code'|'name'|'category'|'brand'|'ean'|'price'|'cost'|'stock';
type Inspect={source_sha256:string;sheets:string[];headers:string[];sample_rows:{row:number;cells:Record<string,string>}[];maximum_rows:number};
type Account={id:string;system:'onec'|'wb'|'ozon';name:string};
type Candidate={sku_id:string;sku_version:number;code:string;name:string;ean:string|null;reasons:string[]};
type Row={row:number;facts:Partial<Record<Field,string>>;candidates:Candidate[];links:{system:string;account_name:string;external_id:string;existing_sku_id:string|null}[];
 defects:{field:string;message:string}[];new_product_errors:{field:string;message:string}[]};
type Preview={source_sha256:string;catalog_hash:string;rows:Row[]};
type Choice={mode:'create'|'existing'|'skip';sku_id?:string;sku_version?:number};
type Result={created:number;existing:number;suggested:number;skipped:number};
const FIELDS:[Field,string,RegExp][]=[['code','Артикул',/артикул|код|sku|vendor/i],['name','Название',/наимен|назван|name|товар/i],['category','Категория',/категор|группа|category/i],['brand','Бренд',/бренд|марка|brand|торгов/i],
 ['ean','Штрихкод',/ean|штрих|barcode|шк/i],['price','Цена',/^цена|розн|price/i],['cost','Себестоимость',/себест|закуп|cost/i],['stock','Остаток',/остат|stock|кол/i]];
const SYSTEM:Record<Account['system'],string>={onec:'1С',wb:'Wildberries',ozon:'Ozon'};
const LABEL:Record<string,string>=Object.fromEntries(FIELDS.map(([k,l])=>[k,l]));
/** First header that looks like each field; a header is used once. */
export function guess(headers:string[]){const used=new Set<string>(),out:Partial<Record<Field,string>>={};
 for(const [key,,re] of FIELDS){const h=headers.find(x=>!used.has(x)&&re.test(x.trim()));if(h){out[key]=h;used.add(h);}}return out;}
/** What to do with a row by default: link to a product found by barcode or article, create a new one when the row is complete, otherwise leave it out. */
export function initial(r:Row):Choice{if(r.defects.length)return {mode:'skip'};const exact=r.candidates.find(c=>c.reasons.some(x=>x==='exact_ean'||x==='exact_internal_code'));
 if(exact)return {mode:'existing',sku_id:exact.sku_id,sku_version:exact.sku_version};return r.new_product_errors.length?{mode:'skip'}:{mode:'create'};}
/** Why a row can't become a new product, in words. */
export function problems(r:Row){return [...r.defects.map(d=>d.message),...r.new_product_errors.map(e=>`${LABEL[e.field]??e.field}: ${says(e.message,r.facts[e.field as Field])}`)];}
function says(m:string,value?:string){if(!value?.trim()||/required|missing/i.test(m))return 'не заполнено';if(/^Value error, /.test(m))return m.replace(/^Value error, /,'');
 if(/decimal|number|integer/i.test(m))return 'нужно число';if(/greater than 0/i.test(m))return 'должно быть больше нуля';if(/greater than or equal/i.test(m))return 'не может быть меньше нуля';
 if(/at least/i.test(m))return 'слишком коротко';if(/at most/i.test(m))return 'слишком длинно';if(/pattern/i.test(m))return 'только буквы, цифры, точка, дефис и подчёркивание';return m;}
const base64=(f:File)=>new Promise<string>((ok,fail)=>{const r=new FileReader();r.onload=()=>ok(String(r.result).split(',')[1]??'');r.onerror=()=>fail(r.error);r.readAsDataURL(f);});
/** Loading products from an Excel price list or matrix: check rows against the catalogue, then add new products and link existing ones. */
export function Import(){const user=useSession();const write=user.permissions.includes('catalog.write');
 const [file,setFile]=useState<{name:string;data:string}|null>(null);const [sheet,setSheet]=useState('');const [headerRow,setHeaderRow]=useState(1);
 const [mapping,setMapping]=useState<Partial<Record<Field,string>>>({});const [links,setLinks]=useState<Record<string,string>>({});
 const [preview,setPreview]=useState<Preview|null>(null);const [choice,setChoice]=useState<Record<number,Choice>>({});const [reason,setReason]=useState('');const [key,setKey]=useState(()=>crypto.randomUUID());
 const accounts=useQuery({queryKey:['sku-matrix-accounts'],queryFn:()=>api<Account[]>('/sku-matrix/accounts'),enabled:write});
 const inspect=useMutation({mutationFn:(x:{data:string;sheet?:string;row:number})=>api<Inspect>('/sku-matrix/inspect','POST',{xlsx_base64:x.data,sheet_name:x.sheet||null,header_row:x.row}),
  onSuccess:(d,x)=>{if(!x.sheet&&d.sheets[0]){setSheet(d.sheets[0]);inspect.mutate({...x,sheet:d.sheets[0]});return;}setMapping(guess(d.headers));setLinks({});setPreview(null);}});
 const body=()=>({xlsx_base64:file!.data,sheet_name:sheet,header_row:headerRow,mapping:Object.fromEntries(Object.entries(mapping).filter(([,v])=>v)),
  links:Object.entries(links).filter(([,c])=>c).map(([id,column])=>({system:accounts.data!.find(a=>a.id===id)!.system,account_id:id,column}))});
 const check=useMutation({mutationFn:()=>api<Preview>('/sku-matrix/preview','POST',body()),onSuccess:p=>{setPreview(p);setChoice(Object.fromEntries(p.rows.map(r=>[r.row,initial(r)])));setKey(crypto.randomUUID());}});
 const apply=useMutation({mutationFn:()=>api<Result>('/sku-matrix/apply','POST',{...body(),source_sha256:preview!.source_sha256,catalog_hash:preview!.catalog_hash,idempotency_key:key,
  selections:preview!.rows.map(r=>({row:r.row,mode:choice[r.row].mode,sku_id:choice[r.row].sku_id??null,sku_version:choice[r.row].sku_version??null,reason:reason.trim()}))})});
 const header=<EntityHeader title="Загрузка из Excel" description="Новые товары и связи из прайса или матрицы: сначала сверяем строки со справочником, потом вы решаете, что добавить" action={<Link className="fat-button fat-button-secondary" href="/products">Все товары</Link>}/>;
 if(!write)return <>{header}<SectionTabs/><p className="fat-muted">Загружать товары может только тот, кто ведёт справочник.</p></>;
 const d=inspect.data;
 const pick=async(f:File|undefined)=>{if(!f)return;setPreview(null);apply.reset();setSheet('');setHeaderRow(1);const data=await base64(f);setFile({name:f.name,data});inspect.mutate({data,row:1});};
 const counts=preview?{create:preview.rows.filter(r=>choice[r.row]?.mode==='create').length,existing:preview.rows.filter(r=>choice[r.row]?.mode==='existing').length}:null;
 if(apply.data)return <>{header}<SectionTabs/><section className="fat-panel"><h2>Готово</h2><p>Новых товаров: <b>{number(apply.data.created)}</b>, связано с существующими: <b>{number(apply.data.existing)}</b>, пропущено строк: {number(apply.data.skipped)}.{apply.data.suggested?` Предложено связей с площадками и 1С: ${number(apply.data.suggested)} — подтвердите их в «Качестве данных».`:''}</p>
  <div className="fat-row"><Link className="fat-button" href="/products/fill">Дозаполнить товары</Link>{apply.data.suggested>0&&<Link className="fat-button fat-button-secondary" href="/products/quality">Подтвердить связи</Link>}
   <Button variant="secondary" onClick={()=>{setFile(null);setPreview(null);inspect.reset();apply.reset();}}>Загрузить ещё файл</Button></div></section></>;
 return <>{header}<SectionTabs/>
  <section className="fat-panel"><h2>1. Файл</h2>
   <label className="fat-upload">Файл Excel (.xlsx, до 5 МБ, до 500 строк)<span className="fat-button fat-button-secondary"><Upload size={16} aria-hidden="true"/>Выбрать файл</span><input className="fat-sr" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={e=>void pick(e.target.files?.[0])}/></label>
   {inspect.isPending&&<p className="fat-muted">Читаем файл…</p>}{inspect.error&&<ErrorState error={inspect.error}/>}
   {d&&file&&<div className={own.pair}>
    <label>Лист<select value={sheet} onChange={e=>{setSheet(e.target.value);inspect.mutate({data:file.data,sheet:e.target.value,row:headerRow});}}>{d.sheets.map(s=><option key={s}>{s}</option>)}</select></label>
    <label>Заголовки в строке<input type="number" min={1} max={1000} value={headerRow} onChange={e=>{const n=Number(e.target.value);setHeaderRow(n);if(n>=1)inspect.mutate({data:file.data,sheet,row:n});}}/></label></div>}
  </section>
  {d&&file&&sheet&&!inspect.isPending&&<section className="fat-panel"><h2>2. Колонки</h2>
   {d.headers.length?<><p className="fat-muted">Мы угадали колонки по заголовкам — проверьте. Для новых товаров нужны артикул, название, категория, цена и себестоимость.</p>
    <div className={own.form}>{FIELDS.map(([k,l])=><label key={k}>{l}<select value={mapping[k]??''} onChange={e=>{setMapping({...mapping,[k]:e.target.value});setPreview(null);}}><option value="">— нет в файле —</option>{d.headers.map(h=><option key={h}>{h}</option>)}</select></label>)}</div>
    {(accounts.data??[]).length>0&&<details><summary>Колонки с кодами площадок и 1С</summary><div className={own.form}>{accounts.data!.map(a=><label key={a.id}>{SYSTEM[a.system]} · {a.name}<select value={links[a.id]??''} onChange={e=>{setLinks({...links,[a.id]:e.target.value});setPreview(null);}}><option value="">— нет —</option>{d.headers.map(h=><option key={h}>{h}</option>)}</select></label>)}</div></details>}
    {d.sample_rows.length>0&&<details><summary>Первые строки файла</summary><div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Строка</th>{d.headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{d.sample_rows.map(r=><tr key={r.row}><td>{r.row}</td>{d.headers.map(h=><td key={h}>{r.cells[h]}</td>)}</tr>)}</tbody></table></div></details>}
    {check.error&&<ErrorState error={check.error}/>}
    <Button disabled={check.isPending||!(mapping.code||mapping.name||mapping.ean)} onClick={()=>check.mutate()}>{check.isPending?'Сверяем…':'Сверить со справочником'}</Button></>
   :<p className="fat-muted">В этой строке нет заголовков — укажите другую строку или лист.</p>}</section>}
  {preview&&counts&&<section className="fat-panel"><h2>3. Что сделать со строками</h2>
   <p>Строк: {preview.rows.length} · добавим новых: <b>{counts.create}</b> · свяжем с существующими: <b>{counts.existing}</b> · пропустим: {preview.rows.length-counts.create-counts.existing}</p>
   <ul className={list.list}>{preview.rows.map(r=>{const c=choice[r.row],bad=problems(r);return <li key={r.row} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{r.facts.name||r.facts.code||r.facts.ean||'Без названия'}</strong><small>строка {r.row}{r.facts.code?` · ${r.facts.code}`:''}{r.facts.ean?` · ${r.facts.ean}`:''}</small>
     {c.mode==='create'?<Badge tone="success">Новый товар</Badge>:c.mode==='existing'?<Badge tone="neutral">Связать</Badge>:<Badge tone="warning">Пропустить</Badge>}</div>
    {bad.length>0&&<small className={list.meta}><span>{bad.join('; ')}</span></small>}
    {r.links.length>0&&<small className={list.meta}>{r.links.map(l=><span key={l.account_name}>{l.account_name}: {l.external_id}{l.existing_sku_id?' (уже связан с другим товаром)':''}</span>)}</small>}</div>
    <div className={list.actions}><select aria-label={'Действие для строки '+r.row} value={c.mode==='existing'?'id:'+c.sku_id:c.mode} onChange={e=>{const v=e.target.value,x=r.candidates.find(k=>'id:'+k.sku_id===v);setChoice({...choice,[r.row]:x?{mode:'existing',sku_id:x.sku_id,sku_version:x.sku_version}:{mode:v as 'create'|'skip'}});}}>
      <option value="skip">Пропустить</option>{!r.defects.length&&!r.new_product_errors.length&&<option value="create">Добавить новым товаром</option>}
      {!r.defects.length&&r.candidates.map(k=><option key={k.sku_id} value={'id:'+k.sku_id}>Это {k.code} · {k.name}{k.reasons.includes('exact_ean')?' (тот же штрихкод)':k.reasons.includes('exact_internal_code')?' (тот же артикул)':' (похожее название)'}</option>)}</select></div></li>;})}</ul>
   <label>Откуда файл<input value={reason} onChange={e=>setReason(e.target.value)} maxLength={2000} placeholder="Например: прайс поставщика «Вкусный край» от 15.10"/></label>
   {apply.error&&<ErrorState error={apply.error}/>}
   <Button disabled={reason.trim().length<3||apply.isPending||!(counts.create+counts.existing)} onClick={()=>apply.mutate()}>Добавить {counts.create} и связать {counts.existing}</Button>
   <p className="fat-muted fat-footnote">Существующие товары не меняются — только получают связи с кодами из файла. Связи с площадками приходят как предложения: их подтверждают в «Качестве данных». На площадки ничего не отправляется.</p></section>}
 </>;}
