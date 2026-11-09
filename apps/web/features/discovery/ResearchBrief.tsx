'use client';
import {useRef,useState} from 'react';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from '../workspace/AppShell';
import {Button,ErrorState,Select,Skeleton,DateInput} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import type {Brief} from './types';
import styles from './Research.module.css';

type Basis={basis_id:string;since:string;until:string;proposed_brief:Brief;products:{id:string;code:string;name:string;stock:number}[];sales:{offer_id:string;sku_id:string;provider:string;account:string;article:string;units:string|null;complete:boolean;unit_factor:number|null;finance?:{revenue:string|null;profit:string|null;complete:boolean}}[];reviews_available:boolean;review_topics:{clusters:{id:string;name:string;count:number;negative_count:number}[];truncated_selection:boolean}};
export function ResearchBrief({category,apply}:{category:string;apply:(brief:Brief)=>void}){
 const user=useSession();
 const [selected,setSelected]=useState(category),[ids,setIds]=useState<string[]>([]),[since,setSince]=useState(()=>new Date(Date.now()-28*86400000).toISOString().slice(0,10)),[until,setUntil]=useState(()=>new Date(Date.now()-86400000).toISOString().slice(0,10));
 const [result,setResult]=useState<Basis|null>(null),key=useRef(crypto.randomUUID());
 const options=useQuery({queryKey:['discovery-analog-options',sessionScope(user),selected],queryFn:()=>api<{categories:string[];products:{id:string;code:string;name:string}[];has_more:boolean}>('/v2/discovery/analog-options?category='+encodeURIComponent(selected))});
 const prepare=useMutation({mutationFn:()=>api<Basis>('/v2/discovery/briefs','POST',{category:selected,sku_ids:ids,since,until,request_key:key.current}),onSuccess:r=>{setResult(r);key.current=crypto.randomUUID()}});
 return <GuardedForm draft={{selected,ids,since,until}} clean={!!result} busy={prepare.isPending} error={prepare.error} reviewHref="/products/discovery" className={styles.form} onSubmit={()=>prepare.mutateAsync()}>
  <p>Выберите до 10 действующих товаров. Бриф соберёт загруженные продажи, темы отзывов и доступную по правам экономику. Данные останутся снимком выбранного периода.</p>
  {options.isPending?<Skeleton/>:options.error?<ErrorState error={options.error}/>:<fieldset disabled={prepare.isPending}><Select label="Категория аналогов" value={selected} onChange={e=>{setSelected(e.target.value);setIds([]);setResult(null)}}><option value="">Выберите категорию</option>{options.data?.categories.map(c=><option key={c} value={c}>{c}</option>)}</Select>
  <div className={styles.pair}><DateInput label="Начало периода аналогов" type="date" value={since} required onChange={e=>{setSince(e.target.value);setResult(null)}}/><DateInput label="Конец периода аналогов" type="date" value={until} required onChange={e=>{setUntil(e.target.value);setResult(null)}}/></div>
  <fieldset><legend>Товары-аналоги · выбрано {ids.length} из 10</legend>{options.data?.products.map(p=><label className={styles.check} key={p.id}><input type="checkbox" checked={ids.includes(p.id)} disabled={!ids.includes(p.id)&&ids.length>=10} onChange={e=>{setIds(prev=>e.target.checked?[...prev,p.id]:prev.filter(id=>id!==p.id));setResult(null)}}/>{p.code} · {p.name}</label>)}</fieldset>{options.data?.has_more&&<p>Показаны первые 100 товаров категории.</p>}</fieldset>}
  {prepare.error&&<ErrorState error={prepare.error}/>}<Button type="submit" disabled={prepare.isPending||!selected||!ids.length}>{prepare.isPending?'Собираем…':'Подготовить бриф'}</Button>
  {result&&<section className={styles.panel} aria-label="Бриф по аналогам"><h3>Основания брифа</h3><p>{result.since} — {result.until}. Количество — в единицах каждого предложения; разные комплектации и кабинеты показаны отдельно.</p>
   <ul>{result.products.map(p=><li key={p.id}>{p.code} · {p.name}. Остаток справочника: {p.stock}.</li>)}</ul>
   {result.sales.length?<ul>{result.sales.map(s=><li key={s.offer_id}>{s.article} · {s.provider} · {s.account}: {s.units??'неизвестно'} ед. · {s.complete?'период загружен':'данные неполные'}{s.unit_factor===null?' · кратность не подтверждена':''}{s.finance&&<> · выручка {s.finance.revenue??'неизвестна'} ₽ · вклад по загрузкам {s.finance.profit??'неизвестен'} ₽{!s.finance.complete?' · финансовый расчёт предварительный':''}</>}</li>)}</ul>:<p>Предложения площадок и наблюдения продаж для аналогов не найдены.</p>}
   {!result.reviews_available?<p>Отзывы недоступны по правам.</p>:result.review_topics.clusters.length?<ul>{result.review_topics.clusters.slice(0,10).map(t=><li key={t.id}>{t.name}: {t.count} отзывов, оценок 1–3: {t.negative_count}.</li>)}</ul>:<p>Темы отзывов за период не найдены.</p>}
   <p className={styles.muted}>Отзывы отобраны по дате регистрации в приложении. Темы выделены по словам, контекст проверяет сотрудник.{result.review_topics.truncated_selection?' Показана ограниченная выборка отзывов.':''} Продажи аналога не подтверждают спрос на новинку.</p><p>{result.proposed_brief.query}</p><Button type="button" variant="secondary" onClick={()=>apply({...result.proposed_brief,basis_id:result.basis_id})}>Использовать бриф</Button>
  </section>}
 </GuardedForm>;
}
