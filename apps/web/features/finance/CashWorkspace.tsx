'use client';
import {useMemo,useState} from 'react';
import type {ColumnDef} from '@tanstack/react-table';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EmptyState,ErrorState,Select,Skeleton} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {GuardedDialog} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {ListCount} from '../../ui/ListToolbar';
import {MobileRecordCard,MobileRecordList} from '../../ui/MobileList';
import {DataTable} from '../../ui/DataTable';
import {usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import {FinancialChart} from './FinancialChart';
import {CashOperationForm} from './CashOperationForm';
import {CashImports} from './CashImports';
import {CashPayouts} from './CashPayouts';
import {CashPasteForm,CashRecurringForm} from './CashEntryTools';
import {CashOpeningBalance} from './CashOpeningBalance';
import {cashKinds,cashMoney,cashRoot,cashSum,type CashAnalytics,type CashDictionary,type CashJournal,type CashOperation} from './cash';
import s from './CashWorkspace.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
export type CashMode='journal'|'matrix'|'cashflow'|'imports'|'review'|'payouts';

export function CashWorkspace({mode,createOpen=false,onCreateClose}:{mode:CashMode;createOpen?:boolean;onCreateClose?:()=>void}){
 const user=useSession(),client=useQueryClient(),period=usePeriod(),write=user.permissions.includes('finance.write');
 const scope=JSON.stringify([user.id,user.tenant_id,user.demo,user.permissions]);
 const dictionary=useQuery({queryKey:['cash',scope,'dictionary'],queryFn:()=>api<CashDictionary>(cashRoot+'/dictionary')});
 const [dialog,setDialog]=useState<'expense'|'recurring'|'paste'|CashOperation|null>(null),[notice,inline]=useNotice();
 const refresh=()=>{void client.invalidateQueries({queryKey:['cash']});void client.invalidateQueries({queryKey:['finance-overview']})};
 const close=()=>{setDialog(null);onCreateClose?.();refresh()};
 const done=()=>{notice('Данные сохранены.');close();refresh()};
 if(dictionary.isPending)return <Skeleton/>;
 if(dictionary.error||!dictionary.data)return <ErrorState error={dictionary.error} retry={()=>void dictionary.refetch()}/>;
 const d=dictionary.data;
 return <div className={s.workspace} data-sensitive="bank-ledger">
  {write&&<div className={s.actions}><Button onClick={()=>setDialog('expense')}>Добавить операцию</Button><Button variant="secondary" onClick={()=>setDialog('recurring')}>Повторяющийся платёж</Button><Button variant="secondary" onClick={()=>setDialog('paste')}>Вставить из Excel</Button></div>}
  {!d.payroll_access&&<p className={s.muted}>Зарплатные операции доступны по отдельному личному допуску.</p>}
  {inline}
  {mode==='review'&&<HelpHeading as="h2" help={{id:'cash.review'}}>Операции на проверке</HelpHeading>}
  {(mode==='journal'||mode==='review')&&<Journal key={mode+scope} review={mode==='review'} dictionary={d} period={period} scope={scope} write={write} edit={setDialog} refresh={refresh}/>}
  {(mode==='matrix'||mode==='cashflow')&&<Analytics mode={mode} period={period} scope={scope} canConfirm={write&&d.payroll_access}/>}
  {mode==='imports'&&<CashImports scope={scope} write={write} dictionary={d} onApplied={refresh}/>}
  {mode==='payouts'&&<CashPayouts scope={scope} write={write} onDone={refresh}/>}
  <GuardedDialog open={write&&(!!dialog||createOpen)} onOpenChange={open=>{if(!open)close()}} title={dialog==='recurring'?'Повторяющийся платёж':dialog==='paste'?'Вставка операций из Excel':dialog&&typeof dialog==='object'?'Редактирование операции':'Быстрый расход'}>
   {dialog==='recurring'?<CashRecurringForm dictionary={d} onDone={done}/>:dialog==='paste'?<CashPasteForm dictionary={d} onDone={done}/>:write&&(!!dialog||createOpen)?<CashOperationForm key={typeof dialog==='object'&&dialog?dialog.id:'new'} dictionary={d} operation={typeof dialog==='object'&&dialog?dialog:undefined} onDone={done}/>:null}
  </GuardedDialog>
 </div>;
}

function Journal({review,dictionary,period,scope,write,edit,refresh}:{review:boolean;dictionary:CashDictionary;period:string;scope:string;write:boolean;edit:(row:CashOperation)=>void;refresh:()=>void}){
 const [search,setSearch]=useState(''),[account,setAccount]=useState(''),[category,setCategory]=useState(''),[kind,setKind]=useState(''),[page,setPage]=useState({key:'',offset:0}),[remove,setRemove]=useState<CashOperation|null>(null);
 const key=[search,account,category,kind,period].join('|'),offset=page.key===key?page.offset:0;
 const query=useQuery({queryKey:['cash',scope,'journal',review,key,offset],queryFn:({signal})=>api<CashJournal>(cashRoot+'?'+new URLSearchParams({q:search,account,category,kind,review:String(review),offset:String(offset)})+period,'GET',undefined,{signal})});
 const deletion=useMutation({mutationFn:(row:CashOperation)=>api(cashRoot+'/operations/'+row.id+'?version='+row.version,'DELETE'),onSuccess:()=>{setRemove(null);refresh()}});
 const reset=()=>{setSearch('');setAccount('');setCategory('');setKind('');setPage({key:'',offset:0})};
 return <section className={s.workspace} aria-label={review?'Операции на проверке':'Журнал движения денег'}>
  <div className={s.toolbar}><SearchInput label="Поиск операции" placeholder="Контрагент или назначение" value={search} onValueChange={setSearch}/><Select label="Счёт операций" value={account} onChange={event=>setAccount(event.target.value)}><option value="">Все счета</option>{dictionary.accounts.map(a=><option key={a.code} value={a.code}>{a.name}</option>)}</Select><Select label="Статья операций" value={category} onChange={event=>setCategory(event.target.value)}><option value="">Все статьи</option>{dictionary.categories.map(c=><option key={c.code} value={c.code}>{c.name}</option>)}</Select><Select label="Назначение операций" value={kind} onChange={event=>setKind(event.target.value)}><option value="">Все назначения</option>{Object.entries(cashKinds).filter(([key])=>key!=='salary'||dictionary.payroll_access).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select></div>
  {(search||account||category||kind)&&<Button variant="secondary" onClick={reset}>Сбросить фильтры операций</Button>}
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {offset>0?<p className={s.muted} role="status">Операции {offset+1}–{offset+query.data.items.length} из {query.data.count}</p>:<ListCount shown={query.data.items.length} total={query.data.count}/>}
   {!!query.data.protected_review_count&&<p className={s.warning}>Владелец должен проверить ещё {query.data.protected_review_count} строк импорта. Они скрыты до разнесения, поскольку могут содержать зарплатные данные.</p>}
   {query.data.items.length?<MobileRecordList>{query.data.items.map(row=><MobileRecordCard key={row.id} title={row.counterparty||row.category||'Без статьи'} identity={<>{row.paid_on} · {dictionary.accounts.find(a=>a.code===row.account)?.name??row.account}{row.planned?' · План':''}{row.review?' · Требует проверки':''}</>} metrics={[{label:row.direction==='in'?'Поступление':'Платёж',help:{id:'cash.payment',context:{value:row.amount,unit:'money',source:'Журнал операций по дате '+row.paid_on}},value:(row.direction==='in'?'+':'−')+cashMoney(row.amount)},{label:'Статья',value:row.category||'Без статьи'},{label:'Начисление',value:row.period.slice(0,7),help:{id:'cash.accrual'}}]}>
    <p>Назначение: {cashKinds[row.kind]??row.kind}</p>{row.note&&<p>{row.note}</p>}{row.vat&&<p>НДС: {cashMoney(row.vat)}</p>}
    {!!Object.keys(row.source).length&&<p className={s.muted}>Источник: {String(row.source.sheet??'Импорт')} · строка {String(row.source.line??row.source.source_line??'—')}</p>}
    <CashAttachments identity={row.id} scope={scope}/>
    <CashHistory identity={row.id} scope={scope}/>
    {write&&row.planned&&!row.links.settled_by&&<CashSettle operation={row} scope={scope} onDone={refresh}/>}
    {row.links.settled_by&&<p>План закрыт фактической оплатой.</p>}{row.links.closes_plan&&<p>Оплата закрывает плановый платёж.</p>}
    {write&&<div className={s.actions}><Button variant="secondary" onClick={()=>edit(row)}>{review?'Разнести операцию':'Изменить'}</Button><Button variant="ghost" onClick={()=>setRemove(row)}>Удалить</Button></div>}
   </MobileRecordCard>)}</MobileRecordList>:<EmptyState title={review?'Операций на проверке нет':'Операций за период нет'} description="Измените период или фильтры. Новую выписку можно проверить на вкладке «Выписка»."/>}
   {(offset>0||query.data.has_more)&&<div className={s.actions}><Button variant="secondary" disabled={!offset} onClick={()=>setPage({key,offset:Math.max(0,offset-15)})}>Предыдущие операции</Button>{query.data.has_more&&<Button variant="secondary" onClick={()=>setPage({key,offset:offset+15})}>Следующие 15 операций</Button>}</div>}
  </>}
  <GuardedDialog open={!!remove} onOpenChange={open=>{if(!open&&!deletion.isPending)setRemove(null)}} title="Удалить операцию?">{remove&&<div data-sensitive="bank-operation"><p>Операция на {cashMoney(remove.amount)} будет исключена из журнала и итогов. История сохранится.</p>{deletion.error&&<ErrorState error={deletion.error}/>}<Button disabled={deletion.isPending} onClick={()=>deletion.mutate(remove)}>Удалить операцию</Button></div>}</GuardedDialog>
 </section>;
}

function CashAttachments({identity,scope}:{identity:string;scope:string}){
 const [open,setOpen]=useState(false);
 const query=useQuery({queryKey:['cash',scope,'attachments',identity],queryFn:()=>api<{attachments:{id:string;file_name:string}[]}>('/attachments/cash_operation/'+identity),enabled:open});
 return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>Чеки и документы</summary>{open&&(query.isPending?<p>Загружаем документы…</p>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data?.attachments.length?<ul className={s.months}>{query.data.attachments.map(file=><li key={file.id}><a className="fat-link" href={'/api/attachments/'+file.id+'/download'} download>{file.file_name}</a></li>)}</ul>:<p className={s.muted}>Вложений пока нет. Чек можно добавить при редактировании операции.</p>)}</details>;
}
function CashHistory({identity,scope}:{identity:string;scope:string}){
 const [open,setOpen]=useState(false);
 const query=useQuery({queryKey:['cash',scope,'history',identity],queryFn:()=>api<{items:{version:number;created_at:string;snapshot:Partial<CashOperation>&{day?:string;deleted_at?:string}}[]}>(cashRoot+'/operations/'+identity+'/history'),enabled:open});
 return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>История операции</summary>{open&&(query.isPending?<p>Загружаем историю…</p>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<ul className={s.months}>{query.data?.items.map(item=><li key={item.version}><strong>Версия {item.version}</strong><span>{item.snapshot.paid_on??item.snapshot.day} · {cashMoney(item.snapshot.amount)}<small>{item.snapshot.category} · {item.snapshot.counterparty}{item.snapshot.deleted_at?' · Удалена':''}</small></span></li>)}</ul>)}</details>;
}
function CashSettle({operation,scope,onDone}:{operation:CashOperation;scope:string;onDone:()=>void}){
 const [open,setOpen]=useState(false),[offset,setOffset]=useState(0),[selected,setSelected]=useState<CashOperation|null>(null);
 const anchor=Date.parse(operation.paid_on),since=new Date(anchor-60*86400000).toISOString().slice(0,10),until=new Date(anchor+60*86400000).toISOString().slice(0,10);
 const query=useQuery({queryKey:['cash',scope,'settle-options',operation.id,offset],queryFn:()=>api<CashJournal>(cashRoot+'?'+new URLSearchParams({account:operation.account,kind:operation.kind,since,until,offset:String(offset)})),enabled:open});
 const matching=query.data?.items.filter(row=>!row.planned&&!row.review&&!row.links.closes_plan&&row.direction===operation.direction&&row.amount===operation.amount)??[];
 const save=useMutation({mutationFn:()=>{if(!selected)throw new Error('Выберите фактическую оплату');return api(cashRoot+'/operations/'+operation.id+'/settle','POST',{version:operation.version,actual_id:selected.id,actual_version:selected.version})},onSuccess:onDone,onError:onDone});
 return <details onToggle={event=>setOpen(event.currentTarget.open)}><summary>Закрыть план фактической оплатой</summary><ContextHelp help={{id:'cash.plan'}}/>{open&&(query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<div className={s.fields}><Select label="Фактическая оплата" value={selected?.id??''} onChange={event=>setSelected(matching.find(row=>row.id===event.target.value)??null)}><option value="">Выберите совпадающую операцию</option>{matching.map(row=><option key={row.id} value={row.id}>{row.paid_on} · {row.counterparty||row.category} · {cashMoney(row.amount)}</option>)}</Select>{!matching.length&&<p className={s.muted}>На этой странице нет подходящей оплаты. Совпадать должны счёт, сумма, назначение и направление.</p>}{query.data?.has_more&&<Button variant="secondary" onClick={()=>{setOffset(offset+15);setSelected(null)}}>Посмотреть следующие операции</Button>}{save.error&&<ErrorState error={save.error}/>}<Button disabled={!selected||save.isPending||!!save.error} onClick={()=>save.mutate()}>Подтвердить закрытие плана</Button></div>)}</details>;
}

function Analytics({mode,period,scope,canConfirm}:{mode:'matrix'|'cashflow';period:string;scope:string;canConfirm:boolean}){
 const query=useQuery({queryKey:['cash',scope,'analytics',period],queryFn:()=>api<CashAnalytics>(cashRoot+'/analytics?'+period.replace(/^&/,''))});
 if(query.isPending)return <Skeleton/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const d=query.data;
 if(mode==='matrix')return <Matrix months={d.matrix} review={d.review_count}/>;
 return <section className={s.workspace} aria-label="Движение денег по счетам"><p className={s.muted}>Движение денег считается по дате платежа. Прогноз на 30 и 60 дней использует плановые операции и тот же расчёт бюджета, что Расчётный центр.</p>{!d.cashflow.length?<EmptyState title="Движения денег пока нет" description="Загрузите выписку или добавьте операцию."/>:d.cashflow.map(a=><article data-ui="record-card" className={s.panel} key={a.code}><h2>{a.name}</h2>{canConfirm&&<CashOpeningBalance code={a.code} scope={scope}/>} {!a.opening_verified&&<p className={s.warning}>Входящий остаток не подтверждён. Суммы платежей видны, итоговый баланс пока неизвестен.</p>}<dl className={s.metrics}>{[['На начало',a.opening],['На конец',a.closing],['Платежи на 30 дней',a.planned_30],['Платежи на 60 дней',a.planned_60]].map(([label,value],index)=><div key={label} data-help-anchor><dt>{label}<ContextHelp help={{id:cashAccountMetricHelp[index],context:{value,unit:'money',...responseHelpContext(d),complete:a.opening_verified&&a.movement_coverage_complete!==false}}}/></dt><dd>{cashMoney(value)}</dd></div>)}</dl>
  {a.movement_coverage_complete===false&&<p className={s.warning}>Не завершена проверка {a.unresolved_rows??0} строк. По разобранным операциям получается {cashMoney(a.calculated_closing)}; итоговый остаток не подтверждён.</p>}{a.months.length>0&&<>{a.opening_verified&&<FinancialChart title={(a.movement_coverage_complete===false?'Предварительный остаток':'Остаток по месяцам')+' · '+a.name} description="По разобранным операциям на конец каждого месяца" rows={a.months.filter(m=>m.closing!==null).map(m=>({name:m.period.slice(0,7),amount:Number(m.closing)}))} help={{id:'finance-cash-workspace.block',context:responseHelpContext(d)}}/>}<details><summary>Поступления и платежи по месяцам</summary><ul className={s.months}>{a.months.map(m=><li key={m.period}><strong>{m.period.slice(0,7)}</strong><span>Пришло {cashMoney(m.income)}<small>Ушло {cashMoney(m.payments)}</small></span><span>{cashMoney(m.opening)} → {cashMoney(m.closing)}</span></li>)}</ul></details></>}
  {a.forecast&&<p className={Number(a.forecast.funding_gap)>0?s.warning:s.muted}>Минимальный плановый остаток: {cashMoney(a.forecast.minimum_cash)}. Потребность в финансировании: {cashMoney(a.forecast.funding_gap)}.</p>}
 </article>)}<Link className="fat-button fat-button-secondary" href="/finance/calculations/budget">Открыть сценарий бюджета на 30–60 дней</Link></section>;
}

type Category={category:string};
const matrixColumns=(months:CashAnalytics['matrix']):ColumnDef<Category>[]=>{const total=(category:string,key:'actual'|'plan')=>cashMoney(cashSum(months.flatMap(m=>m.categories.filter(c=>c.category===category).map(c=>c[key]))));return [
 {id:'category',header:'Статья',meta:{help:{id:'finance-cash-workspace.7fd6de20'}},cell:({row})=>row.original.category,footer:()=><>Всего<ContextHelp help={{id:'finance-cash-workspace.3b514390'}}/></>},
 ...months.map((m):ColumnDef<Category>=>({id:m.period,header:()=><>{m.period.slice(0,7)}<small>Факт / план / отклонение<ContextHelp help={{id:'cash.difference'}}/></small></>,cell:({row})=>{const c=m.categories.find(c=>c.category===row.original.category);return <>{cashMoney(c?.actual??'0.00')}<small>{cashMoney(c?.plan??'0.00')} / {cashMoney(c?.difference??'0.00')}</small></>},footer:()=><>{cashMoney(m.actual)}<small>{cashMoney(m.plan)}</small></>})),
 {id:'total',header:'Всего факт / план',meta:{help:{id:'finance-cash-workspace.e41e90e3'}},cell:({row})=><>{total(row.original.category,'actual')}<small>{total(row.original.category,'plan')}</small></>,footer:()=><>{cashMoney(cashSum(months.map(m=>m.actual)))}<small>{cashMoney(cashSum(months.map(m=>m.plan)))}</small></>}]};

function Matrix({months,review}:{months:CashAnalytics['matrix'];review:number}){
 const rows=useMemo(()=>[...new Set(months.flatMap(m=>m.categories.map(c=>c.category)))].map(category=>({category})),[months]),columns=useMemo(()=>matrixColumns(months),[months]);
 return <section className={s.workspace} aria-label="Платежи по статьям и месяцам"><p className={s.muted}>По месяцу начисления: факт, план и отклонение. Оплата производства и переводы показаны как отдельные статьи движения денег. Месячные планы из документов предварительные: проверьте годы и даты оплаты. Без даты платежа они не входят в прогноз денег.{review>0&&` Не разнесены: ${review}; они не включены в итоги.`}</p>{!months.length?<EmptyState title="Статьи расходов пока не заполнены" description="Добавьте операции или проверьте выбранный период."/>:<>
  <div className={s.desktopMatrix}><DataTable data={rows} columns={columns} label="Матрица статей" sortable={false} rowHeader="category" rowId={r=>r.category} className={s.table} empty="Статей за период нет."/></div>
  <div className={s.mobileMatrix}>{months.map(m=><details className={s.panel} key={m.period}><summary>{m.period.slice(0,7)} · Факт {cashMoney(m.actual)} · План {cashMoney(m.plan)}</summary><ContextHelp help={{id:'cash.difference',context:{source:'Месяц начисления '+m.period}}}/><ul className={s.months}>{m.categories.map(c=><li key={c.category}><strong>{c.category}</strong><span>Факт {cashMoney(c.actual)}<small>План {cashMoney(c.plan)} · отклонение {cashMoney(c.difference)}</small></span></li>)}</ul></details>)}</div>
 </>}</section>;
}

import {cashAccountMetricHelp} from '../../lib/contextHelpFields';
