'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {CatalogField,type CatalogValue} from '../../ui/CatalogField';
import {invalidateProductFacts} from '../../lib/productQueries';
import {ListToolbar} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm,CancelChanges} from '../../ui/FormGuard';
import workspace from './ProductWorkspace.module.css';
import {ProductGuide} from './ProductGuide';
import {ProductScope} from './ProductScope';
import {scopedItems,stateCounts} from '../../lib/productContext';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput,ErrorNote} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {StateDot,Summary,none} from './ProductList';
import {useSession} from '../workspace/AppShell';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
type Doc={revision:string;id:string;kind:string;kind_name:string;number:string;valid_from:string;valid_until:string;file_ref:string;current:boolean};
type Item={sku_id:string;name:string;code:string;state:'missing'|'expired'|'soon'|'valid'|'future';state_name:string;until:string|null;days_left:number|null;documents:Doc[]};
type Data={items:Item[];summary:Record<Item['state'],number>;kinds:Record<string,string>;soon_days:number;today:string;can:{write:boolean}};
const TONE:Record<Item['state'],'neutral'|'warning'|'success'|'error'>={missing:'error',expired:'error',soon:'warning',valid:'success',future:'warning'};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric'});
/** Only an https link to the document file is accepted. */
export function link(value:string){const v=value.trim();try{const u=new URL(v);return u.protocol==='https:'?'':'Нужна ссылка https://';}catch{return 'Вставьте ссылку на файл документа';}}
/** The default validity: from today for a year, as declarations usually run. */
export function period(today:string){const d=new Date(today+'T12:00:00');d.setFullYear(d.getFullYear()+1);d.setDate(d.getDate()-1);return {from:today,until:d.toISOString().slice(0,10)};}
/** Quality documents by product: valid, expiring, expired or missing. */
export function QualityDocs(props:{doc?:string;sku?:string;embedded?:boolean}={}){return <QualityDocsWorkspace key={(props.sku??'all')+':'+(props.doc??'')} {...props}/>;}
function QualityDocsWorkspace({doc,sku,embedded=false}:{doc?:string;sku?:string;embedded?:boolean}={}){const client=useQueryClient();const [view,setView]=useState(doc||sku?'all':'attention');const [q,setQ]=useState('');const [editing,setEditing]=useState<Doc|null>(null);const [history,setHistory]=useState<Doc|null>(null);const [add,setAdd]=useState<string|null|false>(false);
 const query=useQuery({queryKey:['quality-docs'],queryFn:()=>api<Data>('/v2/products/documents')});
 const selectedSku=sku??(doc?query.data?.items.find(item=>item.documents.some(x=>x.id===doc))?.sku_id:undefined);
 const action=query.data?.can.write&&(!sku||query.data.items.some(item=>item.sku_id===sku))?<Button onClick={()=>setAdd(sku??query.data?.items.find(i=>i.documents.some(d=>d.id===doc))?.sku_id??null)}>Добавить документ</Button>:undefined;
 const header=embedded?<div className="fat-row" style={{justifyContent:'space-between'}}><HelpHeading as="h2" help={{id:'products-quality-docs.340af0f9'}}>Документы качества товара</HelpHeading>{action}</div>:<EntityHeader title="Документы качества" description="Декларации, сертификаты и протоколы по товарам: что действует, что истекает и чего нет" action={action}/>;
 if(query.isPending)return <>{header}{!embedded&&(selectedSku&&<ProductScope sku={selectedSku}/>)}{!embedded&&!selectedSku&&<ProductGuide section="documents"/>}<Skeleton/></>;
 if(!query.data)return <>{header}{!embedded&&(selectedSku&&<ProductScope sku={selectedSku}/>)}{!embedded&&!selectedSku&&<ProductGuide section="documents"/>}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data,selected=scopedItems(all.items,sku).filter(item=>!doc||item.documents.some(x=>x.id===doc));
 const d={...all,items:selected,summary:sku||doc?stateCounts(selected,Object.keys(all.summary) as Item['state'][]):all.summary},s=d.summary;
 const groups:[string,string,(i:Item)=>boolean][]=[['attention','Требуют внимания',i=>i.state!=='valid'],['valid','Действуют',i=>i.state==='valid'],['all','Все',()=>true]];
 const shown=d.items.filter(i=>!doc||i.documents.some(x=>x.id===doc)).filter(i=>!sku||i.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(i=>textMatches(q,i.name,i.code,...i.documents.map(x=>x.number+' '+x.kind_name)));
 const status=(i:Item)=><><StateDot tone={TONE[i.state]}>{i.state_name}</StateDot>{i.until&&<small className={workspace.sub}>{i.state==='expired'?'Истёк':'Действует до'} {day(i.until)}{i.days_left!==null&&i.days_left>=0&&` · осталось ${i.days_left} дн.`}</small>}</>;
 const docs=(i:Item)=><ul className={workspace.docs}>{i.documents.map(x=><li key={x.id} data-current={x.current}><b>{x.kind_name} {x.number}</b> · {day(x.valid_from)} — {day(x.valid_until)}{!x.current&&' · не действует'} · <a className="fat-link" href={x.file_ref} target="_blank" rel="noreferrer">открыть</a>{x.file_ref.startsWith('/api/')&&<> · <a className="fat-link" href={x.file_ref+'?inline=true'} target="_blank" rel="noreferrer">просмотр</a></>}{d.can.write&&<Button variant="ghost" size="small" onClick={()=>{setEditing(x);setAdd(i.sku_id);}}>Изменить</Button>}<Button variant="ghost" size="small" onClick={()=>setHistory(x)}>История</Button></li>)}</ul>;
 const columns:ColumnDef<Item>[]=[
  {id:'name',header:'Товар',cell:({row:{original:i}})=><span className={workspace.name}><Link className="fat-link" href={'/products/'+i.sku_id+'/documents'}>{i.name}</Link><small className={workspace.sub}>{i.code}</small></span>},
  {id:'state',header:'Состояние',cell:({row:{original:i}})=>status(i)},
  ...(d.items.some(i=>i.documents.length)?[{id:'docs',header:'Документы',cell:({row:{original:i}})=>i.documents.length?docs(i):none} satisfies ColumnDef<Item>]:[]),
  ...(d.can.write?[{id:'add',header:()=><span className="fat-sr">Действие</span>,cell:({row:{original:i}})=><Button variant="secondary" size="small" onClick={()=>setAdd(i.sku_id)}>{i.state==='missing'?'Добавить':'Новый документ'}</Button>} satisfies ColumnDef<Item>]:[]),
 ];
 return <>{header}{!embedded&&(selectedSku&&<ProductScope sku={selectedSku}/>)}{!embedded&&!selectedSku&&<ProductGuide section="documents"/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {!embedded&&<Summary items={[{label:'Нет документа',value:s.missing,tone:'error',help:<ContextHelp help={{id:'products-quality-docs.fact-15da5dce',context:{...responseHelpContext(d),value:s.missing,unit:'number'}}}/>},{label:'Истёк',value:s.expired,tone:'error',help:<ContextHelp help={{id:'products-quality-docs.fact-76b518e6',context:{...responseHelpContext(d),value:s.expired,unit:'number'}}}/>},{label:`Истекает за ${d.soon_days} дней`,value:s.soon,tone:'warning'},{label:'Действует',value:s.valid,tone:'success',help:<ContextHelp help={{id:'products-quality-docs.fact-d0a5abb1',context:{...responseHelpContext(d),value:s.valid,unit:'number'}}}/>}]}/>}
  {!embedded&&(doc||sku)&&<p className="fat-muted">{doc?'Показан товар документа из задачи':'Показан один товар'} · <Link className="fat-link" href="/products/documents">все товары</Link></p>}
  {!embedded&&<ListToolbar label="Поиск документа" placeholder="Товар, артикул, вид или номер документа" search={q} onSearch={setQ} view={view} onView={setView} views={groups.map(([key,title,match])=>[key,title,d.items.filter(match).length])} shown={shown.length} total={d.items.length} initialView={doc||sku?'all':'attention'} reset={()=>{setQ('');setView(doc||sku?'all':'attention')}}/>}
  {(embedded||selectedSku)&&<p className={workspace.note}>Карточку товара согласуют к публикации только при действующей декларации или сертификате. Протокол испытаний хранится рядом, но его одного недостаточно.</p>}
  {shown.length?embedded?shown.map(i=><div key={i.sku_id} className={workspace.embedded}>{status(i)}{i.documents.length>0&&docs(i)}</div>):<DataTable data={shown} columns={columns} label="Документы качества по товарам" rowId={i=>i.sku_id} sortable={false} stickyHeader={false} mobileCards/>
   :<EmptyState title={!d.items.length?(sku||doc?'Товар не найден':'Товаров пока нет'):q.trim()?'Документы не найдены':view==='attention'?'Все документы действуют':'Действующих документов пока нет'} description={!d.items.length?'Откройте каталог и проверьте доступные товары.':q.trim()?'Измените запрос или снимите фильтр состояния.':'Посмотрите все товары и документы в текущем контексте.'} action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all')}}>Показать все товары</Button>:<Link className="fat-button fat-button-secondary" href="/products">Открыть каталог</Link>}/>}
  {!sku&&!doc&&<Reminders/>}
  <Dialog open={add!==false} onOpenChange={o=>{if(!o){setAdd(false);setEditing(null);}}} title="Документ качества">{add!==false&&<Form data={d} sku={add} document={editing} done={changedSku=>{setAdd(false);setEditing(null);void invalidateProductFacts(client,changedSku);}}/>}</Dialog>
  <Dialog open={!!history} onOpenChange={o=>{if(!o)setHistory(null);}} title="История документа">{history&&<DocumentHistory id={history.id}/>}</Dialog>
 </>;}
type Policy={enabled:boolean;routes:Record<'60'|'30'|'7'|'0',string>;version:number;allowed_roles:string[]};
const ROLE:Record<string,string>={product_manager:'продакт-менеджеру',logistician:'логисту',head:'руководителю',admin:'администратору'};
const NAME:Record<string,string>={product_manager:'Продакт-менеджер',logistician:'Логист',head:'Руководитель',admin:'Администратор'};
const STEPS=[['60','за 60 дней'],['30','за 30 дней'],['7','за 7 дней'],['0','в день окончания']] as const;
/** Who gets the expiry reminder at each step, in one line. */
export function plan(p:{enabled:boolean;routes:Record<string,string>}){if(!p.enabled)return 'Напоминания выключены: задачи о сроках документов не ставятся.';
 return 'Задача придёт '+STEPS.map(([k,w])=>`${w} — ${ROLE[p.routes[k]]??p.routes[k]}`).join(', ')+'.';}
function Reminders(){const user=useSession(),client=useQueryClient();const [edit,setEdit]=useState(false);
 const canRead=user.permissions.includes('compliance.read');
 const query=useQuery({queryKey:['quality-expiry-policy'],queryFn:()=>api<Policy>('/quality-expiry/policy'),enabled:canRead});
 if(!canRead)return <p className={workspace.reminders}>Правила напоминаний доступны сотрудникам с правом чтения документов качества.</p>;
 if(query.isPending)return <p role="status" className={workspace.reminders}>Загружаем правила напоминаний…</p>;
 if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;const p=query.data,can=user.permissions.includes('automation.write');
 return <div className={workspace.reminders}>{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}<p><b>Напоминания о сроках.</b> {plan(p)}</p>{can&&!edit&&<Button variant="ghost" size="small" onClick={()=>setEdit(true)}>Настроить</Button>}
  {edit&&<ReminderForm p={p} done={()=>{setEdit(false);void client.invalidateQueries({queryKey:['quality-expiry-policy']});}}/>}</div>;}
function ReminderForm({p,done}:{p:Policy;done:()=>void}){const [v,setV]=useState({enabled:p.enabled,routes:{...p.routes}});
 const [version]=useState(p.version);
 const save=useMutation({mutationFn:()=>api('/quality-expiry/policy','PUT',{version,enabled:v.enabled,routes:v.routes}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/products/documents"} className={own.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <label className={own.check}><input type="checkbox" checked={v.enabled} onChange={e=>setV({...v,enabled:e.target.checked})}/>Ставить задачи о сроках документов</label>
  <div className={own.terms}>{STEPS.map(([k,w])=><Select key={k} label={w.charAt(0).toUpperCase()+w.slice(1)} value={v.routes[k]} disabled={!v.enabled} onChange={e=>setV({...v,routes:{...v.routes,[k]:e.target.value}})}>{p.allowed_roles.map(r=><option key={r} value={r}>{NAME[r]??r}</option>)}</Select>)}</div>
  {save.error&&<ErrorState error={save.error}/>}<div className={own.tools}><Button type="submit" disabled={save.isPending}>Сохранить</Button><CancelChanges onCancel={done}/></div></GuardedForm>;}
function DocumentHistory({id}:{id:string}){const q=useQuery({queryKey:['document-history',id],queryFn:()=>api<{items:{at:string;before:Record<string,string>|null;after:Record<string,string>}[]}>('/product-documents/'+id+'/history')});
 if(q.isPending)return <Skeleton/>;if(q.error)return <ErrorState error={q.error} retry={()=>void q.refetch()}/>;
 return <>{q.data?.items.length?q.data.items.map((x,i)=><section key={i} className="fat-panel"><strong>{new Date(x.at).toLocaleString('ru-RU')} · {x.before?'Изменён':'Добавлен'}</strong><p>{x.after.number} · {x.after.valid_from} — {x.after.valid_until}</p>{x.before&&<p>Ранее: {x.before.number} · {x.before.valid_from} — {x.before.valid_until} · <a className="fat-link" href={x.before.file_ref} target="_blank" rel="noreferrer">Старый файл</a></p>}</section>):<p>Документ добавлен до включения истории изменений.</p>}</>;}
function Form({data,sku,document,done}:{data:Data;sku:string|null;document:Doc|null;done:(changedSku:string)=>void}){const p=period(data.today);
 const [initial]=useState({kind:document?.kind??'declaration',number:document?.number??'',from:document?.valid_from??p.from,until:document?.valid_until??p.until,file:document?.file_ref??''});
 const [v,setV]=useState({...initial,sku:sku??''}),[chosen,setChosen]=useState<CatalogValue|null>(null),[selectionValid,setSelectionValid]=useState(true),[fileSelection,setFileSelection]=useState(0);
 const [file,setFile]=useState<{file_name:string;mime_type:string;content_base64:string}|null>(null);const [fileError,setFileError]=useState('');const [reading,setReading]=useState(false);
 const identity=useRequestIdentity();
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const problem=!file&&v.file&&!v.file.startsWith('/api/attachments/')?link(v.file):'',order=v.until<v.from;
 const pick=async(f:File|undefined)=>{setFileError('');if(!f)return;if(f.size>20*1024*1024||!['application/pdf','image/png','image/jpeg'].includes(f.type)){setFileError('Выберите PDF, PNG или JPEG до 20 МБ');return;}
 setReading(true);try{const content=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('Не удалось прочитать файл'));reader.readAsDataURL(f);});setFile({file_name:f.name,mime_type:f.type,content_base64:content});setFileSelection(n=>n+1);}catch{setFileError('Не удалось прочитать файл. Выберите его повторно.');}finally{setReading(false);}};
 const save=useMutation({mutationFn:()=>api('/product-documents'+(document?'/'+document.id:''),document?'PUT':'POST',identity({sku_id:v.sku,kind:v.kind,number:v.number.trim(),valid_from:v.from,valid_until:v.until,file_ref:v.file.trim(),file,revision:document?.revision},'request_id')),onSuccess:()=>done(v.sku)});
 const item=data.items.find(i=>i.sku_id===v.sku);
 return <GuardedForm draft={{v,file:file?{name:file.file_name,type:file.mime_type,selection:fileSelection}:null}} busy={save.isPending||reading} error={save.error} reviewHref={"/products/documents"} onSubmit={e=>{e.preventDefault();if(v.sku&&selectionValid&&!problem&&!order&&!reading)return save.mutateAsync();}}>
  {sku?<p><b>{item?.name}</b> · {item?.code}</p>:<CatalogField label="Товар документа" value={chosen} onValidityChange={setSelectionValid} onChange={next=>{
    if(next?.id===v.sku)return;
    const touched=!!file||Object.keys(initial).some(k=>v[k as keyof typeof initial]!==initial[k as keyof typeof initial]);
    if(touched&&!window.confirm('Сменить товар? Реквизиты и загруженный файл будут очищены.'))return;
    setChosen(next);setV({...initial,sku:next?.id??''});setFile(null);setFileError('');
   }}/>}
  <div className={styles.pair}><Select label="Вид" value={v.kind} onChange={set('kind')}>{Object.entries(data.kinds).map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select>
   <label>Номер<input value={v.number} onChange={set('number')} required minLength={2} maxLength={120}/></label></div>
  <div className={styles.pair}><DateInput label="Действует с" value={v.from} onChange={set('from')} required/><DateInput label="по" value={v.until} min={v.from} onChange={set('until')} required/></div>
  {order&&<p role="alert">Дата окончания раньше начала.</p>}
  <label>Загрузить файл · PDF, PNG, JPEG до 20 МБ<input type="file" accept=".pdf,.png,.jpg,.jpeg" disabled={save.isPending||reading} onChange={e=>void pick(e.target.files?.[0])}/></label>
  {reading&&<p role="status">Читаем файл…</p>}{file&&<p><span>{file.file_name}</span> <Button type="button" variant="ghost" onClick={()=>setFile(null)}>Убрать файл</Button></p>}{fileError&&<ErrorNote>{fileError}</ErrorNote>}
  {!file&&<label>{v.file.startsWith('/api/')?'Сохранённый файл':'Или ссылка на файл'}<input value={v.file} onChange={set('file')} required maxLength={500} placeholder="https://…"/></label>}
  {problem&&<ErrorNote>{problem}</ErrorNote>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||reading||!v.sku||!selectionValid||!!problem||order||(!file&&!v.file)}>Сохранить документ</Button></GuardedForm>;}
