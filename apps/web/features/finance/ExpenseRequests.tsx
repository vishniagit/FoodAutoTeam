'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {CalendarDays,Plus,Search} from 'lucide-react';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {textMatches} from '../../lib/textSearch';
import {Button,DateInput,EmptyState,EntityHeader,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {useSession} from '../workspace/SessionBoundary';
import {ExpenseActionForm,ExpensePaymentForm,ExpenseRequestEditor,type ExpenseAction} from './ExpenseRequestForms';
import {expenseRoot,expenseStatuses,financeCents,financeDate,financeDay,financeMoney,financeSum,managementRoot,safeFinanceHref,type ExpenseExecutionReport,type ExpenseHistory,type ExpenseOptions,type ExpensePage,type ExpenseRequest} from './financeManagement';
import styles from './FinanceManagement.module.css';

type Editor={kind:'new'}|{kind:'edit'|'correction';request:ExpenseRequest};
const purchaseStatuses:Record<string,string>={draft:'Черновик заказа',confirmed:'Заказ подтверждён',in_transit:'В пути',received:'Принят',cancelled:'Заказ отменён'};
function querySelection(name:string,value:string|null){const params=new URLSearchParams(window.location.search);if(value)params.set(name,value);else params.delete(name);window.history.replaceState(window.history.state,'',window.location.pathname+(params.size?'?'+params:''))}
const positive=(value:string)=>{const amount=financeCents(value);return amount!==null&&amount>0n};

export function ExpenseRequests(){const user=useSession();return <ExpenseWorkspace key={sessionScope(user)}/>}

function ExpenseWorkspace(){
 const user=useSession(),scope=sessionScope(user),params=useSearchParams(),client=useQueryClient();
 const [view,setView]=useState(params.get('view')==='execution'?'execution':'requests'),[selected,setSelected]=useState<string|null>(params.get('request'));
 const [editor,setEditor]=useState<Editor|null>(null),[status,setStatus]=useState(''),[q,setQ]=useState(''),[offset,setOffset]=useState(0),[prior,setPrior]=useState<ExpenseRequest[]>([]);
 const allowed=user.permissions.includes('finance.read'),write=user.permissions.includes('finance.write');
 const options=useQuery({queryKey:['expense-options',scope],queryFn:()=>api<ExpenseOptions>(expenseRoot+'/options'),enabled:allowed});
 const list=useQuery({queryKey:['expense-requests',scope,status,offset],queryFn:()=>api<ExpensePage>(expenseRoot+'?'+new URLSearchParams({limit:'25',offset:String(offset),...(status?{status}:{})})),enabled:allowed&&view==='requests'});
 const incoming=params.get('request'),[observedIncoming,setObservedIncoming]=useState(incoming);
 if(observedIncoming!==incoming){setObservedIncoming(incoming);setSelected(incoming)}
 const rows=[...prior,...(list.data?.items??[])].filter((row,index,all)=>all.findIndex(other=>other.id===row.id)===index);
 const filtered=rows.filter(row=>textMatches(q,row.title,row.counterparty,expenseStatuses[row.status]??row.status));
 const refresh=()=>{void client.invalidateQueries({queryKey:['expense-requests']});void client.invalidateQueries({queryKey:['expense-request']});void client.invalidateQueries({queryKey:['expense-history']});void client.invalidateQueries({queryKey:['finance-expense-execution']});void client.invalidateQueries({queryKey:['finance-cash-calendar']});void client.invalidateQueries({queryKey:['pnl']});void client.invalidateQueries({queryKey:['cash']});setPrior([]);setOffset(0)};
 const open=(id:string)=>{setSelected(id);querySelection('request',id)};
 const close=()=>{setSelected(null);querySelection('request',null)};
 const saved=(row:ExpenseRequest)=>{setEditor(null);open(row.id);refresh()};
 const changeView=(next:string)=>{setView(next);querySelection('view',next==='execution'?'execution':null)};
 return <div className={styles.workspace} data-ui="expense-requests">
  <EntityHeader title="Заявки и расходы" description="От согласованной траты к начислению и оплате без повторного списания" primary={write&&options.data?.can_write?<Button onClick={()=>setEditor({kind:'new'})}><Plus size={16} aria-hidden="true"/>Новая заявка</Button>:undefined}/>
  <div className={styles.toolbar}><div className={styles.tabs} role="group" aria-label="Разделы заявок на расход"><button type="button" aria-pressed={view==='requests'} onClick={()=>changeView('requests')}>Заявки</button><button type="button" aria-pressed={view==='execution'} onClick={()=>changeView('execution')}>Исполнение</button></div>
   <Link className="fat-button fat-button-secondary" href="/finance/calendar"><CalendarDays size={16} aria-hidden="true"/>Деньги на 13 недель</Link></div>
  {!allowed?<EmptyState title="Нет доступа к расходам" description="Для просмотра нужно право чтения финансов."/>:options.error?<ErrorState error={options.error} retry={()=>void options.refetch()}/>:options.isPending?<Skeleton label="Загрузка справочников расходов"/>:view==='execution'?<ExpenseExecution open={open}/>:<>
   <div className={styles.notice}><p><strong>Согласование — разрешение на трату.</strong> В P&L расход появляется после подтверждения факта по месяцам начисления. Авансы и частичные оплаты связываются отдельно.</p></div>
   <div className={styles.toolbar}><div className={styles.search}><SearchInput label="Поиск в загруженных заявках" value={q} onValueChange={setQ}/></div>
    <Select label="Состояние заявки" value={status} onChange={event=>{setStatus(event.target.value);setOffset(0);setPrior([])}}><option value="">Все состояния</option>{Object.entries(expenseStatuses).filter(([value])=>value!=='aggregate').map(([value,label])=><option key={value} value={value}>{label}</option>)}</Select>
   </div>
   {list.isPending?<Skeleton label="Загрузка заявок"/>:list.error?<ErrorState error={list.error} retry={()=>void list.refetch()}/>:!filtered.length?<EmptyState title={q?'Заявки не найдены':status?'Заявок в выбранном состоянии нет':'Заявок пока нет'} description={q||status?'Проверьте фильтры или загрузите следующую страницу.':'Создайте заявку, распределите сумму по месяцам и отправьте руководителю.'} action={q?<Button variant="secondary" onClick={()=>setQ('')}>Очистить поиск</Button>:status?<Button variant="secondary" onClick={()=>setStatus('')}>Все состояния</Button>:write&&options.data.can_write?<Button onClick={()=>setEditor({kind:'new'})}>Создать первую заявку</Button>:undefined}/>:<section className={styles.workspace} aria-label="Заявки на расход">{filtered.map(row=><ExpenseRequestCard key={row.id} request={row} open={()=>open(row.id)}/>)}</section>}
   {list.data?.has_more&&<Button variant="secondary" disabled={list.isFetching} onClick={()=>{setPrior(rows);setOffset(offset+25)}}>Показать ещё заявки</Button>}
  </>}
  <GuardedDialog side open={!!editor} onOpenChange={open=>{if(!open)setEditor(null)}} title={editor?.kind==='edit'?'Редактирование заявки':editor?.kind==='correction'?'Корректировка расхода':'Новая заявка на расход'}>
   {editor&&options.data&&<ExpenseRequestEditor key={editor.kind+('request'in editor?editor.request.id:'new')} options={options.data} request={editor.kind==='edit'?editor.request:undefined} correction={editor.kind==='correction'?editor.request:undefined} onDone={saved}/>}
  </GuardedDialog>
  <GuardedDialog side open={!!selected&&!editor} onOpenChange={open=>{if(!open)close()}} title="Заявка на расход">
   {selected&&options.data&&<ExpenseRequestDetails key={selected} id={selected} options={options.data} onChange={refresh} edit={request=>setEditor({kind:'edit',request})} correct={request=>setEditor({kind:'correction',request})}/>}
  </GuardedDialog>
 </div>;
}

function ExpenseRequestCard({request,open}:{request:ExpenseRequest;open:()=>void}){
 return <article className={styles.record} data-ui="expense-request-card" data-request-id={request.id}>
  <div className={styles.recordHead}><div><button type="button" onClick={open}>{request.title}</button><p>{request.counterparty}{request.correction_of?' · Корректировка':''}</p></div><span className={styles.tag} data-state={request.status}>{expenseStatuses[request.status]??request.status}</span></div>
  <dl className={styles.recordNumbers}><div><dt>Сумма заявки</dt><dd>{financeMoney(request.amount)}</dd></div><div><dt>Начислено документом</dt><dd>{financeMoney(financeSum(request.accruals.map(row=>row.amount)))}</dd></div><div><dt>Оплачено</dt><dd>{financeMoney(request.paid)}</dd></div><div><dt>К оплате</dt><dd>{financeMoney(request.remaining)}</dd></div></dl>
  {positive(request.overpaid)&&<p className={styles.muted}>Переплата {financeMoney(request.overpaid)} — требуется сверка или возврат.</p>}
  <div className={styles.actions}><Button variant="secondary" size="small" onClick={open}>Открыть заявку</Button><small className={styles.muted}>Обновлена {financeDate(request.updated_at)}</small></div>
 </article>;
}

function ExpenseRequestDetails({id,options,onChange,edit,correct}:{id:string;options:ExpenseOptions;onChange:()=>void;edit:(request:ExpenseRequest)=>void;correct:(request:ExpenseRequest)=>void}){
 const user=useSession(),scope=sessionScope(user),[action,setAction]=useState<{kind:ExpenseAction|'payment';allocationId?:string}|null>(null),[historyOpen,setHistoryOpen]=useState(false);
 const query=useQuery({queryKey:['expense-request',scope,id],queryFn:()=>api<ExpenseRequest>(expenseRoot+'/'+encodeURIComponent(id))});
 const history=useQuery({queryKey:['expense-history',scope,id],queryFn:()=>api<{items:ExpenseHistory[]}>(expenseRoot+'/'+encodeURIComponent(id)+'/history'),enabled:historyOpen});
 const done=()=>{setAction(null);onChange();void query.refetch()};
 if(query.isPending)return <Skeleton label="Загрузка заявки"/>;
 if(query.error||!query.data)return <ErrorState error={query.error} retry={()=>void query.refetch()}/>;
 const request=query.data,write=user.permissions.includes('finance.write'),head=user.roles.includes('head'),article=options.pnl_codes.find(row=>row.code===request.pnl_code)?.label??request.pnl_code;
 return <div className={styles.detail} data-ui="expense-request-detail">
  <div className={styles.status}><h3>{request.title}</h3><span className={styles.tag} data-state={request.status}>{expenseStatuses[request.status]??request.status}</span></div>
  <dl><div><dt>Контрагент</dt><dd>{request.counterparty}</dd></div><div><dt>Статья P&L</dt><dd>{article}</dd></div><div><dt>Заявлено</dt><dd>{financeMoney(request.amount)}</dd></div><div><dt>С учётом корректировок</dt><dd>{financeMoney(request.net_amount)}</dd></div><div><dt>Оплачено</dt><dd>{financeMoney(request.paid)}</dd></div><div><dt>К оплате</dt><dd>{financeMoney(request.remaining)}</dd></div></dl>
  {positive(request.overpaid)&&<div className={styles.notice} data-tone="warning"><p>Переплата: {financeMoney(request.overpaid)}. Корректировка начисления сама по себе не создаёт возврат денег.</p></div>}
  {request.correction_of&&<p><Link className="fat-link" href={'/finance/requests?request='+encodeURIComponent(request.correction_of)}>Открыть исходную заявку</Link>. Оплаты связываются с исходной заявкой.</p>}
  <section><h3>Основание</h3><p>{request.source_note}</p>{request.documents.length>0&&<ul>{request.documents.map((document,index)=><li key={index}>{document}</li>)}</ul>}</section>
  <section><h3>Распределение по месяцам</h3><ul>{request.allocations.map((row,index)=><li key={row.month+index}><Link className="fat-link" href={'/finance/pnl?month='+row.month}>{row.month}</Link> · {financeMoney(row.amount)}{request.accruals.some(item=>item.month===row.month)?row.month>financeDay().slice(0,7)?' · будущий период, учтён в прогнозе':' · начисление создано':' · ожидает подтверждения факта'}</li>)}</ul></section>
  {request.payment_schedule.length>0&&<section><h3>График платежей</h3><ul>{request.payment_schedule.map(row=><li key={row.id}>{row.label} · {financeDate(row.due_on)} · {financeMoney(row.amount)}</li>)}</ul></section>}
  {request.status==='approved'&&<div className={styles.notice}><p>Трата согласована. Подтверждение факта создаст начисление в P&L; согласование и оплата сами по себе его не заменяют.</p></div>}
  {request.approval_id&&<p><Link className="fat-link" href={'/tasks/approvals?id='+encodeURIComponent(request.approval_id)}>Открыть согласование</Link></p>}
  {write&&!action&&<div className={styles.actions}>
   {request.can.edit&&<Button variant="secondary" onClick={()=>edit(request)}>Изменить заявку</Button>}
   {request.can.submit&&<Button onClick={()=>setAction({kind:'submit'})}>Отправить на согласование</Button>}
   {head&&request.status==='submitted'&&request.approval_id&&request.approval_version!=null&&<><Button onClick={()=>setAction({kind:'approve'})}>Согласовать расход</Button><Button variant="secondary" onClick={()=>setAction({kind:'reject'})}>Отклонить расход</Button></>}
   {request.can.confirm&&<Button onClick={()=>setAction({kind:'confirm'})}>Подтвердить факт расхода</Button>}
   {request.can.pay&&positive(request.remaining)&&<Button variant="secondary" onClick={()=>setAction({kind:'payment'})}>Связать оплату</Button>}
   {request.can.correct&&<Button variant="secondary" onClick={()=>correct(request)}>Создать корректировку</Button>}
   {request.can.cancel&&<Button variant="ghost" onClick={()=>setAction({kind:'cancel'})}>Отменить заявку</Button>}
  </div>}
  {action&&<section className={styles.notice}>{action.kind==='payment'?<ExpensePaymentForm key={'payment:'+request.id+':'+request.version} request={request} onDone={done} onCancel={()=>setAction(null)}/>:<ExpenseActionForm key={action.kind+':'+request.id+':'+request.version} request={request} action={action.kind} allocationId={action.allocationId} onDone={done} onCancel={()=>setAction(null)}/>}</section>}
  <section><h3>Связанные оплаты</h3>{request.payments.length?<ul>{request.payments.map(row=><li key={row.id}><p>{financeDate(row.paid_on)} · {financeMoney(row.amount)}{row.void?' · связь отменена':''}</p>{write&&request.can.pay&&!row.void&&!action&&<Button variant="ghost" size="small" onClick={()=>setAction({kind:'unallocate',allocationId:row.id})}>Отменить связь с платежом</Button>}</li>)}</ul>:<p className={styles.muted}>Фактические платежи ещё не связаны.</p>}</section>
  <details open={historyOpen} onToggle={event=>setHistoryOpen(event.currentTarget.open)}><summary>История заявки</summary>{historyOpen&&(history.isPending?<Skeleton label="Загрузка истории"/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:<ol className={styles.history}>{history.data?.items.map(row=><li key={row.id}><strong>Версия {row.revision} · {historyAction(row.action)}</strong><p>{financeDate(row.created_at)} · {row.reason}</p></li>)}</ol>)}</details>
  {!action&&<Button variant="ghost" onClick={()=>void query.refetch()}>Обновить заявку</Button>}
 </div>;
}

function historyAction(action:string){return ({created:'Создана',updated:'Изменена',submitted:'Отправлена на согласование',approved:'Согласована',rejected:'Отклонена',confirmed:'Факт подтверждён',posted:'Начисление создано',cancelled:'Отменена',payment_allocated:'Связана оплата',payment_unallocated:'Связь оплаты отменена'} as Record<string,string>)[action]??action}

function ExpenseExecution({open}:{open:(id:string)=>void}){
 const user=useSession(),params=useSearchParams(),today=financeDay(),month=today.slice(0,7),last=new Date(Date.UTC(Number(month.slice(0,4)),Number(month.slice(5,7)),0)).toISOString().slice(0,10);
 const [dates,setDates]=useState({since:params.get('from')??month+'-01',until:params.get('to')??last}),[draft,setDraft]=useState(dates);
 const query=useQuery({queryKey:['finance-expense-execution',sessionScope(user),dates],queryFn:()=>api<ExpenseExecutionReport>(managementRoot+'/expenses?'+new URLSearchParams(dates))});
 const labels={requested:'Запрошено по заявкам',approved:'Согласовано по заявкам',accrued:'Начислено за период',paid:'Оплачено по заявкам',remaining:'Остаток по заявкам',overdue:'Просрочено'};
 return <div className={styles.workspace} data-ui="expense-execution">
  <form className={styles.toolbar} onSubmit={event=>{event.preventDefault();if(draft.since&&draft.until&&draft.since<=draft.until)setDates(draft)}}><div className={styles.actions}><DateInput label="Расходы с" required value={draft.since} onChange={event=>setDraft({...draft,since:event.target.value})}/><DateInput label="Расходы по" required min={draft.since} value={draft.until} onChange={event=>setDraft({...draft,until:event.target.value})}/></div><Button variant="secondary" type="submit" disabled={query.isFetching||!draft.since||!draft.until||draft.since>draft.until}><Search size={15} aria-hidden="true"/>Показать исполнение</Button></form>
  {query.isPending?<Skeleton label="Загрузка исполнения расходов"/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   <dl className={styles.metrics} aria-label="Исполнение расходов">{Object.entries(labels).map(([key,label])=><div key={key}><dt>{label}</dt><dd className={key==='overdue'&&positive(query.data.totals.overdue)?styles.negative:undefined}>{financeMoney(query.data.totals[key as keyof typeof labels])}</dd></div>)}</dl>
   <p className={styles.muted}>В отчёт входят заявки с месяцами начисления, пересекающими выбранный период. Согласованные суммы, оплаты и остатки показывают обязательство по документу целиком; начисление — только за выбранные месяцы по текущую дату. Закупочные заказы показаны отдельно от расходов P&L.</p>
   {query.data.items.length?<div className={styles.scroll}><table className={styles.reportTable}><caption className="fat-sr">Исполнение расходов и закупок</caption><thead><tr><th scope="col">Расход или закупка</th><th scope="col">Состояние</th>{['Согласовано по заявке','Начислено за период','Оплачено по заявке','К оплате по заявке','Просрочено'].map(label=><th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{query.data.items.map(row=><tr key={row.source+row.id}><td>{row.source==='expense_request'&&row.status!=='aggregate'?<button type="button" onClick={()=>open(row.id)}>{row.title}</button>:safeFinanceHref(row.href)?<Link className="fat-link" href={safeFinanceHref(row.href)!}>{row.title}</Link>:row.title}<small>{row.counterparty} · {row.source==='purchase_order'?'Закупка':row.status==='aggregate'?'Сводные расходы':'Расход'}</small></td><td>{(row.source==='purchase_order'?purchaseStatuses:expenseStatuses)[row.status]??row.status}</td>{[row.approved_amount,row.accrued_amount,row.paid_amount,row.remaining_amount,row.overdue_amount].map((value,index)=><td className={styles.number} key={index}>{financeMoney(value)}</td>)}</tr>)}</tbody></table></div>:<EmptyState title="За период расходов нет" description="Выберите другой период или создайте заявку на расход."/>}
  </>}
 </div>;
}
