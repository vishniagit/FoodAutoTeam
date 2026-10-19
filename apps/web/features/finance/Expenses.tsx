'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {ArrowDownLeft,ArrowUpRight,ChartNoAxesCombined,CircleHelp,Info,Plus} from 'lucide-react';
import {api} from '../../lib/api';
import {Button,EmptyState,EntityHeader,ErrorState,Skeleton,Badge} from '../../ui';
import {MetricTiles} from '../../ui/OverviewTiles';
import {PeriodPicker,usePeriod} from '../../ui/PeriodPicker';
import {SearchInput} from '../../ui/SearchInput';
import Link from 'next/link';
import {useSession} from '../workspace/AppShell';
import {FinancialChart} from './FinancialChart';
import s from './FinanceModules.module.css';
type ExpenseData={since:string;until:string;total:string;articles:{key:string;label:string;amount:string;unknown?:boolean}[];summary?:{debits:string;credits:string;net_expense:string;operations:number;unmatched:number};unmatched:number;imports:{id:string;source:string;channel:string;account:string;revision:number;rows:number;unmatched:number;updated_at:string}[];policies:unknown[]};
const ARTICLES={other:'Прочие расходы',ads:'Реклама',logistics:'Логистика',storage:'Хранение',commission:'Комиссия',penalty:'Штрафы',cost:'Себестоимость продаж',returns:'Возвраты'};
const money=(value:string|number)=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',minimumFractionDigits:0,maximumFractionDigits:2}).format(Number(value));
const today=()=>new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
const date=(value:string)=>new Date(value.length===10?value+'T12:00:00':value).toLocaleDateString('ru-RU');
/** Manual expenses use the existing versioned ledger import, one report per entry. */
export function expensePayload(v:{day:string;amount:string;article:string;document:string},id:string){
 const value=v.amount.trim().replace(',','.');
 if(!/^\d{1,12}(\.\d{1,2})?$/.test(value)||Number(value)<=0)throw new Error('Укажите положительную сумму, не более двух знаков после запятой.');
 if(v.document.trim().length<3)throw new Error('Укажите документ или основание расхода: минимум 3 символа.');
 const [whole,fraction='']=value.split('.'),amount='-'+whole+'.'+fraction.padEnd(2,'0');
 return {source_key:v.document.trim().slice(0,60)+' · '+id,channel:'manual',account:'Общие расходы',control_total:amount,rows:[{source_id:id,day:v.day,article:v.article,amount,quantity:0}]};
}
export function Expenses(){
 const user=useSession(),period=usePeriod(),client=useQueryClient();
 const [tab,setTab]=useState('overview'),[search,setSearch]=useState(''),[open,setOpen]=useState(false),[message,setMessage]=useState('');
 const q=useQuery({queryKey:['expenses',period],queryFn:()=>api<ExpenseData>('/v2/finance/expenses?'+period.replace(/^&/,''))});
 const write=user.permissions.includes('finance.write'),data=q.data;
 const changeTab=(value:string)=>{setTab(value);setSearch('')};
 const reports=(data?.imports??[]).filter(r=>textMatches(search,r.source,r.channel,r.account));
 return <><EntityHeader title="Расходы" description="Списания, компенсации и источники финансовых операций" action={<div className="fat-row"><PeriodPicker/>{write&&<Button onClick={()=>{setMessage('');setOpen(true)}}><Plus size={16} aria-hidden="true"/> Добавить расход</Button>}</div>}/>
 <div className={s.workspace}>
  <div className={s.toolbar}><div className={s.tabs} role="group" aria-label="Разделы расходов">{[['overview','Обзор'],['sources','Источники'],['rules','Правила разнесения']].map(([key,label])=><button key={key} type="button" aria-pressed={tab===key} onClick={()=>changeTab(key)}>{label}</button>)}</div>{data&&<span className={s.muted}>{date(data.since)} — {date(data.until)}</span>}</div>
  {message&&<div className={s.notice} data-tone="success" role="status">{message}</div>}
  {q.isPending?<Skeleton/>:q.error?<ErrorState error={q.error} retry={()=>{void q.refetch()}}/>:data&&<>
   {tab==='overview'&&<>
    <MetricTiles items={[
     {label:'Списания',value:money(data.summary?.debits??data.articles.reduce((sum,a)=>sum+Math.max(0,-Number(a.amount)),0)),icon:ArrowUpRight,tone:'blue',note:'Все отрицательные операции без выручки'},
     {label:'Компенсации и сторно',value:money(data.summary?.credits??data.articles.reduce((sum,a)=>sum+Math.max(0,Number(a.amount)),0)),icon:ArrowDownLeft,tone:'mint',note:'Положительные движения без выручки'},
     {label:'Расходы после корректировок',value:money(data.summary?.net_expense??-Number(data.total)),icon:ChartNoAxesCombined,tone:'violet',note:'Списания минус компенсации и сторно'},
     {label:'Требуют разнесения',value:data.summary?.unmatched??'—',icon:CircleHelp,tone:data.summary?.unmatched?'amber':'slate',note:'Операции с неизвестной статьёй за период'},
    ]}/>
    {data.summary?.unmatched? <div className={s.notice} data-tone="warning"><CircleHelp size={16} aria-hidden="true"/><span>Есть операции с неизвестной статьёй. Проверьте источники и правила; сохранение правила само по себе не меняет уже загруженный реестр. <Button variant="ghost" size="small" onClick={()=>changeTab('rules')}>Открыть правила</Button></span></div>:null}
    {data.articles.length?<div className={s.grid}><FinancialChart title="Расходы по статьям" description="Итог по каждой статье за выбранный период" precision={2} rows={[...data.articles].sort((a,b)=>Math.abs(Number(b.amount))-Math.abs(Number(a.amount))).map(a=>({name:a.label,amount:Number(a.amount),color:Number(a.amount)>0?'var(--ds-success)':'var(--ds-info)'}))} note="Отрицательные суммы — списания, положительные — компенсации и сторно. Внутри статьи движения свёрнуты."/>
     <section className={s.panel} data-ui="panel"><h2 data-ui="section-title">Состав расходов</h2><ul className={s.breakdown}>{data.articles.map(a=><li key={a.key}><span>{a.label}{a.unknown&&<small>Неизвестная статья · требуется правило</small>}</span><b>{money(a.amount)}</b></li>)}</ul><p className={s.muted}>Итог со знаком реестра: {money(data.total)}{data.summary&&` · операций: ${data.summary.operations}`}</p></section></div>
     :<EmptyState title="За период расходов нет" description="Добавьте расход вручную или выберите период, в котором уже загружены финансовые операции." action={write?<Button onClick={()=>setOpen(true)}>Добавить первый расход</Button>:undefined}/>}
   </>}
   {tab==='sources'&&<section className={s.panel} data-ui="panel"><div className={s.toolbar}><div><h2 data-ui="section-title">Источники операций</h2><p className={s.muted}>Последние 50 загрузок за всё время. Период выше применяется к обзору, а не к этому списку.</p></div><SearchInput className={s.search} label="Поиск источника расходов" placeholder="Документ, канал, счёт" value={search} onValueChange={setSearch}/></div>
    <ListCount shown={reports.length} total={data.imports.length}/>
    {reports.length?<div className={s.table} role="region" aria-label="Источники расходов" tabIndex={0}><table><thead><tr><th>Документ / отчёт</th><th>Источник</th><th>Строк</th><th>Без статьи</th><th>Загружен</th></tr></thead><tbody>{reports.map(r=><tr key={r.id}><td>{r.source}<small>Версия {r.revision}</small></td><td>{r.channel==='manual'?'Вручную':r.channel}<small>{r.account||'Без счёта'}</small></td><td>{r.rows}</td><td>{r.unmatched?<Badge tone="warning">{r.unmatched}</Badge>:'0'}</td><td>{date(r.updated_at)}</td></tr>)}</tbody></table></div>:<EmptyState title={search?'Источники не найдены':'Загрузок пока нет'} description={search?'Измените запрос или очистите поиск.':'После добавления расхода здесь появится его документ и версия загрузки.'} action={search?<Button variant="secondary" onClick={()=>setSearch('')}>Сбросить поиск</Button>:undefined}/>}</section>}
   {tab==='rules'&&<><div className={s.notice}><Info size={16} aria-hidden="true"/><span>Правила переводят названия статей источника в статьи приложения. Здесь можно проверить выбранные данные и сохранить отдельный результат разнесения; финансовый реестр автоматически не перезаписывается.</span></div><Link className="fat-button fat-button-secondary" href="/tools/finance-mapping">Открыть правила разнесения</Link></>}
   <details className={s.panel}><summary>Как работать с расходами</summary><ol><li>Выберите период и проверьте списания, компенсации и итог.</li><li>Добавьте общий расход: дата, статья, положительная сумма и документ. Знак списания приложение поставит само.</li><li>В «Источниках» найдите документ и проверьте загрузку; неизвестные статьи разберите в «Правилах разнесения».</li></ol><p className={s.muted}>Обзор использует финансовый реестр. Черновики себестоимости партий и распределения общих счетов сюда автоматически не попадают. Расходы без SKU не распределяются на товары. Это расходы по датам операций, а не календарь денежных платежей.</p></details>
  </>}
 </div><Dialog open={open} onOpenChange={setOpen} title="Добавить расход">{open&&<ExpenseForm done={day=>{setOpen(false);setMessage('Расход сохранён'+(data&&(day<data.since||day>data.until)?'. Дата вне выбранного периода — измените период, чтобы увидеть его в обзоре.':'.'));void client.invalidateQueries({queryKey:['expenses']});void client.invalidateQueries({queryKey:['finance']});}}/>}</Dialog></>;
}
function ExpenseForm({done}:{done:(day:string)=>void}){
 const [v,setV]=useState({day:today(),article:'other',amount:'',document:''}),[id,setId]=useState(()=>crypto.randomUUID());
 const [payload,setPayload]=useState<ReturnType<typeof expensePayload>|null>(null),[validation,setValidation]=useState('');
 const save=useMutation({mutationFn:(body:ReturnType<typeof expensePayload>)=>api('/ledger/import','POST',body),onSuccess:(_,body)=>done(body.rows[0].day)});
 const status=(save.error as {status?:number}|null)?.status,correctable=status===400||status===422;
 return <GuardedForm uncertainResult={!!payload&&!!save.error&&!correctable} draft={v} busy={save.isPending} error={save.error} reviewHref={"/finance/expenses"} className={s.form} onSubmit={e=>{e.preventDefault();try{const body=payload??expensePayload(v,id);setPayload(body);setValidation('');return save.mutateAsync(body)}catch(error){setValidation((error as Error).message)}}}>
  <p className={s.muted}>Общий расход компании без привязки к товару. Для каждой записи сохраняется отдельный документ в финансовом реестре.</p>
  <fieldset disabled={!!payload}><div className={s.pair}><label>Дата операции<input type="date" required max={today()} value={v.day} onChange={e=>setV({...v,day:e.target.value})}/></label><label>Статья<select value={v.article} onChange={e=>setV({...v,article:e.target.value})}>{Object.entries(ARTICLES).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label></div>
   <label>Сумма расхода, ₽<input inputMode="decimal" required value={v.amount} onChange={e=>setV({...v,amount:e.target.value})} placeholder="Например, 2500,00"/></label><label>Документ или основание<input required minLength={3} maxLength={60} value={v.document} onChange={e=>setV({...v,document:e.target.value})} placeholder="Счёт № 118 · доставка"/></label>
  </fieldset>{validation&&<p role="alert">{validation}</p>}{save.error&&<><ErrorState error={save.error}/><p className={s.muted}>Повтор отправит ту же запись с тем же идентификатором: повторная загрузка не создаст дубль.</p></>}
  {correctable&&<Button type="button" variant="secondary" onClick={()=>{setPayload(null);setId(crypto.randomUUID());save.reset()}}>Исправить данные</Button>}
  <Button type="submit" disabled={save.isPending}>{save.isPending?'Сохранение…':save.error?'Повторить сохранение':'Сохранить расход'}</Button>
 </GuardedForm>;
}
