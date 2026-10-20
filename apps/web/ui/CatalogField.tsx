'use client';
import {useEffect,useId,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../lib/api';
import {useSession} from '../features/workspace/AppShell';
import {Badge,Button,ErrorState} from './index';
import {SearchInput} from './SearchInput';
import styles from './CatalogField.module.css';

export type CatalogValue={id:string;name:string;code?:string;status?:'active'|'draft'|'archived';version?:number};
type Page={items:CatalogValue[];has_more:boolean;next_cursor:string|null};
type Props={label:string;value:CatalogValue|null;onChange:(value:CatalogValue|null)=>void;onSelect?:(value:CatalogValue)=>void;autoOpen?:boolean;disabled?:boolean;exclude?:string[];onValidityChange?:(valid:boolean)=>void};
/** A bounded catalog field that can live inside another form without nested forms. */
export function CatalogField({label,value,onChange,onSelect,autoOpen=false,disabled=false,exclude=[],onValidityChange}:Props){
 const user=useSession(),id=useId(),canRead=user.permissions.includes('catalog.read');
 const [open,setOpen]=useState(autoOpen&&!disabled),[draft,setDraft]=useState(''),[search,setSearch]=useState(''),[pages,setPages]=useState<(string|null)[]>([null]);
 const cursor=pages.at(-1),params=new URLSearchParams({limit:'10'});if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 const list=useQuery({queryKey:['catalog-field',search,cursor],queryFn:({signal})=>api<Page>('/catalog-page?'+params,'GET',undefined,{signal}),enabled:open&&canRead&&!disabled});
 const selected=useQuery({queryKey:['catalog-option',value?.id],queryFn:({signal})=>api<CatalogValue>('/catalog-options/'+encodeURIComponent(value!.id),'GET',undefined,{signal}),enabled:!!value&&canRead});
 const valid=!value||canRead&&selected.isSuccess&&selected.data.id===value.id&&selected.data.status!=='archived'&&!exclude.includes(value.id);
 useEffect(()=>onValidityChange?.(valid),[valid,onValidityChange]);
 const find=()=>{setSearch(draft.trim());setPages([null]);if(search===draft.trim()&&pages.length===1)void list.refetch()};
 const current=value?(selected.data??value):null;
 return <section className={styles.field} aria-label={label}>
  <span className={styles.label}>{label}</span>
  <div className={styles.chosen}><div>{current?<><strong>{current.name}</strong><small>{current.code??'Артикул проверяется'}{current.status==='archived'?' · В архиве':''}</small></>:<span className="fat-muted">Товар не выбран</span>}</div><div className={styles.actions}>
   {canRead&&<Button id={id+'-toggle'} type="button" size="small" variant="secondary" disabled={disabled} aria-expanded={open} aria-controls={id} onClick={()=>setOpen(v=>!v)}>{open?'Свернуть выбор':value?'Изменить товар':'Выбрать товар'}</Button>}
   {value&&<Button type="button" size="small" variant="ghost" disabled={disabled} onClick={()=>onChange(null)}>Снять выбор</Button>}
  </div></div>
  {!canRead&&<p className={styles.note}>Нет права на чтение каталога. Выбор товара недоступен.</p>}
  {value&&canRead&&selected.isPending&&<p role="status" className={styles.note}>Проверяем выбранный товар…</p>}
  {value&&selected.error&&<ErrorState error={selected.error} retry={()=>void selected.refetch()}/>}
  {value&&selected.data?.status==='archived'&&<p role="alert" className={styles.note}>Товар в архиве. Выберите доступный товар или снимите связь.</p>}
  {value&&exclude.includes(value.id)&&<p role="alert" className={styles.note}>Этот товар уже включён в состав или является самим комплектом.</p>}
  {open&&canRead&&<div id={id} className={styles.browser}>
   <div className={styles.search}><SearchInput label={label+': поиск товара'} placeholder="Название, артикул или бренд" maxLength={120} value={draft} disabled={disabled} onValueChange={setDraft} onClear={()=>{setSearch('');setPages([null])}} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();if(!disabled)find()}}}/><Button type="button" variant="secondary" disabled={disabled} onClick={find}>Найти</Button></div>
   {list.isPending?<p role="status" className={styles.note}>Загружаем товары…</p>:list.error?<ErrorState error={list.error} retry={()=>void list.refetch()}/>:<>
    <ul className={styles.results}>{list.data?.items.map(row=><li key={row.id}><button type="button" disabled={disabled||row.status==='archived'||exclude.includes(row.id)} aria-label={'Выбрать '+row.code+' · '+row.name} onClick={()=>{if(disabled||!user.permissions.includes('catalog.read')||row.status==='archived'||exclude.includes(row.id))return;const opener=document.getElementById(id+'-toggle');onChange(row);onSelect?.(row);setOpen(false);queueMicrotask(()=>{if(opener?.isConnected)opener.focus()})}}><span><strong>{row.name}</strong><small>{row.code}</small></span><Badge tone={row.status==='archived'?'neutral':row.status==='draft'?'warning':'success'}>{row.status==='archived'?'В архиве':row.status==='draft'?'Черновик':'Утверждён'}</Badge></button></li>)}</ul>
    {!list.data?.items.length&&<p className={styles.note}>Товары не найдены. Измените название или артикул.</p>}
    <div className={styles.paging}><Button type="button" size="small" variant="secondary" disabled={disabled||pages.length<2} onClick={()=>setPages(p=>p.slice(0,-1))}>Назад</Button><span className={styles.note}>Страница {pages.length} · до 10 товаров</span><Button type="button" size="small" variant="secondary" disabled={disabled||!list.data?.has_more||!list.data.next_cursor} onClick={()=>setPages(p=>[...p,list.data!.next_cursor])}>Далее</Button></div>
   </>}
   <p className={styles.note}>Поиск выполняется по всему доступному каталогу. Выбор сохраняется при смене страницы поиска.</p>
  </div>}
 </section>;
}
