'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,Badge,Skeleton,ErrorState,Select,DateInput} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {GuardedForm} from '../../ui/FormGuard';
import {type Kind,type Provider,type Mode,type Settings,type Policy,type Control,type Status,type Product,type Action,labels,states,defaults,explain} from './model';
import styles from '../discovery/Research.module.css';
import {HelpHeading,HelpField} from '../../ui/ContextHelp';

export function Budget({control,done}:{control:Control;done:()=>void}){
 const [budget,setBudget]=useState(control.daily_budget??'0');
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/pause','POST',{version:control.version,paused:control.paused,daily_budget:budget}),onSuccess:done});
 return <GuardedForm draft={budget} clean={budget===(control.daily_budget??'0')} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" onSubmit={event=>{event.preventDefault();return save.mutateAsync()}} className={styles.form}><HelpHeading as="h3" help={{id:'autopilot-autopilot-editors.76fb01d5'}}>Общий дневной бюджет</HelpHeading><HelpField help={{id:'autopilot.budget'}}>Лимит обязательств, ₽<input required inputMode="decimal" value={budget} onChange={event=>setBudget(event.target.value)}/></HelpField><p className={styles.muted}>Бюджет общий для всех направлений и кабинетов. Неопределённый результат сохраняет резерв до сверки.</p><Button type="submit" disabled={save.isPending}>Сохранить общий бюджет</Button>{save.error&&<ErrorState error={save.error}/>}</GuardedForm>;
}

export function PolicyEditor({policies,capabilities,done}:{policies:Policy[];capabilities:Status['capabilities'];done:()=>void}){
 const [kind,setKind]=useState<Kind>('price'),[provider,setProvider]=useState<Provider>('wb');
 const current=policies.find(p=>p.kind===kind&&p.provider===provider);
 return <div className={styles.form}><HelpHeading as="h3" help={{id:'autopilot-autopilot-editors.f0442873'}}>Правило направления</HelpHeading><div className={styles.pair}><Select label="Направление" value={kind} onChange={event=>setKind(event.target.value as Kind)}>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select><Select label="Площадка" value={provider} onChange={event=>setProvider(event.target.value as Provider)}><option value="wb">WB</option><option value="ozon">Ozon</option></Select></div><RuleForm key={kind+provider+(current?.version??0)} kind={kind} provider={provider} policy={current} capability={capabilities.find(c=>c.kind===kind&&c.provider===provider)} done={done}/></div>;
}

function RuleForm({kind,provider,policy,capability,done}:{kind:Kind;provider:Provider;policy?:Policy;capability?:Status['capabilities'][number];done:()=>void}){
 const [mode,setMode]=useState<Mode>(policy?.mode??'observe'),[settings,setSettings]=useState<Settings>({...defaults,...policy?.settings}),[saved,setSaved]=useState(false);
 const [category,setCategory]=useState(''),[article,setArticle]=useState('commission'),[notice,inline]=useNotice();
 const categories=useQuery({queryKey:['autopilot','finance-categories',provider],queryFn:()=>api<{items:{category:string;count:number}[]}>('/v2/autopilot/finance-categories?provider='+provider),enabled:kind==='finance'});
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/policies/'+kind+'/'+provider,'PUT',{version:policy?.version??0,mode,settings}),onSuccess:()=>{setSaved(true);notice('Правило сохранено.');done()}});
 const field=(key:keyof Settings,value:string|number)=>{setSaved(false);setSettings(previous=>({...previous,[key]:value}))};
 return <GuardedForm draft={{mode,settings}} clean={saved||mode===(policy?.mode??'observe')&&JSON.stringify(settings)===JSON.stringify({...defaults,...policy?.settings})} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" onSubmit={event=>{event.preventDefault();return save.mutateAsync()}} className={styles.form}>
  <Select help={{id:'autopilot.mode'}} label="Режим" value={mode} onChange={event=>{setSaved(false);setMode(event.target.value as Mode)}}><option value="observe">Наблюдать</option><option value="approval">Выполнять после согласования</option><option value="auto">Выполнять автоматически в пределах правил</option><option value="disabled">Выключить</option></Select>
  <p className={styles.muted}>Область: {settings.sku_ids.length?settings.sku_ids.length+' выбранных товаров':'весь действующий ассортимент'}; {settings.account_ids.length?settings.account_ids.length+' выбранных кабинетов':'все кабинеты площадки'}. {policy?'Наблюдение с '+new Date(policy.observed_since).toLocaleDateString('ru-RU')+' · дней с готовыми решениями: '+(policy.observation_days?.length??0)+'/7':''}</p>
  {capability?.external&&!capability.enabled&&<p className={styles.notice}>Внешний исполнитель ещё не подключён. Можно сохранять правила и оценивать решения в наблюдении.</p>}
  <div className={styles.pair}><HelpField help={{id:'autopilot.freshness'}}>Максимальный возраст цен и остатков, минут<input type="number" required min="15" max="1440" value={settings.fresh_minutes} onChange={event=>field('fresh_minutes',Number(event.target.value))}/></HelpField><HelpField help={{id:'autopilot.history'}}>Полный период продаж, дней<input type="number" required min="7" max="90" value={settings.history_days} onChange={event=>field('history_days',Number(event.target.value))}/></HelpField></div>
  {['price','ads'].includes(kind)&&<div className={styles.pair}><HelpField help={{id:'autopilot.margin'}}>Минимальная маржа, %<input required inputMode="decimal" value={settings.min_margin_pct} onChange={event=>field('min_margin_pct',event.target.value)}/></HelpField><HelpField help={{id:'autopilot.step'}}>Максимальный шаг изменения, %<input required inputMode="decimal" value={settings.max_step_pct} onChange={event=>field('max_step_pct',event.target.value)}/></HelpField></div>}
  {['purchase','ads'].includes(kind)&&<HelpField help={{id:'autopilot.direction-budget'}}>Бюджет направления в день, ₽<input required inputMode="decimal" value={settings.daily_budget} onChange={event=>field('daily_budget',event.target.value)}/></HelpField>}
  {kind==='ads'&&<div className={styles.pair}><HelpField help={{id:'autopilot.drr'}}>Максимальная ДРР, %<input required inputMode="decimal" value={settings.max_drr_pct} onChange={event=>field('max_drr_pct',event.target.value)}/></HelpField><HelpField help={{id:'autopilot.min-spend'}}>Минимальные расходы для оценки, ₽<input required inputMode="decimal" value={settings.min_ad_spend} onChange={event=>field('min_ad_spend',event.target.value)}/></HelpField></div>}
  {['purchase','shipment'].includes(kind)&&<><div className={styles.pair}><HelpField help={{id:'autopilot.target-stock'}}>Целевой запас, дней<input type="number" min="7" max="180" value={settings.target_stock_days} onChange={event=>field('target_stock_days',Number(event.target.value))}/></HelpField><HelpField help={{id:'autopilot.safety'}}>Страховой запас, дней<input type="number" min="0" max="90" value={settings.safety_days} onChange={event=>field('safety_days',Number(event.target.value))}/></HelpField></div><HelpField help={{id:'autopilot.shelf'}}>Минимальный остаточный срок годности, дней<input type="number" min="1" max="730" value={settings.min_shelf_days} onChange={event=>field('min_shelf_days',Number(event.target.value))}/></HelpField></>}
  {kind==='shipment'&&<div className={styles.pair}><label>Откуда<input value={settings.origin_label} onChange={event=>field('origin_label',event.target.value)}/></label><label>Куда<input value={settings.destination_label} onChange={event=>field('destination_label',event.target.value)}/></label></div>}
  {kind==='finance'&&<fieldset><legend>Сопоставление статей источника</legend>{categories.error&&<ErrorState error={categories.error}/>}<div className={styles.pair}><Select label="Категория из загруженных операций" value={category} onChange={event=>setCategory(event.target.value)}><option value="">Выберите категорию</option>{categories.data?.items.map(item=><option key={item.category} value={item.category}>{item.category} · {item.count}</option>)}</Select><Select label="Статья учёта" value={article} onChange={event=>setArticle(event.target.value)}>{Object.entries({revenue:'Выручка',returns:'Возвраты',commission:'Комиссия',logistics:'Логистика',storage:'Хранение',ads:'Реклама',other:'Прочее',tax:'Налоги',compensation:'Компенсация'}).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select></div><Button type="button" variant="secondary" disabled={!category} onClick={()=>{setSaved(false);setSettings(previous=>({...previous,finance_map:{...previous.finance_map,[category]:article}}))}}>Назначить статью</Button>{Object.entries(settings.finance_map).map(([source,target])=><p key={source}>{source} → {target} <Button type="button" variant="ghost" onClick={()=>{setSaved(false);setSettings(previous=>({...previous,finance_map:Object.fromEntries(Object.entries(previous.finance_map).filter(([key])=>key!==source))}))}}>Убрать</Button></p>)}</fieldset>}
  <Button type="submit" disabled={save.isPending}>Сохранить правило</Button>{save.error&&<ErrorState error={save.error}/>} {inline}
 </GuardedForm>;
}

export function EconomicsEditor({product,done}:{product:Product;done:()=>void}){
 const current=product.economics;
 const [draft,setDraft]=useState({unit_cost:current?.unit_cost??'',logistics:current?.logistics??'',storage:current?.storage??'',fees_pct:current?.fees_pct??'',ads_pct:current?.ads_pct??'',returns_pct:current?.returns_pct??'',tax_pct:current?.tax_pct??'',valid_from:current?.valid_from??'',valid_until:current?.valid_until??'',source_ref:current?.source_ref??''});
 const save=useMutation({mutationFn:()=>api('/v2/autopilot/economics/'+encodeURIComponent(product.sku_id)+'/'+product.provider,'PUT',{version:current?.version??0,...draft}),onSuccess:done});
 const names:Record<keyof typeof draft,string>={unit_cost:'Себестоимость внутренней единицы, ₽',logistics:'Логистика продажи упаковки, ₽',storage:'Хранение упаковки, ₽',fees_pct:'Комиссии, %',ads_pct:'Реклама, %',returns_pct:'Резерв возвратов, %',tax_pct:'Налоги, %',valid_from:'Действует с',valid_until:'Действует до',source_ref:'Основание всех значений'};
 return <GuardedForm draft={draft} busy={save.isPending} error={save.error} reviewHref="/operations/autopilot" className={styles.form} onSubmit={event=>{event.preventDefault();return save.mutateAsync()}}><p>Каждую статью нужно подтвердить. Отсутствие расхода укажите явно числом 0. Себестоимость относится к внутренней единице товара, логистика и хранение — к продаваемой упаковке.</p>{Object.entries(names).map(([key,label])=><label key={key}>{label}<input required type={key.startsWith('valid_')?'date':'text'} inputMode={key.endsWith('_pct')||['unit_cost','logistics','storage'].includes(key)?'decimal':undefined} maxLength={key==='source_ref'?1000:50} value={draft[key as keyof typeof draft]} onChange={event=>setDraft(previous=>({...previous,[key]:event.target.value}))}/></label>)}<Button type="submit" disabled={save.isPending}>Подтвердить экономику</Button>{save.error&&<ErrorState error={save.error}/>}</GuardedForm>;
}

export function FinanceJournal(){
 const [open,setOpen]=useState(false);
 const [since,setSince]=useState(()=>new Date(Date.now()-28*86400000).toISOString().slice(0,10));
 const [until,setUntil]=useState(()=>new Date().toISOString().slice(0,10));
 const [period,setPeriod]=useState({since,until});
 const query=useQuery({queryKey:['autopilot','ledger',period.since,period.until],queryFn:()=>api<{articles:Record<string,string>;unclassified:number;known_net:string}>('/v2/autopilot/ledger?'+new URLSearchParams(period)),enabled:open});
 const articleLabels:Record<string,string>={revenue:'Выручка',returns:'Возвраты',commission:'Комиссия',logistics:'Логистика',storage:'Хранение',ads:'Реклама',other:'Прочее',tax:'Налоги',compensation:'Компенсация'};
 return <details className={styles.panel} onToggle={event=>setOpen(event.currentTarget.open)}><summary>Классифицированные финансовые операции</summary><form className={styles.toolbar} onSubmit={event=>{event.preventDefault();if(since&&until&&since<=until)setPeriod({since,until})}}><DateInput label="Начало периода" type="date" required max={until} value={since} onChange={event=>setSince(event.target.value)}/><DateInput label="Конец периода" type="date" required min={since} value={until} onChange={event=>setUntil(event.target.value)}/><Button type="submit" variant="secondary">Показать период</Button></form>{open&&query.isPending&&<Skeleton/>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>} {query.data&&<><p>Операций без текущей классификации: {query.data.unclassified}</p><div className={styles.rows}>{Object.entries(query.data.articles).map(([key,amount])=><div className={styles.heading} key={key}><span>{articleLabels[key]??key}</span><strong>{amount} ₽</strong></div>)}</div><p>Сумма классифицированных составляющих: {query.data.known_net} ₽.</p><p className={styles.muted}>Итоговая прибыль подтверждается после сверки выручки, себестоимости и полноты расходов периода.</p><Link className="fat-link" href="/finance">Открыть финансовую сверку</Link></>}</details>;
}

export function ActionDetail({initial,canDecide,done}:{initial:Action;canDecide:boolean;done:()=>void}){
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
   <HelpField help={{id:'autopilot.reason'}}>Основание решения<textarea minLength={3} maxLength={1000} value={note} onChange={event=>setNote(event.target.value)}/></HelpField>
   <div className={styles.actions}>
    {action.status==='awaiting_approval'&&<Button disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('approve')}>Согласовать выполнение</Button>}
    {action.status==='blocked'&&<Button variant="secondary" disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('retry')}>Повторить после исправления</Button>}
    <Button variant="danger" disabled={save.isPending||note.trim().length<3||query.isFetching||!!query.error} onClick={()=>save.mutate('cancel')}>Отменить</Button>
   </div>
  </>}
  {save.error&&<ErrorState error={save.error}/>}</div>;
}
