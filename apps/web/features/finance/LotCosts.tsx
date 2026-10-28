'use client';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import {useSearchParams} from 'next/navigation';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {Calculator,CheckCheck,FilePenLine,Info,PackageSearch} from 'lucide-react';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Select,DateInput,ErrorNote} from '../../ui';
import {MetricTiles} from '../../ui/OverviewTiles';
import {ListToolbar} from '../../ui/ListToolbar';
import {ProductScope} from '../products/ProductScope';
import {useSession} from '../workspace/AppShell';
import {LotSplit,SplitHistory} from './LotSplit';
import s from './FinanceModules.module.css';
import {ContextHelp} from '../../ui/ContextHelp';
type Basis={receipt_id:string;receipt_version:number;lot:string;order_id:string;order_version:number;sku_id:string;sku_code:string;sku_name:string;supplier_name:string;received:number;defective:number;unit_purchase_cost:string;existing_cost_id:string|null;quarantined?:boolean};
type Charge={kind:'freight'|'duty'|'tax'|'certification';amount:string;source_ref:string};
type Cost={id:string;receipt_id:string;effective_on:string;base_cost_source:string;charges:Charge[];note:string;status:'draft'|'finalized';version:number;total_cost:string;unit_cost:string;basis_current:boolean;basis?:Basis;calculation:{purchase_cost:string;additional_cost:string;rounding_residual?:string}};
const KIND:Record<Charge['kind'],string>={freight:'Доставка',duty:'Пошлина',tax:'Налог (НДС на ввоз и др.)',certification:'Сертификация'};
const rub=(x:string|number)=>Number(x).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+' ₽';
const today=()=>new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
/** Preview in kopecks; out-of-range values are left to the server. */
export function unit(received:number,purchase:string,charges:{amount:string}[]){
 const values=[purchase,...charges.map(c=>c.amount||'0')];
 if(!Number.isSafeInteger(received)||received<=0||values.some(v=>!/^\d+(\.\d{1,2})?$/.test(v)))return null;
 const cents=Math.round(Number(purchase)*100)*received+charges.reduce((sum,c)=>sum+Math.round(Number(c.amount||0)*100),0);
 if(!Number.isSafeInteger(cents))return null;
 return {total:cents/100,unit:Math.round(cents/received)/100};
}
export function markup(purchase:string,unitCost:string){const p=Number(purchase);return p>0?Math.round((Number(unitCost)-p)*100/p):null;}
export function LotCosts(){const params=useSearchParams();return <LotCostsWorkspace key={(params.get('sku')??'all')+':'+(params.get('lot')??'')} sku={params.get('sku')??undefined} lot={params.get('lot')??undefined}/>;}
function LotCostsWorkspace({sku,lot}:{sku?:string;lot?:string}){
 const user=useSession(),client=useQueryClient();
 const [view,setView]=useState('all'),[search,setSearch]=useState(''),[ask,setAsk]=useState<{basis:Basis;cost:Cost|null}|null>(null),[split,setSplit]=useState(false),[history,setHistory]=useState<Cost|null>(null),[confirm,setConfirm]=useState<{b:Basis;c:Cost}|null>(null);
 const options=useQuery({queryKey:['lot-cost-options'],queryFn:()=>api<Basis[]>('/lot-costs/options')});
 const costs=useQuery({queryKey:['lot-costs'],queryFn:()=>api<Cost[]>('/lot-costs')});
 const refresh=()=>{for(const key of ['lot-cost-options','lot-costs','lot-allocations','lot-cost-history'])void client.invalidateQueries({queryKey:[key]});};
 const write=user.permissions.includes('finance.write');
 const fix=useMutation({mutationFn:({b,c}:{b:Basis;c:Cost})=>api('/lot-costs/'+c.id+'/finalize','POST',{version:c.version,receipt_version:b.receipt_version,order_version:b.order_version}),onSuccess:()=>{setConfirm(null);refresh();}});
 const bases=(options.data??[]).filter(b=>(!sku||b.sku_id===sku)&&(!lot||b.receipt_id===lot));
 const header=<EntityHeader title="Себестоимость партий" description="Закупка и дополнительные расходы → проверка → фиксация расчёта" action={<div className="fat-row">{write&&bases.length>=2&&<Button variant="secondary" onClick={()=>setSplit(true)}>Разнести общий счёт</Button>}{user.permissions.includes('procurement.read')&&<Link className="fat-button fat-button-secondary" href={sku?'/supply/lots?sku='+encodeURIComponent(sku):'/supply/lots'}>Партии и сроки</Link>}</div>}/>;
 const scope=sku?<ProductScope sku={sku}/>:null;
 if(options.isPending||costs.isPending)return <>{header}{scope}<Skeleton/></>;
 if(!options.data||!costs.data)return <>{header}{scope}<ErrorState error={options.error??costs.error} retry={()=>{void options.refetch();void costs.refetch();}}/></>;
 const by=Object.fromEntries(costs.data.map(c=>[c.receipt_id,c]));
 const rows=bases.map(b=>({b,c:by[b.receipt_id] as Cost|undefined}));
 const groups:[string,string,(r:{c?:Cost})=>boolean][]=[['all','Все',()=>true],['todo','Не рассчитаны',r=>!r.c],['draft','Черновики',r=>r.c?.status==='draft'],['done','Зафиксированы',r=>r.c?.status==='finalized'],['stale','Проверить базу',r=>!!r.c&&!r.c.basis_current]];
 const shown=rows.filter(groups.find(g=>g[0]===view)![2]).filter(({b})=>textMatches(search,b.sku_name,b.sku_code,b.lot,b.supplier_name));
 return <>{header}{scope}{(options.error||costs.error)&&<ErrorState error={options.error??costs.error} retry={()=>{void options.refetch();void costs.refetch()}}/>}<div className={s.workspace}>
  <MetricTiles label="Состояние расчётов партий" items={[
   {label:'Ожидают расчёта',help:{id:'finance-lot-costs.f9247bf7'} as const,value:rows.filter(r=>!r.c).length,icon:PackageSearch,tone:'amber',note:'Принятые партии без себестоимости'},
   {label:'Черновики',help:{id:'finance-lot-costs.6349aef3'} as const,value:rows.filter(r=>r.c?.status==='draft').length,icon:FilePenLine,tone:'blue',note:'Можно дополнить и пересчитать'},
   {label:'Зафиксированы',help:{id:'finance-lot-costs.36d535dc'} as const,value:rows.filter(r=>r.c?.status==='finalized').length,icon:CheckCheck,tone:'mint',note:'Сохранены как неизменяемый расчёт'},
   {label:'Нужна проверка базы',help:{id:'finance-lot-costs.084416b6'} as const,value:rows.filter(r=>r.c&&!r.c.basis_current).length,icon:Calculator,tone:rows.some(r=>r.c&&!r.c.basis_current)?'amber':'slate',note:'Заказ или приёмка менялись после расчёта'},
  ]} help={{id:'finance-lot-costs.block'}}/>
  <ListToolbar label="Поиск себестоимости партии" placeholder="Товар, артикул, партия или поставщик" search={search} onSearch={setSearch} view={view} onView={setView} views={groups.map(([key,title,match])=>[key,title,rows.filter(match).length])} shown={shown.length} total={rows.length} initialView="all" reset={()=>{setSearch('');setView('all')}}/>
  {shown.length?<ul className={s.list}>{shown.map(({b,c})=>{const m=c?markup(c.basis?.unit_purchase_cost??b.unit_purchase_cost,c.unit_cost):null;return <li key={b.receipt_id} className={s.record} data-ui="record-card" data-status={!c?'todo':!c.basis_current?'stale':c.status}>
   <div className={s.recordHead}><div><div className={s.title}><Link className="fat-link" href={'/products/'+b.sku_id+'/economics'}><strong data-ui="record-title">{b.sku_name}</strong></Link><Badge tone={!c?'warning':c.status==='finalized'?'success':'info'}>{!c?'Не рассчитана':c.status==='finalized'?'Зафиксирована':'Черновик'}</Badge>{b.quarantined&&<Badge tone="warning">Карантин</Badge>}{c&&!c.basis_current&&<Badge tone="warning">База изменилась</Badge>}</div><div className={s.meta}><span>{b.sku_code}</span><span>Партия {b.lot}</span><span>{b.supplier_name}</span><span>Принято {b.received} шт.{b.defective>0&&`, брак ${b.defective}`}</span></div></div>
    <div className={s.actions}>{write&&!c&&<Button size="small" onClick={()=>setAsk({basis:b,cost:null})}>Рассчитать</Button>}{write&&c?.status==='draft'&&<><Button size="small" variant="secondary" onClick={()=>setAsk({basis:b,cost:c})}>{c.basis_current?'Изменить':'Обновить расчёт'}</Button><Button size="small" disabled={fix.isPending||!c.basis_current} onClick={()=>{fix.reset();setConfirm({b,c})}}>Зафиксировать</Button></>}{c&&<Button size="small" variant="ghost" onClick={()=>setHistory(c)}>История</Button>}</div>
   </div>
   <dl className={s.numbers}><div><dt>{c?'Полная себестоимость / шт.':'Закупочная цена / шт.'}</dt><dd>{rub(c?.unit_cost??b.unit_purchase_cost)}</dd></div>{c&&<><div><dt>Закупка всей партии<ContextHelp help={{id:'finance-lot-costs.0566082c'}}/></dt><dd>{rub(c.calculation.purchase_cost)}</dd></div><div><dt>Дополнительные расходы<ContextHelp help={{id:'finance-lot-costs.5d0c3ac3'}}/></dt><dd>{rub(c.calculation.additional_cost)}</dd></div><div><dt>Стоимость партии<ContextHelp help={{id:'finance-lot-costs.c970277b'}}/></dt><dd>{rub(c.total_cost)}</dd></div>{m!==null&&<div><dt>К закупочной цене<ContextHelp help={{id:'finance-lot-costs.3aaf35d6'}}/></dt><dd>+{m} %</dd></div>}</>}</dl>
   {!c&&<p className={s.muted}>Укажите документ закупки и расходы на партию — приложение рассчитает стоимость единицы.</p>}
   {c&&!c.basis_current&&<div className={s.notice} data-tone="warning"><Info size={15} aria-hidden="true"/><span>{c.status==='draft'?'Обновите расчёт по текущей приёмке и заказу перед фиксацией.':'Показан зафиксированный расчёт по прежней базе. Новые изменения приёмки в него не входят.'}</span></div>}
   {c&&<details className={s.details}><summary>Состав расчёта · {c.charges.length} доп. расходов</summary><p>Документ закупки: {c.base_cost_source} · дата расчёта {new Date(c.effective_on+'T12:00:00').toLocaleDateString('ru-RU')} · версия {c.version}</p>{c.basis&&<p>База расчёта: {c.basis.received} шт., включая {c.basis.defective} шт. брака, по {rub(c.basis.unit_purchase_cost)}.</p>}<ul className={s.breakdown}>{c.charges.map((x,i)=><li key={i}><span>{KIND[x.kind]}<small>{x.source_ref}</small></span><b>{rub(x.amount)}</b></li>)}</ul>{!c.charges.length&&<p>Дополнительные расходы не внесены.</p>}{c.note&&<p>{c.note}</p>}{c.calculation.rounding_residual&&Number(c.calculation.rounding_residual)!==0&&<p>Разница при умножении округлённой цены на количество: {rub(c.calculation.rounding_residual)}. Итог партии хранится точно.</p>}</details>}
  </li>})}</ul>:<EmptyState title={rows.length?'Партии не найдены':'Принятых партий пока нет'} description={rows.length?'Измените поиск или снимите фильтр статуса.':'Сначала примите заказ поставщика. После приёмки партия появится здесь для расчёта.'} action={rows.length?<Button variant="secondary" onClick={()=>{setView('all');setSearch('')}}>Сбросить фильтры</Button>:user.permissions.includes('procurement.read')?<Link className="fat-button fat-button-secondary" href={sku?'/supply/orders?sku='+encodeURIComponent(sku):'/supply/orders'}>Перейти к приёмке заказов</Link>:undefined}/>}
  <details className={s.panel}><summary>Как считается себестоимость партии</summary><ol><li>Выберите принятую партию и укажите документ закупочной цены.</li><li>Добавьте доставку, пошлины, налоги и сертификацию с документом для каждой суммы. Общий счёт можно распределить на несколько партий.</li><li>Проверьте черновик и зафиксируйте его. История хранит версии и основания изменений.</li></ol><p className={s.muted}>Себестоимость единицы = (закупочная цена × принятое количество + дополнительные расходы) / принятое количество. Брак входит в знаменатель; карантин не исключает партию из расчёта. Фиксация сохраняет расчёт и закрывает редактирование. Проводки в «Расходах», цены каталога и себестоимость продаж автоматически не меняются.</p></details>
  {!sku&&!lot&&<SplitHistory write={write} done={refresh}/>}
 </div>
 <Dialog open={split} onOpenChange={setSplit} title="Общий счёт на несколько партий">{split&&<LotSplit lots={bases} done={refresh}/>}</Dialog>
 <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null)}} title={'Себестоимость партии '+(ask?.basis.lot??'')}>{ask&&<Form {...ask} done={()=>{setAsk(null);refresh()}}/>}</Dialog>
 <Dialog open={!!history} onOpenChange={o=>{if(!o)setHistory(null)}} title="История себестоимости">{history&&<CostHistory cost={history}/>}</Dialog>
 <Dialog open={!!confirm} onOpenChange={o=>{if(!o&&!fix.isPending)setConfirm(null)}} title="Зафиксировать себестоимость">{confirm&&<div className={s.form}><p>{confirm.b.sku_name} · партия {confirm.b.lot}</p><div className={s.summary}><div data-help-anchor><span>Стоимость партии<ContextHelp help={{id:'finance-lot-costs.fact-c970277b',context:{value:confirm.c.total_cost,unit:'money'}}}/></span><strong>{rub(confirm.c.total_cost)}</strong></div><div data-help-anchor><span>Себестоимость / шт.<ContextHelp help={{id:'finance-lot-costs.fact-984f9433',context:{value:confirm.c.unit_cost,unit:'money'}}}/></span><strong>{rub(confirm.c.unit_cost)}</strong></div><div data-help-anchor><span>Принято<ContextHelp help={{id:'finance-lot-costs.fact-32274481',context:{value:confirm.b.received,unit:'number'}}}/></span><strong>{confirm.b.received} шт.</strong></div></div><p className={s.muted}>После фиксации редактирование закрывается. Сервер повторно проверит версии заказа, приёмки и расчёта. Финансовые проводки не создаются.</p>{fix.error&&<ErrorState error={fix.error}/>}<Button disabled={fix.isPending} onClick={()=>fix.mutate(confirm)}>{fix.isPending?'Фиксация…':'Подтвердить фиксацию'}</Button></div>}</Dialog>
 </>;
}
function Form({basis:b,cost:c,done}:{basis:Basis;cost:Cost|null;done:()=>void}){
 const [v,setV]=useState(()=>({source:c?.base_cost_source??'',on:c?.effective_on??today(),note:c?.note??'',charges:c?.charges??[{kind:'freight',amount:'',source_ref:''}] as Charge[]}));
 const [validation,setValidation]=useState('');
 const filled=v.charges.filter(x=>x.amount!==''),calc=unit(b.received,b.unit_purchase_cost,filled);
 const setCharge=(i:number,p:Partial<Charge>)=>setV({...v,charges:v.charges.map((x,j)=>j===i?{...x,...p}:x)});
 const save=useMutation({mutationFn:()=>{const body={receipt_id:b.receipt_id,receipt_version:b.receipt_version,order_version:b.order_version,currency:'RUB',effective_on:v.on,base_cost_source:v.source.trim(),charges:filled.map(x=>({...x,source_ref:x.source_ref.trim()})),note:v.note.trim()};return c?api('/lot-costs/'+c.id,'PUT',{...body,version:c.version}):api('/lot-costs','POST',body)},onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/finance/lot-costs?lot="+b.receipt_id} unsafeCreate={!c} className={s.form} onSubmit={e=>{e.preventDefault();if(v.source.trim().length<3||filled.some(x=>!/^\d{1,16}(\.\d{1,2})?$/.test(x.amount)||x.source_ref.trim().length<3)){setValidation('Проверьте суммы (до двух знаков после запятой) и документы: минимум 3 символа.');return}setValidation('');return save.mutateAsync()}}>
  <p className={s.muted}>{b.sku_name} · {b.supplier_name} · принято {b.received} шт. по {rub(b.unit_purchase_cost)}</p>
  {c&&!c.basis_current&&<div className={s.notice} data-tone="warning">Черновик будет пересчитан по текущей базе: {b.received} шт. × {rub(b.unit_purchase_cost)}. Дополнительные расходы сохранены для проверки.</div>}
  <fieldset disabled={save.isPending}><div className={s.pair}><label>Документ закупочной цены<input value={v.source} onChange={e=>setV({...v,source:e.target.value})} required minLength={3} maxLength={500} placeholder="Счёт поставщика № 118"/></label><DateInput label="Дата расчёта" max={today()} value={v.on} onChange={e=>setV({...v,on:e.target.value})} required/></div>
   <strong>Дополнительные расходы</strong>{v.charges.map((x,i)=><div key={i} className={s.charge}><div className={s.pair}><Select label="Статья" value={x.kind} onChange={e=>setCharge(i,{kind:e.target.value as Charge['kind']})}>{Object.entries(KIND).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select><label>Сумма, ₽<input inputMode="decimal" value={x.amount} onChange={e=>setCharge(i,{amount:e.target.value.replace(',','.')})}/></label></div><label>Документ расхода<input value={x.source_ref} onChange={e=>setCharge(i,{source_ref:e.target.value})} required={x.amount!==''} minLength={3} maxLength={500} placeholder="Счёт перевозчика, декларация"/></label><div><Button type="button" size="small" variant="ghost" onClick={()=>setV({...v,charges:v.charges.filter((_,j)=>j!==i)})}>Удалить расход</Button></div></div>)}
   {v.charges.length<50&&<div><Button type="button" variant="secondary" onClick={()=>setV({...v,charges:[...v.charges,{kind:'freight',amount:'',source_ref:''}]})}>Добавить расход</Button></div>}
   <label>Комментарий<textarea rows={2} value={v.note} onChange={e=>setV({...v,note:e.target.value})} maxLength={2000}/></label>
  </fieldset>
  {calc?<div className={s.summary}><div data-help-anchor><span>Закупка<ContextHelp help={{id:'finance-lot-costs.fact-c651ee47'}}/></span><strong>{rub(Number(b.unit_purchase_cost)*b.received)}</strong></div><div data-help-anchor><span>Стоимость партии<ContextHelp help={{id:'finance-lot-costs.fact-c970277b',context:{value:calc.total,unit:'money'}}}/></span><strong>{rub(calc.total)}</strong></div><div data-help-anchor><span>Себестоимость / шт.<ContextHelp help={{id:'finance-lot-costs.fact-984f9433',context:{value:calc.unit,unit:'money'}}}/></span><strong>{rub(calc.unit)}</strong></div></div>:<p className={s.muted}>Проверьте суммы. Окончательный расчёт выполняется сервером при сохранении.</p>}
  <p className={s.muted}>Распределение на {b.received} принятых единиц, включая брак. Сохранение создаёт редактируемый черновик.</p>
  {validation&&<ErrorNote>{validation}</ErrorNote>}{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{save.isPending?'Сохранение…':'Сохранить черновик'}</Button>
 </GuardedForm>;
}
function CostHistory({cost}:{cost:Cost}){
 const q=useQuery({queryKey:['lot-cost-history',cost.id,cost.version],queryFn:()=>api<{version:number;actor:string;created_at:string;snapshot:{status:string;effective_on:string;base_cost_source:string;charges:Charge[];calculation:{total_cost:string;unit_cost_rounded:string};note:string}}[]>('/lot-costs/'+cost.id+'/history')});
 if(q.isPending)return <Skeleton/>;
 if(q.error)return <ErrorState error={q.error} retry={()=>{void q.refetch()}}/>;
 return <ul className={s.history}>{[...(q.data??[])].reverse().map(row=><li key={row.version}><div className={s.title}><strong>Версия {row.version}</strong><Badge tone={row.snapshot.status==='finalized'?'success':'info'}>{row.snapshot.status==='finalized'?'Фиксация':'Черновик'}</Badge></div><time>{new Date(row.created_at).toLocaleString('ru-RU')}</time><p>{rub(row.snapshot.calculation.total_cost)} за партию · {rub(row.snapshot.calculation.unit_cost_rounded)} / шт.</p><p>Закупка: {row.snapshot.base_cost_source}</p><details className={s.details}><summary>Основания версии</summary><p>Автор: {row.actor} · дата расчёта: {row.snapshot.effective_on}</p><ul className={s.breakdown}>{row.snapshot.charges.map((charge,i)=><li key={i}><span>{KIND[charge.kind]}<small>{charge.source_ref}</small></span><b>{rub(charge.amount)}</b></li>)}</ul>{row.snapshot.note&&<p>{row.snapshot.note}</p>}</details></li>)}</ul>;
}
