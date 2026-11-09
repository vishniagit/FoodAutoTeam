'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from '../workspace/AppShell';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {moneyFields,countFields,type Assessment,type AssessmentInputs,type AssessmentResult,type AssessmentSnapshot,type Candidate} from './types';
import styles from './Research.module.css';

const money=(v:string|number|null|undefined)=>v==null?'Неизвестно':Number(v).toLocaleString('ru-RU',{maximumFractionDigits:2});
export function AssessmentSummary({value}:{value:AssessmentResult}){
 return <section className={styles.panel} aria-label="Результат экономики кандидата"><p className={styles.muted}>{value.state==='preliminary'?'Предварительный расчёт':'Плановый сценарий'} · {value.unit} · ₽. Вклад показан до общих расходов компании.</p><dl className={styles.economicMetrics}>
  {[['Вклад с единицы',value.contribution],['Маржа, %',value.margin_pct],['Вложения в первую партию',value.investment],['Вклад за месяц',value.monthly_contribution],['Безубыточная цена',value.break_even_price],['Покрытие затрат запуска, ед.',value.break_even_units],['Условная окупаемость, мес.',value.payback_months],['Распродажа партии, мес.',value.sell_through_months]].map(([label,v])=><div key={String(label)}><dt>{label}</dt><dd>{money(v)}</dd></div>)}
 </dl>{value.missing.length>0&&<p role="status">Нужно уточнить: {value.missing.map(x=>x.label).join(', ')}.</p>}{value.warnings.length>0&&<ul>{value.warnings.map(w=><li key={w}>{w}</li>)}</ul>}
 <details><summary>Как рассчитано</summary><p className={styles.muted}>Вклад = цена − себестоимость − комиссия − реклама − логистика − фулфилмент − возвраты − налоги − прочие прямые расходы. Вложения = закупка партии + подготовка + доставка партии + дополнительный оборотный капитал. Условная окупаемость = вложения / плановый месячный вклад; это не прогноз движения денег. Покрытие затрат запуска относится к подготовке и доставке партии.</p></details></section>;
}

function initial(candidate:Candidate,basisId?:string|null):AssessmentInputs{
 return candidate.assessment?.snapshot.inputs??{name:'Основной вариант',channel:'wb',unit:'',source_ref:'',demand_evidence:'',source_checked:false,manufacturer_ids:[],analog_basis_id:basisId??null,
  price:null,cost:null,fees_pct:null,ads_pct:null,logistics:null,fulfillment:null,returns_unit:null,tax_unit:null,other_per_unit:null,setup_cost:null,freight:null,working_capital:null,
  batch_units:null,moq:null,pack_units:null,monthly_units:null,shelf_life_days:null};
}

export function CandidateEconomics({candidate,basisId,done}:{candidate:Candidate;basisId?:string|null;done:()=>void}){
 const user=useSession();
 const [v,setV]=useState(()=>initial(candidate,basisId)),[version,setVersion]=useState(candidate.version),[calculated,setCalculated]=useState<AssessmentSnapshot|null>(null),[offset,setOffset]=useState(0);
 const [supplierQuery,setSupplierQuery]=useState(''),[supplierSearch,setSupplierSearch]=useState<string|null>(null),[saved,setSaved]=useState(false);
 const requestKey=useRef(crypto.randomUUID());
 const history=useQuery({queryKey:['discovery-assessment-history',sessionScope(user),candidate.id,offset],queryFn:()=>api<{items:Assessment[];version:number;has_more:boolean}>(`/v2/discovery/candidates/${candidate.id}/assessments?offset=${offset}`)});
 const manufacturers=useQuery({queryKey:['discovery-manufacturers',sessionScope(user),supplierSearch],queryFn:()=>api<{items:{id:string;name:string;source_url:string}[];has_more:boolean}>('/v2/discovery/manufacturer-options?q='+encodeURIComponent(supplierSearch??'')),enabled:supplierSearch!==null});
 const update=<K extends keyof AssessmentInputs>(key:K,value:AssessmentInputs[K])=>{setV(prev=>({...prev,[key]:value}));setCalculated(null);setSaved(false)};
 const preview=useMutation({mutationFn:()=>api<AssessmentSnapshot>(`/v2/discovery/candidates/${candidate.id}/assessment-preview`,'POST',{inputs:v}),onSuccess:setCalculated});
 const save=useMutation({mutationFn:()=>api<Assessment&{version:number}>(`/v2/discovery/candidates/${candidate.id}/assessments`,'POST',{inputs:v,version,preview_hash:calculated!.preview_hash,request_key:requestKey.current}),onSuccess:r=>{setVersion(r.version);requestKey.current=crypto.randomUUID();setSaved(true);void history.refetch();done()}});
 const busy=preview.isPending||save.isPending;
 return <GuardedForm draft={v} clean={saved} busy={busy} error={preview.error??save.error} reviewHref="/products/discovery" className={styles.form} onSubmit={()=>preview.mutateAsync()}>
  <p>{candidate.name}. Цена, себестоимость и прямые расходы — в рублях за одну указанную единицу; подготовка, доставка партии и оборотный капитал — за всю партию. Пустое поле означает неизвестное значение; отсутствие расхода укажите явным нулём с основанием. Налоги добавляйте отдельно, если они не включены в себестоимость.</p>
  {candidate.assessment?.has_new_data&&<p className={styles.notice}>Есть новые данные. Расчёт сохранён без изменений; нажмите «Рассчитать», затем сохраните новую ревизию.</p>}
  <fieldset disabled={busy}><div className={styles.pair}><label>Название варианта<input value={v.name} maxLength={100} required minLength={3} onChange={e=>update('name',e.target.value)}/></label><Select label="Канал" value={v.channel} onChange={e=>update('channel',e.target.value as AssessmentInputs['channel'])}><option value="wb">WB</option><option value="ozon">Ozon</option><option value="ym">Яндекс Маркет</option><option value="b2b">B2B</option></Select></div>
  <label>Единица расчёта<input value={v.unit} required minLength={3} maxLength={100} placeholder="Например: упаковка 250 г или набор 3 × 100 г" onChange={e=>update('unit',e.target.value)}/></label>
  <div className={styles.pair}>{moneyFields.map(([field,label])=><label key={field}>{label}{field.endsWith('_pct')?'':', ₽'}<input type="number" step="0.000001" min={field==='price'?'0.000001':0} max={field.endsWith('_pct')?100:1000000000} value={v[field]??''} onChange={e=>update(field,e.target.value||null)}/></label>)}</div>
  <div className={styles.pair}>{countFields.map(([field,label])=><label key={field}>{label}<input type="number" step={1} min={field==='monthly_units'?0:1} max={field==='shelf_life_days'?10000:10000000} value={v[field]??''} onChange={e=>update(field,e.target.value===''?null:Number(e.target.value))}/></label>)}</div>
  <label>Основания цены, расходов и налогов<textarea rows={3} value={v.source_ref} required minLength={3} maxLength={1000} placeholder="КП, расчёт логистики и рекламы, подтверждённые налоговые основания. Укажите предположения отдельно." onChange={e=>update('source_ref',e.target.value)}/></label>
  <label>Основание плана продаж<textarea rows={2} value={v.demand_evidence} maxLength={2000} onChange={e=>update('demand_evidence',e.target.value)} placeholder="Аналог, период, отличие новинки и обоснование выбранного количества"/></label>
  {v.analog_basis_id&&<p className={styles.muted}>Сохранён бриф по аналогам. Его продажи не подставляются в план автоматически.</p>}
  <label className={styles.check}><input type="checkbox" checked={v.source_checked} onChange={e=>update('source_checked',e.target.checked)}/>Источники и условия проверены сотрудником</label>
  <details><summary>Варианты производителей · выбрано {v.manufacturer_ids.length} из 5</summary><div className={styles.form}><label>Поиск среди найденных производителей<input value={supplierQuery} maxLength={120} onChange={e=>setSupplierQuery(e.target.value)}/></label><Button type="button" variant="secondary" onClick={()=>setSupplierSearch(supplierQuery)}>Показать производителей</Button>
   {manufacturers.isFetching&&<Skeleton/>}{manufacturers.error&&<ErrorState error={manufacturers.error}/>} {manufacturers.data?.items.map(m=><label className={styles.check} key={m.id}><input type="checkbox" checked={v.manufacturer_ids.includes(m.id)} disabled={!v.manufacturer_ids.includes(m.id)&&v.manufacturer_ids.length>=5} onChange={e=>update('manufacturer_ids',e.target.checked?[...v.manufacturer_ids,m.id]:v.manufacturer_ids.filter(id=>id!==m.id))}/>{m.name} <a href={m.source_url} target="_blank" rel="noopener noreferrer">Источник</a></label>)}
   {v.manufacturer_ids.length>0&&<Button type="button" variant="ghost" onClick={()=>update('manufacturer_ids',[])}>Очистить выбор производителей</Button>}{manufacturers.data?.has_more&&<p>Уточните поиск, чтобы увидеть остальных производителей.</p>}
  </div></details></fieldset>
  {preview.error&&<ErrorState error={preview.error}/>} {save.error&&<ErrorState error={save.error}/>} {save.error&&<Button type="button" variant="secondary" onClick={async()=>{const fresh=await history.refetch();if(fresh.data){setVersion(fresh.data.version);requestKey.current=crypto.randomUUID();setCalculated(null)}}}>Обновить версию, сохранив введённое</Button>}
  <div className={styles.actions}><Button type="submit" disabled={busy}>{preview.isPending?'Считаем…':'Рассчитать'}</Button><Button type="button" variant="secondary" disabled={busy||!calculated||saved} onClick={()=>save.mutate()}>{save.isPending?'Сохраняем…':'Сохранить ревизию'}</Button>{saved&&<span role="status">Ревизия сохранена</span>}</div>
  {calculated&&<AssessmentSummary value={calculated.result}/>}
  <details><summary>История расчётов</summary>{history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error}/>:<><ul className={styles.history}>{history.data?.items.map(r=><li key={r.id}><details><summary>Ревизия {r.revision} · {r.snapshot.inputs.name} · {new Date(r.created_at).toLocaleString('ru-RU')}{r.has_new_data?' · Есть новые данные':''}</summary><p>{r.snapshot.inputs.source_ref}</p><AssessmentSummary value={r.snapshot.result}/><Button type="button" variant="secondary" disabled={busy} onClick={()=>{setV(r.snapshot.inputs);setCalculated(null);setSaved(false)}}>Взять за основу</Button></details></li>)}</ul><div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-20))}>Ранее</Button><Button type="button" variant="ghost" disabled={!history.data?.has_more} onClick={()=>setOffset(n=>n+20)}>Ещё ревизии</Button></div></>}</details>
 </GuardedForm>;
}

export function CandidateIdea({candidate,done}:{candidate:Candidate;done:()=>void}){
 const [title,setTitle]=useState(candidate.name),[concept,setConcept]=useState(candidate.summary),[created,setCreated]=useState<string|null>(null);
 const save=useMutation({mutationFn:()=>api<{idea_id:string}>(`/v2/discovery/candidates/${candidate.id}/idea`,'POST',{version:candidate.version,assessment_id:candidate.assessment!.id,title,concept}),onSuccess:r=>{setCreated(r.idea_id);done()}});
 if(created)return <p role="status">Идея создана. <Link href={'/products/ideas?idea='+encodeURIComponent(created)}>Открыть идею</Link></p>;
 return <GuardedForm draft={{title,concept}} busy={save.isPending} error={save.error} reviewHref="/products/discovery" className={styles.form} onSubmit={()=>save.mutateAsync()}><p>Сохранятся исследование, источники и выбранный расчёт. Идея станет черновиком для решения комитета.</p><label>Название идеи<input value={title} required minLength={3} maxLength={200} disabled={save.isPending} onChange={e=>setTitle(e.target.value)}/></label><label>Концепция<textarea value={concept} required minLength={3} maxLength={4000} disabled={save.isPending} onChange={e=>setConcept(e.target.value)}/></label>{candidate.assessment&&<AssessmentSummary value={candidate.assessment.snapshot.result}/>} {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Создать черновик идеи</Button></GuardedForm>;
}
