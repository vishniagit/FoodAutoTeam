'use client';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Skeleton,Select,DateInput} from '../../ui';
import {PageHeader} from '../../ui/PageHeader';
import {useWorkspaceNavigation} from '../../ui/WorkspaceNavigationContext';
import {useSession} from '../workspace/AppShell';
import {CalculationSources} from './CalculationSources';
import {CalculationCosts} from './CalculationCosts';
import {CalculationBulkCosts} from './CalculationBulkCosts';
import {CalculationUnitCosts} from './CalculationUnitCosts';
import {CalculationScenario} from './CalculationScenario';
import {CalculationBudget} from './CalculationBudget';
import {CalculationAssortment} from './CalculationAssortment';
import {calculationRoot,currentDay,currency,type CalculationOverview} from './calculations';
import s from './CalculationCenter.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

export type CalculationTab='overview'|'sources'|'costs'|'economics'|'procurement'|'launch'|'budget';
const titles:Record<CalculationTab,string>={overview:'Расчётный центр',sources:'Документы и сверка',costs:'Расчёт себестоимости',economics:'Экономика товара',procurement:'Расчёт закупки',launch:'Экономика новинки',budget:'Бюджет и ДДС'};
const paths:Record<CalculationTab,string>={overview:'/finance/calculations',sources:'/finance/calculations/sources',costs:'/finance/calculations/costs',economics:'/finance/calculations/economics',procurement:'/finance/calculations/procurement',launch:'/finance/calculations/launch',budget:'/finance/calculations/budget'};
export function CalculationCenter({tab='overview'}:{tab?:CalculationTab}){
 const params=useSearchParams(),router=useRouter(),session=useSession(),shell=useWorkspaceNavigation();
 const sku=params.get('sku')??'',asOf=params.get('as_of')??currentDay();
 const query=useQuery({queryKey:['calculation-overview',asOf],queryFn:()=>api<CalculationOverview>(calculationRoot+'?as_of='+asOf)});
 const [search,setSearch]=useState(''),[missingOnly,setMissingOnly]=useState(true),[visible,setVisible]=useState(15);
 function context(key:string,value:string){const next=new URLSearchParams(params.toString());if(value)next.set(key,value);else next.delete(key);if(key==='sku')next.delete('source_row');router.replace(paths[tab]+'?'+next.toString())}
 const product=query.data?.items.find(p=>p.id===sku),write=session.permissions.includes('finance.write');
 const planOnly=query.data?.items.filter(p=>p.cost===null&&p.planned_cost!==null).length??0;
 const filtered=query.data?.items.filter(p=>(!missingOnly||p.cost===null)&&(p.name+' '+p.code).toLowerCase().includes(search.toLowerCase()))??[];
 const scope=params.toString()?'?'+params.toString():'';
 return <div className={s.workspace}><PageHeader title={titles[tab]} subtitle="Источники → стоимость → прибыль → запас и бюджет"/>
  {!shell&&<nav className={s.links} aria-label="Блоки расчётного центра">{(Object.keys(paths) as CalculationTab[]).map(key=><Link key={key} href={paths[key]+scope} aria-current={tab===key?'page':undefined}>{titles[key]}</Link>)}</nav>}
  {query.isPending?<Skeleton/>:!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
   <div className={s.toolbar}><Select label="Товар" value={sku} onChange={e=>context('sku',e.target.value)}><option value="">Выберите товар</option>{query.data.items.map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</Select><DateInput label="Дата расчёта" type="date" value={asOf} required onChange={e=>{if(e.target.value)context('as_of',e.target.value)}}/></div>
   {product&&<div className={s.notice}><strong>{product.name}</strong> · {product.code} · подтверждённая стоимость: {currency(product.cost)}{product.unit?' / '+product.unit:''}</div>}
   {tab==='overview'?<>
    <div className={s.grid}><div className={s.metric} data-help-anchor><span>Активных товаров<ContextHelp help={{id:'finance-calculation-center.fact-15f9bbbd',context:{value:query.data.total,unit:'number'}}}/></span><strong>{query.data.total}</strong></div><div className={s.metric} data-help-anchor><span>Стоимость подтверждена на дату<ContextHelp help={{id:'finance-calculation-center.fact-77d11ff5'}}/></span><strong>{query.data.total-query.data.missing}</strong></div><div className={s.metric} data-help-anchor><span>Требуют стоимости<ContextHelp help={{id:'finance-calculation-center.fact-418b1f4d',context:{value:query.data.missing,unit:'number'}}}/></span><strong className={s.negative}>{query.data.missing}</strong></div></div>
    {query.data.missing>0&&write&&<p className={s.warning}>Без подтверждённой себестоимости прибыль по этим товарам не посчитана. <Link href={paths.costs}>Загрузить файл юнит-экономики</Link></p>}
    {planOnly>0&&<p className={s.warning}>Только плановая стоимость у {planOnly} товаров: план не входит в прибыль. Отберите «Требуют стоимости», откройте товар и сохраните стоимость как «Подтверждена по документу».</p>}
    <section className={s.panel}><div className={s.toolbar}><HelpHeading as="h2" help={{id:'finance-calculation-center.de76534d'}}>Готовность расчётов</HelpHeading><label>Поиск по ассортименту<input value={search} onChange={e=>{setSearch(e.target.value);setVisible(15)}} placeholder="Артикул или название"/></label><Select label="Готовность стоимости" value={missingOnly?'missing':'all'} onChange={e=>{setMissingOnly(e.target.value==='missing');setVisible(15)}}><option value="missing">Требуют стоимости</option><option value="all">Все товары</option></Select></div><p className={s.muted}>Показано {Math.min(visible,filtered.length)} из {filtered.length}</p><div className={s.tableWrap} tabIndex={0} role="region" aria-label="Готовность расчётов по товарам"><table className={s.table} role="table"><thead><tr><th>Товар<ContextHelp help={{id:'finance-calculation-center.638867d5'}}/></th><th>Подтверждённая стоимость<ContextHelp help={{id:'finance-calculation-center.ababd18c'}}/></th><th>Плановая стоимость<ContextHelp help={{id:'finance-calculation-center.25c14133'}}/></th><th>Основание<ContextHelp help={{id:'finance-calculation-center.481d8f73'}}/></th><th>Действие<ContextHelp help={{id:'finance-calculation-center.4fe9c067'}}/></th></tr></thead><tbody>{filtered.slice(0,visible).map(p=><tr key={p.id} data-ui="record-card"><td data-label="Товар">{p.name}<small>{p.code}</small>{!p.cost&&<small className={s.mobileStatus}>Требует стоимости{!p.source_ref?' · Нужен источник':''}</small>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-center.638867d5'}}/></span></td><td className={!p.cost?s.emptyCell:undefined} data-label="Подтверждённая стоимость">{currency(p.cost)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-center.ababd18c'}}/></span></td><td className={!p.planned_cost?s.emptyCell:undefined} data-label="Плановая стоимость">{currency(p.planned_cost)}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-center.25c14133'}}/></span></td><td className={!p.source_ref&&!p.unit?s.emptyCell:undefined} data-label="Основание">{p.source_ref??'Нужен источник'}{p.unit&&<small>{p.unit}</small>}<span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-center.481d8f73'}}/></span></td><td data-label="Действие"><Link href={paths.costs+'?sku='+encodeURIComponent(p.id)+'&as_of='+asOf}>Рассчитать</Link><span className="fat-mobile-column-help"><ContextHelp help={{id:'finance-calculation-center.4fe9c067'}}/></span></td></tr>)}</tbody></table></div>{visible<filtered.length&&<Button variant="secondary" onClick={()=>setVisible(value=>value+15)}>Показать ещё 15</Button>}{!filtered.length&&<p className={s.empty}>Товары с такими фильтрами не найдены.</p>}</section>
    <CalculationAssortment asOf={asOf}/>
   </>:tab==='sources'?<CalculationSources products={query.data.items} write={write}/>:tab==='budget'?<CalculationBudget key={asOf} asOf={asOf} write={write}/>:tab==='costs'?<>{!product?<><CalculationUnitCosts write={write}/><CalculationBulkCosts asOf={asOf} write={write}/></>:<><details className={s.panel}><summary>Сравнить и подтвердить стоимость группой</summary><CalculationBulkCosts asOf={asOf} write={write}/></details><CalculationCosts key={sku+':'+asOf+':'+(params.get('source_row')??'')} product={product} asOf={asOf} sourceRow={params.get('source_row')??undefined} write={write}/></>}</>:!product?<div className={s.empty}>Выберите товар, чтобы открыть {titles[tab].toLowerCase()}.</div>:<CalculationScenario key={sku+':'+asOf+':'+tab} kind={tab} product={product} asOf={asOf} write={write} sourceRow={params.get('source_row')??undefined}/>}
  </>}
 </div>;
}
