'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import list from './Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Doc={id:string;kind:string;kind_name:string;number:string;valid_from:string;valid_until:string;file_ref:string;current:boolean};
type Item={sku_id:string;name:string;code:string;state:'missing'|'expired'|'soon'|'valid'|'future';state_name:string;until:string|null;days_left:number|null;documents:Doc[]};
type Data={items:Item[];summary:Record<Item['state'],number>;kinds:Record<string,string>;soon_days:number;today:string;can:{write:boolean}};
const TONE:Record<Item['state'],'neutral'|'warning'|'success'|'error'>={missing:'error',expired:'error',soon:'warning',valid:'success',future:'warning'};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric'});
/** Only an https link to the document file is accepted. */
export function link(value:string){const v=value.trim();try{const u=new URL(v);return u.protocol==='https:'?'':'Нужна ссылка https://';}catch{return 'Вставьте ссылку на файл документа';}}
/** The default validity: from today for a year, as declarations usually run. */
export function period(today:string){const d=new Date(today+'T12:00:00');d.setFullYear(d.getFullYear()+1);d.setDate(d.getDate()-1);return {from:today,until:d.toISOString().slice(0,10)};}
/** Quality documents by product: valid, expiring, expired or missing. */
export function QualityDocs({doc,sku}:{doc?:string;sku?:string}={}){const client=useQueryClient();const [view,setView]=useState(doc||sku?'all':'attention');const [q,setQ]=useState('');const [add,setAdd]=useState<string|null|false>(false);
 const query=useQuery({queryKey:['quality-docs'],queryFn:()=>api<Data>('/v2/products/documents')});
 const header=<EntityHeader title="Документы качества" description="Декларации, сертификаты и протоколы по товарам: что действует, что истекает и чего нет" action={query.data?.can.write?<Button onClick={()=>setAdd(null)}>Добавить документ</Button>:undefined}/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 const groups:[string,string,(i:Item)=>boolean][]=[['attention','Требуют внимания',i=>i.state!=='valid'],['valid','Действуют',i=>i.state==='valid'],['all','Все',()=>true]];
 const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const shown=d.items.filter(i=>!doc||i.documents.some(x=>x.id===doc)).filter(i=>!sku||i.sku_id===sku).filter(groups.find(g=>g[0]===view)![2]).filter(i=>words.every(w=>(i.name+' '+i.code+' '+i.documents.map(x=>x.number).join(' ')).toLowerCase().includes(w)));
 return <>{header}<SectionTabs/>
  <div className={own.tiles}><article data-bad={s.missing>0}><span>Нет документа</span><strong>{s.missing}</strong></article><article data-bad={s.expired>0}><span>Истёк</span><strong>{s.expired}</strong></article>
   <article data-warn={s.soon>0}><span>Истекает за {d.soon_days} дней</span><strong>{s.soon}</strong></article><article><span>Действует</span><strong>{s.valid}</strong></article></div>
  {(doc||sku)&&<p className="fat-muted">{doc?'Показан товар документа из задачи':'Показан один товар'} · <Link className="fat-link" href="/products/documents">все товары</Link></p>}
  <div className={own.tools}><div className="fat-chips" role="group" aria-label="Документы">{groups.map(([k,label,f])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {d.items.filter(f).length}</button>)}</div>
   <input type="search" value={q} onChange={e=>setQ(e.target.value)} placeholder="Товар, артикул или номер документа" aria-label="Поиск документа"/></div>
  <p className="fat-muted">Карточку товара согласуют к публикации только при действующей декларации или сертификате. Протокол испытаний хранится рядом, но его одного недостаточно.</p>
  <Reminders/>
  {shown.length?<ul className={list.list}>{shown.map(i=><li key={i.sku_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+i.sku_id+'/documents'}><strong>{i.name}</strong></Link><Badge tone={TONE[i.state]}>{i.state_name}</Badge></div>
   <small className={list.meta}><span>{i.code}</span>{i.until&&<span>{i.state==='expired'?'Истёк':'Действует до'} {day(i.until)}{i.days_left!==null&&i.days_left>=0&&` · осталось ${i.days_left} дн.`}</span>}</small>
   {i.documents.length>0&&<ul className={styles.history}>{i.documents.map(x=><li key={x.id} data-current={x.current}><b>{x.kind_name} {x.number}</b> · {day(x.valid_from)} — {day(x.valid_until)}{!x.current&&' · не действует'} · <a className="fat-link" href={x.file_ref} target="_blank" rel="noreferrer">открыть</a></li>)}</ul>}
  </div><div className={list.actions}>{d.can.write&&<Button variant={i.state==='valid'?'secondary':'primary'} onClick={()=>setAdd(i.sku_id)}>{i.state==='missing'?'Добавить':'Новый документ'}</Button>}</div></li>)}</ul>
   :<EmptyState title={d.items.length?'Здесь пусто':'Товаров нет'} description={d.items.length?'В этом фильтре товаров нет.':'Добавьте товары в каталог.'}/>}
  <Dialog open={add!==false} onOpenChange={o=>{if(!o)setAdd(false);}} title="Документ качества">{add!==false&&<Form data={d} sku={add} done={()=>{setAdd(false);void client.invalidateQueries({queryKey:['quality-docs']});}}/>}</Dialog>
 </>;}
type Policy={enabled:boolean;routes:Record<'60'|'30'|'7'|'0',string>;version:number;allowed_roles:string[]};
const ROLE:Record<string,string>={product_manager:'продакт-менеджеру',logistician:'логисту',head:'руководителю',admin:'администратору'};
const NAME:Record<string,string>={product_manager:'Продакт-менеджер',logistician:'Логист',head:'Руководитель',admin:'Администратор'};
const STEPS=[['60','за 60 дней'],['30','за 30 дней'],['7','за 7 дней'],['0','в день окончания']] as const;
/** Who gets the expiry reminder at each step, in one line. */
export function plan(p:{enabled:boolean;routes:Record<string,string>}){if(!p.enabled)return 'Напоминания выключены: задачи о сроках документов не ставятся.';
 return 'Задача придёт '+STEPS.map(([k,w])=>`${w} — ${ROLE[p.routes[k]]??p.routes[k]}`).join(', ')+'.';}
function Reminders(){const user=useSession(),client=useQueryClient();const [edit,setEdit]=useState(false);
 const query=useQuery({queryKey:['quality-expiry-policy'],queryFn:()=>api<Policy>('/quality-expiry/policy')});
 if(!query.data)return null;const p=query.data,can=user.permissions.includes('automation.write');
 return <div className={own.reminders}><p><b>Напоминания о сроках.</b> {plan(p)}</p>{can&&!edit&&<Button variant="secondary" onClick={()=>setEdit(true)}>Настроить</Button>}
  {edit&&<ReminderForm p={p} done={()=>{setEdit(false);void client.invalidateQueries({queryKey:['quality-expiry-policy']});}}/>}</div>;}
function ReminderForm({p,done}:{p:Policy;done:()=>void}){const [v,setV]=useState({enabled:p.enabled,routes:{...p.routes}});
 const save=useMutation({mutationFn:()=>api('/quality-expiry/policy','PUT',{version:p.version,enabled:v.enabled,routes:v.routes}),onSuccess:done});
 return <form className={own.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <label className={own.check}><input type="checkbox" checked={v.enabled} onChange={e=>setV({...v,enabled:e.target.checked})}/>Ставить задачи о сроках документов</label>
  <div className={own.terms}>{STEPS.map(([k,w])=><label key={k}>{w.charAt(0).toUpperCase()+w.slice(1)}<select value={v.routes[k]} disabled={!v.enabled} onChange={e=>setV({...v,routes:{...v.routes,[k]:e.target.value}})}>{p.allowed_roles.map(r=><option key={r} value={r}>{NAME[r]??r}</option>)}</select></label>)}</div>
  {save.error&&<ErrorState error={save.error}/>}<div className={own.tools}><Button type="submit" disabled={save.isPending}>Сохранить</Button><Button type="button" variant="secondary" onClick={done}>Отмена</Button></div></form>;}
function Form({data,sku,done}:{data:Data;sku:string|null;done:()=>void}){const p=period(data.today);
 const [v,setV]=useState({sku:sku??data.items[0]?.sku_id??'',kind:'declaration',number:'',from:p.from,until:p.until,file:''});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const problem=v.file?link(v.file):'',order=v.until<v.from;
 const save=useMutation({mutationFn:()=>api('/master-data/documents','POST',{sku_id:v.sku,kind:v.kind,number:v.number.trim(),valid_from:v.from,valid_until:v.until,file_ref:v.file.trim()}),onSuccess:done});
 const item=data.items.find(i=>i.sku_id===v.sku);
 return <form onSubmit={e=>{e.preventDefault();if(!problem&&!order)save.mutate();}}>
  {sku?<p><b>{item?.name}</b> · {item?.code}</p>:<label>Товар<select value={v.sku} onChange={set('sku')} required>{data.items.map(i=><option key={i.sku_id} value={i.sku_id}>{i.name} · {i.code}</option>)}</select></label>}
  <div className={styles.pair}><label>Вид<select value={v.kind} onChange={set('kind')}>{Object.entries(data.kinds).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select></label>
   <label>Номер<input value={v.number} onChange={set('number')} required minLength={2} maxLength={120} placeholder="Например: ЕАЭС N RU Д-RU.РА01.В.12345/26"/></label></div>
  <div className={styles.pair}><label>Действует с<input type="date" value={v.from} onChange={set('from')} required/></label><label>по<input type="date" value={v.until} min={v.from} onChange={set('until')} required/></label></div>
  {order&&<p className={own.warn}>Дата окончания раньше начала.</p>}
  <label>Ссылка на файл<input type="url" value={v.file} onChange={set('file')} required maxLength={500} placeholder="https://… (папка с документами, реестр ФСА)"/></label>
  {problem&&<p className={own.warn}>{problem}</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!!problem||order}>Сохранить документ</Button></form>;}
