'use client';
import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {timestamp} from '../../lib/format';
import {Button,ErrorState,Skeleton} from '../../ui';
import styles from './ProductChanges.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
type Change={id:string;at:string;text:string;lines:string[];who:string};
const PAGE=10;
/** What happened to the product and who did it, newest first. */
export function ProductChanges({id}:{id:string}){const [limit,setLimit]=useState(PAGE);
 const query=useQuery({queryKey:['product-changes',id],queryFn:()=>api<{items:Change[];more:boolean}>('/v2/products/'+id+'/changes')});
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const {items,more}=query.data;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-product-changes.e7743438'}}>Журнал изменений</HelpHeading>
  {items.length?<><ul className={styles.list}>{items.slice(0,limit).map(c=><li key={c.id}><strong>{c.text}</strong>
   {c.lines.length>0&&<ul className={styles.lines}>{c.lines.map(l=><li key={l}>{l}</li>)}</ul>}
   <small className={styles.meta}><span>{timestamp(c.at)}</span><span>{c.who}</span></small></li>)}</ul>
   {items.length>limit&&<Button variant="secondary" onClick={()=>setLimit(limit+PAGE*3)}>Показать ещё · {items.length-limit}</Button>}
   {more&&items.length<=limit&&<p className="fat-muted">Показаны последние {items.length} записей.</p>}</>
  :<p className="fat-muted">Пока ничего не менялось. Здесь появятся правки данных, себестоимости, привязка карточек площадок и объединение дублей — с тем, кто это сделал.</p>}
 </section>;}
