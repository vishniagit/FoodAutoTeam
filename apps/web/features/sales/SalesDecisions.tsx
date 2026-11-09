'use client';
import {useState} from 'react';
import Link from 'next/link';
import {usePathname,useSearchParams,useRouter} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number} from '../../lib/format';
import {textMatches} from '../../lib/textSearch';
import {allowed,routes} from '../../lib/nav';
import {EntityHeader,Tabs,Button,Badge,DateInput,Select,ErrorState,EmptyState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {useSession} from '../workspace/AppShell';
import {businessDate,decisionKinds,decisionStates,type DecisionOffer,type SalesDecision,type Observation,type DecisionKind,type DecisionAssessment} from './salesDecisions';
import styles from './SalesDecisions.module.css';

type Data={since:string;until:string;items:DecisionOffer[];can_finance:boolean};
type Filters={since:string;until:string;provider:string};
export function SalesDecisions(){
 const user=useSession(),path=usePathname(),params=useSearchParams(),router=useRouter(),cache=useQueryClient();
 const until=params.get('to')??businessDate(-1),since=params.get('from')??businessDate(-7),provider=params.get('provider')??'all';
 const [view,setView]=useState<'offers'|'actions'>('offers'),[search,setSearch]=useState(''),[offset,setOffset]=useState(0),[actionOffset,setActionOffset]=useState(0);
 const [create,setCreate]=useState<DecisionOffer|null>(null),[identity,setIdentity]=useState<string|null>(params.get('action'));
 const query=useQuery({queryKey:['sales-decisions',since,until,provider],queryFn:()=>api<Data>('/v2/sales/decisions?'+new URLSearchParams({since,until,provider}))});
 const actions=useQuery({queryKey:['sales-decisions-actions',actionOffset],queryFn:()=>api<{items:SalesDecision[];has_more:boolean}>('/v2/sales/decisions/actions?offset='+actionOffset)});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions));
 const filtered=(query.data?.items??[]).filter(i=>textMatches(search,i.name,i.code,i.account,i.external_sku));
 const saved=(id:string)=>{setCreate(null);setIdentity(id);void cache.invalidateQueries({queryKey:['sales-decisions-actions']})};
 return <><EntityHeader title="Решения по продажам" description="Приоритеты по предложениям и наблюдаемый результат выполненных решений"/><Tabs active={path} items={tabs}/>
  <div className={styles.workspace}>
   <FilterForm key={[since,until,provider].join('|')} initial={{since,until,provider}} onApply={values=>{setOffset(0);router.push(path+'?'+new URLSearchParams({from:values.since,to:values.until,provider:values.provider}),{scroll:false})}}/>
   <div className={styles.toolbar}><div className="fat-segmented" role="group" aria-label="Режим решений"><button className="fat-control" aria-pressed={view==='offers'} onClick={()=>setView('offers')}>Предложения</button><button className="fat-control" aria-pressed={view==='actions'} onClick={()=>setView('actions')}>Решения и результаты</button></div><Button variant="secondary" onClick={()=>{void query.refetch();void actions.refetch()}}>Обновить</Button></div>
   {view==='offers'?<>
    <SearchInput label="Поиск предложения" placeholder="Товар, артикул или кабинет" value={search} onValueChange={value=>{setSearch(value);setOffset(0)}}/>
    {query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
     <p className="fat-muted">{query.data.since} — {query.data.until}. Сначала убытки, дефицит и дорогая реклама. Предложения разных кабинетов и комплектаций показаны отдельно.</p>
     {filtered.length?<><p className="fat-muted">Показано {Math.min(offset+25,filtered.length)} из {filtered.length}</p><section className={styles.grid} aria-label="Предложения для решений">{filtered.slice(offset,offset+25).map(item=><article className="fat-panel" key={item.offer_id}>
      <div className={styles.cardHead}><h2>{item.name}</h2><Badge tone={item.suggestions.length?'warning':'neutral'}>{item.provider.toUpperCase()}</Badge></div>
      <p className="fat-muted">{item.code} · {item.account} · {item.external_sku}{item.factor?' · упаковка '+number(item.factor):' · комплектация не подтверждена'}</p>
      <ObservationMetrics value={item.observation}/>
      <p>Текущая цена API: {item.price?.amount?money(item.price.amount):'не загружена'}{item.price?' · '+item.price.day+(item.price.fresh?'':' · требуется обновление'):''}.</p>
      {item.financial&&<p>Вклад в прибыль до общих расходов и налогов: <strong>{item.financial.complete?money(item.financial.profit):'не подтверждён'}</strong></p>}
      {item.financial&&<details><summary>Состав финансового результата</summary><dl><dt>Себестоимость продаж</dt><dd>{money(item.financial.cogs)}</dd>{Object.entries(item.financial.expenses).map(([key,value])=><div key={key}><dt>{expenseNames[key]??key}</dt><dd>{money(value)}</dd></div>)}</dl>{item.financial.reason&&<p className="fat-muted">{item.financial.reason}</p>}</details>}
      {!!item.campaign_ids?.length&&<p className="fat-muted">Кампании: {item.campaign_ids.join(', ')}</p>}
      <p>Остаток предложения: {item.stock===null?'неизвестен':number(item.stock)+' шт.'}{!item.stock_fresh?' · требуется обновление':''}</p>
      {item.suggestions.map(s=><p className={styles.suggestion} key={s.kind}><strong>{s.label}</strong><span>{s.reason}</span></p>)}
      {item.gaps.length>0&&<details><summary>Что уточнить ({item.gaps.length})</summary><ul>{item.gaps.map(gap=><li key={gap}>{gap}</li>)}</ul></details>}
      <div className={styles.links}>{item.can_create&&<Button variant="secondary" onClick={()=>setCreate(item)}>Запланировать решение</Button>}{item.sku_id&&<Link className="fat-link" href={'/products/'+item.sku_id+'/sales'}>Товар</Link>}{user.permissions.includes('finance.read')&&item.sku_id&&<Link className="fat-link" href={'/finance/unit?sku='+item.sku_id}>Экономика</Link>}</div>
     </article>)}</section><Pagination offset={offset} more={offset+25<filtered.length} onChange={setOffset}/></>:<EmptyState title="Предложений нет" description="Измените поиск или загрузите каталог и продажи выбранной площадки." href="/settings/integrations" label="Подключения"/>}
    </>}
   </>:actions.isPending?<Skeleton/>:actions.error||!actions.data?<ErrorState error={actions.error} retry={()=>void actions.refetch()}/>:<>
    {actions.data.items.length?<section className={styles.grid} aria-label="Сохранённые решения">{actions.data.items.map(action=><article className="fat-panel" key={action.id}><div className={styles.cardHead}><h2>{action.name}</h2><Badge>{decisionStates[action.status]}</Badge></div><p>{decisionKinds[action.kind]} · {action.account} · {action.external_sku}</p><p>{action.note}</p><p className="fat-muted">Срок: {action.due_on} · исходный период {action.since} — {action.until}</p>{action.expected_profit_delta!==null&&<p>План изменения прибыли: {money(action.expected_profit_delta)}</p>}<Button variant="secondary" onClick={()=>setIdentity(action.id)}>Открыть решение</Button></article>)}</section>:<EmptyState title="Решений пока нет" description="Выберите предложение и запишите действие, ответственного по роли и срок. Исходные показатели сохранятся вместе с решением."/>}
    <Pagination offset={actionOffset} more={actions.data.has_more} onChange={setActionOffset}/>
   </>}
   <p className="fat-muted">Рекламные заказы — атрибуция площадки, продажи — отдельный факт. Прибыль берётся из финансового учёта; рекламный расход повторно не вычитается. Сравнение периодов показывает наблюдаемое изменение и требует проверки причин.</p>
  </div>
  <GuardedDialog open={create!==null} onOpenChange={open=>{if(!open)setCreate(null)}} title="Запланировать решение">{create&&query.data&&<CreateDecision item={create} since={query.data.since} until={query.data.until} onSaved={saved}/>}</GuardedDialog>
  <GuardedDialog open={identity!==null} onOpenChange={open=>{if(!open)setIdentity(null)}} title="Решение и результат">{identity&&<DecisionDetail identity={identity}/>}</GuardedDialog>
 </>;
}

function FilterForm({initial,onApply}:{initial:Filters;onApply:(filters:Filters)=>void}){
 const [value,setValue]=useState(initial);
 return <form className={styles.filters} onSubmit={event=>{event.preventDefault();onApply(value)}}>
  <DateInput label="Начало исходного периода" required value={value.since} max={businessDate(-1)} onChange={e=>setValue({...value,since:e.target.value})}/>
  <DateInput label="Конец исходного периода" required value={value.until} max={businessDate(-1)} onChange={e=>setValue({...value,until:e.target.value})}/>
  <Select label="Площадка решений" value={value.provider} onChange={e=>setValue({...value,provider:e.target.value})}><option value="all">Все площадки</option><option value="wb">WB</option><option value="ozon">Ozon</option><option value="ym">Яндекс Маркет</option></Select>
  <Button type="submit" variant="secondary">Применить</Button>
 </form>;
}

function Pagination({offset,more,onChange}:{offset:number;more:boolean;onChange:(offset:number)=>void}){
 return offset>0||more?<div className={styles.links}><Button variant="secondary" disabled={offset===0} onClick={()=>onChange(Math.max(0,offset-25))}>Предыдущие</Button><Button variant="secondary" disabled={!more} onClick={()=>onChange(offset+25)}>Следующие</Button></div>:null;
}

function ObservationMetrics({value:v}:{value:Observation}){
 return <dl className={styles.metrics}><div><dt>Выручка после возвратов</dt><dd>{v.sales_complete?money(v.net_revenue):'неполный период'}</dd></div><div><dt>Продажи нетто, предложений</dt><dd>{v.sales_complete?number(v.net_units):'—'}</dd></div><div><dt>Расход рекламы</dt><dd>{v.ads_complete?money(v.ad_spend):'нет полных данных'}</dd></div><div><dt>ДРР к выручке</dt><dd>{v.drr===null?'—':number(v.drr)+' %'}</dd></div><div><dt>Возвраты</dt><dd>{v.sales_complete?number(v.returns)+' · '+money(v.returns_amount):'—'}</dd></div><div><dt>Средняя цена продаж</dt><dd>{v.sales_complete?money(v.average_sale_price):'—'}</dd></div></dl>;
}

const expenseNames:Record<string,string>={commission:'Комиссия',logistics:'Логистика',storage:'Хранение',ads:'Реклама',acquiring:'Эквайринг',services:'Услуги',penalties:'Штрафы',compensation:'Компенсации',other:'Прочее'};

function CreateDecision({item,since,until,onSaved}:{item:DecisionOffer;since:string;until:string;onSaved:(id:string)=>void}){
 const [requestKey]=useState(()=>crypto.randomUUID()),[kind,setKind]=useState<DecisionKind>(item.suggestions[0]?.kind??'price'),[note,setNote]=useState(''),[due,setDue]=useState(businessDate(3)),[expected,setExpected]=useState('');
 const draft={request_key:requestKey,offer_id:item.offer_id,kind,since,until,source_hash:item.source_hash,note,due_on:due,expected_profit_delta:expected||null};
 const mutation=useMutation({mutationFn:()=>api<SalesDecision>('/v2/sales/decisions/actions','POST',draft),onSuccess:result=>onSaved(result.id)});
 return <GuardedForm draft={draft} busy={mutation.isPending} error={mutation.error} unsafeCreate clean={mutation.isSuccess} reviewHref="/sales/actions" onSubmit={()=>mutation.mutateAsync()}>
  <p><strong>{item.name}</strong> · {item.account} · {item.external_sku}</p><p className="fat-muted">Исходный период: {since} — {until}. Будет создана внутренняя задача менеджеру.</p>
  <Select label="Направление решения" value={kind} onChange={e=>setKind(e.target.value as DecisionKind)}>{Object.entries(decisionKinds).map(([key,label])=><option key={key} value={key} disabled={key==='ads'&&!item.observation.ads_complete}>{label}</option>)}</Select>
  <label>Что сделать<textarea required minLength={3} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label>
  <DateInput label="Срок выполнения решения" value={due} min={businessDate()} required onChange={e=>setDue(e.target.value)}/>
  <label>Ожидаемое изменение прибыли за такой же период, ₽<input inputMode="decimal" type="number" step="0.01" value={expected} onChange={e=>setExpected(e.target.value)}/></label>
  <p className="fat-muted">Ожидание задаёт сотрудник. После подтверждения выполнения начнётся отдельный период наблюдения той же длины.</p>
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button type="submit" disabled={mutation.isPending}>Сохранить решение и задачу</Button>
 </GuardedForm>;
}

function DecisionDetail({identity}:{identity:string}){
 const cache=useQueryClient(),[operation,setOperation]=useState<'implemented'|'evaluate'|'cancel'|null>(null);
 const query=useQuery({queryKey:['sales-decision',identity],queryFn:()=>api<SalesDecision>('/v2/sales/decisions/actions/'+encodeURIComponent(identity))});
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const action=query.data;
 const changed=()=>{setOperation(null);void query.refetch();void cache.invalidateQueries({queryKey:['sales-decisions-actions']})};
 return <div className={styles.workspace}>
  <h2>{action.name}</h2><p>{decisionStates[action.status]} · {decisionKinds[action.kind]} · {action.account}</p><p>{action.note}</p>
  <Link className="fat-link" href={'/tasks/'+action.task_id}>Задача по решению</Link>
  <section><h3>До выполнения: {action.since} — {action.until}</h3><ObservationMetrics value={action.baseline.observation}/>{action.baseline.financial&&<p>Вклад в прибыль: {money(action.baseline.financial.profit)}</p>}</section>
  {action.expected_profit_delta!==null&&<p>Ожидаемое изменение прибыли: {money(action.expected_profit_delta)}</p>}
  {action.result&&<Comparison result={action.result} saved/>}
  {action.assessment&&<Comparison result={action.assessment}/>}
  {action.can_write&&!['evaluated','cancelled'].includes(action.status)&&!operation&&<div className={styles.links}>
   {action.status==='proposed'&&<Button onClick={()=>setOperation('implemented')}>Подтвердить выполнение</Button>}
   {action.assessment?.ready&&<Button onClick={()=>setOperation('evaluate')}>Сохранить оценку результата</Button>}
   <Button variant="secondary" onClick={()=>setOperation('cancel')}>Отменить решение</Button>
   <Button variant="secondary" onClick={()=>void query.refetch()}>Обновить основания</Button>
  </div>}
  {operation&&<EventForm key={operation+':'+action.revision} action={action} operation={operation} onSaved={changed}/>}
  <details><summary>История решения ({action.history.length})</summary><ol>{action.history.map(event=><li key={event.revision}>{decisionStates[event.status as SalesDecision['status']]??event.status}: {event.note}{event.source_ref?' · '+event.source_ref:''}</li>)}</ol></details>
 </div>;
}

function Comparison({result,saved=false}:{result:DecisionAssessment;saved?:boolean}){
 return <section><h3>{saved?'Сохранённый результат':'Наблюдение'}: {result.since} — {result.until}</h3>{!result.ready?<p className="fat-notice">{result.reason}</p>:<>
  {result.after&&<ObservationMetrics value={result.after.observation}/>}
  <dl className={styles.metrics}><div><dt>Изменение выручки</dt><dd>{money(result.delta?.net_revenue)}</dd></div><div><dt>Изменение рекламы</dt><dd>{result.delta?.ad_spend==null?'неизвестно':money(result.delta.ad_spend)}</dd></div>{result.delta?.financial&&<><div><dt>Изменение вклада в прибыль</dt><dd>{result.delta.financial.profit===null?'не подтверждено':money(result.delta.financial.profit)}</dd></div>{result.delta.financial.against_plan!=null&&<div><dt>Отклонение от ожидаемого</dt><dd>{money(result.delta.financial.against_plan)}</dd></div>}</>}</dl>
  <p className="fat-muted">Периоды одинаковой длины. На результат также влияют спрос, цена, наличие товара и другие изменения.</p>
 </>}</section>;
}

function EventForm({action,operation,onSaved}:{action:SalesDecision;operation:'implemented'|'evaluate'|'cancel';onSaved:()=>void}){
 const [key]=useState(()=>crypto.randomUUID()),[note,setNote]=useState(''),[source,setSource]=useState(''),[date,setDate]=useState(businessDate());
 const draft={request_key:key,revision:action.revision,action:operation,note,source_ref:source,implemented_on:operation==='implemented'?date:null,preview_hash:operation==='evaluate'?action.assessment?.preview_hash:null};
 const mutation=useMutation({mutationFn:()=>api('/v2/sales/decisions/actions/'+action.id+'/events','POST',draft),onSuccess:onSaved});
 return <GuardedForm draft={draft} busy={mutation.isPending} error={mutation.error} unsafeCreate clean={mutation.isSuccess} reviewHref={'/sales/actions?action='+action.id} onSubmit={()=>mutation.mutateAsync()}>
  <h3>{operation==='implemented'?'Подтверждение выполненного действия':operation==='evaluate'?'Оценка результата':'Отмена решения'}</h3>
  {operation==='implemented'&&<DateInput label="Дата фактического выполнения" required max={businessDate()} value={date} onChange={e=>setDate(e.target.value)}/>}
  <label>Основание действия<input required minLength={3} maxLength={1000} value={source} onChange={e=>setSource(e.target.value)} placeholder="Ссылка, документ или запись проверки"/></label>
  <label>Результат или причина<textarea required minLength={3} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label>
  {mutation.error&&<ErrorState error={mutation.error}/>}<Button type="submit" disabled={mutation.isPending}>Записать {operation==='evaluate'?'результат':'подтверждение'}</Button>
 </GuardedForm>;
}
