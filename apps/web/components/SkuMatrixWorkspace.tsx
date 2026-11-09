"use client";
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import {Select,Button,ErrorNote} from '../ui';
import {Upload} from 'lucide-react';
import styles from './SkuMatrixWorkspace.module.css';
import {HelpHeading} from '../ui/ContextHelp';
type Props={user:User;onChange?:()=>Promise<void>;notify?:(message:string)=>void};
type Account={id:string;system:'onec'|'wb'|'ozon';name:string};
type Config={xlsx_base64:string;sheet_name:string;header_row:number;mapping:Record<string,string>;links:{system:Account['system'];account_id:string;column:string}[]};
type Inspection={sheets:string[];headers:string[];sample_rows:{row:number;cells:Record<string,string>}[]};
type Candidate={sku_id:string;sku_version:number;code:string;name:string;reasons:string[]};
type Row={row:number;facts:Record<string,string>;candidates:Candidate[];links:{system:string;external_id:string;account_name:string}[];defects:{message:string}[];new_product_errors:{field:string;message:string}[]};
type Preview={source_sha256:string;catalog_hash:string;rows:Row[]};
type Decision={mode:''|'existing'|'create'|'skip';sku_id:string;reason:string};
type Selection={row:number;mode:'existing'|'create'|'skip';reason:string;sku_id?:string;sku_version?:number};
type Apply=Config&{source_sha256:string;catalog_hash:string;selections:Selection[];idempotency_key:string};
type RecordResult={created:number;existing:number;record_count:number};
type Result={created:number;existing:number;suggested:number;skipped:number;unchanged:boolean};
const fields={code:'Артикул',name:'Название',category:'Категория',brand:'Бренд',ean:'EAN',price:'Цена',cost:'Себестоимость',stock:'Остаток'};
export function SkuMatrixWorkspace(props:Props){
 const [session,setSession]=useState({user:props.user,key:0});
 if(session.user!==props.user)setSession({user:props.user,key:session.key+1});
 return props.user.permissions.includes('catalog.write')?<MatrixSession key={session.key+':'+JSON.stringify([props.user.roles,props.user.permissions])} {...props}/>:<p>Для матрицы товаров требуется право изменения каталога.</p>;
}
function MatrixSession({user,onChange,notify}:Props){
 const alive=useRef(true),epoch=useRef(0),reader=useRef<FileReader|null>(null),pending=useRef(false);
 const [file,setFile]=useState(''),[fileName,setFileName]=useState(''),[inspection,setInspection]=useState<Inspection|null>(null),[sheet,setSheet]=useState(''),[header,setHeader]=useState(1),[mapping,setMapping]=useState<Record<string,string>>({}),[accounts,setAccounts]=useState<Account[]>([]),[links,setLinks]=useState<Config['links']>([]);
 const [recordResult,setRecordResult]=useState<RecordResult|null>(null);
 const [preview,setPreview]=useState<{config:Config;data:Preview}|null>(null),[decisions,setDecisions]=useState<Record<number,Decision>>({}),[attempt,setAttempt]=useState<Apply|null>(null),[result,setResult]=useState<Result|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[page,setPage]=useState(0);
 useEffect(()=>{alive.current=true;api<Account[]>('/sku-matrix/accounts').then(data=>{if(alive.current)setAccounts(data);}).catch(()=>{if(alive.current)setError('Не удалось загрузить кабинеты. Связи можно выбрать после повторного открытия блока.');});return()=>{alive.current=false;reader.current?.abort();};},[]);
 function invalidate(){epoch.current++;pending.current=false;setBusy(false);setPreview(null);setDecisions({});setAttempt(null);setResult(null);setRecordResult(null);setError('');setPage(0);}
 async function inspect(base64:string,chosen:string,row:number,token:number){
  setBusy(true);
  try{const data=await api<Inspection>('/sku-matrix/inspect','POST',{xlsx_base64:base64,sheet_name:chosen||null,header_row:row});if(alive.current&&epoch.current===token)setInspection(data);}
  catch(e){if(alive.current&&epoch.current===token)setError(e instanceof Error?e.message:'Ошибка чтения');}
  finally{if(alive.current&&epoch.current===token)setBusy(false);}
 }
 function load(selected:File|undefined){
  invalidate();reader.current?.abort();setFile('');setFileName(selected?.name||'');setInspection(null);setSheet('');setMapping({});setLinks([]);setHeader(1);
  if(!selected)return;
  if(selected.size>5*1024*1024||!selected.name.toLowerCase().endsWith('.xlsx')){setError('Выберите XLSX размером не более 5 МиБ.');return;}
  const token=epoch.current;const current=new FileReader();reader.current=current;setBusy(true);
  current.onload=()=>{if(!alive.current||epoch.current!==token)return;const value=typeof current.result==='string'?current.result.split(',')[1]:undefined;if(!value){setBusy(false);setError('Не удалось прочитать XLSX');return;}setFile(value);void inspect(value,'',1,token);};
  current.onerror=()=>{if(alive.current&&epoch.current===token){setBusy(false);setError('Не удалось прочитать XLSX');}};current.readAsDataURL(selected);
 }
 function parameters(chosen:string,row:number){invalidate();setSheet(chosen);setHeader(row);setMapping({});setLinks([]);setInspection(old=>old?{...old,headers:[],sample_rows:[]}:null);if(file&&Number.isInteger(row)&&row>=1&&row<=1000)void inspect(file,chosen,row,epoch.current);}
 async function createPreview(){
  if(pending.current||!sheet)return;invalidate();pending.current=true;setBusy(true);const token=epoch.current;
  const config:Config={xlsx_base64:file,sheet_name:sheet,header_row:header,mapping:{...mapping},links:links.map(link=>({...link}))};
  try{const data=await api<Preview>('/sku-matrix/preview','POST',config);if(alive.current&&epoch.current===token){setPreview({config,data});setDecisions({});}}
  catch(e){if(alive.current&&epoch.current===token)setError(e instanceof Error?e.message:'Ошибка предпросмотра');}
  finally{if(alive.current&&epoch.current===token){pending.current=false;setBusy(false);}}
 }
 function selections():Selection[]|null{
  if(!preview||!preview.data.rows.length)return null;const values:Selection[]=[];
  for(const row of preview.data.rows){const decision=decisions[row.row];if(!decision?.mode||decision.reason.trim().length<3)return null;
   if(decision.mode==='existing'){const candidate=row.candidates.find(item=>item.sku_id===decision.sku_id);if(!candidate||row.defects.length)return null;values.push({row:row.row,mode:'existing',reason:decision.reason,sku_id:candidate.sku_id,sku_version:candidate.sku_version});}
   else{if(decision.mode==='create'&&(row.defects.length||row.new_product_errors.length))return null;values.push({row:row.row,mode:decision.mode,reason:decision.reason});}
  }return values;
 }
 async function apply(){
  if(pending.current||!preview)return;const selected=selections();if(!attempt&&!selected)return;
  const body=attempt||{...preview.config,source_sha256:preview.data.source_sha256,catalog_hash:preview.data.catalog_hash,selections:selected!,idempotency_key:'matrix-'+crypto.randomUUID()};
  setAttempt(body);pending.current=true;setBusy(true);setError('');const token=epoch.current;
  try{const data=await api<Result>('/sku-matrix/apply','POST',body);if(!alive.current||epoch.current!==token)return;setResult(data);notify?.('Матрица товаров применена');await onChange?.();}
  catch(e){if(alive.current&&epoch.current===token)setError(e instanceof Error?e.message:'Ошибка применения');}
  finally{if(alive.current&&epoch.current===token){pending.current=false;setBusy(false);}}
 }

 async function recordDefects(){
  if(pending.current||!preview||attempt||result||!user.roles.some(role=>['head','admin','product_manager'].includes(role)))return;
  pending.current=true;setBusy(true);setError('');const token=epoch.current;
  const body={...preview.config,source_sha256:preview.data.source_sha256,catalog_hash:preview.data.catalog_hash,owner_role:'product_manager',assignee_id:null};
  try{const data=await api<RecordResult>('/import-defects/record-preview','POST',body);if(!alive.current||epoch.current!==token)return;setRecordResult(data);notify?.('Замечания предпросмотра сохранены в очередь');await onChange?.();}
  catch(e){if(alive.current&&epoch.current===token)setError((e instanceof Error?e.message:'Не удалось сохранить замечания')+' При изменении источника повторите предпросмотр.');}
  finally{if(alive.current&&epoch.current===token){pending.current=false;setBusy(false);}}
 }
 const headers=inspection?.headers||[];const selected=selections();
 return <section className={"card "+styles.workspace}><HelpHeading as="h2" help={{id:'sku-matrix-workspace.487174be'}}>Матрица товаров XLSX</HelpHeading><p>Внутренний импорт до 500 строк. Подсказки требуют ручного решения; внешние связи сохраняются как предложенные. Поля существующих товаров не изменяются.</p>
 <label className={styles.file} data-disabled={busy&&!!attempt}><Upload size={22} aria-hidden="true"/><span><strong>Выбрать файл XLSX</strong><span>{fileName||'Файл не выбран'}</span><small>XLSX · до 5 МиБ · до 500 строк</small></span><input className="fat-sr" aria-label="Файл XLSX" type="file" accept=".xlsx" disabled={busy&&!!attempt} onChange={e=>load(e.target.files?.[0])}/></label>
 <Select label="Лист" value={sheet} disabled={!inspection||!!attempt} onChange={e=>parameters(e.target.value,header)}><option value="">Выберите лист</option>{inspection?.sheets.map(name=><option key={name}>{name}</option>)}</Select>
 <label>Строка заголовков<input type="number" min={1} max={1000} value={header} disabled={!file||!!attempt} onChange={e=>parameters(sheet,Number(e.target.value))}/></label>
 {!!headers.length&&<><div className="calendar-form">{Object.entries(fields).map(([field,label])=><Select key={field} label={label} aria-label={'Колонка: '+label} value={mapping[field]||''} disabled={!!attempt} onChange={e=>{invalidate();setMapping(old=>{const next={...old};if(e.target.value)next[field]=e.target.value;else delete next[field];return next;});}}><option value="">Не импортировать</option>{headers.map(name=><option key={name}>{name}</option>)}</Select>)}</div>
 <p>Для создания товара нужны фактические колонки артикула, названия, категории, цены и себестоимости. Идентификаторы должны быть текстом в исходном XLSX.</p>
 {inspection?.sample_rows.map(row=><p key={row.row}>Строка {row.row}: {Object.entries(row.cells).map(([key,value])=>key+': '+value).join(' · ')}</p>)}
 <HelpHeading as="h3" help={{id:'sku-matrix-workspace.402b9c7f'}}>Колонки внешних связей</HelpHeading>{links.map((link,index)=><div key={index}><Select label="Кабинет" value={link.account_id} disabled={!!attempt} onChange={e=>{const account=accounts.find(item=>item.id===e.target.value);if(account){invalidate();setLinks(old=>old.map((item,i)=>i===index?{...item,account_id:account.id,system:account.system}:item));}}}><option value="">Выберите кабинет</option>{accounts.map(account=><option key={account.id} value={account.id}>{account.system}: {account.name}</option>)}</Select><Select label="Колонка внешнего ID" value={link.column} disabled={!!attempt} onChange={e=>{invalidate();setLinks(old=>old.map((item,i)=>i===index?{...item,column:e.target.value}:item));}}><option value="">Выберите колонку</option>{headers.map(name=><option key={name}>{name}</option>)}</Select><Button variant="danger" disabled={!!attempt} onClick={()=>{invalidate();setLinks(old=>old.filter((_,i)=>i!==index));}}>Удалить связь {index+1}</Button></div>)}
 <Button variant="secondary" disabled={!accounts.length||links.length>=10||!!attempt} onClick={()=>{invalidate();setLinks(old=>[...old,{account_id:'',system:accounts[0].system,column:''}]);}}>Добавить колонку связи</Button>
 <Button variant="secondary" disabled={busy||!sheet||!['code','ean','name'].some(key=>mapping[key])||links.some(link=>!link.column||!link.account_id)} onClick={()=>void createPreview()}>{attempt?'Новый предпросмотр':'Предпросмотр'}</Button></>}
 {busy&&<p role="status">Обработка…</p>}{error&&<ErrorNote>{error}</ErrorNote>}
 {preview&&<>{user.roles.some(role=>['head','admin','product_manager'].includes(role))&&<><p>Замечания можно сохранить отдельно до применения решений. Сервер проверяет хэши файла и справочника и параметры этого предпросмотра. Создаются задачи в очереди продуктового менеджера; товары, файл и внешние связи автоматически не исправляются.</p><Button variant="secondary" disabled={busy||!!attempt||!!result} onClick={()=>void recordDefects()}>Сохранить замечания в очередь</Button>{recordResult&&<p role="status">Замечания: создано {recordResult.created}, уже существовали {recordResult.existing}, проверено дефектов {recordResult.record_count}. Повтор не создаёт новые задачи для тех же замечаний.</p>}</>}<p>Предпросмотр: {preview.data.rows.length} строк. Источник: {preview.data.source_sha256}. Для каждой строки выберите действие и основание.</p>
 {preview.data.rows.slice(page*25,(page+1)*25).map(row=>{const decision=decisions[row.row]||{mode:'',sku_id:'',reason:''};const update=(patch:Partial<Decision>)=>setDecisions(old=>({...old,[row.row]:{...decision,...patch}}));return <fieldset key={row.row} disabled={!!attempt}><legend>Строка {row.row}</legend><p>{Object.entries(row.facts).map(([key,value])=>(fields[key as keyof typeof fields]||key)+': '+value).join(' · ')}</p>{row.defects.map((defect,i)=><p key={i}>{defect.message}</p>)}{row.new_product_errors.length>0&&<p>Создание недоступно: {row.new_product_errors.map(item=>item.field+': '+item.message).join('; ')}</p>}{row.links.map((link,i)=><p key={i}>{link.system} · {link.account_name} · {link.external_id} · предложенная связь</p>)}
 <Select label={`Действие строки ${row.row}`} value={decision.mode} onChange={e=>update({mode:e.target.value as Decision['mode'],sku_id:''})}><option value="">Выберите вручную</option><option value="existing" disabled={!row.candidates.length||!!row.defects.length}>Существующий товар: подтвердить сопоставление</option><option value="create" disabled={!!row.defects.length||!!row.new_product_errors.length}>Создать товар</option><option value="skip">Пропустить</option></Select>
 {decision.mode==='existing'&&<Select label={`Товар строки ${row.row}`} value={decision.sku_id} onChange={e=>update({sku_id:e.target.value})}><option value="">Выберите кандидат</option>{row.candidates.map(candidate=><option key={candidate.sku_id} value={candidate.sku_id}>{candidate.code} · {candidate.name} · v{candidate.sku_version} · {candidate.reasons.join(', ')}</option>)}</Select>}
 <label>Основание строки {row.row}<input maxLength={2000} value={decision.reason} onChange={e=>update({reason:e.target.value})}/></label></fieldset>;})}
 <p>Страница {page+1} из {Math.max(1,Math.ceil(preview.data.rows.length/25))}</p><Button variant="secondary" disabled={!page} onClick={()=>setPage(old=>old-1)}>Предыдущие строки</Button><Button variant="secondary" disabled={(page+1)*25>=preview.data.rows.length} onClick={()=>setPage(old=>old+1)}>Следующие строки</Button>
 {!result&&<Button variant="secondary" disabled={busy||(!attempt&&!selected)} onClick={()=>void apply()}>{attempt?'Повторить тот же запрос':'Применить решения'}</Button>}{attempt&&!result&&<p>Запрос зафиксирован. Повтор использует тот же ключ и решения. Для изменения данных выполните новый предпросмотр.</p>}
 </>}{result&&<p role="status">Создано: {result.created}; существующих: {result.existing}; предложенных связей: {result.suggested}; пропущено: {result.skipped}. {result.unchanged?'Повтор подтверждён без повторной записи.':''}</p>}
 </section>;
}
