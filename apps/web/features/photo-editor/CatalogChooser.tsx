'use client';
import {useEffect,useState} from 'react';
import {Search,Package,ChevronRight} from 'lucide-react';
import {api} from '../../lib/api';
import {Button,Dialog} from '../../ui';
import type {CatalogOption} from '../../components/PagedCatalogPicker';
import styles from './SourcePhotoPicker.module.css';
type CatalogPage={items:CatalogOption[];has_more:boolean;next_cursor:string|null};
export function CatalogChooser({onChoose,onClose}:{onChoose:(sku:CatalogOption)=>void;onClose:()=>void}){
 const [query,setQuery]=useState(''),[search,setSearch]=useState(''),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const params=new URLSearchParams({limit:'12'});if(search)params.set('q',search);if(cursor)params.set('cursor',cursor);
 function submit(){setSearch(query.trim());setCursor(null);setPrevious([]);setRevision(value=>value+1);}
 return <Dialog open onOpenChange={open=>{if(!open)onClose();}} title="Выберите товар"><div className={styles.chooser}>
  <form className={styles.search} onSubmit={event=>{event.preventDefault();submit();}}><label><Search size={17}/><input aria-label="Поиск товара" placeholder="Название или артикул" maxLength={120} value={query} onChange={event=>setQuery(event.target.value)}/></label><Button type="submit" size="small">Найти</Button></form>
  <CatalogRows key={params.toString()+revision} path={'/catalog-page?'+params} canBack={previous.length>0} onChoose={onChoose} onRetry={()=>setRevision(value=>value+1)} onBack={()=>{setCursor(previous.at(-1)??null);setPrevious(value=>value.slice(0,-1));}} onNext={next=>{setPrevious(value=>[...value,cursor]);setCursor(next);}}/>
 </div></Dialog>;
}
function CatalogRows({path,canBack,onChoose,onRetry,onBack,onNext}:{path:string;canBack:boolean;onChoose:(sku:CatalogOption)=>void;onRetry:()=>void;onBack:()=>void;onNext:(cursor:string)=>void}){
 const [page,setPage]=useState<CatalogPage|null>(null),[error,setError]=useState('');
 useEffect(()=>{const controller=new AbortController();api<CatalogPage>(path,'GET',undefined,{signal:controller.signal,timeoutMs:15000}).then(value=>{if(!controller.signal.aborted)setPage(value);}).catch(error=>{if(!controller.signal.aborted)setError(error instanceof Error?error.message:'Не удалось загрузить товары.');});return()=>controller.abort();},[path]);
 return <>{error?<div role="alert" className={styles.catalogMessage}>{error}<Button variant="secondary" size="small" onClick={onRetry}>Повторить</Button></div>:!page?<p role="status" className={styles.catalogMessage}>Загружаем товары…</p>:<><div className={styles.catalogRows}>{page.items.map(sku=><button type="button" key={sku.id} aria-label={'Выбрать '+sku.code+' · '+sku.name} onClick={()=>onChoose(sku)}><Package size={20}/><span><strong>{sku.name}</strong><small>{sku.code}</small></span><ChevronRight size={16}/></button>)}{page.items.length===0&&<p className={styles.catalogMessage}>Товары не найдены. Попробуйте другое название или артикул.</p>}</div><div className={styles.catalogFooter}><Button variant="secondary" size="small" disabled={!canBack} onClick={onBack}>Назад</Button><span>До 12 товаров на странице</span><Button variant="secondary" size="small" disabled={!page.has_more||!page.next_cursor} onClick={()=>{if(page.next_cursor)onNext(page.next_cursor);}}>Далее</Button></div></> }</>;
}
