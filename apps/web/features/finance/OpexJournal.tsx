'use client';
import {useId,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {ActionMenu,Button,DateInput,EmptyState,ErrorState,KpiRow,Skeleton,ErrorNote} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {usePeriod} from '../../ui/PeriodPicker';
import {useSession} from '../workspace/AppShell';
import {opexMetricHelp} from './contextHelp';
import {opexAmount,opexMoney,type OpexEntry,type OpexReport} from './opex';
import s from './OpexJournal.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type Props={createOpen:boolean;onAdd:()=>void;onCreateClose:()=>void};
const today=()=>new Date().toLocaleDateString('en-CA',{timeZone:'Europe/Moscow'});
const day=(value:string)=>new Date(value+'T12:00:00+03:00').toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',year:'numeric'});
const status=(error:unknown)=>(error as {status?:number}|null)?.status;
export function OpexJournal(props:Props){const period=usePeriod();return <Journal key={period} period={period} {...props}/>}
function Journal({period,createOpen,onAdd,onCreateClose}:Props&{period:string}){
 const user=useSession(),client=useQueryClient(),write=user.permissions.includes('finance.write');
 const [offset,setOffset]=useState(0),[selected,setSelected]=useState<OpexEntry|null>(null),[removing,setRemoving]=useState<OpexEntry|null>(null),[warning,setWarning]=useState(''),[notice,inline]=useNotice();
 const query=useQuery({queryKey:['opex',period,offset],queryFn:()=>api<OpexReport>('/v2/finance/opex?offset='+offset+period)}),data=query.data;
 const close=()=>{setSelected(null);onCreateClose()};
 function refresh(){void client.invalidateQueries({queryKey:['opex']});void client.invalidateQueries({queryKey:['finance-overview']})}
 function saved(entry:OpexEntry){close();setOffset(0);const outside=!!data&&(entry.day<data.since||entry.day>data.until);setWarning(outside?'Расход сохранён. Дата вне выбранного периода — измените период, чтобы увидеть запись.':'');notice(outside?'':'Расход сохранён.');refresh()}
 return <div className={s.journal}>
  {warning&&<p role="status" className={s.notice}>{warning}</p>}{inline}
  {query.isPending?<Skeleton/>:!data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<>
   {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   {data.count>0&&<><KpiRow label="Операционные расходы" items={[{label:'Расходы за период',help:opexMetricHelp(data,'total'),value:opexMoney(data.total),note:day(data.since)+' — '+day(data.until)},{label:'В среднем за месяц',help:opexMetricHelp(data,'monthly_average'),value:opexMoney(data.monthly_average),note:'Календарных месяцев: '+data.months+' · включая неполные'}]} help={{id:'finance-opex-journal.block',context:responseHelpContext(data)}}/>
    <section className={s.panel} aria-label="Расходы по статьям" data-help-anchor><HelpHeading as="h2" help={{id:'finance-opex-journal.8141517e'}}>По статьям</HelpHeading><dl className={s.categories}>{data.categories.map(item=><div key={item.category}><dt>{item.category}</dt><dd>{opexMoney(item.amount)}</dd></div>)}</dl></section></>}
   <section aria-label="Журнал операционных расходов" data-help-anchor><div className={s.heading}><HelpHeading as="h2" help={{id:'finance-opex-journal.4f5d60fa'}}>Записи расходов</HelpHeading><Button variant="ghost" disabled={query.isFetching} onClick={()=>void query.refetch()}>Обновить</Button></div>
    {data.items.length?<><p className={s.muted}>Показано {offset+1}–{offset+data.items.length} из {data.count}</p><ul className={s.entries}>{data.items.map(entry=><li key={entry.id}><article className={s.entry}><div><h3>{entry.category}</h3><time dateTime={entry.day}>{day(entry.day)}</time>{entry.note&&<p>{entry.note}</p>}</div><strong className={s.amount}>{opexMoney(entry.amount)}</strong>{write&&<ActionMenu label="Действия" ariaLabel={'Действия с расходом: '+entry.category} items={[{key:'edit',label:'Изменить',onSelect:()=>setSelected(entry)},{key:'delete',label:'Удалить',onSelect:()=>setRemoving(entry)}]}/>}</article></li>)}</ul></>:data.count?<EmptyState title="На этой странице записей нет" description="Вернитесь к началу списка или обновите записи." action={<Button variant="secondary" onClick={()=>setOffset(0)}>К началу списка</Button>}/>:<EmptyState title="Операционных расходов пока нет" description="Внесите аренду, зарплату, бухгалтерию или сервисы за выбранный период." action={write?<Button variant="secondary" onClick={onAdd}>Добавить расход</Button>:undefined}/>}
    {(offset>0||data.pagination.has_more)&&<nav className={s.pager} aria-label="Страницы расходов"><Button variant="secondary" disabled={!offset||query.isFetching} onClick={()=>setOffset(value=>Math.max(0,value-100))}>Назад</Button><span>Страница {Math.floor(offset/100)+1}</span><Button variant="secondary" disabled={!data.pagination.has_more||query.isFetching} onClick={()=>setOffset(value=>value+100)}>Далее</Button></nav>}
   </section>
  </>}
  {write&&<GuardedDialog open={createOpen||!!selected} onOpenChange={open=>{if(!open)close()}} title={selected?'Изменить расход':'Добавить расход'}>{(createOpen||selected)&&<ExpenseForm key={selected?.id??'new'} entry={selected} suggestions={data?.suggestions??[]} done={saved}/>}</GuardedDialog>}
  {write&&removing&&<GuardedDialog open onOpenChange={open=>{if(!open)setRemoving(null)}} title="Удалить расход"><DeleteExpense entry={removing} done={()=>{setRemoving(null);setWarning('');notice('Расход удалён из журнала и итогов.');refresh()}}/></GuardedDialog>}
 </div>;
}
function ExpenseForm({entry,suggestions,done}:{entry:OpexEntry|null;suggestions:string[];done:(entry:OpexEntry)=>void}){
 const list=useId(),[identity]=useState(()=>crypto.randomUUID()),[draft,setDraft]=useState({day:entry?.day??today(),amount:entry?.amount??'',category:entry?.category??'',note:entry?.note??''}),[validation,setValidation]=useState('');
 type Payload=typeof draft&{id?:string;version?:number};
 const [attempt,setAttempt]=useState<Payload|null>(null);
 const save=useMutation({mutationFn:(body:Payload)=>api<OpexEntry>('/v2/finance/opex'+(entry?'/'+encodeURIComponent(entry.id):''),entry?'PATCH':'POST',body),onSuccess:done,onError:error=>{if([400,422].includes(status(error)??0))setAttempt(null)}});
 const conflict=status(save.error)===409,uncertain=!!attempt&&!!save.error&&(!status(save.error)||(status(save.error)??0)>=500);
 return <GuardedForm draft={draft} busy={save.isPending} uncertainResult={uncertain} error={save.error} reviewHref="/finance/expenses" className={s.form} onSubmit={event=>{event.preventDefault();try{if(!draft.day||!draft.category.trim())throw new Error('Укажите дату и статью расхода.');const body=attempt??{...draft,category:draft.category.trim(),note:draft.note.trim(),amount:opexAmount(draft.amount),...(entry?{version:entry.version}:{id:identity})};setValidation('');setAttempt(body);return save.mutateAsync(body)}catch(error){setValidation((error as Error).message)}}}>
  <fieldset disabled={save.isPending||!!attempt}><DateInput label="Дата расхода" required value={draft.day} onChange={event=>setDraft({...draft,day:event.target.value})}/><label>Сумма, ₽<input inputMode="decimal" required maxLength={19} value={draft.amount} placeholder="Например, 2500,00" onChange={event=>setDraft({...draft,amount:event.target.value})}/></label><label>Статья<input required maxLength={60} list={list} value={draft.category} placeholder="Аренда, зарплата, сервисы" onChange={event=>setDraft({...draft,category:event.target.value})}/></label><datalist id={list}>{suggestions.map(category=><option key={category} value={category}/>)}</datalist><label>Комментарий<textarea rows={3} maxLength={500} value={draft.note} onChange={event=>setDraft({...draft,note:event.target.value})}/></label></fieldset>
  {validation&&<ErrorNote>{validation}</ErrorNote>}{save.error&&(conflict?<p role="alert">Запись изменили — обновите</p>:<ErrorState error={save.error}/>)}{conflict&&<p className={s.muted}>Обновите список и откройте запись заново. Введённые здесь изменения пока не сохранены.</p>}{uncertain&&<p className={s.muted}>Ответ не получен. Повтор отправит ту же запись без создания дубля.</p>}
  <Button type="submit" disabled={save.isPending||conflict}>{save.isPending?'Сохраняем…':uncertain?'Повторить сохранение':'Сохранить расход'}</Button>
 </GuardedForm>;
}
function DeleteExpense({entry,done}:{entry:OpexEntry;done:()=>void}){
 const remove=useMutation({mutationFn:()=>api('/v2/finance/opex/'+encodeURIComponent(entry.id)+'?version='+entry.version,'DELETE'),onSuccess:done});
 return <GuardedForm draft={entry} clean busy={remove.isPending} error={remove.error} reviewHref="/finance/expenses" className={s.form} onSubmit={event=>{event.preventDefault();return remove.mutateAsync()}}><p>Удалить «{entry.category}» от {day(entry.day)} на {opexMoney(entry.amount)}? Расход перестанет учитываться в итогах; история изменения сохранится.</p>{remove.error&&<ErrorState error={remove.error}/>}<Button type="submit" variant="danger" disabled={remove.isPending||status(remove.error)===409}>Удалить расход</Button></GuardedForm>;
}
