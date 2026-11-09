'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money} from '../../lib/format';
import {Badge,EmptyState,ErrorState,Skeleton} from '../../ui';
import {ProductPlanTable} from './ProductEconomics';
import {economyRoot,type ProductPnl,type ScenarioRevision} from './productEconomics';
import s from './ProductEconomics.module.css';
type Report=ProductPnl&{actual_status:string;actual_through:string|null;actual_product_contribution:string|null;remaining_product_forecast:string|null;projected_product_contribution:string|null;scenario_name:string;shared_actual:{name:string;fees:string}[]};
export function PnlProductPlan({month}:{month:string}){
 const params=useSearchParams(),[chosen,setChosen]=useState(params.get('revision')??'');
 const list=useQuery({queryKey:['product-scenarios',month],queryFn:()=>api<{items:ScenarioRevision[]}>(economyRoot+'/scenarios?month='+month)});
 const id=chosen||list.data?.items[0]?.id;
 const query=useQuery({queryKey:['product-pnl',month,id],queryFn:()=>api<Report>('/pnl/'+month+'/product-plan?revision_id='+encodeURIComponent(id!)),enabled:!!id});
 const selected=list.data?.items.find(i=>i.id===id);
 return <section className={s.panel}><h2>План по товарам</h2><p>Выручка, себестоимость и расходы из сохранённого товарного сценария. Общие расходы учитываются отдельно, ручные поправки добавляются один раз.</p>
  {list.isPending?<Skeleton label="Загрузка товарных сценариев" retry={()=>void list.refetch()}/>:list.error?<ErrorState error={list.error}/>:!id?<EmptyState title="Товарный сценарий ещё не сохранён" description="Задайте объём продаж и условия для предложений." action={<Link className="fat-button fat-button-primary" href={'/finance/unit?month='+month}>Создать план по товарам</Link>}/>:<>
   <div className={s.toolbar}><label>Сценарий <select aria-label="Сценарий товарного плана" value={id} onChange={e=>setChosen(e.target.value)}>{chosen&&!selected&&<option value={chosen}>Сохранённая ревизия</option>}{list.data?.items.map(r=><option key={r.id} value={r.id}>{r.snapshot.inputs.name} · ревизия {r.snapshot.revision}</option>)}</select></label><Link href={'/finance/unit?month='+month+'&revision='+id}>Открыть товары и условия</Link></div>
   {selected?.has_new_data&&<p className={s.warning}><Badge tone="warning">Есть новые данные</Badge> Сохранённый план показывает прежние источники. <Link href={'/finance/unit?month='+month+'&revision='+id}>Пересчитать</Link></p>}
   {query.isPending?<Skeleton label="Загрузка плана по товарам" retry={()=>void query.refetch()}/>:query.error||!query.data?<ErrorState error={query.error}/>:<><p>{query.data.complete?'Расчёт заполнен':'Предварительный расчёт: есть неизвестные суммы'} · факт: {query.data.actual_status==='closed'?'закрытый срез':'незавершённый отчёт'}</p><ProductPlanTable data={query.data}/><p>Нераспределённые расходы в плане: {money(query.data.unallocated.marketplace)}.</p>
    {query.data.tax_settings_confirmed===false&&<p className={s.warning}><Link href={'/finance/pnl/manual?month='+month+'#pnl-settings'}>Подтвердите налоговые настройки месяца</Link>, затем пересчитайте товарный сценарий.</p>}
    <div className={s.result}><p>Факт по последнюю полностью загруженную дату: {query.data.actual_through??'нет общего полного периода'}.</p><p>Вклад товаров по эту дату: {money(query.data.actual_product_contribution)}.</p><p>Прогноз оставшейся части: {money(query.data.remaining_product_forecast)}.</p><p>Ожидаемый вклад товаров за месяц: {money(query.data.projected_product_contribution)}.</p><small>После расходов площадок и себестоимости, до общих расходов и налогов. Дневное распределение взято из сохранённого сценария.</small></div>
    {!!query.data.shared_actual.length&&<details open><summary>Нераспределённые суммы фактического отчёта</summary>{query.data.shared_actual.map((r,i)=><p key={i}>{r.name}: {money(-Number(r.fees))}</p>)}</details>}
   </>}
  </>}
 </section>;
}
