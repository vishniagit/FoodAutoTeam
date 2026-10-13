'use client';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge} from '../../ui';
import type {Product} from './types';
type Kinds={total:number;kinds:{key:string;label:string;tone:string;count:number}[]};
// Registry views by open problem: products that rule tasks are about right now.
export function ProblemChips({status,problem,onChange}:{status:string;problem:string;onChange:(value:string)=>void}){
 const query=useQuery({queryKey:['products-attention',status],queryFn:()=>api<Kinds>('/v2/products/attention?status='+status)});
 if(!query.data?.total&&!problem)return null;
 const d=query.data??{total:0,kinds:[]};
 return <div className="fat-chips" role="group" aria-label="Проблемы товаров">
  <button aria-pressed={!problem} onClick={()=>onChange('')}>Все товары</button>
  <button aria-pressed={problem==='any'} onClick={()=>onChange('any')}>Требуют внимания · {d.total}</button>
  {d.kinds.map(k=><button key={k.key} aria-pressed={problem===k.key} onClick={()=>onChange(k.key)}>{k.label} · {k.count}</button>)}
 </div>;}
export function ProblemBadges({product}:{product:Product}){
 if(!product.attention?.length)return null;
 return <span style={{display:'flex',flexWrap:'wrap',gap:4}}>{product.attention.map(a=><span key={a.key}><Badge tone={a.tone}>{a.label}{a.count>1?' · '+a.count:''}</Badge></span>)}</span>;}
