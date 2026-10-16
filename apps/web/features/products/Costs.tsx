'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import styles from './Fill.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Row={id:string;code:string;name:string;ean:string|null;version:number;cost:string|null;units:number;revenue:string;price:string|null};
type Data={items:Row[];missing:number;since:string;until:string;can_edit:boolean};
export const amount=(text:string)=>{const v=text.replace(/[\s₽р.]+$/i,'').replace(/\s/g,'').replace(',','.');return /^\d+(\.\d{1,2})?$/.test(v)&&Number(v)>0&&Number(v)<=1e7?v:null;};
/** Paste «code — cost» lines copied from Excel or 1C. */
export function parse(text:string,rows:Pick<Row,'id'|'code'|'ean'>[]){const by=new Map<string,{id:string}>();for(const r of rows){by.set(r.code.toUpperCase(),r);if(r.ean)by.set(r.ean,r);}
 const found:Record<string,string>={},unknown:string[]=[],bad:string[]=[];
 for(const line of text.split('\n').map(l=>l.trim()).filter(Boolean)){const cells=line.split(/\t|;/).map(c=>c.trim()).filter(Boolean);if(cells.length<2){bad.push(line);continue;}
  const row=by.get(cells[0].toUpperCase()),cost=amount(cells[cells.length-1]);
  if(!row){unknown.push(cells[0]);continue;}if(!cost){bad.push(line);continue;}found[row.id]=cost;}
 return {found,unknown,bad};}
export function Costs(){const client=useQueryClient();
 const query=useQuery({queryKey:['products-costs'],queryFn:()=>api<Data>('/v2/products/costs')});
 const [drafts,setDrafts]=useState<Record<string,string>>({});const [paste,setPaste]=useState('');const [all,setAll]=useState(false);
 const [busy,setBusy]=useState(false);const [result,setResult]=useState('');const [error,setError]=useState<Error|null>(null);
 const header=<><EntityHeader title="Себестоимость товаров" description="Без себестоимости нет прибыли по товару. Введите её в списке или вставьте из Excel или 1С: артикул и себестоимость за штуку, по строке."/><Link className="fat-button fat-button-secondary" href="/products?problem=cost">← Товары без себестоимости</Link></>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<SectionTabs/><EmptyState title="Рабочих товаров нет" description="Себестоимость вводят для товаров в работе."/></>;
 const parsed=paste.trim()?parse(paste,d.items):null;
 const changed=d.items.filter(r=>{const v=drafts[r.id]===undefined?null:amount(drafts[r.id]);return v!==null&&(r.cost===null||Number(v)!==Number(r.cost));});
 const invalid=d.items.filter(r=>drafts[r.id]!==undefined&&drafts[r.id].trim()!==''&&amount(drafts[r.id])===null);
 const save=async()=>{setBusy(true);setError(null);
  try{const r=await api<{saved:number;failed:{id:string;message:string}[]}>('/v2/products/costs','POST',{items:changed.map(r=>({id:r.id,version:r.version,cost:amount(drafts[r.id])}))});
   setResult(`Сохранено: ${r.saved}${r.failed.length?`. Не сохранено: ${r.failed.length} — ${r.failed[0].message}`:''}`);
   setDrafts(s=>Object.fromEntries(Object.entries(s).filter(([id])=>r.failed.some(f=>f.id===id))));
   await Promise.all([client.invalidateQueries({queryKey:['products-costs']}),client.invalidateQueries({queryKey:['products']}),client.invalidateQueries({queryKey:['products-attention']}),client.invalidateQueries({queryKey:['finance-overview']})]);}
  catch(e){setError(e as Error);}finally{setBusy(false);}};
 const shown=d.items.filter(r=>all||r.cost===null||drafts[r.id]!==undefined);
 return <>{header}<SectionTabs/>
  {d.can_edit&&<section className="fat-panel" style={{marginTop:16}}><h2>Вставить из таблицы</h2>
   <label>Строки «артикул — себестоимость» (из Excel: два столбца; можно через точку с запятой)<textarea rows={4} value={paste} placeholder={'1201010201\t85,50\n1203010202\t120'} onChange={e=>setPaste(e.target.value)}/></label>
   {parsed&&<p className="fat-muted">Найдено товаров: {Object.keys(parsed.found).length}{parsed.unknown.length>0&&<> · нет в каталоге: {parsed.unknown.slice(0,5).join(', ')}{parsed.unknown.length>5?` и ещё ${parsed.unknown.length-5}`:''}</>}{parsed.bad.length>0&&<> · не разобрано строк: {parsed.bad.length}</>}</p>}
   <Button variant="secondary" disabled={!parsed||!Object.keys(parsed.found).length} onClick={()=>{if(parsed){setDrafts(s=>({...s,...parsed.found}));setPaste('');setResult(`Подставлено в список: ${Object.keys(parsed.found).length}. Проверьте и сохраните.`);}}}>Подставить в список</Button>
  </section>}
  <div className={styles.bar}><div className="fat-chips" role="group" aria-label="Какие товары"><button className="fat-control" aria-pressed={!all} onClick={()=>setAll(false)}>Без себестоимости · {d.missing}</button><button className="fat-control" aria-pressed={all} onClick={()=>setAll(true)}>Все · {d.items.length}</button></div>
   {d.can_edit&&<Button disabled={!changed.length||invalid.length>0||busy} onClick={()=>void save()}>Сохранить изменённые · {changed.length}</Button>}</div>
  {result&&<p role="status">{result}</p>}{error&&<ErrorState error={error}/>}
  {invalid.length>0&&<p className={styles.error} role="alert">Проверьте себестоимость у товаров: {invalid.slice(0,3).map(r=>r.name).join(', ')} — нужна сумма больше нуля, например 85,50.</p>}
  {!d.can_edit&&<p className="fat-muted">Менять себестоимость может финансист или менеджер каталога.</p>}
  {shown.length?<ul className={styles.list}>{shown.map(r=><li key={r.id} className={styles.item}>
   <div className={styles.head}><Link className="fat-link" href={'/products/'+r.id}>{r.name}</Link><small>{r.code} · продано {number(r.units)} шт. за период{Number(r.revenue)>0?' на '+money(r.revenue):''}</small></div>
   <div className={styles.fields}><label>Себестоимость за штуку, ₽<input inputMode="decimal" value={drafts[r.id]??(r.cost===null?'':String(Number(r.cost)).replace('.',','))} disabled={!d.can_edit||busy} placeholder="не указана" onChange={e=>setDrafts(s=>({...s,[r.id]:e.target.value}))}/></label></div>
  </li>)}</ul>:<EmptyState title="Себестоимость указана у всех товаров" description="Прибыль считается по всем товарам."/>}
 </>;}
