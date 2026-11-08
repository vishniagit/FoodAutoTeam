'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EmptyState,ErrorState,Select,Skeleton} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {GuardedDialog} from '../../ui/FormGuard';
import {MobileListMore,MobileRecordCard,MobileRecordList,useMobileRows} from '../../ui/MobileList';
import {CashOperationForm} from './CashOperationForm';
import {cashMoney,cashRoot,type CashDictionary,type CashImport,type CashLabel,type CashOperation} from './cash';
import s from './CashWorkspace.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
const problemNames:Record<string,string>={invalid_money:'Текст или неверное число в денежной колонке',invalid_date:'Не распознана дата платежа',invalid_period:'Не распознан месяц начисления',multiple_movements:'Несколько направлений движения в одной строке',negative_movement:'Отрицательная сумма движения',year_corrected:'Год месяца исправлен по порядку колонок',year_inferred:'Год месяца взят по порядку колонок',suspicious_year:'Месяц не продолжает план — колонка пропущена',duplicate_period:'Повтор месяца — колонка пропущена',category_from_section:'Статья взята из блока производства',changed_source_row:'Изменена уже учтённая строка',payment_day_unknown:'План на месяц без дня оплаты',future_payment_needs_confirmation:'Будущий платёж — нужен факт',date_year_corrected:'Год даты платежа исправлен по месяцу строки',date_year_inferred:'Год даты платежа взят из месяца строки'};
const columnProblem:Record<string,string>={duplicate_period:'повтор месяца',suspicious_year:'месяц вне порядка',invalid_period:'нет года'};

export function CashImports({scope,write,dictionary,onApplied}:{scope:string;write:boolean;dictionary:CashDictionary;onApplied:()=>void}){
 const client=useQueryClient(),[source,setSource]=useState(''),[preview,setPreview]=useState<CashImport|null>(null),[file,setFile]=useState<File|null>(null),[hint,setHint]=useState(''),[notice,inline]=useNotice();
 const imports=useQuery({queryKey:['cash',scope,'imports'],queryFn:()=>api<{items:CashImport[]}>(cashRoot+'/imports')});
 const sources=useQuery({queryKey:['cash',scope,'calculation-imports'],queryFn:()=>api<{items:{id:string;name:string}[]}>('/calculation-center/imports'),enabled:write});
 const load=useMutation({mutationFn:async(mode:'source'|'file')=>{
  if(mode==='source'){if(!source)throw new Error('Выберите документ');return api<CashImport>(cashRoot+'/imports/source','POST',{import_id:source})}
  if(!file)throw new Error('Выберите XLSX или CSV');
  if(file.size>10*1024*1024)throw new Error('Выписка не должна превышать 10 МБ');
  const response=await fetch('/api'+cashRoot+'/imports/file?filename='+encodeURIComponent(file.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file,cache:'no-store'});
  if(!response.ok){const data=await response.json().catch(()=>({}));throw new Error(typeof data.detail==='string'?data.detail:'Не удалось прочитать выписку')}
  return response.json() as Promise<CashImport>;
 },onSuccess:result=>{setPreview(result);notice('');setHint('Предпросмотр готов. Проверьте проблемы и расхождения перед применением.');void client.invalidateQueries({queryKey:['cash',scope,'imports']})}});
 const apply=useMutation({mutationFn:(item:CashImport)=>api<{created:number;invalid:number;unchanged:boolean;already_imported?:number;replaced_monthly_plans?:number}>(cashRoot+'/imports/'+item.id+'/apply','POST',{version:item.version}),onSuccess:result=>{setHint('');notice(result.unchanged?'Выписка уже применена; повторных операций нет.':`Добавлено операций: ${result.created}.`+(result.already_imported?` Уже были в журнале: ${result.already_imported}.`:'')+(result.replaced_monthly_plans?` Заменено строк прежнего плана: ${result.replaced_monthly_plans}.`:'')+' Неоднозначные строки остались в проверке источника.');void client.invalidateQueries({queryKey:['cash',scope,'labels']});setPreview(null);onApplied()}});
 const selected=preview;
 return <section className={s.workspace} aria-label="Импорт и проверка выписки">
  <p className={s.muted}>Сначала создайте предпросмотр, затем явно примените проверенную выписку. Повторная загрузка не создаёт дублей. План затрат остаётся планом, ДДС используется для сверки.</p>
  {write&&<div className={s.grid}><form className={s.panel+' '+s.form} onSubmit={event=>{event.preventDefault();load.mutate('source')}}><HelpHeading as="h2" help={{id:'finance-cash-imports.48d80968'}}>Документ команды</HelpHeading><Select label="Документ выписки" value={source} onChange={event=>setSource(event.target.value)} required><option value="">Выберите загруженный документ</option>{sources.data?.items.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</Select><p className={s.muted}>Проверяются листы «затраты факт», «план затрат» и «ДДС».</p>{sources.error&&<ErrorState error={sources.error} retry={()=>void sources.refetch()}/>}<Button type="submit" disabled={load.isPending||!source}>Проверить документ</Button></form>
   <form className={s.panel+' '+s.form} onSubmit={event=>{event.preventDefault();load.mutate('file')}}><HelpHeading as="h2" help={{id:'finance-cash-imports.1fba6fee'}}>Новая выписка</HelpHeading><label>Файл XLSX или CSV до 10 МБ<input type="file" accept=".xlsx,.csv" required onChange={event=>setFile(event.target.files?.[0]??null)}/></label><Button type="submit" disabled={load.isPending||!file}>Проверить файл</Button></form></div>}
  {load.error&&<ErrorState error={load.error}/>} {apply.error&&<ErrorState error={apply.error}/>}{hint&&<p role="status">{hint}</p>}{inline}
  {selected&&<ImportDetails item={selected} write={write} busy={apply.isPending} apply={()=>apply.mutate(selected)}/>}
  {write&&dictionary.payroll_access&&<LabelRules scope={scope} dictionary={dictionary} onSaved={onApplied}/>}
  {selected?.payroll_access&&selected.applied&&<ImportReview item={selected} scope={scope} write={write} dictionary={dictionary} onResolved={onApplied}/>}
  <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-cash-imports.1eaa151e'}}>Проверенные загрузки</HelpHeading>{imports.isPending?<Skeleton/>:imports.error?<ErrorState error={imports.error} retry={()=>void imports.refetch()}/>:!imports.data?.items.length?<EmptyState title="Выписки ещё не проверялись" description="Создайте предпросмотр документа или новой выписки."/>:<ul className={s.months}>{imports.data.items.map(item=><li key={item.id}><div><strong>{item.name}</strong><small>{item.operations} операций · {item.invalid_rows} проблемных строк · {item.applied?'Применена':'Предпросмотр'}</small></div><Button variant="secondary" onClick={()=>{setPreview(item);apply.reset();setHint('');notice('')}}>Проверить результат</Button></li>)}</ul>}</section>
 </section>;
}
type ReviewRow=Omit<Partial<CashOperation>,'paid_on'|'period'>&{source_key:string;paid_on:string|null;period:string|null;issues:{code:string;column?:string}[]};
function ImportReview({item,scope,write,dictionary,onResolved}:{item:CashImport;scope:string;write:boolean;dictionary:CashDictionary;onResolved:()=>void}){
 const [open,setOpen]=useState(false),[editing,setEditing]=useState<ReviewRow|null>(null);
 const query=useQuery({queryKey:['cash',scope,'import-review',item.id],queryFn:()=>api<{id:string;version:number;items:ReviewRow[]}>(cashRoot+'/imports/'+item.id+'/review'),enabled:open});
 const visible=useMobileRows(query.data?.items??[],item.id);
 return <section className={s.panel}><Button variant="secondary" onClick={()=>setOpen(!open)}>{open?'Свернуть':'Проверить'} пропущенные строки</Button>{open&&(query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<><p className={s.muted}>Только личный финансовый допуск. Здесь строки с нераспознанными датами и денежными ячейками. Исправление добавит одну операцию с сохранённой ссылкой на источник.</p><MobileRecordList>{visible.rows.map(row=><MobileRecordCard key={row.source_key} title={row.counterparty||'Проблемная строка'} identity={String(row.source?.sheet??'Выписка')+' · строка '+String(row.source?.row??row.source?.line??'—')} metrics={[{label:'Сумма',value:row.amount?cashMoney(row.amount):'Нужно проверить'},{label:'Дата',value:row.paid_on??'Не распознана'},{label:'Проблемы',value:row.issues.map(issue=>problemNames[issue.code]??'Нужна проверка').join('; ')}]}>{row.note&&<p>{row.note}</p>}{write&&<Button variant="secondary" onClick={()=>setEditing(row)}>Исправить строку</Button>}</MobileRecordCard>)}</MobileRecordList><MobileListMore remaining={visible.remaining} onMore={visible.more}/>{!query.data.items.length&&<p role="status">Пропущенных строк с операциями нет.</p>}</>)}
  <GuardedDialog open={!!editing} onOpenChange={value=>{if(!value)setEditing(null)}} title="Исправить строку выписки">{editing&&<CashOperationForm key={editing.source_key} dictionary={dictionary} initial={{...editing,paid_on:editing.paid_on??undefined,period:editing.period??undefined}} submitOperation={body=>api<CashOperation>(cashRoot+'/imports/'+item.id+'/review/'+editing.source_key,'POST',{...body,import_version:query.data!.version})} onDone={()=>{setEditing(null);void query.refetch();onResolved()}}/>}</GuardedDialog>
 </section>;
}
function ImportDetails({item,write,busy,apply}:{item:CashImport;write:boolean;busy:boolean;apply:()=>void}){
 return <article className={s.panel} data-ui="record-card"><h2>{item.name}</h2><dl className={s.metrics}>{[['Операций',item.operations],['Уже в журнале',item.already_imported??0],['Без статьи',item.needs_classification],['Проблемных строк',item.invalid_rows],['Расхождений остатков',item.balance_differences]].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl><p className={s.muted}>Счета: {item.accounts.map(a=>a.name).join(', ')||'Не распознаны'}. {item.applied?'Эта загрузка уже применена.':'Операции с неверными датами и денежными ячейками не записываются в журнал.'}</p>
  {item.issues.length>0&&<details><summary>Проблемы строк · {item.invalid_rows}</summary><ul className={s.months}>{item.issues.map((issue,index)=><li key={index}><strong>{issue.sheet}, строка {issue.line} · {issue.account}</strong><span>{issue.problems.map(p=>(problemNames[p.code]??'Требуется ручная проверка')+(p.column?' · колонка '+p.column:'')).join('; ')}</span></li>)}</ul></details>}
  {item.balances.length>0?<details><summary>Сверка остатков · {item.balance_differences}</summary><ul className={s.months}>{item.balances.map((b,index)=><li key={index}><strong>{b.sheet}, строка {b.line} · {b.account}</strong><span>Ожидалось {cashMoney(b.expected)}<small>В файле {cashMoney(b.observed)} · разница {cashMoney(b.difference)}</small></span></li>)}</ul></details>:item.balance_differences>0&&<p className={s.muted}>Подробности банковских остатков доступны владельцу с личным финансовым допуском.</p>}
  {item.reports.length>0&&<p className={s.muted}>Только для сверки: {item.reports.map(r=>r.sheet+' · '+r.rows+' строк').join(', ')}.</p>}
  {item.reports.filter(r=>r.skipped_columns?.length||r.rows_after_expenses).map(r=><p key={r.sheet} className={s.muted}>{r.sheet}: {r.skipped_columns?.length?'пропущены колонки '+r.skipped_columns.map(c=>c.column+' ('+(columnProblem[c.code]??'не месяц плана')+')').join(', ')+'. ':''}{r.rows_after_expenses?'Строки ниже блока затрат (продажи, остатки, заметки) в план платежей не входят: '+r.rows_after_expenses+'.':''}</p>)}
  {!!item.undated?.length&&<p className={s.muted}>Без даты платежа (в журнал не попадают, месяц P&L останется незакрытым до разбора): {item.undated.map(u=>(u.period?u.period.slice(0,7):'месяц не указан')+' — '+u.count+' на '+cashMoney(u.amount)).join('; ')}.</p>}
  {write&&!item.applied&&<Button disabled={busy} onClick={apply}>Применить проверенные операции</Button>}
 </article>;
}

function LabelRules({scope,dictionary,onSaved}:{scope:string;dictionary:CashDictionary;onSaved:()=>void}){
 const client=useQueryClient(),[choice,setChoice]=useState<Record<string,string>>({}),[notice,inline]=useNotice();
 const labels=useQuery({queryKey:['cash',scope,'labels'],queryFn:()=>api<{items:CashLabel[]}>(cashRoot+'/rules/labels')});
 const save=useMutation({mutationFn:(item:CashLabel)=>{const category=dictionary.categories.find(c=>c.code===choice[item.label]);if(!category)throw new Error('Выберите статью');return api<{reclassified:number}>(cashRoot+'/rules/label','POST',{label:item.label,direction:item.direction,category_code:category.code,kind:category.kind})},
  onSuccess:(result,item)=>{notice(`«${item.label}»: разнесено операций ${result.reclassified}. Следующие загрузки разнесутся так же.`);void client.invalidateQueries({queryKey:['cash',scope,'labels']});onSaved()}});
 const items=labels.data?.items??[];
 if(!items.length&&!labels.error)return null;
 return <section className={s.panel} aria-label="Статьи из файла без сопоставления"><h2>Статьи из файла без сопоставления</h2>
  <p className={s.muted}>Платежи с этими статьями не входят в P&L. Выберите статью системы один раз — правило применится ко всем таким платежам и к следующим загрузкам.</p>
  {labels.error?<ErrorState error={labels.error} retry={()=>void labels.refetch()}/>:<ul className={s.months}>{items.map(item=><li key={item.label}><strong>{item.label}</strong><span>{item.count} опер. · {cashMoney(item.amount)}</span>
   <Select label={'Статья для «'+item.label+'»'} value={choice[item.label]??''} onChange={event=>setChoice({...choice,[item.label]:event.target.value})}><option value="">Выберите статью</option>{dictionary.categories.filter(c=>!['income','transfer','financing','wholesale'].includes(c.code)).map(c=><option key={c.code} value={c.code}>{c.name}</option>)}</Select>
   <Button disabled={save.isPending||!choice[item.label]} onClick={()=>save.mutate(item)}>Сопоставить</Button></li>)}</ul>}
  {save.error&&<ErrorState error={save.error}/>}{inline}
 </section>;
}
