'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {Badge,Button,Dialog,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import list from './Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Value={value:number|boolean|string;version:number;source_kind:string;source:string;source_ref:string;effective_on:string;stale:boolean};
type Key={key:string;label:string;type:'integer'|'boolean'|'text';owner_role:string;min:number|null;max:number|null;may_write:boolean};
type Item={sku_id:string;sku_version:number;name:string;code:string;category:string;state:'empty'|'filled'|'stale';filled:number;stale:string[];values:Record<string,Value>};
type Data={items:Item[];summary:Record<Item['state'],number>;keys:Key[];sources:{code:string;label:string}[]};
const STATE:Record<Item['state'],[string,'neutral'|'warning'|'success']>={empty:['Нет данных','neutral'],filled:['Заполнено','success'],stale:['Проверить','warning']};
/** A value as people read it. */
export function shown(k:Pick<Key,'type'>,v:Value['value']){return k.type==='boolean'?(v?'да':'нет'):String(v);}
/** What the server accepts for a field, or the problem in words. */
export function parse(k:Pick<Key,'type'|'min'|'max'>,raw:string):{value?:number|boolean|string;error?:string}{
 const t=raw.trim();if(k.type==='boolean')return {value:raw==='yes'};
 if(k.type==='integer'){if(!/^\d+$/.test(t))return {error:'Нужно целое число'};const n=Number(t);if(k.min!=null&&n<k.min||k.max!=null&&n>k.max)return {error:`Число от ${k.min} до ${k.max}`};return {value:n};}
 if(t.length<3)return {error:'Хотя бы 3 символа'};return {value:t};}
/** The source must be a plain reference: no links, addresses or passwords. */
export function reference(ref:string){const v=ref.trim().toLowerCase();if(v.length<3)return 'Укажите, откуда данные: хотя бы 3 символа';
 if(['://','www.','?','@'].some(s=>v.includes(s)))return 'Без ссылок и адресов почты — напишите словами, например «письмо поставщика от 10.10»';return '';}
const raw=(k:Key,v?:Value)=>!v?'':k.type==='boolean'?(v.value?'yes':'no'):String(v.value);
/** Handling notes by product: lead time, pack and pallet sizes, fragile, notes. */
export function Attributes({sku}:{sku?:string}={}){const client=useQueryClient();const [view,setView]=useState(sku?'all':'stale');const [q,setQ]=useState('');const [edit,setEdit]=useState<Item|null>(null);
 const query=useQuery({queryKey:['attributes'],queryFn:()=>api<Data>('/v2/products/attributes')});
 const header=<EntityHeader title="Особенности товара" description="Срок подготовки к отправке, сколько штук в комплекте и на паллете, хрупкость и примечания для склада, дизайнера и продвижения"/>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary,keys=Object.fromEntries(d.keys.map(k=>[k.key,k]));
 const groups:[string,string,(i:Item)=>boolean][]=[['stale','Проверить',i=>i.state==='stale'],['filled','Заполнено',i=>i.state!=='empty'],['empty','Нет данных',i=>i.state==='empty'],['all','Все',()=>true]];
 const current=groups.find(g=>g[0]===view)??groups[3];
 const words=q.toLowerCase().split(/\s+/).filter(Boolean);
 const items=d.items.filter(i=>!sku||i.sku_id===sku).filter(current[2]).filter(i=>words.every(w=>(i.name+' '+i.code+' '+i.category).toLowerCase().includes(w)));
 return <>{header}<SectionTabs/>
  <div className={own.tiles}><article data-warn={s.stale>0}><span>Товар изменился после записи</span><strong>{s.stale}</strong></article><article><span>Заполнено</span><strong>{s.filled}</strong></article><article><span>Нет данных</span><strong>{s.empty}</strong></article></div>
  <div className={own.tools}><div className="fat-chips" role="group" aria-label="Товары">{groups.map(([k,label,f])=><button className="fat-control" key={k} aria-pressed={current[0]===k} onClick={()=>setView(k)}>{label} · {d.items.filter(f).length}</button>)}</div>
   <input type="search" value={q} onChange={e=>setQ(e.target.value)} placeholder="Товар или категория" aria-label="Поиск товара"/></div>
  {sku&&<p className="fat-muted">Показан один товар · <Link className="fat-link" href="/products/attributes">все товары</Link></p>}
  <p className="fat-muted">Каждое поле заполняет своя роль — закупщик, логист, дизайнер или менеджер; руководитель может всё. «Проверить» значит, что карточку товара меняли после записи и значение стоит сверить.</p>
  {items.length?<ul className={list.list}>{items.map(i=>{const [label,tone]=STATE[i.state];const can=d.keys.some(k=>k.may_write);return <li key={i.sku_id} className={list.item}><div className={list.body}>
   <div className={list.head}><Link className="fat-link" href={'/products/'+i.sku_id}><strong>{i.name}</strong></Link><Badge tone={tone}>{label}</Badge></div>
   <small className={list.meta}><span>{i.code}</span><span>{i.category}</span>{i.filled>0&&<span>заполнено {i.filled} из {d.keys.length}</span>}</small>
   {i.filled>0&&<small className={own.counts}>{d.keys.filter(k=>i.values[k.key]).map(k=><span key={k.key}>{k.label}: <b>{shown(k,i.values[k.key].value)}</b>{i.values[k.key].stale?' · сверить':''}</span>)}</small>}
   {i.stale.length>0&&<p className={list.next}>Сверить: {i.stale.map(k=>keys[k]?.label.toLowerCase()).join(', ')}</p>}
  </div><div className={list.actions}>{can&&<Button variant={i.state==='stale'?'primary':'secondary'} onClick={()=>setEdit(i)}>{i.filled?'Изменить':'Заполнить'}</Button>}</div></li>;})}</ul>
   :<EmptyState title={d.items.length?'Здесь пусто':'Товаров нет'} description="В этом фильтре товаров нет."/>}
  <Dialog open={!!edit} onOpenChange={o=>{if(!o)setEdit(null);}} title={'Особенности · '+(edit?.name??'')}>{edit&&<Editor item={edit} data={d} done={()=>{setEdit(null);void client.invalidateQueries({queryKey:['attributes']});}}/>}</Dialog>
 </>;}
function Editor({item,data,done}:{item:Item;data:Data;done:()=>void}){
 const today=new Date().toISOString().slice(0,10);
 const [v,setV]=useState(()=>Object.fromEntries(data.keys.map(k=>[k.key,raw(k,item.values[k.key])])) as Record<string,string>);
 const last=Object.values(item.values)[0];
 const [src,setSrc]=useState({kind:last?.source_kind??'manual',ref:'',on:today});
 const touched=data.keys.filter(k=>k.may_write&&v[k.key]!==raw(k,item.values[k.key])&&!(k.type!=='boolean'&&v[k.key].trim()===''&&!item.values[k.key]));
 const confirm=data.keys.filter(k=>k.may_write&&item.values[k.key]?.stale&&!touched.includes(k));
 const [check,setCheck]=useState<string[]>([]);
 const sending=[...touched,...confirm.filter(k=>check.includes(k.key))];
 const errors=Object.fromEntries(touched.map(k=>[k.key,parse(k,v[k.key]).error??'']));
 const refError=sending.length?reference(src.ref):'';
 const save=useMutation({mutationFn:async()=>{for(const k of sending){const value=touched.includes(k)?parse(k,v[k.key]).value!:item.values[k.key].value;
  await api('/sku-attributes/'+item.sku_id+'/attributes/'+k.key,'PUT',{version:item.values[k.key]?.version??0,sku_version:item.sku_version,value,owner_role:k.owner_role,source_kind:src.kind,source_ref:src.ref.trim(),effective_on:src.on,idempotency_key:crypto.randomUUID()});}},onSuccess:done});
 const bad=Object.values(errors).some(Boolean)||!!refError||!src.on||src.on>today;
 return <form className={own.form} onSubmit={e=>{e.preventDefault();if(!bad&&sending.length)save.mutate();}}>
  {data.keys.map(k=>{const cur=item.values[k.key];const hint=k.may_write?'':'Заполняет: '+(roleNames[k.owner_role]??k.owner_role).toLowerCase();
   return <div key={k.key} className={own.part}>
    {k.type==='boolean'?<label>{k.label}<select value={v[k.key]} disabled={!k.may_write} onChange={e=>setV({...v,[k.key]:e.target.value})}>{!cur&&<option value="">Не указано</option>}<option value="yes">Да, обращаться бережно</option><option value="no">Нет</option></select></label>
     :k.type==='integer'?<label>{k.label}<input inputMode="numeric" value={v[k.key]} disabled={!k.may_write} onChange={e=>setV({...v,[k.key]:e.target.value})}/></label>
     :<label>{k.label}<textarea rows={2} maxLength={500} value={v[k.key]} disabled={!k.may_write} onChange={e=>setV({...v,[k.key]:e.target.value})}/></label>}
    {errors[k.key]&&<p className={own.warn}>{errors[k.key]}</p>}
    {(hint||cur)&&<small className="fat-muted">{[hint,cur&&`${cur.source}: ${cur.source_ref}, с ${new Date(cur.effective_on+'T12:00:00').toLocaleDateString('ru-RU')}`].filter(Boolean).join(' · ')}</small>}
    {confirm.includes(k)&&<label className={own.check}><input type="checkbox" checked={check.includes(k.key)} onChange={e=>setCheck(e.target.checked?[...check,k.key]:check.filter(x=>x!==k.key))}/>Сверено — значение верное</label>}
   </div>;})}
  {data.keys.every(k=>!k.may_write)&&<p className="fat-muted">Изменять эти поля может только их владелец или руководитель.</p>}
  <fieldset className={own.part}><legend>Откуда данные</legend>
   <div className={styles.pair}><label>Источник<select value={src.kind} onChange={e=>setSrc({...src,kind:e.target.value})}>{data.sources.map(x=><option key={x.code} value={x.code}>{x.label}</option>)}</select></label>
    <label>Действует с<input type="date" max={today} value={src.on} onChange={e=>setSrc({...src,on:e.target.value})}/></label></div>
   <label>Документ или основание<input value={src.ref} maxLength={200} onChange={e=>setSrc({...src,ref:e.target.value})} placeholder="Например: письмо поставщика от 10.10"/></label>
   {refError&&src.ref&&<p className={own.warn}>{refError}</p>}</fieldset>
  {save.error&&<ErrorState error={save.error}/>}
  <Button type="submit" disabled={save.isPending||bad||!sending.length}>{sending.length?`Сохранить${sending.length>1?' · полей: '+sending.length:''}`:'Нет изменений'}</Button></form>;}
