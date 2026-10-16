'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
import styles from './Fill.module.css';
import {SectionTabs} from '../workspace/SectionTabs';
type Field='ean'|'category'|'brand';
type Item={id:string;code:string;name:string;version:number;ean:string;category:string;brand:string;missing:Field[];suggest:Partial<Record<Field,{value:string;why:string}>>};
type Data={items:Item[];categories:string[];brands:string[]};
type Draft=Partial<Record<Field,string>>;
const LABEL:Record<Field,string>={ean:'Штрихкод EAN-13',category:'Категория',brand:'Бренд'};
const start=(i:Item):Draft=>Object.fromEntries(i.missing.map(f=>[f,i.suggest[f]?.value??'']));
const filled=(d:Draft)=>Object.values(d).some(v=>v?.trim());
/** Products missing a barcode, category or brand: suggestions to check and save. */
export function Fill(){const user=useSession(),client=useQueryClient();const writable=user.permissions.includes('catalog.write');
 const query=useQuery({queryKey:['products-fill'],queryFn:()=>api<Data>('/v2/products/fill')});
 const [drafts,setDrafts]=useState<Record<string,Draft>>({});const [errors,setErrors]=useState<Record<string,string>>({});
 const [busy,setBusy]=useState<string[]>([]);const [result,setResult]=useState('');
 const header=<><EntityHeader title="Заполнить данные товаров" description="Штрихкод, категория и бренд, которых не хватает. Подсказки — из карточки площадки и товара с похожим названием: проверьте и сохраните."/><Link className="fat-button fat-button-secondary" href="/products?problem=data">← Товары с недостающими данными</Link></>;
 if(query.isPending)return <>{header}<SectionTabs/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<SectionTabs/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data;
 if(!d.items.length)return <>{header}<SectionTabs/><EmptyState title="Все данные заполнены" description="У рабочих товаров есть штрихкод, категория и бренд."/></>;
 const draft=(i:Item)=>drafts[i.id]??start(i);
 const save=async(i:Item)=>{setBusy(b=>[...b,i.id]);
  try{await api('/v2/products/'+i.id+'/fill','PATCH',{version:i.version,...draft(i)});setErrors(e=>({...e,[i.id]:''}));return true;}
  catch(error){setErrors(e=>({...e,[i.id]:(error as Error).message}));return false;}
  finally{setBusy(b=>b.filter(x=>x!==i.id));}};
 const done=()=>{void client.invalidateQueries({queryKey:['products-fill']});void client.invalidateQueries({queryKey:['products']});void client.invalidateQueries({queryKey:['products-attention']});void client.invalidateQueries({queryKey:['product']});};
 const one=async(i:Item)=>{if(await save(i)){setResult('');done();}};
 const ready=d.items.filter(i=>filled(draft(i)));
 const all=async()=>{let ok=0;for(const i of ready)if(await save(i))ok++;setResult(`Сохранено товаров: ${ok}${ok<ready.length?`, не удалось: ${ready.length-ok} — причина у товара`:''}`);done();};
 return <>{header}<SectionTabs/>
  <datalist id="fill-categories">{d.categories.map(c=><option key={c} value={c}/>)}</datalist>
  <datalist id="fill-brands">{d.brands.map(b=><option key={b} value={b}/>)}</datalist>
  <div className={styles.bar}><span>Товаров: {d.items.length}</span>{writable&&<Button disabled={!ready.length||busy.length>0} onClick={()=>void all()}>Сохранить заполненное · {ready.length}</Button>}</div>
  <p className="fat-muted">Сколько штук товара в карточке площадки, подтверждают в карточке товара, вкладка «Площадки» — поэтому здесь товаров может быть меньше, чем в «Не хватает данных».</p>
  {result&&<p role="status">{result}</p>}
  {!writable&&<p className="fat-muted">Менять данные товара может менеджер каталога.</p>}
  <ul className={styles.list}>{d.items.map(i=>{const v=draft(i);return <li key={i.id} className={styles.item}>
   <div className={styles.head}><Link className="fat-link" href={'/products/'+i.id}>{i.name}</Link><small>{i.code}{i.category&&' · '+i.category}{i.brand&&' · '+i.brand}</small></div>
   <div className={styles.fields}>{i.missing.map(f=><label key={f}>{LABEL[f]}
     <input value={v[f]??''} disabled={!writable||busy.includes(i.id)} maxLength={f==='ean'?13:f==='category'?100:120} inputMode={f==='ean'?'numeric':undefined}
      list={f==='category'?'fill-categories':f==='brand'?'fill-brands':undefined} placeholder={f==='ean'?'13 цифр с упаковки':'не указан'}
      onChange={e=>setDrafts(s=>({...s,[i.id]:{...v,[f]:e.target.value}}))}/>
     {i.suggest[f]&&<small>{v[f]===i.suggest[f]!.value?'подсказка: ':'было предложено «'+i.suggest[f]!.value+'»: '}{i.suggest[f]!.why}</small>}</label>)}</div>
   {writable&&<div className={styles.save}><Button variant="secondary" disabled={!filled(v)||busy.includes(i.id)} onClick={()=>void one(i)}>Сохранить</Button></div>}
   {errors[i.id]&&<p className={styles.error} role="alert">{errors[i.id]}</p>}
  </li>;})}</ul>
 </>;}
