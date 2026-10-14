'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button} from '../../ui';
import {ProductTaskDialog} from './ProductTask';
import type {Product} from './types';
type Kinds={total:number;kinds:{key:string;label:string;tone:string;count:number}[]};
// Registry views by open problem: products that rule tasks are about right now.
export function ProblemChips({status,problem,onChange}:{status:string;problem:string;onChange:(value:string)=>void}){
 const query=useQuery({queryKey:['products-attention',status],queryFn:()=>api<Kinds>('/v2/products/attention?status='+status)});
 if(!query.data?.total&&!problem)return null;
 const d=query.data??{total:0,kinds:[]};
 return <div className="fat-chips" role="group" aria-label="Проблемы товаров" style={{flex:'1 1 320px',minWidth:0}}>
  <button aria-pressed={!problem} onClick={()=>onChange('')}>Все товары</button>
  <button aria-pressed={problem==='any'} onClick={()=>onChange('any')}>Требуют внимания · {d.total}</button>
  {d.kinds.map(k=><button key={k.key} aria-pressed={problem===k.key} onClick={()=>onChange(k.key)}>{k.label} · {k.count}</button>)}
  {problem==='data'&&<Link className="fat-button fat-button-primary" href="/products/fill">Заполнить с подсказками</Link>}
  {problem==='cost'&&<Link className="fat-button fat-button-primary" href="/products/costs">Ввести себестоимость</Link>}
 </div>;}
export function ProblemBadges({product}:{product:Product}){
 // Cost is missing for most products until it is entered: a view of its own, not a badge on every row.
 const shown=(product.attention??[]).filter(a=>a.key!=='cost');if(!shown.length)return null;
 return <span style={{display:'flex',flexWrap:'wrap',gap:4}}>{shown.map(a=><span key={a.key} title={a.detail}><Badge tone={a.tone}>{a.label}{a.count>1&&a.key!=='data'?' · '+a.count:''}</Badge></span>)}</span>;}
// The registry as filtered on screen, all pages, as CSV for Excel.
export function ExportLink({q,status,problem,period}:{q:string;status:string;problem:string;period:string}){
 return <a className="fat-button fat-button-secondary" style={{whiteSpace:'nowrap',marginLeft:'auto',marginBottom:12}} download href={'/api/v2/products/export?status='+status+'&q='+encodeURIComponent(q)+(problem?'&problem='+problem:'')+period}>Выгрузить в CSV</a>;}
// Products ticked in the registry: one task each.
export function PickedBar({ids,clear}:{ids:string[];clear:()=>void}){
 if(!ids.length)return null;
 return <div className="fat-row" style={{position:'sticky',top:8,zIndex:5,padding:'10px 14px',background:'var(--fat-panel)',border:'1px solid var(--fat-primary)',borderRadius:12,marginBottom:12}}>
  <strong style={{marginRight:'auto'}}>Выбрано товаров: {ids.length}</strong><ProductTaskDialog ids={ids} label="Поставить задачу" onDone={clear}/><Button variant="secondary" onClick={clear}>Снять выбор</Button></div>;}
