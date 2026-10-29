'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money,number,timestamp} from '../../lib/format';
import {marketplaceName,MARKETPLACE_PROVIDERS} from '../../lib/marketplaces';
import {Badge,Button,EmptyState,EntityHeader,ErrorState,Select,Skeleton,DateInput} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import type {ColumnDef} from '@tanstack/react-table';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {KpiRow} from '../../ui/KpiRow';
import styles from './Competition.module.css';
import {CompetitionImport} from './CompetitionImport';
import {CompetitionHistoryChart} from './CompetitionHistoryChart';

type Observation={id:string;observed_at:string;price:string;own_price:string|null;delivery:string|null;available:boolean|null;condition:string;note:string;source?:string};
type Watch={id:string;offer_id:string;provider:string;seller:string;url:string;region:string;unit:string;enabled:boolean;version:number;own_quantity:string;rival_quantity:string;latest:Observation|null;fresh:boolean;comparable:boolean;price_per_unit:string|null;own_price_per_unit:string|null;gap_percent:string|null;equivalent_price:string|null};
type Item={offer_id:string;sku_id:string|null;provider:string;external_sku:string;name:string;current_price:string|null;captured_at:string|null;source_error:string|null;fresh:boolean;benchmark:{kind:string;label:string;price:string|null;basis:string;status:string|null;source_scope:string};watches:Watch[];comparisons:{region:string;unit:string;own_quantity:string;competitors:number;minimum:string;median:string}[];suggestion:string|null;state:string;signals?:{code:string;title:string;tone:string}[];floor?:{price:string;source_note:string;version:number}|null};
type Data={items:Item[];summary:{offers:number;with_benchmark:number;watches:number;fresh_observations:number;needs_review?:number};can_write:boolean;can_finance:boolean;can_floor:boolean;can_refresh:boolean;can_task?:boolean;max_age_hours:number};
const units:Record<string,string>={kg:'кг',l:'л',piece:'шт.'};
const price=(v:string|null|undefined)=>v?Number(v):undefined;
/** Offer columns; prices without a value sort last. */
function offerColumns(finance:boolean,compare:(offer:string)=>void):ColumnDef<Item>[]{return [
 {id:'name',header:'Товар и площадка',accessorFn:r=>`${r.name} ${r.external_sku}`,cell:({row:{original:r}})=><><strong>{r.name||r.external_sku}</strong><small className="fat-row-note"><Badge tone={r.provider}>{marketplaceName(r.provider)}</Badge> · {r.external_sku}</small></>},
 {id:'price',header:'Цена продавца',accessorFn:r=>price(r.current_price),sortUndefined:'last',enableGlobalFilter:false,cell:({row:{original:r}})=><>{money(r.current_price)}<small className="fat-row-note">{timestamp(r.captured_at)}{!r.fresh&&' · требуется обновление'}</small></>},
 {id:'benchmark',header:'Ориентир площадки',accessorFn:r=>price(r.benchmark.price),sortUndefined:'last',enableGlobalFilter:false,cell:({row:{original:r}})=><>{money(r.benchmark.price)}<small className="fat-row-note">{r.benchmark.label}{r.benchmark.price&&' · '+(r.benchmark.basis==='buyer'?'цена покупателя':'цена продавца')}</small></>},
 ...(finance?[{id:'floor',header:'Допустимая цена продавца',accessorFn:(r:Item)=>price(r.floor?.price),sortUndefined:'last',enableGlobalFilter:false,cell:({row:{original:r}}:{row:{original:Item}})=><>{money(r.floor?.price)}<small className="fat-row-note">{r.floor?'Ручной порог':'Порог не задан'}</small></>} satisfies ColumnDef<Item>]:[]),
 {id:'watches',header:'Наблюдения',accessorFn:r=>r.watches.filter(w=>w.enabled).length,enableGlobalFilter:false,cell:({row:{original:r}})=><>{r.watches.filter(w=>w.enabled).length}<small className="fat-row-note">сравнимых: {r.watches.filter(w=>w.comparable).length}</small></>},
 {id:'action',header:'Действие',enableSorting:false,enableGlobalFilter:false,cell:({row:{original:r}})=><><Button variant="secondary" onClick={()=>compare(r.offer_id)}>Сравнить</Button><small className="fat-row-note">{states[r.state]}</small>{r.signals?.slice(0,1).map(signal=><small className="fat-row-note" key={signal.code}>{signal.title}</small>)}</>},
];}
const historyColumns:ColumnDef<Observation>[]=[
 {id:'observed_at',header:'Дата проверки',cell:({row:{original:row}})=>timestamp(row.observed_at)},
 {id:'source',header:'Источник',cell:({row:{original:row}})=>row.source==='file'?'Импорт файла':'Ручная проверка'},
 {id:'price',header:'Конкурент',cell:({row:{original:row}})=>money(row.price)},
 {id:'own_price',header:'Наша цена покупателя',cell:({row:{original:row}})=>money(row.own_price)},
 {id:'condition',header:'Условия',cell:({row:{original:row}})=><>{row.condition==='regular'?'Общедоступная':'Карта / подписка'}{row.available!==true&&' · наличие не подтверждено'}</>},
];
const states:Record<string,string>={no_benchmark:'Добавьте наблюдения',reference_only:'Ориентир для сравнения',needs_floor:'Укажите допустимую цену',below_floor:'Ориентир ниже допустимой цены',review:'Можно рассмотреть',stale:'Проверьте свежесть цен'};
const condition=(w:Watch)=>!w.enabled?'Наблюдение приостановлено':!w.latest?'Цена ещё не внесена':!w.fresh?'Наблюдение устарело':w.latest.available!==true?'Наличие не подтверждено':w.latest.condition!=='regular'?'Цена по карте или подписке':'Свежее наблюдение';
const localNow=()=>{const d=new Date();return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};

export function Competition(){
 const [provider,setProvider]=useState('all'),[q,setQ]=useState(''),[selected,setSelected]=useState<string|null>(null),[filter,setFilter]=useState('all'),[importing,setImporting]=useState(false);
 const query=useQuery({queryKey:['competition'],queryFn:()=>api<Data>('/competition'),refetchInterval:60000});
 const refresh=useMutation({mutationFn:()=>api('/competition/refresh','POST')});
 const header=<EntityHeader title="Конкуренты и цены" description="Wildberries, Ozon и Яндекс Маркет: ценовые ориентиры и выбранные конкуренты" action={<Link className="fat-button fat-button-secondary" href="/sales/prices">Текущие цены</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const data=query.data,rows=data.items.filter(row=>(provider==='all'||row.provider===provider)&&(filter==='all'||filter==='review'&&!!row.signals?.length||filter==='observed'&&row.watches.length>0)&&[row.name,row.external_sku].some(s=>s.toLocaleLowerCase().includes(q.toLocaleLowerCase())));
 const item=data.items.find(row=>row.offer_id===selected);
 return <>{header}<KpiRow items={[{label:'Предложения',value:number(data.summary.offers)},{label:'С ориентиром площадки',value:number(data.summary.with_benchmark)},{label:'Выбранные конкуренты',value:number(data.summary.watches)},{label:'Свежие сравнимые наблюдения',value:number(data.summary.fresh_observations),note:`Не старше ${data.max_age_hours} ч., наличие подтверждено`},{label:'Требуют проверки',value:number(data.summary.needs_review??0)}]}/>
 <p className="fat-notice">Ориентиры площадок и цены конкретных продавцов показаны с указанием источника. Для выбранных конкурентов добавляйте проверенные наблюдения вручную или загружайте Excel/CSV. Цены по ссылкам автоматически не считываются.</p>
 <div className={styles.toolbar}><SearchInput label="Поиск товара или артикула" value={q} onValueChange={setQ}/><Select label="Площадка" value={provider} onChange={e=>setProvider(e.target.value)}><option value="all">Все площадки</option>{MARKETPLACE_PROVIDERS.map(p=><option key={p} value={p}>{marketplaceName(p)}</option>)}</Select><Select label="Показать" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Все предложения</option><option value="review">Требуют проверки</option><option value="observed">С выбранными конкурентами</option></Select>{data.can_write&&<Button variant="secondary" onClick={()=>setImporting(true)}>Загрузить Excel / CSV</Button>}{data.can_refresh&&<Button variant="secondary" disabled={refresh.isPending} onClick={()=>refresh.mutate()}>Обновить цены площадок</Button>}</div>
 {refresh.isSuccess&&<p role="status">Загрузка цен и доступных ориентиров поставлена в очередь. Данные обновятся после обработки с учётом лимитов площадок.</p>}{refresh.error&&<ErrorState error={refresh.error}/>}
 {rows.length?<section className="fat-panel"><DataTable data={rows} columns={offerColumns(data.can_finance,setSelected)} label="Цены конкурентов по предложениям" stickyColumn="name"/></section>:<EmptyState title="Нет предложений по выбранным условиям" description="Измените поиск или загрузите каталог и цены площадок." href="/tools/marketplace-sources" label="Источники данных"/>}
 <GuardedDialog open={!!item} title={item?.name||'Сравнение цен'} description="Ориентиры и выбранные конкуренты товара" side onOpenChange={open=>{if(!open)setSelected(null)}}>{item&&<Details key={item.offer_id} item={item} data={data}/>}</GuardedDialog>
 <GuardedDialog open={importing} title="Загрузка цен конкурентов" description="Проверка и загрузка наблюдений из Excel или CSV" side onOpenChange={setImporting}><CompetitionImport changed={()=>void query.refetch()}/></GuardedDialog>
 </>;
}

function Details({item,data}:{item:Item;data:Data}){
 const [adding,setAdding]=useState(false),[observing,setObserving]=useState<Watch|null>(null),[history,setHistory]=useState<Watch|null>(null),[floor,setFloor]=useState(false),[importing,setImporting]=useState(false);
 const client=useQueryClient();const changed=()=>void client.invalidateQueries({queryKey:['competition']});
 const task=useMutation({mutationFn:()=>api<{task_id:string}>('/competition/offers/'+item.offer_id+'/review-task','POST')});
 const toggle=useMutation({mutationFn:(w:Watch)=>api('/competition/watches/'+w.id,'PATCH',{version:w.version,enabled:!w.enabled}),onSuccess:changed});
 return <div className={styles.details}><p><Badge tone={item.provider}>{marketplaceName(item.provider)}</Badge> · {item.external_sku}</p><p>Текущая цена продавца: <strong>{money(item.current_price)}</strong> · {timestamp(item.captured_at)}.</p>{item.source_error&&<p className="fat-notice">{item.source_error}</p>}
 {!!item.signals?.length&&<section className="fat-panel" aria-label="Что проверить"><h3>Требует проверки</h3><ul className={styles.signalList}>{item.signals?.map(signal=><li key={signal.code}>{signal.title}</li>)}</ul></section>}
 {data.can_task&&<div className={styles.reviewButton}><Button variant="secondary" disabled={task.isPending} onClick={()=>task.mutate()}>Создать задачу на проверку цены</Button>{task.data&&<p role="status"><Link className="fat-link" href={'/tasks/'+task.data.task_id}>Открыть задачу</Link></p>}{task.error&&<ErrorState error={task.error}/>}</div>}
 <section className="fat-panel"><h3>{item.benchmark.label}</h3><p>{money(item.benchmark.price)}{item.benchmark.price&&' · '+(item.benchmark.basis==='buyer'?'цена покупателя':'цена продавца')}</p>{item.benchmark.kind==='ozon_index'&&<p className="fat-muted">Ориентир получен от Ozon. Дата проверки внешнего предложения источником не передана. Цена покупателя может отличаться от цены продавца из-за скидок.</p>}{item.benchmark.kind==='ym_recommendation'&&<p className="fat-muted">Маркет оценивает привлекательность цены с учётом своих правил сравнения. Порог не гарантирует прибыль.</p>}{item.benchmark.kind==='manual'&&<p className="fat-muted">В подключённом потоке WB нет цен выбранных конкурентов. Добавьте продавцов и проверенные наблюдения.</p>}
 {data.can_finance&&<p>Допустимая цена продавца: {money(item.floor?.price)}{item.floor&&' · '+item.floor.source_note}.</p>}{data.can_floor&&<Button variant="secondary" onClick={()=>setFloor(v=>!v)}>Настроить допустимую цену</Button>}{floor&&<FloorForm item={item} done={()=>{setFloor(false);changed()}}/>}
 <p>{states[item.state]}{item.suggestion&&': '+money(item.suggestion)+'. Перед изменением проверьте расходы и условия продажи.'}</p></section>
 <section><div className={styles.toolbar}><h3>Выбранные конкуренты</h3>{data.can_write&&<Button variant="secondary" onClick={()=>setAdding(v=>!v)}>Добавить конкурента</Button>}{data.can_write&&<Button variant="ghost" onClick={()=>setImporting(true)}>Загрузить наблюдения</Button>}</div>{adding&&<WatchForm item={item} done={()=>{setAdding(false);changed()}}/>}
 {!item.watches.length&&<p className="fat-muted">Добавьте ссылку на карточку конкурента, регион и размеры упаковок для сравнения.</p>}
 {item.watches.map(w=><article className="fat-panel" key={w.id}><p><Badge tone={w.provider}>{marketplaceName(w.provider)}</Badge> <strong>{w.seller}</strong> · {w.region}</p><a className="fat-link" href={w.url} target="_blank" rel="noopener noreferrer">Открыть карточку конкурента</a><p>Наша упаковка: {number(w.own_quantity)} {units[w.unit]}; конкурент: {number(w.rival_quantity)} {units[w.unit]}.</p><p>Цена покупателя: <strong>{money(w.latest?.price)}</strong> · {timestamp(w.latest?.observed_at)}.</p>{w.latest&&<p>{money(w.price_per_unit)} / {units[w.unit]}{w.gap_percent!==null&&' · отклонение нашей цены за единицу: '+w.gap_percent+' %'}{w.latest.delivery!==null&&' · доставка отдельно '+money(w.latest.delivery)}</p>}<p className="fat-muted">{condition(w)}</p>{w.equivalent_price&&<p>Ориентир при объёме нашей упаковки: {money(w.equivalent_price)} для покупателя, без доставки.</p>}<div className={styles.actions}>{data.can_write&&w.enabled&&<Button variant="secondary" onClick={()=>setObserving(w)}>Внести цену</Button>}<Button variant="ghost" onClick={()=>setHistory(w)}>История</Button>{data.can_write&&<Button variant="ghost" disabled={toggle.isPending} onClick={()=>toggle.mutate(w)}>{w.enabled?'Приостановить':'Возобновить'}</Button>}</div></article>)}{toggle.error&&<ErrorState error={toggle.error}/>}
 {item.comparisons.map(group=><p key={[group.region,group.unit,group.own_quantity].join('|')}>По {group.competitors} сравнимым наблюдениям · {group.region}: минимум {money(group.minimum)}, медиана {money(group.median)} за {number(group.own_quantity)} {units[group.unit]}. Цены для покупателя без доставки.</p>)}</section>
 <p className="fat-muted">Для решения по цене учитывайте себестоимость, комиссии, логистику и рекламу. Ручной порог требует вашей проверки расходов. Цены на площадках изменяются в их кабинетах.</p>
 <GuardedDialog open={importing} title="Загрузка цен конкурентов" side onOpenChange={setImporting}><CompetitionImport offerId={item.offer_id} changed={changed}/></GuardedDialog>
 <GuardedDialog open={!!observing} title="Наблюдение цены" onOpenChange={open=>{if(!open)setObserving(null)}}>{observing&&<ObservationForm watch={observing} done={()=>{setObserving(null);changed()}}/>}</GuardedDialog>
 <GuardedDialog open={!!history} title="История наблюдений" onOpenChange={open=>{if(!open)setHistory(null)}}>{history&&<History watch={history}/>}</GuardedDialog>
 </div>;
}

function WatchForm({item,done}:{item:Item;done:()=>void}){
 const [draft,set]=useState({provider:item.provider,seller:'',url:'',region:'',unit:'kg',own_quantity:'',rival_quantity:''});
 const mutation=useMutation({mutationFn:()=>api('/competition/watches','POST',{offer_id:item.offer_id,...draft}),onSuccess:done});
 const field=(key:keyof typeof draft,label:string,type='text')=><label>{label}<input required type={type} value={draft[key]} onChange={e=>set({...draft,[key]:e.target.value})} {...(type==='number'?{min:'0.0001',step:'0.0001'}:{})}/></label>;
 return <GuardedForm draft={draft} busy={mutation.isPending} error={mutation.error} clean={mutation.isSuccess} onSubmit={()=>mutation.mutateAsync()} className={styles.form}>
 <Select label="Площадка конкурента" value={draft.provider} onChange={e=>set({...draft,provider:e.target.value})}>{MARKETPLACE_PROVIDERS.map(p=><option key={p} value={p}>{marketplaceName(p)}</option>)}</Select>{field('seller','Название продавца')}{field('url','Ссылка на карточку','url')}{field('region','Регион сравнения')}<Select label="Единица сравнения" value={draft.unit} onChange={e=>set({...draft,unit:e.target.value})}><option value="kg">Килограмм</option><option value="l">Литр</option><option value="piece">Штука</option></Select>{field('own_quantity','Количество в нашей упаковке','number')}{field('rival_quantity','Количество в упаковке конкурента','number')}<p className="fat-muted">Для 500 г укажите 0.5 кг. Сравнивайте одинаковые виды товара и состав.</p><Button disabled={mutation.isPending}>Сохранить конкурента</Button>{mutation.error&&<ErrorState error={mutation.error}/>}</GuardedForm>;
}

function ObservationForm({watch,done}:{watch:Watch;done:()=>void}){
 const [requestKey]=useState(()=>crypto.randomUUID()),[draft,set]=useState({price:'',own_price:'',delivery:'',available:'yes',condition:'regular',observed_at:localNow(),note:''});
 const mutation=useMutation({mutationFn:()=>api('/competition/watches/'+watch.id+'/observations','POST',{...draft,request_key:requestKey,own_price:draft.own_price||null,delivery:draft.delivery||null,available:draft.available==='unknown'?null:draft.available==='yes',observed_at:new Date(draft.observed_at).toISOString()}),onSuccess:done});
 return <GuardedForm draft={draft} busy={mutation.isPending} clean={mutation.isSuccess} error={mutation.error} onSubmit={()=>mutation.mutateAsync()} className={styles.form}><p>{watch.seller} · {watch.region}. Цены для покупателя в одном регионе и на одинаковых условиях.</p>{([['price','Цена конкурента, ₽'],['own_price','Наша цена для покупателя, ₽ (если проверена)'],['delivery','Доставка конкурента, ₽ (если известна)']] as const).map(([key,label])=><label key={key}>{label}<input type="number" required={key==='price'} min={key==='delivery'?'0':'0.01'} step="0.01" value={draft[key]} onChange={e=>set({...draft,[key]:e.target.value})}/></label>)}<DateInput label="Дата и время проверки" required type="datetime-local" value={draft.observed_at} onChange={e=>set({...draft,observed_at:e.target.value})}/><Select label="Наличие у конкурента" value={draft.available} onChange={e=>set({...draft,available:e.target.value})}><option value="yes">В наличии</option><option value="no">Нет в наличии</option><option value="unknown">Неизвестно</option></Select><Select label="Условия цены" value={draft.condition} onChange={e=>set({...draft,condition:e.target.value})}><option value="regular">Общедоступная цена</option><option value="loyalty">Карта или подписка</option></Select><label>Примечание<input maxLength={1000} value={draft.note} onChange={e=>set({...draft,note:e.target.value})}/></label><Button disabled={mutation.isPending}>Сохранить наблюдение</Button>{mutation.error&&<ErrorState error={mutation.error}/>}</GuardedForm>;
}

function FloorForm({item,done}:{item:Item;done:()=>void}){
 const [draft,set]=useState({price:item.floor?.price??'',source_note:item.floor?.source_note??''});
 const mutation=useMutation({mutationFn:()=>api('/competition/offers/'+item.offer_id+'/floor','PUT',{...draft,version:item.floor?.version??0}),onSuccess:done});
 return <GuardedForm draft={draft} busy={mutation.isPending} clean={mutation.isSuccess} error={mutation.error} onSubmit={()=>mutation.mutateAsync()} className={styles.form}><label>Минимальная цена продавца за нашу упаковку, ₽<input required type="number" min="0.01" step="0.01" value={draft.price} onChange={e=>set({...draft,price:e.target.value})}/></label><label>Основание расчёта<input required minLength={3} maxLength={1000} value={draft.source_note} onChange={e=>set({...draft,source_note:e.target.value})} placeholder="Себестоимость, комиссии, логистика и целевая прибыль"/></label><Button disabled={mutation.isPending}>Сохранить порог</Button>{mutation.error&&<ErrorState error={mutation.error}/>}</GuardedForm>;
}

function History({watch}:{watch:Watch}){
 const query=useQuery({queryKey:['competition-history',watch.id],queryFn:()=>api<{items:Observation[]}>('/competition/watches/'+watch.id+'/history')});
 if(query.isPending)return <Skeleton/>;if(!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 return <><p>{watch.seller} · {watch.region}. Последние 50 наблюдений.</p><CompetitionHistoryChart points={query.data.items} ownQuantity={watch.own_quantity} rivalQuantity={watch.rival_quantity} unit={units[watch.unit]}/>{!query.data.items.length?<p>Наблюдений пока нет.</p>:<DataTable data={query.data.items} columns={historyColumns} label="История наблюдений" stickyHeader={false} sortable={false} rowId={row=>row.id}/>}</>;
}
