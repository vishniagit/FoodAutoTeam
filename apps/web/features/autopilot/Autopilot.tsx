'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSession} from '../workspace/AppShell';
import {EntityHeader,Button,Badge,Skeleton,ErrorState,EmptyState,Dialog,KpiTile} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import styles from '../discovery/Research.module.css';
import local from './Autopilot.module.css';
import {DataTable} from '../../ui/DataTable';

type Kind='price'|'ads'|'reply'|'content'|'purchase'|'shipment'|'development'|'finance';
type Provider='wb'|'ozon';
type Mode='disabled'|'observe'|'approval'|'auto';
type Settings={sku_ids:string[];account_ids:string[];fresh_minutes:number;history_days:number;daily_budget:string;max_step_pct:string;min_margin_pct:string;target_stock_days:number;safety_days:number;min_shelf_days:number;origin_label:string;destination_label:string;max_drr_pct:string;min_ad_spend:string;finance_map:Record<string,string>};
type Policy={id:string;kind:Kind;provider:Provider;mode:Mode;version:number;settings:Settings;observed_since:string;observation_days?:string[];last_run_at:string|null;last_result:{created?:number;scanned?:number;blocked?:string}};
type Control={paused:boolean;version:number;daily_budget?:string};
type Status={control:Control;policies:Policy[];counts:Record<string,number>;capabilities:{kind:Kind;label:string;provider:Provider;external:boolean;enabled:boolean}[];can_configure:boolean;shadow_days:number};
type PageInfo={offset:number;limit:number;total:number;has_more:boolean};
type CheckResult={results:{kind:Kind;provider:Provider;blocked?:string}[]};
type Economics={version:number;unit_cost:string;logistics:string;storage:string;fees_pct:string;ads_pct:string;returns_pct:string;tax_pct:string;valid_from:string;valid_until:string;source_ref:string};
type Product={sku_id:string;name:string;code:string;provider:Provider;account_id?:string;external_sku?:string;economics?:Economics|null;stock?:number|null;daily?:string;current_price?:string|null;minimum_price?:string|null;price_reasons:string[];supply_reasons:string[]};
type Action={id:string;kind:Kind;provider:Provider;title:string;status:string;reason:string;version:number;sku_id:string|null;created_at:string;submitted_at:string|null;payload:{price?:string;before?:string;quantity?:number;text?:string;entries?:{article:string;amount:string}[]};result:{scope?:string;order_id?:string;plan_id?:string;supplier_notified?:boolean;verified?:boolean;marketplace_slot_booked?:boolean}};
const labels:Record<Kind,string>={price:'Цены',ads:'Реклама',reply:'Ответы покупателям',content:'Контент',purchase:'Пополнение',shipment:'Поставки FBW/FBO',development:'Продуктовая команда',finance:'Финансовые операции'};
const states:Record<string,string>={succeeded:'Выполнено автоматически',awaiting_approval:'Требует решения',blocked:'Заблокировано',observed:'Наблюдение',queued:'В очереди',running:'Выполняется',verifying:'Проверяем результат',uncertain:'Результат требует сверки',failed:'Ошибка',cancelled:'Отменено',superseded:'Основания обновились'};
const reasons:Record<string,string>={mapping_unconfirmed:'Подтвердите сопоставление товара и количество единиц в упаковке',account_missing:'Подключите кабинет маркетплейса',sku_not_active:'Товар ещё не действует',stocks_stale:'Обновите остатки',prices_stale:'Обновите цены',catalog_stale:'Обновите каталог',sales_history_incomplete:'Загрузите полный период продаж',economics_unconfirmed:'Финансисту нужно подтвердить все статьи экономики',economics_expired:'Обновите срок действия экономики',price_unknown:'Текущая цена неизвестна',stock_unknown:'Остаток неизвестен',price_limits_missing:'Укажите допустимый диапазон цены в карточке товара',margin_outside_limits:'Требуемая маржа не помещается в диапазон цен',supplier_terms_unconfirmed:'Подтвердите поставщика и актуальные условия',demand_unknown:'Недостаточно данных для расчёта спроса',shelf_life_insufficient:'Проверьте срок годности',quote_unconfirmed:'Обновите коммерческое предложение',quote_quantity_mismatch:'Запросите предложение на рассчитанное количество',daily_budget_exceeded:'Недостаточно общего бюджета или бюджета направления',live_executor_disabled:'Исполнитель ещё не подключён на сервере',authority_revoked:'Проверьте действующего владельца правила и его права',source_changed:'Исходные данные изменились',policy_changed:'Настройки правила изменились',price_unchanged:'Текущая цена соответствует ограничениям',price_step_exceeded:'Изменение цены превышает разрешённый шаг',margin_below_target:'Маржа ниже заданной',stock_sufficient:'Запаса достаточно',stock_below_target:'Нужно пополнение',safety_review:'Требуется проверка качества ответственным специалистом',reply_claims_unverified:'Ответ содержит неподтверждённые утверждения',review_source_missing:'Нет подтверждённого источника отзыва',content_unapproved:'Согласуйте контент',ad_statistics_missing:'Загрузите рекламную статистику',shipment_route_missing:'Укажите маршрут поставки в правиле',finance_category_unknown:'Финансисту нужно назначить статью операции',finance_amount_unknown:'В источнике нет суммы',external_result_not_yet_verified:'Команда могла выполниться. Повторная отправка остановлена, проверка продолжается',source_access_denied:'Проверьте доступ к кабинету',source_rate_limited:'Ожидаем разрешённого времени запроса',source_contract_mismatch:'Ответ площадки требует проверки интеграции',promotion_controls_price:'Ценой управляет действующая акция',price_shape_unsupported:'Проверьте цены размеров товара',order_quantity_invalid:'Проверьте MOQ, кратность и стоимость заказа',no_action_needed:'Изменения не требуются',finance_ready:'Операция готова к классификации',development_next_step:'Подготовить следующий шаг разработки',reply_ready:'Ответ готов',content_ready:'Материалы согласованы',shipment_ready:'Можно подготовить план поставки',ad_stock_empty:'Рекламу нужно остановить из-за отсутствия товара',ad_spend_excessive:'Расходы на рекламу превышают ограничение',external_result_verified:'Результат подтверждён площадкой',internal_result_verified:'Внутренний результат сохранён',desired_state_already_present:'На площадке уже установлено требуемое значение',approved:'Решение согласовано',submission_accepted:'Команда принята; ожидаем подтверждение результата',readback_pending:'Проверяем состояние площадки',preflight_pending:'Проверяем условия перед отправкой'};
const explain=(reason:string)=>reasons[reason]??'Требуется проверка ответственного';
Object.assign(reasons,{
 inventory_unreconciled:'Сверьте физический и партийный остаток',
 shelf_life_capacity_exceeded:'Рассчитанный объём превышает запас, который можно продать до окончания годности',
 external_review_changed:'Покупатель изменил отзыв; подготовьте новое решение',
 internal_execution_failed:'Внутренняя операция остановлена; проверьте данные и состояние системы',
 account_identity_changed:'Проверьте привязку ключей к кабинету',
 content_contract_requires_validation:'Для публикации контента Ozon нужно завершить подключение исполнителя',
 preflight_authority_or_source_changed:'Перед отправкой изменились данные, правило или полномочия',
 purchase_approval_pending:'Согласуйте или отмените существующий заказ перед новым пополнением',
 food_facts_unconfirmed:'Подтвердите пищевую информацию товара',
 quality_documents_missing:'Добавьте действующий документ качества',
 content_sources_newer_than_approval:'Исходные сведения изменились после согласования; согласуйте контент заново',
 ad_campaign_shared:'Кампания содержит несколько товаров; требуется отдельное решение по всей кампании',
});
const defaults:Settings={sku_ids:[],account_ids:[],fresh_minutes:120,history_days:28,daily_budget:'0',max_step_pct:'5',min_margin_pct:'15',target_stock_days:28,safety_days:7,min_shelf_days:30,origin_label:'',destination_label:'',max_drr_pct:'15',min_ad_spend:'1000',finance_map:{}};

export function Autopilot(){
 const user=useSession(),client=useQueryClient();
 const [status,setStatus]=useState('awaiting_approval'),[offset,setOffset]=useState(0),[productOffset,setProductOffset]=useState(0),[selected,setSelected]=useState<Product|null>(null),[detail,setDetail]=useState<Action|null>(null);
 const summary=useQuery({queryKey:['autopilot','status'],queryFn:()=>api<Status>('/v2/autopilot/status'),refetchInterval:60000});
 const products=useQuery({queryKey:['autopilot','readiness',productOffset],queryFn:()=>api<{items:Product[];pagination:PageInfo}>('/v2/autopilot/readiness?offset='+productOffset)});
 const actions=useQuery({queryKey:['autopilot','actions',status,offset],queryFn:()=>api<{items:Action[];pagination:PageInfo}>('/v2/autopilot/actions?'+new URLSearchParams({...(status?{status}:{}),offset:String(offset)})),refetchInterval:30000});
 const refresh=()=>{void client.invalidateQueries({queryKey:['autopilot']});void client.invalidateQueries({queryKey:['tasks']})};
 const check=useMutation({mutationFn:()=>api<CheckResult>('/v2/autopilot/check','POST'),onSuccess:refresh});
 const pause=useMutation({mutationFn:()=>api('/v2/autopilot/pause','POST',{version:summary.data!.control.version,paused:!summary.data!.control.paused}),onSuccess:refresh});
 if(summary.isPending)return <Skeleton/>;
 if(!summary.data)return <ErrorState error={summary.error} retry={()=>void summary.refetch()}/>;
 const data=summary.data;
 return <div className={styles.workspace}>
  <EntityHeader title="Автопилот" description="Прибыль и наличие: готовность ассортимента, правила, решения и подтверждённые результаты" action={<Link className="fat-button fat-button-secondary" href="/operations">Центр команды</Link>}/>
  {summary.error&&<ErrorState error={summary.error} retry={()=>void summary.refetch()}/>}
  <div className={local.kpis}>{['succeeded','awaiting_approval','blocked','uncertain'].map(key=><KpiTile key={key} label={states[key]} value={data.counts[key]??0}/>)}</div>
  <section className={styles.panel}><div className={styles.heading}><div><h2>{data.control.paused?'Новые действия остановлены':'Контроль автоматизации'}</h2><p className={styles.muted}>Проверка уже отправленных команд продолжается при остановке. Новые правила начинают с наблюдения; автоматический режим доступен после {data.shadow_days} дней с неизменными настройками.</p></div>{data.can_configure&&<Button variant={data.control.paused?'primary':'danger'} disabled={pause.isPending} onClick={()=>pause.mutate()}>{data.control.paused?'Возобновить':'Остановить новые действия'}</Button>}</div>
   {data.can_configure&&<div className={styles.actions}><Button variant="secondary" disabled={check.isPending} onClick={()=>check.mutate()}>Проверить правила сейчас</Button><span className={styles.muted}>Проверка формирует решения; исполнением управляет фоновый обработчик.</span></div>}
   {pause.error&&<ErrorState error={pause.error}/>} {check.error&&<ErrorState error={check.error}/>} {check.isSuccess&&<p role="status">Проверка завершена. Решения и готовность обновлены.</p>}{check.data?.results?.filter(result=>result.blocked).map(result=><p key={result.kind+result.provider} role="alert">{labels[result.kind]} · {result.provider.toUpperCase()}: {explain(result.blocked!)}</p>)}
  </section>
  <section className={styles.panel}><h2>Действия</h2><div className={styles.toolbar}><label>Показать<select value={status} onChange={event=>{setStatus(event.target.value);setOffset(0)}}><option value="">Все действия</option>{Object.entries(states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label></div>
   {actions.isPending?<Skeleton/>:actions.error?<ErrorState error={actions.error} retry={()=>void actions.refetch()}/>:actions.data?.items.length?<div className={styles.rows}>{actions.data.items.map(action=><article className={styles.row} key={action.id}><div className={styles.heading}><h3>{action.title}</h3><Badge tone={action.status==='blocked'||action.status==='uncertain'?'warning':'neutral'}>{states[action.status]}</Badge></div><p>{explain(action.reason)}</p><div className={styles.metrics}><span>{labels[action.kind]} · {action.provider.toUpperCase()}</span><span>{new Date(action.created_at).toLocaleString('ru-RU')}</span></div>{action.result.supplier_notified===false&&<p>Заказ создан. Передачу поставщику нужно подтвердить в задаче закупщика.</p>}{action.result.marketplace_slot_booked===false&&<p>План подготовлен. Слот на площадке ещё не забронирован.</p>}<Button variant="secondary" onClick={()=>setDetail(action)}>Открыть решение</Button></article>)}</div>:<EmptyState title="Нет действий в этом состоянии" description="Сохраните правило и выполните проверку. Наблюдение сохраняет решения для оценки до включения исполнения."/>}
   {actions.data&&<Pager page={actions.data.pagination} setOffset={setOffset}/>}
  </section>
  <section className={styles.panel}><h2>Весь ассортимент</h2><p className={styles.muted}>Каждый действующий товар показан, включая позиции без сопоставления. Упаковка переводится во внутренние единицы; отсутствие данных сохраняет причину блокировки.</p>
   {products.isPending?<Skeleton/>:products.error?<ErrorState error={products.error} retry={()=>void products.refetch()}/>:<DataTable data={products.data?.items??[]} label="Готовность ассортимента" stickyColumn="name" mobileCards columns={[
    {id:'name',header:'Товар',enableSorting:false,cell:({row:{original:p}})=><Link className="fat-link" href={'/products/'+encodeURIComponent(p.sku_id)}>{p.name}<small>{p.code}</small></Link>},
    {id:'provider',header:'Площадка',cell:({row:{original:p}})=><Badge>{p.provider?.toUpperCase()||'Кабинет не подключён'}</Badge>},
    {id:'stock',header:'Остаток',cell:({row:{original:p}})=>p.stock??'Остаток неизвестен'},
    {id:'price',header:'Цены',enableSorting:false,cell:({row:{original:p}})=>p.price_reasons.length?p.price_reasons.map(explain).join('; '):'Данные готовы'},
    {id:'supply',header:'Пополнение',enableSorting:false,cell:({row:{original:p}})=>p.supply_reasons.length?p.supply_reasons.map(explain).join('; '):'Данные готовы'},
    {id:'economics',header:'Экономика',enableSorting:false,cell:({row:{original:p}})=>p.provider&&user.permissions.includes('finance.write')?<Button variant="secondary" onClick={()=>setSelected(p)}>{p.economics?'Обновить экономику':'Подтвердить экономику'}</Button>:<span className={styles.muted}>{p.economics?'Подтверждена':'Не подтверждена'}</span>},
   ]}/>}
   {products.data&&<Pager page={products.data.pagination} setOffset={setProductOffset}/>}
  </section>
  {user.permissions.includes('finance.read')&&<FinanceJournal/>}
  {data.can_configure&&<details className={styles.panel}><summary>Правила и бюджеты</summary><Budget key={data.control.version} control={data.control} done={refresh}/><PolicyEditor policies={data.policies} capabilities={data.capabilities} done={refresh}/></details>}
  {selected&&<Dialog open onOpenChange={open=>{if(!open)setSelected(null)}} title={'Экономика · '+selected.name}><EconomicsEditor product={selected} done={()=>{setSelected(null);refresh()}}/></Dialog>}
  {detail&&<Dialog open side onOpenChange={open=>{if(!open)setDetail(null)}} title="Решение автопилота"><ActionDetail initial={detail} canDecide={data.can_configure} done={()=>{setDetail(null);refresh()}}/></Dialog>}
 </div>;
}

function Pager({page,setOffset}:{page:PageInfo;setOffset:(offset:number)=>void}){return <div className={styles.actions}><Button variant="secondary" disabled={!page.offset} onClick={()=>setOffset(Math.max(0,page.offset-page.limit))}>Назад</Button><span>Страница {Math.floor(page.offset/page.limit)+1} · всего {page.total}</span><Button variant="secondary" disabled={!page.has_more} onClick={()=>setOffset(page.offset+page.limit)}>Далее</Button></div>}

function Budget({control,done}:{control:Control;done:()=>void}){
 const [budget,setBudget]=useState(control.daily_budget??'0');
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/pause','POST',{version:control.version,paused:control.paused,daily_budget:budget}),onSuccess:done});
 return <GuardedForm draft={budget} clean={budget===(control.daily_budget??'0')} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" onSubmit={event=>{event.preventDefault();return save.mutateAsync()}} className={styles.form}><h3>Общий дневной бюджет</h3><label>Лимит обязательств, ₽<input required inputMode="decimal" value={budget} onChange={event=>setBudget(event.target.value)}/></label><p className={styles.muted}>Бюджет общий для всех направлений и кабинетов. Неопределённый результат сохраняет резерв до сверки.</p><Button type="submit" disabled={save.isPending}>Сохранить общий бюджет</Button>{save.error&&<ErrorState error={save.error}/>}</GuardedForm>;
}

function PolicyEditor({policies,capabilities,done}:{policies:Policy[];capabilities:Status['capabilities'];done:()=>void}){
 const [kind,setKind]=useState<Kind>('price'),[provider,setProvider]=useState<Provider>('wb');
 const current=policies.find(p=>p.kind===kind&&p.provider===provider);
 return <div className={styles.form}><h3>Правило направления</h3><div className={styles.pair}><label>Направление<select value={kind} onChange={event=>setKind(event.target.value as Kind)}>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><label>Площадка<select value={provider} onChange={event=>setProvider(event.target.value as Provider)}><option value="wb">Wildberries</option><option value="ozon">Ozon</option></select></label></div><RuleForm key={kind+provider+(current?.version??0)} kind={kind} provider={provider} policy={current} capability={capabilities.find(c=>c.kind===kind&&c.provider===provider)} done={done}/></div>;
}

function RuleForm({kind,provider,policy,capability,done}:{kind:Kind;provider:Provider;policy?:Policy;capability?:Status['capabilities'][number];done:()=>void}){
 const [mode,setMode]=useState<Mode>(policy?.mode??'observe'),[settings,setSettings]=useState<Settings>({...defaults,...policy?.settings}),[saved,setSaved]=useState(false);
 const [category,setCategory]=useState(''),[article,setArticle]=useState('commission');
 const categories=useQuery({queryKey:['autopilot','finance-categories',provider],queryFn:()=>api<{items:{category:string;count:number}[]}>('/v2/autopilot/finance-categories?provider='+provider),enabled:kind==='finance'});
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/policies/'+kind+'/'+provider,'PUT',{version:policy?.version??0,mode,settings}),onSuccess:()=>{setSaved(true);done()}});
 const field=(key:keyof Settings,value:string|number)=>{setSaved(false);setSettings(previous=>({...previous,[key]:value}))};
 return <GuardedForm draft={{mode,settings}} clean={saved||mode===(policy?.mode??'observe')&&JSON.stringify(settings)===JSON.stringify({...defaults,...policy?.settings})} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" onSubmit={event=>{event.preventDefault();return save.mutateAsync()}} className={styles.form}>
  <label>Режим<select value={mode} onChange={event=>{setSaved(false);setMode(event.target.value as Mode)}}><option value="observe">Наблюдать</option><option value="approval">Выполнять после согласования</option><option value="auto">Выполнять автоматически в пределах правил</option><option value="disabled">Выключить</option></select></label>
  <p className={styles.muted}>Область: {settings.sku_ids.length?settings.sku_ids.length+' выбранных товаров':'весь действующий ассортимент'}; {settings.account_ids.length?settings.account_ids.length+' выбранных кабинетов':'все кабинеты площадки'}. {policy?'Наблюдение с '+new Date(policy.observed_since).toLocaleDateString('ru-RU')+' · дней с готовыми решениями: '+(policy.observation_days?.length??0)+'/7':''}</p>
  {capability?.external&&!capability.enabled&&<p className={styles.notice}>Внешний исполнитель ещё не подключён. Можно сохранять правила и оценивать решения в наблюдении.</p>}
  <div className={styles.pair}><label>Максимальный возраст цен и остатков, минут<input type="number" required min="15" max="1440" value={settings.fresh_minutes} onChange={event=>field('fresh_minutes',Number(event.target.value))}/></label><label>Полный период продаж, дней<input type="number" required min="7" max="90" value={settings.history_days} onChange={event=>field('history_days',Number(event.target.value))}/></label></div>
  {['price','ads'].includes(kind)&&<div className={styles.pair}><label>Минимальная маржа, %<input required inputMode="decimal" value={settings.min_margin_pct} onChange={event=>field('min_margin_pct',event.target.value)}/></label><label>Максимальный шаг изменения, %<input required inputMode="decimal" value={settings.max_step_pct} onChange={event=>field('max_step_pct',event.target.value)}/></label></div>}
  {['purchase','ads'].includes(kind)&&<label>Бюджет направления в день, ₽<input required inputMode="decimal" value={settings.daily_budget} onChange={event=>field('daily_budget',event.target.value)}/></label>}
  {kind==='ads'&&<div className={styles.pair}><label>Максимальная ДРР, %<input required inputMode="decimal" value={settings.max_drr_pct} onChange={event=>field('max_drr_pct',event.target.value)}/></label><label>Минимальные расходы для оценки, ₽<input required inputMode="decimal" value={settings.min_ad_spend} onChange={event=>field('min_ad_spend',event.target.value)}/></label></div>}
  {['purchase','shipment'].includes(kind)&&<><div className={styles.pair}><label>Целевой запас, дней<input type="number" min="7" max="180" value={settings.target_stock_days} onChange={event=>field('target_stock_days',Number(event.target.value))}/></label><label>Страховой запас, дней<input type="number" min="0" max="90" value={settings.safety_days} onChange={event=>field('safety_days',Number(event.target.value))}/></label></div><label>Минимальный остаточный срок годности, дней<input type="number" min="1" max="730" value={settings.min_shelf_days} onChange={event=>field('min_shelf_days',Number(event.target.value))}/></label></>}
  {kind==='shipment'&&<div className={styles.pair}><label>Откуда<input value={settings.origin_label} onChange={event=>field('origin_label',event.target.value)}/></label><label>Куда<input value={settings.destination_label} onChange={event=>field('destination_label',event.target.value)}/></label></div>}
  {kind==='finance'&&<fieldset><legend>Сопоставление статей источника</legend>{categories.error&&<ErrorState error={categories.error}/>}<div className={styles.pair}><label>Категория из загруженных операций<select value={category} onChange={event=>setCategory(event.target.value)}><option value="">Выберите категорию</option>{categories.data?.items.map(item=><option key={item.category} value={item.category}>{item.category} · {item.count}</option>)}</select></label><label>Статья учёта<select value={article} onChange={event=>setArticle(event.target.value)}>{Object.entries({revenue:'Выручка',returns:'Возвраты',commission:'Комиссия',logistics:'Логистика',storage:'Хранение',ads:'Реклама',other:'Прочее',tax:'Налоги',compensation:'Компенсация'}).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label></div><Button type="button" variant="secondary" disabled={!category} onClick={()=>{setSaved(false);setSettings(previous=>({...previous,finance_map:{...previous.finance_map,[category]:article}}))}}>Назначить статью</Button>{Object.entries(settings.finance_map).map(([source,target])=><p key={source}>{source} → {target} <Button type="button" variant="ghost" onClick={()=>{setSaved(false);setSettings(previous=>({...previous,finance_map:Object.fromEntries(Object.entries(previous.finance_map).filter(([key])=>key!==source))}))}}>Убрать</Button></p>)}</fieldset>}
  <Button type="submit" disabled={save.isPending}>Сохранить правило</Button>{save.error&&<ErrorState error={save.error}/>} {saved&&<p role="status">Правило сохранено.</p>}
 </GuardedForm>;
}

function EconomicsEditor({product,done}:{product:Product;done:()=>void}){
 const current=product.economics;
 const [draft,setDraft]=useState({unit_cost:current?.unit_cost??'',logistics:current?.logistics??'',storage:current?.storage??'',fees_pct:current?.fees_pct??'',ads_pct:current?.ads_pct??'',returns_pct:current?.returns_pct??'',tax_pct:current?.tax_pct??'',valid_from:current?.valid_from??'',valid_until:current?.valid_until??'',source_ref:current?.source_ref??''});
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/economics/'+encodeURIComponent(product.sku_id)+'/'+product.provider,'PUT',{version:current?.version??0,...draft}),onSuccess:done});
 const names:Record<keyof typeof draft,string>={unit_cost:'Себестоимость внутренней единицы, ₽',logistics:'Логистика продажи упаковки, ₽',storage:'Хранение упаковки, ₽',fees_pct:'Комиссии, %',ads_pct:'Реклама, %',returns_pct:'Резерв возвратов, %',tax_pct:'Налоги, %',valid_from:'Действует с',valid_until:'Действует до',source_ref:'Основание всех значений'};
 return <GuardedForm draft={draft} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" className={styles.form} onSubmit={event=>{event.preventDefault();return save.mutateAsync()}}><p>Каждую статью нужно подтвердить. Отсутствие расхода укажите явно числом 0. Себестоимость относится к внутренней единице товара, логистика и хранение — к продаваемой упаковке.</p>{Object.entries(names).map(([key,label])=><label key={key}>{label}<input required type={key.startsWith('valid_')?'date':'text'} inputMode={key.endsWith('_pct')||['unit_cost','logistics','storage'].includes(key)?'decimal':undefined} maxLength={key==='source_ref'?1000:50} value={draft[key as keyof typeof draft]} onChange={event=>setDraft(previous=>({...previous,[key]:event.target.value}))}/></label>)}<Button type="submit" disabled={save.isPending}>Подтвердить экономику</Button>{save.error&&<ErrorState error={save.error}/>}</GuardedForm>;
}

function FinanceJournal(){
 const [open,setOpen]=useState(false);
 const [since,setSince]=useState(()=>new Date(Date.now()-28*86400000).toISOString().slice(0,10));
 const [until,setUntil]=useState(()=>new Date().toISOString().slice(0,10));
 const [period,setPeriod]=useState({since,until});
 const query=useQuery({queryKey:['autopilot','ledger',period.since,period.until],queryFn:()=>api<{articles:Record<string,string>;unclassified:number;known_net:string}>('/v2/autopilot/ledger?'+new URLSearchParams(period)),enabled:open});
 const articleLabels:Record<string,string>={revenue:'Выручка',returns:'Возвраты',commission:'Комиссия',logistics:'Логистика',storage:'Хранение',ads:'Реклама',other:'Прочее',tax:'Налоги',compensation:'Компенсация'};
 return <details className={styles.panel} onToggle={event=>setOpen(event.currentTarget.open)}><summary>Классифицированные финансовые операции</summary><form className={styles.toolbar} onSubmit={event=>{event.preventDefault();if(since&&until&&since<=until)setPeriod({since,until})}}><label>Начало периода<input type="date" required max={until} value={since} onChange={event=>setSince(event.target.value)}/></label><label>Конец периода<input type="date" required min={since} value={until} onChange={event=>setUntil(event.target.value)}/></label><Button type="submit" variant="secondary">Показать период</Button></form>{open&&query.isPending&&<Skeleton/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} {query.data&&<><p>Операций без текущей классификации: {query.data.unclassified}</p><div className={styles.rows}>{Object.entries(query.data.articles).map(([key,amount])=><div className={styles.heading} key={key}><span>{articleLabels[key]??key}</span><strong>{amount} ₽</strong></div>)}</div><p>Сумма классифицированных составляющих: {query.data.known_net} ₽.</p><p className={styles.muted}>Итоговая прибыль подтверждается после сверки выручки, себестоимости и полноты расходов периода.</p><Link className="fat-link" href="/finance">Открыть финансовую сверку</Link></>}</details>;
}

function ActionDetail({initial,canDecide,done}:{initial:Action;canDecide:boolean;done:()=>void}){
 const [note,setNote]=useState('');
 const query=useQuery({queryKey:['autopilot','action',initial.id],queryFn:()=>api<Action>('/v2/autopilot/actions/'+initial.id)});
 const action=query.data??initial;
 const save=useMutation({mutationFn:(decision:'approve'|'cancel'|'retry')=>api('/v2/autopilot/actions/'+action.id+'/'+decision,'POST',{version:action.version,note}),onSuccess:done});
 return <div className={styles.form}>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <h3>{action.title}</h3><Badge>{states[action.status]}</Badge><p>{explain(action.reason)}</p>
  {action.payload.price&&<p>Цена: {action.payload.before} → {action.payload.price} ₽</p>}
  {action.payload.quantity&&<p>Количество: {action.payload.quantity}</p>}
  {action.payload.text&&<blockquote>{action.payload.text}</blockquote>}
  {action.payload.entries?.map((entry,index)=><p key={index}>{entry.article}: {entry.amount} ₽</p>)}
  {action.result.order_id&&<Link className="fat-link" href={'/supply/orders/'+action.result.order_id}>Открыть заказ</Link>}
  {action.result.plan_id&&<Link className="fat-link" href={'/supply/shipments?plan='+action.result.plan_id}>Открыть план поставки</Link>}
  {action.submitted_at&&<p>Отправка начата {new Date(action.submitted_at).toLocaleString('ru-RU')}. Подтверждение результата: {action.result.verified?'получено':'ожидается'}.</p>}
  {canDecide&&!action.submitted_at&&['awaiting_approval','queued','observed','blocked'].includes(action.status)&&<>
   <label>Основание решения<textarea minLength={3} maxLength={1000} value={note} onChange={event=>setNote(event.target.value)}/></label>
   <div className={styles.actions}>
    {action.status==='awaiting_approval'&&<Button disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('approve')}>Согласовать выполнение</Button>}
    {action.status==='blocked'&&<Button variant="secondary" disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('retry')}>Повторить после исправления</Button>}
    <Button variant="danger" disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('cancel')}>Отменить</Button>
   </div>
  </>}
  {save.error&&<ErrorState error={save.error}/>}</div>;
}
