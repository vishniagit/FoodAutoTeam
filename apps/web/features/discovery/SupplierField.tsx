'use client';
import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select} from '../../ui';
import type {SupplierOption} from './types';
import styles from './Research.module.css';
type Page={items:SupplierOption[];has_more:boolean;next_cursor:string|null};
export function SupplierField({value,onChange,disabled=false}:{value:string;onChange:(id:string)=>void;disabled?:boolean}){
 const [draft,setDraft]=useState(''),[q,setQ]=useState(''),[pages,setPages]=useState<(string|null)[]>([null]);
 const params=new URLSearchParams({limit:'10'});if(q)params.set('q',q);if(pages.at(-1))params.set('cursor',pages.at(-1)!);
 const list=useQuery({queryKey:['research-supplier-options',q,pages.at(-1)],queryFn:()=>api<Page>('/supplier-options?'+params)});
 const chosen=useQuery({queryKey:['research-supplier-option',value],queryFn:()=>api<SupplierOption>('/supplier-options/'+encodeURIComponent(value)),enabled:!!value});
 return <section aria-label="Выбор производителя" className={styles.form}><label>Поиск производителя<input value={draft} disabled={disabled} maxLength={120} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();setQ(draft.trim());setPages([null])}}}/></label><div className={styles.actions}><Button type="button" variant="secondary" disabled={disabled} onClick={()=>{setQ(draft.trim());setPages([null])}}>Найти в базе</Button>{value&&<Button type="button" variant="ghost" disabled={disabled} onClick={()=>onChange('')}>Снять производителя</Button>}</div>
  {chosen.data&&<p className={styles.notice}>Выбран: {chosen.data.name}</p>}{chosen.error&&<ErrorState error={chosen.error} retry={()=>void chosen.refetch()}/>}
  {list.isPending?<p role="status">Загружаем производителей…</p>:list.error?<ErrorState error={list.error} retry={()=>void list.refetch()}/>:<><Select label="Производители из базы" value={list.data?.items.some(s=>s.id===value)?value:''} disabled={disabled} onChange={e=>{if(e.target.value)onChange(e.target.value)}}><option value="">Выберите из результатов</option>{list.data?.items.map(s=><option key={s.id} value={s.id} disabled={s.status==='blocked'}>{s.name}{s.status==='blocked'?' · заблокирован':''}</option>)}</Select><div className={styles.actions}><Button type="button" size="small" variant="ghost" disabled={disabled||pages.length===1} onClick={()=>setPages(p=>p.slice(0,-1))}>Назад</Button><span className={styles.muted}>Страница {pages.length}</span><Button type="button" size="small" variant="ghost" disabled={disabled||!list.data?.has_more||!list.data.next_cursor} onClick={()=>setPages(p=>[...p,list.data!.next_cursor])}>Далее</Button></div></>}
 </section>;
}
