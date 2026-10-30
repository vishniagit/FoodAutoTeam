'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import {useNotice} from '../../ui/Toast';
import {money,number} from '../../lib/format';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import styles from './Fill.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
type Row={id:string;code:string;name:string;ean:string|null;version:number;cost:string|null;units:number;revenue:string;price:string|null;dated?:boolean;cost_since?:string|null};
type Data={items:Row[];missing:number;since:string;until:string;today?:string;can_edit:boolean};
const day=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU');
/** Which sales an edit here changes: dated costs keep the past, a plain cost is the whole history. */
export const reach=(row:Pick<Row,'dated'|'cost_since'>,today?:string)=>row.dated?`${row.cost_since?'Действует с '+day(row.cost_since)+'. ':''}Новая цена — с ${today?day(today):'сегодняшнего дня'}, прошлые продажи останутся по прежней.`:'Цена применится ко всем продажам, в том числе прошлым.';
export const amount=(text:string)=>{const v=text.replace(/[\s₽р.]+$/i,'').replace(/\s/g,'').replace(',','.');return /^\d+(\.\d{1,2})?$/.test(v)&&Number(v)>0&&Number(v)<=1e7?v:null;};
/** Paste «code — cost» lines copied from Excel or 1C. */
export function parse(text:string,rows:Pick<Row,'id'|'code'|'ean'>[]){const by=new Map<string,{id:string}|null>();const add=(key:string,row:{id:string})=>{by.set(key,by.has(key)&&by.get(key)?.id!==row.id?null:row)};for(const r of rows){add(r.code.toUpperCase(),r);if(r.ean)add(r.ean,r);}
 const found:Record<string,string>={},unknown:string[]=[],bad:string[]=[];
 for(const line of text.split('\n').map(l=>l.trim()).filter(Boolean)){const cells=line.split(/\t|;/).map(c=>c.trim()).filter(Boolean);if(cells.length<2){bad.push(line);continue;}
  const row=by.get(cells[0].toUpperCase()),cost=amount(cells[cells.length-1]);
  if(row===null){bad.push('Неоднозначный артикул: '+cells[0]);continue;}if(!row){unknown.push(cells[0]);continue;}if(!cost){bad.push(line);continue;}found[row.id]=cost;}
 return {found,unknown,bad};}
export function Costs(){const client=useQueryClient(),[notice,inline]=useNotice();
 const query=useQuery({queryKey:['products-costs'],queryFn:()=>api<Data>('/v2/products/costs')});
 const [drafts,setDrafts]=useState<Record<string,string>>({}),[basis,setBasis]=useState<Record<string,Row>>({});const pending=useRef(false),alive=useRef(true);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[]);const [paste,setPaste]=useState('');const [all,setAll]=useState(false);
 const [busy,setBusy]=useState(false);const [result,setResult]=useState('');const [error,setError]=useState<Error|null>(null);
 useFormGuard({drafts,paste},busy);
 const header=<><EntityHeader title="Себестоимость товаров" description="Без себестоимости нет прибыли по товару. Введите её в списке или вставьте из Excel или 1С: артикул и себестоимость за штуку, по строке. У каждого товара указано, к каким продажам применится цена; изменить цену с прошлой даты можно в «Расчёты → Себестоимость»."/><Link className="fat-button fat-button-secondary" href="/finance/calculations/costs">Расчёты → Себестоимость</Link><Link className="fat-button fat-button-secondary" href="/products?problem=cost">← Товары без себестоимости</Link></>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,rows=[...d.items.map(r=>basis[r.id]??r),...Object.values(basis).filter(r=>!d.items.some(current=>current.id===r.id))];
 if(!rows.length)return <>{header}<EmptyState title="Рабочих товаров нет" description="Себестоимость вводят для товаров в работе."/></>;
 const parsed=paste.trim()?parse(paste,rows):null;
 const changed=rows.filter(r=>{const v=drafts[r.id]===undefined?null:amount(drafts[r.id]);return v!==null&&(r.cost===null||Number(v)!==Number(r.cost));});
 const invalid=rows.filter(r=>drafts[r.id]!==undefined&&drafts[r.id].trim()!==''&&amount(drafts[r.id])===null);
 const save=async()=>{if(pending.current||!d.can_edit)return;pending.current=true;setBusy(true);setError(null);
  try{const r=await api<{saved:number;failed:{id:string;message:string}[]}>('/v2/products/costs','POST',{items:changed.map(r=>({id:r.id,version:r.version,cost:amount(drafts[r.id])}))});
   if(!alive.current)return;if(r.failed.length){notice('');setResult(`Сохранено: ${r.saved}. Не сохранено: ${r.failed.length} — ${r.failed[0].message}`)}else{setResult('');notice(`Сохранено: ${r.saved}`)}
   setBasis(s=>Object.fromEntries(Object.entries(s).filter(([id])=>r.failed.some(f=>f.id===id))));
   setDrafts(s=>Object.fromEntries(Object.entries(s).filter(([id])=>r.failed.some(f=>f.id===id))));
   await Promise.all([client.invalidateQueries({queryKey:['products-costs']}),client.invalidateQueries({queryKey:['products']}),client.invalidateQueries({queryKey:['products-attention']}),client.invalidateQueries({queryKey:['finance-overview']})]);}
  catch(e){if(alive.current)setError(e as Error);}finally{pending.current=false;if(alive.current)setBusy(false);}};
 const shown=rows.filter(r=>all||r.cost===null||drafts[r.id]!==undefined);
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.can_edit&&<section className="fat-panel" style={{marginTop:16}} data-help-anchor><HelpHeading as="h2" help={{id:'products-costs.60585ce8'}}>Вставить из таблицы</HelpHeading>
   <label>Строки «артикул — себестоимость» (из Excel: два столбца; можно через точку с запятой)<textarea rows={4} disabled={busy} value={paste} placeholder={'1201010201\t85,50\n1203010202\t120'} onChange={e=>setPaste(e.target.value)}/></label>
   {parsed&&<p className="fat-muted">Найдено товаров: {Object.keys(parsed.found).length}{parsed.unknown.length>0&&<> · нет в каталоге: {parsed.unknown.slice(0,5).join(', ')}{parsed.unknown.length>5?` и ещё ${parsed.unknown.length-5}`:''}</>}{parsed.bad.length>0&&<> · не разобрано строк: {parsed.bad.length}</>}</p>}
   <Button variant="secondary" disabled={busy||!parsed||!Object.keys(parsed.found).length} onClick={()=>{if(parsed&&!pending.current){setBasis(s=>({...s,...Object.fromEntries(rows.filter(r=>parsed.found[r.id]&&!s[r.id]).map(r=>[r.id,r]))}));setDrafts(s=>({...s,...parsed.found}));setPaste('');notice('');setResult(`Подставлено в список: ${Object.keys(parsed.found).length}. Проверьте и сохраните.`);}}}>Подставить в список</Button>
  </section>}
  <div className={styles.bar}><div className="fat-chips" role="group" aria-label="Какие товары"><button className="fat-control" aria-pressed={!all} onClick={()=>setAll(false)}>Без себестоимости · {d.missing}</button><button className="fat-control" aria-pressed={all} onClick={()=>setAll(true)}>Все · {d.items.length}</button></div>
   {d.can_edit&&<Button disabled={!changed.length||invalid.length>0||busy} onClick={()=>void save()}>Сохранить изменённые · {changed.length}</Button>}</div>
  {result&&<p role="status">{result}</p>}{inline}{error&&<ErrorState error={error}/>}
  {invalid.length>0&&<p className={styles.error} role="alert">Проверьте себестоимость у товаров: {invalid.slice(0,3).map(r=>r.name).join(', ')} — нужна сумма больше нуля, например 85,50.</p>}
  {!d.can_edit&&<p className="fat-muted">Менять себестоимость может финансист или менеджер каталога.</p>}
  {shown.length?<ul className={styles.list}>{shown.map(r=><li key={r.id} className={styles.item}>
   <div className={styles.head}><Link className="fat-link" href={'/products/'+r.id}>{r.name}</Link><small>{r.code} · продано {number(r.units)} шт. за период{Number(r.revenue)>0?' на '+money(r.revenue):''}</small></div>
   <div className={styles.fields}><label>Себестоимость за штуку, ₽<input inputMode="decimal" value={drafts[r.id]??(r.cost===null?'':String(Number(r.cost)).replace('.',','))} disabled={!d.can_edit||busy} placeholder="не указана" onChange={e=>{setBasis(s=>s[r.id]?s:{...s,[r.id]:r});setDrafts(s=>({...s,[r.id]:e.target.value}))}}/></label><small className="fat-muted">{reach(r,d.today)}</small></div>
  </li>)}</ul>:<EmptyState title="Себестоимость указана у всех товаров" description="Прибыль считается по всем товарам."/>}
 </>;}
