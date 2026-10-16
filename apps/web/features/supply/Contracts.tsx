'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import list from '../products/Pipeline.module.css';
import styles from './Suppliers.module.css';
import own from './Lots.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Clause='payment'|'quality'|'liability'|'delivery';
type Deviation={clause:Clause;source_quote:string;comment:string;severe:boolean};
type Contract={id:string;supplier_id:string;supplier_name:string;supplier_status:string;reference:string;title:string;terms:Record<Clause,string>;source_text:string;deviations:Deviation[];
 status:'draft'|'review'|'approved'|'rejected'|'signed';reason:string;signed_reference:string;signed_on:string|null;history:{action:string;at:string;reason:string}[];version:number};
type Supplier={id:string;name:string;status:string;version:number};
const CLAUSES:Record<Clause,string>={payment:'Оплата',quality:'Качество и приёмка',liability:'Ответственность',delivery:'Поставка'};
const STATUS:Record<Contract['status'],[string,'neutral'|'warning'|'success'|'error']>={draft:['Черновик','neutral'],review:['На согласовании','warning'],approved:['Согласован, ждёт подписи','warning'],rejected:['Отклонён','error'],signed:['Подписан','success']};
const ACTIONS:Record<string,string>={created:'Создан',edited:'Изменён',submit:'Отправлен на согласование',approve:'Согласован',reject:'Отклонён',sign:'Подписан'};
const when=(x:string)=>new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
/** Remarks whose quote is not found word for word in the contract text: the server refuses them. */
export function unquoted(text:string,deviations:{source_quote:string}[]){return deviations.map((d,i)=>d.source_quote&&!text.includes(d.source_quote)?i:-1).filter(i=>i>=0);}
/** Severe remarks first, then by clause order. */
export function ordered<T extends {severe:boolean;clause:Clause}>(items:T[]){const order=Object.keys(CLAUSES);return [...items].sort((a,b)=>Number(b.severe)-Number(a.severe)||order.indexOf(a.clause)-order.indexOf(b.clause));}
type Ask={kind:'edit';contract:Contract|null}|{kind:'submit'|'approve'|'reject'|'sign';contract:Contract};
/** Contracts with suppliers: key terms, remarks to the text, approval and signing. */
export function Contracts({supplier,contract}:{supplier?:string;contract?:string}){const user=useSession(),client=useQueryClient();const [view,setView]=useState(contract?'all':'open');const [ask,setAsk]=useState<Ask|null>(null);
 const query=useQuery({queryKey:['contracts'],queryFn:()=>api<Contract[]>('/contracts')});
 const suppliers=useQuery({queryKey:['contract-suppliers'],queryFn:()=>api<Supplier[]>('/suppliers')});
 const write=user.permissions.includes('suppliers.write'),manager=user.roles.some(r=>r==='head'||r==='admin');
 const header=<EntityHeader title="Договоры с поставщиками" description="Ключевые условия, замечания к тексту, согласование и подписание" action={write?<Button onClick={()=>setAsk({kind:'edit',contract:null})}>Новый договор</Button>:undefined}/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data.filter(c=>(!supplier||c.supplier_id===supplier)&&(!contract||c.id===contract));
 const groups:[string,string,(c:Contract)=>boolean][]=[['open','В работе',c=>c.status!=='signed'],['signed','Подписанные',c=>c.status==='signed'],['all','Все',()=>true]];
 const shown=all.filter(groups.find(g=>g[0]===view)![2]);
 const name=supplier?suppliers.data?.find(s=>s.id===supplier)?.name??all[0]?.supplier_name:null;
 return <>{header}<SectionTabs/>
  {contract&&<p className="fat-muted">Показан договор из задачи · <Link className="fat-link" href="/supply/contracts">все договоры</Link></p>}
  {supplier&&<p className="fat-muted">Только поставщик «{name??'—'}» · <Link className="fat-link" href="/supply/contracts">все договоры</Link> · <Link className="fat-link" href={'/supply/suppliers/'+supplier}>карточка поставщика</Link></p>}
  <div className="fat-chips" role="group" aria-label="Договоры">{groups.map(([k,label,f])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {all.filter(f).length}</button>)}</div>
  <p className="fat-muted">Закупщик вносит текст договора и выписывает ключевые условия, отмечает спорные места цитатой из текста. Руководитель согласует и фиксирует подписание — тогда поставщика можно перевести в работу.</p>
  {shown.length?<ul className={list.list}>{shown.map(c=>{const [label,tone]=STATUS[c.status];const severe=c.deviations.filter(d=>d.severe).length;return <li key={c.id} className={list.item}><div className={list.body}>
   <div className={list.head}><strong>{c.title}</strong><Badge tone={tone}>{label}</Badge>{severe>0&&<Badge tone="error">Серьёзных замечаний: {severe}</Badge>}</div>
   <small className={list.meta}><Link className="fat-link" href={'/supply/suppliers/'+c.supplier_id}>{c.supplier_name}</Link><span>№ {c.reference}</span>{c.signed_on&&<span>Подписан {new Date(c.signed_on+'T12:00:00').toLocaleDateString('ru-RU')} · {c.signed_reference}</span>}</small>
   <dl className={own.terms}>{(Object.keys(CLAUSES) as Clause[]).map(k=><div key={k}><dt>{CLAUSES[k]}</dt><dd>{c.terms[k]}</dd></div>)}</dl>
   {c.deviations.length>0&&<ul className={styles.history}>{ordered(c.deviations).map((d,i)=><li key={i}><b className={d.severe?own.bad:undefined}>{CLAUSES[d.clause]}{d.severe?' · серьёзно':''}:</b> «{d.source_quote}» — {d.comment}</li>)}</ul>}
   {c.reason&&<p className={own.warn}>{c.status==='rejected'?'Причина отклонения':'Комментарий'}: {c.reason}</p>}
   <details className={styles.quotes}><summary>Текст и история</summary><p className={own.text}>{c.source_text}</p>
    <ul className={styles.history}>{c.history.map((h,i)=><li key={i}>{when(h.at)} · {ACTIONS[h.action]??h.action}{h.reason&&<> — {h.reason}</>}</li>)}</ul></details>
  </div><div className={list.actions}>
   {write&&(c.status==='draft'||c.status==='rejected')&&<><Button onClick={()=>setAsk({kind:'submit',contract:c})}>На согласование</Button><Button variant="secondary" onClick={()=>setAsk({kind:'edit',contract:c})}>Изменить</Button></>}
   {write&&manager&&c.status==='review'&&<><Button onClick={()=>setAsk({kind:'approve',contract:c})}>Согласовать</Button><Button variant="secondary" onClick={()=>setAsk({kind:'reject',contract:c})}>Отклонить</Button></>}
   {write&&manager&&c.status==='approved'&&<Button onClick={()=>setAsk({kind:'sign',contract:c})}>Подписан</Button>}
   {write&&(c.status==='review'||c.status==='approved')&&<Button variant="secondary" onClick={()=>setAsk({kind:'edit',contract:c})}>Изменить</Button>}
  </div></li>;})}</ul>
   :<EmptyState title={all.length?'Здесь пусто':'Договоров пока нет'} description="Внесите договор, когда поставщик прислал проект: текст, ключевые условия и замечания."/>}
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?{edit:ask.contract?'Изменить договор':'Новый договор',submit:'Отправить на согласование',approve:'Согласовать договор',reject:'Отклонить договор',sign:'Договор подписан'}[ask.kind]:''}>
   {ask&&(ask.kind==='edit'?<Editor contract={ask.contract} suppliers={(suppliers.data??[]).filter(s=>s.status!=='blocked')} supplier={supplier} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['contracts']});}}/>
    :<Decide {...ask} suppliers={suppliers.data??[]} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['contracts']});void client.invalidateQueries({queryKey:['contract-suppliers']});}}/>)}</Dialog>
 </>;}
function Editor({contract:c,suppliers,supplier,done}:{contract:Contract|null;suppliers:Supplier[];supplier?:string;done:()=>void}){
 const [v,setV]=useState(()=>({supplier_id:c?.supplier_id??supplier??suppliers[0]?.id??'',reference:c?.reference??'',title:c?.title??'',source_text:c?.source_text??'',terms:c?.terms??{payment:'',quality:'',liability:'',delivery:''},deviations:c?.deviations??[] as Deviation[]}));
 const bad=unquoted(v.source_text,v.deviations);
 const setDev=(i:number,p:Partial<Deviation>)=>setV({...v,deviations:v.deviations.map((d,j)=>j===i?{...d,...p}:d)});
 const save=useMutation({mutationFn:()=>{const body={...v,reference:v.reference.trim(),title:v.title.trim(),source_text:v.source_text.trim()};return c?api('/contracts/'+c.id,'PUT',{...body,version:c.version}):api('/contracts','POST',body);},onSuccess:done});
 return <form className={own.form} onSubmit={e=>{e.preventDefault();if(!bad.length)save.mutate();}}>
  {c?<p><b>{c.supplier_name}</b>{c.status!=='draft'&&' · после изменения договор вернётся в черновик'}</p>:<label>Поставщик<select value={v.supplier_id} onChange={e=>setV({...v,supplier_id:e.target.value})} required>{suppliers.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>}
  <div className={styles.pair}><label>Номер<input value={v.reference} onChange={e=>setV({...v,reference:e.target.value})} required minLength={3} maxLength={200} placeholder="Например: 14/26 от 01.10.2026"/></label>
   <label>Название<input value={v.title} onChange={e=>setV({...v,title:e.target.value})} required minLength={3} maxLength={200} placeholder="Договор поставки"/></label></div>
  <label>Текст договора<textarea rows={6} value={v.source_text} onChange={e=>setV({...v,source_text:e.target.value})} required minLength={10} maxLength={100000} placeholder="Вставьте текст из файла поставщика"/></label>
  <fieldset className={own.part}><legend>Ключевые условия своими словами</legend>{(Object.keys(CLAUSES) as Clause[]).map(k=><label key={k}>{CLAUSES[k]}<textarea rows={2} value={v.terms[k]} onChange={e=>setV({...v,terms:{...v.terms,[k]:e.target.value}})} required minLength={3} maxLength={4000}/></label>)}</fieldset>
  <fieldset className={own.part}><legend>Замечания к тексту · {v.deviations.length}</legend>
   {v.deviations.map((d,i)=><div key={i} className={own.dev}><div className={styles.pair}><label>Пункт<select value={d.clause} onChange={e=>setDev(i,{clause:e.target.value as Clause})}>{(Object.keys(CLAUSES) as Clause[]).map(k=><option key={k} value={k}>{CLAUSES[k]}</option>)}</select></label>
    <label className={own.check}><input type="checkbox" checked={d.severe} onChange={e=>setDev(i,{severe:e.target.checked})}/>Серьёзное</label></div>
    <label>Цитата из текста<input value={d.source_quote} onChange={e=>setDev(i,{source_quote:e.target.value})} required minLength={3} maxLength={2000} aria-invalid={bad.includes(i)}/></label>
    {bad.includes(i)&&<p className={own.warn}>Такой фразы нет в тексте договора — скопируйте её дословно.</p>}
    <label>Что не так<input value={d.comment} onChange={e=>setDev(i,{comment:e.target.value})} required minLength={3} maxLength={2000}/></label>
    <Button type="button" variant="secondary" onClick={()=>setV({...v,deviations:v.deviations.filter((_,j)=>j!==i)})}>Убрать замечание</Button></div>)}
   {v.deviations.length<50&&<Button type="button" variant="secondary" onClick={()=>setV({...v,deviations:[...v.deviations,{clause:'payment',source_quote:'',comment:'',severe:false}]})}>Добавить замечание</Button>}</fieldset>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||bad.length>0}>Сохранить</Button></form>;}
function Decide({kind,contract:c,suppliers,done}:{kind:'submit'|'approve'|'reject'|'sign';contract:Contract;suppliers:Supplier[];done:()=>void}){
 const today=new Date().toISOString().slice(0,10);const s=suppliers.find(x=>x.id===c.supplier_id);
 const [v,setV]=useState({reason:'',ref:'',on:today,activate:c.supplier_status==='contract'});
 const save=useMutation({mutationFn:()=>api('/contracts/'+c.id+'/decision','POST',{version:c.version,action:kind,reason:v.reason.trim(),...(kind==='sign'?{signed_reference:v.ref.trim(),signed_on:v.on,activate_supplier:v.activate&&!!s,supplier_version:v.activate?s?.version:undefined}:{})}),onSuccess:done});
 return <form className={own.form} onSubmit={e=>{e.preventDefault();save.mutate();}}>
  <p><b>{c.title}</b> · {c.supplier_name} · № {c.reference}</p>
  {kind==='submit'&&<p className="fat-muted">Руководитель получит задачу согласовать договор.</p>}
  {kind==='approve'&&c.deviations.some(d=>d.severe)&&<p className={own.warn}>В договоре есть серьёзные замечания — проверьте, что их сняли или приняли.</p>}
  {kind==='sign'&&<><div className={styles.pair}><label>Реквизиты подписанного<input value={v.ref} onChange={e=>setV({...v,ref:e.target.value})} required minLength={3} maxLength={200} placeholder="Например: скан в папке Договоры/14-26"/></label>
   <label>Дата подписания<input type="date" max={today} value={v.on} onChange={e=>setV({...v,on:e.target.value})} required/></label></div>
   {c.supplier_status==='contract'&&<label className={own.check}><input type="checkbox" checked={v.activate} onChange={e=>setV({...v,activate:e.target.checked})}/>Перевести поставщика в работу</label>}</>}
  <label>{kind==='reject'?'Причина отклонения':'Комментарий'}<textarea rows={2} value={v.reason} onChange={e=>setV({...v,reason:e.target.value})} required={kind==='reject'} minLength={kind==='reject'?3:undefined} maxLength={2000}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{{submit:'Отправить',approve:'Согласовать',reject:'Отклонить',sign:'Зафиксировать подписание'}[kind]}</Button></form>;}
