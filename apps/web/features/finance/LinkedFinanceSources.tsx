'use client';
import {useRef,useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EmptyState,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {ContextHelp} from '../../ui/ContextHelp';
import {useSession} from '../workspace/AppShell';
import type {CashDictionary} from './cash';
import {LinkedFinanceSourceForm} from './LinkedFinanceSourceForm';
import {LinkedFinanceSourceReview} from './LinkedFinanceSourceReview';
import {linkedSourcesRoot,linkedSourceStatus,sourceErrorText,sourceSchedule,sourceTime,type LinkedFinanceSource} from './linkedFinanceSources';
import s from './LinkedFinanceSources.module.css';
const explanation={title:'Связанная финансовая таблица',description:'Источник проверяется по расписанию. Новые строки с уже проверенными правилами могут поступать автоматически, а изменения существующих сумм проходят сравнение.',caveat:'Первое применение и включение проверок требуют явного подтверждения. Планы и контрольные остатки не становятся фактическими расходами.',knowledge:{code:'guide-finance',section:'expenses'}};

export function LinkedFinanceSources({scope,write,dictionary,imports=[],onApplied}:{scope:string;write:boolean;dictionary:CashDictionary;imports?:{id:string;name:string}[];onApplied:()=>void}){
 const user=useSession(),client=useQueryClient(),syncKeys=useRef(new Map<string,string>()),canManage=write&&dictionary.payroll_access&&!user.demo;
 const [editor,setEditor]=useState<{source?:LinkedFinanceSource;accounts?:string[]}|null>(null),[review,setReview]=useState<LinkedFinanceSource|null>(null),[notice,setNotice]=useState('');
 const query=useQuery({queryKey:['cash',scope,'linked-sources'],queryFn:()=>api<{items:LinkedFinanceSource[]}>(linkedSourcesRoot),refetchInterval:5000});
 const refresh=()=>{void query.refetch();void client.invalidateQueries({queryKey:['cash',scope,'linked-source-runs']})};
 const sync=useMutation({mutationFn:(source:LinkedFinanceSource)=>{const token=source.id+':'+source.version;let key=syncKeys.current.get(token);if(!key){key=crypto.randomUUID();syncKeys.current.set(token,key)}return api(linkedSourcesRoot+'/'+source.id+'/sync','POST',{version:source.version,request_key:key})},onSuccess:(_result,source)=>{syncKeys.current.delete(source.id+':'+source.version);setNotice('Источник поставлен на проверку. Существующие суммы сохранятся до принятия изменений.');setReview(source);refresh()}});
 const toggle=useMutation({mutationFn:(source:LinkedFinanceSource)=>api<LinkedFinanceSource>(linkedSourcesRoot+'/'+source.id,'PATCH',{version:source.version,enabled:!source.enabled}),onSuccess:source=>{setNotice(source.enabled?'Ежедневная проверка включена.':'Ежедневная проверка приостановлена.');refresh()}});
 const busy=sync.isPending||toggle.isPending;
 const selectedSource=review&&((query.data?.items.find(item=>item.id===review.id)?.version??0)>=review.version?query.data!.items.find(item=>item.id===review.id)!:review);
 return <section className={s.workspace} aria-label="Связанные финансовые таблицы"><div className={s.head}><div><h2>Таблицы по ссылке <ContextHelp definition={explanation}/></h2><p className={s.muted}>Ежедневная проверка и понятное сравнение новых данных с журналом.</p></div>{canManage&&<Button type="button" onClick={()=>{setEditor({});setNotice('')}}>Подключить таблицу</Button>}</div>
  {!dictionary.payroll_access&&<p className={s.notice}>Настройку банковских источников и просмотр строк выполняет ответственный с личным финансовым допуском.</p>}
  {notice&&<p role="status" className={s.notice}>{notice}</p>}
  {query.isPending?<Skeleton label="Загрузка связанных таблиц" retry={()=>void query.refetch()}/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!query.data?.items.length?<EmptyState title="Таблицы по ссылке ещё не подключены" description="Подключите финансовую таблицу, выберите листы и проверьте первое сравнение."/>:<ul className={s.cards}>{query.data.items.map(source=>{const state=linkedSourceStatus(source);return <li key={source.id} className={s.card}><div className={s.head}><h3>{source.name}</h3><Badge tone={state.tone}>{state.label}</Badge></div>
   <dl className={s.facts}><div><dt>Последняя проверка</dt><dd>{sourceTime(source.last_checked_at)}</dd></div><div><dt>Последняя успешная проверка</dt><dd>{sourceTime(source.last_success_at)}</dd></div><div><dt>Фактические операции по</dt><dd>{sourceTime(source.factual_data_date,true)}</dd></div><div><dt>Расписание</dt><dd>{sourceSchedule(source.schedule)}</dd></div><div><dt>Следующая проверка</dt><dd>{source.enabled?sourceTime(source.next_run_at):'Не включена'}</dd></div><div><dt>Листы</dt><dd>{source.selected_sheets.join(', ')}</dd></div></dl>
   {canManage&&source.url&&<a href={source.url} target="_blank" rel="noopener noreferrer">Открыть исходную таблицу</a>}
   {source.last_error_code&&<p className={s.notice}>{sourceErrorText[source.last_error_code]??'Проверка остановлена. Откройте результат или повторите запрос.'}</p>}
   {canManage&&<div className={s.actions}><Button type="button" variant="secondary" onClick={()=>{setReview(source);setNotice('')}}>Проверить изменения</Button><Button type="button" variant="secondary" disabled={busy||source.status==='queued'||source.status==='running'} onClick={()=>sync.mutate(source)}>Проверить сейчас</Button><Button type="button" variant="ghost" onClick={()=>setEditor({source})}>Настроить</Button>{source.initial_accepted_at&&<Button type="button" variant="ghost" disabled={busy} onClick={()=>toggle.mutate(source)}>{source.enabled?'Приостановить':'Включить ежедневную проверку'}</Button>}</div>}
  </li>})}</ul>}
  {sync.error&&<ErrorState error={sync.error}/>} {toggle.error&&<ErrorState error={toggle.error}/>}
  <GuardedDialog side open={!!editor} onOpenChange={open=>{if(!open)setEditor(null)}} title={editor?.source?'Настройка финансовой таблицы':'Подключить финансовую таблицу'}>{editor&&<LinkedFinanceSourceForm key={editor.source?.id??'new'} source={editor.source} accounts={editor.accounts} dictionary={dictionary} imports={imports} onSaved={source=>{const existing=!!editor.source;setEditor(null);setReview(source);setNotice('Источник сохранён. Сначала проверьте сравнение и статьи.');if(existing)sync.mutate(source);refresh()}}/>}</GuardedDialog>
  <GuardedDialog side open={!!review&&!editor} onOpenChange={open=>{if(!open)setReview(null)}} title="Проверка финансовой таблицы">{selectedSource&&<LinkedFinanceSourceReview scope={scope} source={selectedSource} dictionary={dictionary} onConfigure={accounts=>setEditor({source:selectedSource,accounts})} onApplied={result=>{setReview(null);setNotice(`Применено новых строк: ${result.created}; изменений: ${result.changed}.`+(result.enabled?' Ежедневная проверка включена.':' Ежедневная проверка пока выключена.'));refresh();onApplied()}}/>}</GuardedDialog>
 </section>;
}
