'use client';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import Link from 'next/link';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useFormGuard} from '../../ui/FormGuard';
import {useNotice} from '../../ui/Toast';
import {useSession} from '../workspace/AppShell';
import styles from './Fill.module.css';
type Field='ean'|'category'|'brand';
type Item={id:string;code:string;name:string;version:number;ean:string;category:string;brand:string;missing:Field[];suggest:Partial<Record<Field,{value:string;why:string}>>};
type Data={items:Item[];categories:string[];brands:string[]};
type Draft=Partial<Record<Field,string>>;
type Edit={item:Item;values:Draft};
const LABEL:Record<Field,string>={ean:'Штрихкод EAN-13',category:'Категория',brand:'Бренд'};
const start=(i:Item):Draft=>Object.fromEntries(i.missing.map(f=>[f,i.suggest[f]?.value??'']));
const filled=(d:Draft)=>Object.values(d).some(v=>v?.trim());
const valid=(d:Draft)=>(!d.ean?.trim()||/^\d{13}$/.test(d.ean.trim()))&&(!d.category?.trim()||d.category.trim().length>=2);
export function Fill(){
 const confirm=useConfirm(),[notice,inline]=useNotice();
 const user=useSession(),client=useQueryClient(),writable=user.permissions.includes('catalog.write');
 const query=useQuery({queryKey:['products-fill'],queryFn:({signal})=>api<Data>('/v2/products/fill','GET',undefined,{signal})});
 const [drafts,setDrafts]=useState<Record<string,Edit>>({}),[errors,setErrors]=useState<Record<string,Error>>({}),[busy,setBusy]=useState<string[]>([]),[bulk,setBulk]=useState(false),[result,setResult]=useState('');
 const alive=useRef(true),requests=useRef(new Map<string,AbortController>()),batch=useRef(false);
 useEffect(()=>{alive.current=true;const pending=requests.current;return()=>{alive.current=false;for(const controller of pending.values())controller.abort();pending.clear()}},[]);
 useFormGuard(drafts,busy.length>0||bulk);
 const heading=(primary?:ReactNode)=><EntityHeader title="Заполнение данных" description="Штрихкод, категория и бренд. Подсказки из карточек и похожих товаров нужно проверить перед сохранением." action={primary} menu={<><Link className="fat-link" href="/products?problem=data">Товары с недостающими данными</Link><Button variant="ghost" disabled={busy.length>0||bulk} onClick={event=>{event.currentTarget.closest('details')?.removeAttribute('open');void query.refetch()}}>Обновить список</Button></>}/>;
 if(query.isPending)return <>{heading()}<Skeleton/></>;
 if(!query.data)return <>{heading()}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,ids=new Set(d.items.map(i=>i.id));
 // A refreshed list must not remove an editor or silently replace its observed version.
 const items=[...d.items.map(i=>drafts[i.id]?.item??i),...Object.values(drafts).filter(e=>!ids.has(e.item.id)).map(e=>e.item)];
 const draft=(i:Item)=>drafts[i.id]?.values??start(i),locked=busy.length>0||bulk,writeLocked=locked||query.isFetching||!!query.error;
 const refresh=()=>Promise.all(['products-fill','products','products-attention','product','product-tab','readiness'].map(key=>client.invalidateQueries({queryKey:[key]})));
 const forget=(id:string)=>setDrafts(old=>{const next={...old};delete next[id];return next});
 async function save(edit:Edit){
  const i=edit.item;if(!alive.current||requests.current.has(i.id))return false;
  const controller=new AbortController();requests.current.set(i.id,controller);setBusy(b=>[...b,i.id]);
  try{await api('/v2/products/'+i.id+'/fill','PATCH',{version:i.version,...edit.values},{signal:controller.signal});if(!alive.current)return false;setErrors(old=>{const next={...old};delete next[i.id];return next});forget(i.id);return true}
  catch(error){if(alive.current)setErrors(old=>({...old,[i.id]:error instanceof Error?error:new Error('Не удалось сохранить данные')}));return false}
  finally{requests.current.delete(i.id);if(alive.current)setBusy(b=>b.filter(id=>id!==i.id))}
 }
 async function one(i:Item){if(batch.current||requests.current.size||!writable)return;const edit={item:i,values:{...draft(i)}};if(!filled(edit.values)||!valid(edit.values))return;if(await save(edit)){setResult('');notice('Данные товара «'+i.name+'» сохранены');await refresh()}}
 const ready=items.filter(i=>filled(draft(i))&&valid(draft(i)));
 async function all(){if(batch.current||requests.current.size||!writable)return;batch.current=true;setBulk(true);const work=ready.map(i=>({item:i,values:{...draft(i)}}));let ok=0,attempted=0;
  try{for(const edit of work){if(!alive.current)break;attempted++;if(await save(edit))ok++}if(alive.current){const text=`Сохранено: ${ok} из ${attempted}`;if(ok<attempted){notice('');setResult(text+'. Ошибки показаны у товаров; их правки сохранены.')}else{setResult('');notice(text)}await refresh()}}
  finally{batch.current=false;if(alive.current)setBulk(false)}
 }
 return <>{heading(writable&&items.length?<Button disabled={!ready.length||writeLocked} onClick={()=>void all()}>Сохранить заполненное · {ready.length}</Button>:undefined)}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <datalist id="fill-categories">{d.categories.map(c=><option key={c} value={c}/>)}</datalist><datalist id="fill-brands">{d.brands.map(b=><option key={b} value={b}/>)}</datalist>
  {items.length?<><p className={styles.count}><span>Товаров: {items.length}{query.isFetching?' · обновляем данные':''}</span><span>Единицы предложения площадки подтверждаются на вкладке «Маркетплейсы» товара</span></p>
  {!writable&&<p className="fat-muted">Менять данные может сотрудник с правом редактирования каталога.</p>}
  <ul className={styles.list}>{items.map(i=>{const v=draft(i),current=d.items.find(row=>row.id===i.id),changed=!!drafts[i.id]&&(!current||current.version!==i.version);return <li key={i.id} className={styles.item}>
   <div className={styles.head}><Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link><small>{i.code} · версия {i.version}</small>{changed&&<small>Данные на сервере изменились. Правки остаются на исходной версии.</small>}</div>
   <div className={styles.fields}>{i.missing.map(f=><div key={f} data-field={f}><HelpField help={{id:f==='ean'?'product.ean':'readiness.verified'}}>{LABEL[f]}<input aria-label={LABEL[f]} value={v[f]??''} disabled={!writable||locked} maxLength={f==='ean'?13:f==='category'?100:120} pattern={f==='ean'?'[0-9]{13}':undefined} inputMode={f==='ean'?'numeric':undefined} list={f==='category'?'fill-categories':f==='brand'?'fill-brands':undefined} placeholder={f==='ean'?'13 цифр с упаковки':'Не указано'} onChange={e=>{const value=e.target.value;setDrafts(old=>({...old,[i.id]:{item:old[i.id]?.item??i,values:{...v,[f]:value}}}))}}/>{i.suggest[f]&&<small className={styles.hint} title={'Источник подсказки: '+i.suggest[f]!.why}>Подсказка: {i.suggest[f]!.why}</small>}{f==='ean'&&v.ean?.trim()&&!/^\d{13}$/.test(v.ean.trim())&&<small>Введите 13 цифр. Контрольная цифра и уникальность проверяются при сохранении.</small>}</HelpField></div>)}</div>
   {writable&&<div className={styles.save}><Button variant="secondary" disabled={!filled(v)||!valid(v)||writeLocked} onClick={()=>void one(i)}>Сохранить</Button>{drafts[i.id]&&<Button variant="ghost" disabled={locked} onClick={async()=>{if(await confirm({title:'Отменить правки товара «'+i.name+'»?',confirmLabel:'Отменить правки',cancelLabel:'Оставить',danger:true}))forget(i.id)}}>Отменить правки</Button>}</div>}
   {errors[i.id]&&<div className={styles.error} role="alert"><p>{errors[i.id].message}</p>{(errors[i.id] as {status?:number}).status===409&&<Link className="fat-link" href={'/products/'+i.id+'/data'} target="_blank">Просмотреть актуальные данные</Link>}</div>}
  </li>})}</ul></>:<EmptyState title="Все данные заполнены" description="У рабочих товаров есть штрихкод, категория и бренд." href="/products" label="Открыть каталог"/>}
  {result&&<p role="status">{result}</p>}{inline}
 </>;
}

import {HelpField} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
