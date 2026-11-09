'use client';
import {useMemo,useState} from 'react';
import Link from 'next/link';
import {usePathname,useSearchParams,useRouter} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {allowed,routes} from '../../lib/nav';
import {money,number} from '../../lib/format';
import {textMatches} from '../../lib/textSearch';
import {Badge,Button,EmptyState,EntityHeader,ErrorState,Skeleton,Tabs} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import {UnitAnalytics} from './UnitAnalytics';
import {ExpenseBasis,useExpenseBasis} from './ExpenseBasis';
import {ExpensePlanEditor} from './ExpensePlanEditor';
import {expenseModeHref,expenseRowKey,type UnitExpenseReport,type UnitExpenseRow} from './expensePlans';
import s from './ExpensePlans.module.css';
import {ProductEconomics} from './ProductEconomics';

const names:Record<string,string>={wb:'WB',ozon:'Ozon',ym:'Яндекс Маркет'};
const percent=(v:number|null|undefined)=>v==null?'—':number(v)+' %';
export function UnitEconomics(){
 const params=useSearchParams();
 return params.get('view')==='report'||params.has('expenses')||params.has('from')&&params.has('to')?<HistoricalUnitEconomics/>:<ProductEconomics/>;
}
function HistoricalUnitEconomics(){
 const user=useSession(),path=usePathname(),params=useSearchParams(),router=useRouter(),period=usePeriod(),basis=useExpenseBasis();
 const provider=params.get('provider')??'all',[search,setSearch]=useState(''),[selected,setSelected]=useState<UnitExpenseRow|null>(null);
 const canRead=user.permissions.includes('finance.read');
 const query=useQuery({queryKey:['unit-economics',period,provider,basis.mode],enabled:canRead,queryFn:()=>api<UnitExpenseReport>('/v2/finance/unit-economics?provider='+encodeURIComponent(provider)+'&mode='+basis.mode+period)});
 const data=query.data,rows=useMemo(()=>(data?.items??[]).filter(row=>textMatches(search,row.name,row.code)),[data,search]);
 const mobileRows=useMobileRows(rows,[search,provider,basis.mode,period].join('|'));
 const tabs=routes.filter(r=>(r.href==='/finance'||r.href.startsWith('/finance/'))&&allowed(r,user.permissions)).map(r=>r.href==='/finance'?{...r,label:'Прибыль'}:r);
 const setProvider=(value:string)=>{const next=new URLSearchParams(params.toString());next.set('provider',value);router.push(path+'?'+next,{scroll:false})};
 const columns:ColumnDef<UnitExpenseRow>[]=[
  {id:'name',header:'Товар',accessorFn:r=>r.name,cell:({row:{original:r}})=><div className={s.product}>{r.id?<Link className="fat-link" href={'/products/'+r.id}>{r.name}</Link>:<strong>{r.name}</strong>}<small>{r.code} · {names[r.provider]}{r.scenario_state==='plan'?' · план':''}</small>{r.scenario_reason&&<small>{r.scenario_reason}</small>}<Button type="button" variant="secondary" size="small" onClick={()=>setSelected(r)}>Расходы и план</Button></div>},
  {id:'units',header:'Ед. нетто',accessorFn:r=>r.units,meta:{numeric:true},cell:({row:{original:r}})=>number(r.units)},
  {id:'price',header:'Цена, ₽/ед.',accessorFn:r=>r.seller_price==null?undefined:Number(r.seller_price),sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=>money(r.seller_price)},
  {id:'commission',header:'Комиссия',accessorFn:r=>{const v=r.expense_details.find(d=>d.key==='commission')?.share;return v==null?undefined:Number(v)},sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=>{const d=r.expense_details.find(d=>d.key==='commission');return <>{percent(d?.share==null?null:Number(d.share))}{d?.planned&&<small>план</small>}</>}},
  {id:'payout',header:'После МП, ₽/ед.',accessorFn:r=>r.payout==null?undefined:Number(r.payout),sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=>money(r.payout)},
  {id:'cost',header:'Себест., ₽/ед.',accessorFn:r=>r.cost==null?undefined:Number(r.cost),sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=>r.cost==null?<Link href="/finance/calculations/costs" className="fat-link">Уточнить</Link>:money(r.cost)},
  {id:'profit',header:'Прибыль, ₽/ед.',accessorFn:r=>r.profit==null?undefined:Number(r.profit),sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=><strong className={r.profit!=null&&Number(r.profit)<0?'fat-negative':undefined}>{money(r.profit)}</strong>},
  {id:'margin',header:'Маржа',accessorFn:r=>r.margin??undefined,sortUndefined:'last',meta:{numeric:true},cell:({row:{original:r}})=>r.margin==null?'—':<Badge tone={r.margin<10?'warning':'success'}>{percent(r.margin)}</Badge>},
 ];
 const header=<><EntityHeader title="Юнит-экономика" description="Прибыль единицы по финансовым отчётам и при плановых расходах" action={<PeriodPicker/>}/><Tabs items={tabs} active={path}/></>;
 if(!canRead)return <EmptyState title="Нет доступа к юнит-экономике" description="Для финансовых расчётов нужен доступ к финансам."/>;
 return <div className={s.workspace}>{header}<ExpenseBasis mode={basis.mode} onChange={basis.change} scenario={data?.scenario}/>
  {query.isPending?<Skeleton/>:query.error||!data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
   <div className={s.toolbar}><p>{data.since} — {data.until} · финансовые отчёты</p><Link className="fat-button fat-button-secondary" href={expenseModeHref('/finance/structure',basis.mode,data)}>Структура расходов</Link></div>
   <p className={s.note}>{data.note} Средние на единицу каталога, с учётом возвратов. Комиссия показана без эквайринга. Проценты по отчётам могут отличаться от базового тарифа площадки.</p>
   {!!data.quality.length&&<details className={s.panel}><summary>Полнота расчёта · {data.quality.length}</summary><ul>{data.quality.map(q=><li key={q.key}>{q.title}</li>)}</ul></details>}
   <UnitAnalytics items={rows.map(r=>({...r,id:r.id??expenseRowKey(r)}))}/>
   <section className={s.panel} aria-label="Юнит-экономика по товарам"><div className={s.toolbar}><SearchInput label="Поиск товара" value={search} onValueChange={setSearch} placeholder="Название или SKU"/><div className={s.switch} role="group" aria-label="Площадка юнит-экономики">{['all','wb','ozon','ym'].map(p=><Button key={p} type="button" variant="secondary" aria-pressed={provider===p} onClick={()=>setProvider(p)}>{names[p]??'Все'}</Button>)}</div></div>
    {rows.length?mobileRows.mobile?<><MobileRecordList>{mobileRows.rows.map(r=><MobileRecordCard key={expenseRowKey(r)} title={r.id?<Link className="fat-link" href={'/products/'+r.id}>{r.name}</Link>:r.name} identity={<>{r.code} · {names[r.provider]}{r.scenario_state==='plan'?' · план':''}</>} metrics={[{label:'Цена, ₽/ед.',value:money(r.seller_price)},{label:'Комиссия',value:percent(r.expense_details.find(d=>d.key==='commission')?.share==null?null:Number(r.expense_details.find(d=>d.key==='commission')!.share))},{label:'Прибыль, ₽/ед.',value:money(r.profit)},{label:'Маржа',value:percent(r.margin)}]}><p>{number(r.units)} ед. нетто · себестоимость {money(r.cost)}</p><p>После расходов МП: {money(r.payout)} / ед.</p>{r.scenario_reason&&<p>{r.scenario_reason}</p>}<Button type="button" variant="secondary" onClick={()=>setSelected(r)}>Расходы и план</Button></MobileRecordCard>)}</MobileRecordList><MobileListMore remaining={mobileRows.remaining} step={mobileRows.step} onMore={mobileRows.more}/></>:<DataTable data={rows} columns={columns} label="Юнит-экономика по товарам" stickyColumn="name" rowId={expenseRowKey}/>:<EmptyState title="Нет товаров для расчёта" description="Проверьте период, поиск и загрузку финансовых отчётов."/>}
   </section>
   {!!data.shared.length&&<section className={s.panel}><h2>Нераспределённые расходы площадок</h2><p>Эти суммы входят в структуру расходов и не списываются повторно с каждого товара.</p>{data.shared.map((r,i)=><p key={r.provider+':'+i}>{names[r.provider]}: {money(r.amount)}</p>)}</section>}
  </>}
  {selected&&<ExpensePlanEditor key={expenseRowKey(selected)} row={selected} write={!!data?.can_write&&user.permissions.includes('finance.write')} onClose={()=>setSelected(null)}/>}
 </div>;
}
