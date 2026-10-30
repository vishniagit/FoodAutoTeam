'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSession} from '../workspace/AppShell';
import {EntityHeader,Button,Badge,Skeleton,ErrorState,EmptyState,Dialog,KpiRow,Select} from '../../ui';
import {useNotice} from '../../ui/Toast';
import styles from '../discovery/Research.module.css';
import {type Status,type PageInfo,type Product,type Action,type CheckResult,labels,states,explain,providerName} from './model';
import {Budget,PolicyEditor,EconomicsEditor,FinanceJournal,ActionDetail} from './AutopilotEditors';
import {AutopilotReadiness} from './AutopilotReadiness';
import {AutopilotPager as Pager} from './AutopilotPager';
import own from './Autopilot.module.css';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';

export function Autopilot(){
 const user=useSession(),client=useQueryClient(),rules=useRef<HTMLDetailsElement>(null),[notice,inline]=useNotice();
 const [status,setStatus]=useState('awaiting_approval'),[offset,setOffset]=useState(0),[selected,setSelected]=useState<Product|null>(null),[detail,setDetail]=useState<Action|null>(null);
 const summary=useQuery({queryKey:['autopilot','status'],queryFn:()=>api<Status>('/v2/autopilot/status'),refetchInterval:60000});
 const actions=useQuery({queryKey:['autopilot','actions',status,offset],queryFn:()=>api<{items:Action[];pagination:PageInfo}>('/v2/autopilot/actions?'+new URLSearchParams({...(status?{status}:{}),offset:String(offset)})),refetchInterval:30000});
 const refresh=()=>{void client.invalidateQueries({queryKey:['autopilot']});void client.invalidateQueries({queryKey:['tasks']})};
 const check=useMutation({mutationFn:()=>api<CheckResult>('/v2/autopilot/check','POST'),onSuccess:()=>{notice('Проверка завершена. Решения и готовность обновлены.');refresh()}});
 const pause=useMutation({mutationFn:()=>api('/v2/autopilot/pause','POST',{version:summary.data!.control.version,paused:!summary.data!.control.paused}),onSuccess:refresh});
 const header=<EntityHeader title="Автопилот" description="Прибыль и наличие: готовность ассортимента, правила, решения и подтверждённые результаты" primary={summary.data?.can_configure?<Button disabled={check.isPending} onClick={()=>check.mutate()}>Проверить правила сейчас</Button>:undefined}/>;
 if(summary.isPending)return <>{header}<Skeleton/></>;
 if(!summary.data)return <>{header}<ErrorState error={summary.error} retry={()=>void summary.refetch()}/></>;
 const data=summary.data,hasActions=Object.values(data.counts).some(value=>value>0);
 const openRules=()=>{if(rules.current){rules.current.open=true;rules.current.scrollIntoView({block:'start'})}};
 return <div className={styles.workspace+' '+own.workspace}>
  {header}
  {summary.error&&<ErrorState error={summary.error} retry={()=>void summary.refetch()}/>}
  {hasActions&&<KpiRow items={['succeeded','awaiting_approval','blocked','uncertain'].map(key=>({label:states[key],help:{id:'autopilot.state',context:{value:data.counts[key]??0,unit:'number',source:'Состояние: '+states[key]}} as const,value:data.counts[key]??0}))} help={{id:'autopilot-autopilot.block',context:responseHelpContext(data)}}/>}
  <section className={styles.panel}><div className={styles.heading}><div><h2>{data.control.paused?'Новые действия остановлены':'Контроль автоматизации'}</h2><p className={styles.muted}>Проверка уже отправленных команд продолжается при остановке. Новые правила начинают с наблюдения; автоматический режим доступен после {data.shadow_days} дней с неизменными настройками.</p></div>{data.can_configure&&<Button variant={data.control.paused?'primary':'danger'} disabled={pause.isPending} onClick={()=>pause.mutate()}>{data.control.paused?'Возобновить':'Остановить новые действия'}</Button>}</div>
   {data.can_configure&&<div className={styles.actions}><span className={styles.muted}>Проверка формирует решения; исполнением управляет фоновый обработчик.</span></div>}
   {pause.error&&<ErrorState error={pause.error}/>} {check.error&&<ErrorState error={check.error}/>} {inline}{check.data?.results?.filter(result=>result.blocked).map(result=><p key={result.kind+result.provider} role="alert">{labels[result.kind]} · {providerName(result.provider)}: {explain(result.blocked!)}</p>)}
  </section>
  <section className={styles.panel} data-help-anchor><HelpHeading as="h2" help={{id:'autopilot-autopilot.9978ac34'}}>Действия</HelpHeading><div className={styles.toolbar}><Select label="Показать" value={status} onChange={event=>{setStatus(event.target.value);setOffset(0)}}><option value="">Все действия</option>{Object.entries(states).map(([key,label])=><option key={key} value={key}>{label}</option>)}</Select></div>
   {actions.isPending?<Skeleton/>:actions.error?<ErrorState error={actions.error} retry={()=>void actions.refetch()}/>:actions.data?.items.length?<div className={styles.rows}>{actions.data.items.map(action=><article className={styles.row} key={action.id}><div className={styles.heading}><h3>{action.title}</h3><Badge tone={action.status==='blocked'||action.status==='uncertain'?'warning':'neutral'}>{states[action.status]}</Badge><ContextHelp help={{id:'autopilot.state',context:{source:states[action.status],warnings:[explain(action.reason)]}}}/></div><p>{explain(action.reason)}</p><div className={styles.metrics}><span>{labels[action.kind]} · {providerName(action.provider)}</span><span>{new Date(action.created_at).toLocaleString('ru-RU')}</span></div>{action.result.supplier_notified===false&&<p>Заказ создан. Передачу поставщику нужно подтвердить в задаче закупщика.</p>}{action.result.marketplace_slot_booked===false&&<p>План подготовлен. Слот на площадке ещё не забронирован.</p>}<Button variant="secondary" onClick={()=>setDetail(action)}>Открыть решение</Button></article>)}</div>:<EmptyState title={hasActions?"Нет действий в этом состоянии":"Автоматических действий пока нет"} description="Сохраните правило и выполните проверку. Наблюдение сохраняет решения для оценки до включения исполнения." action={hasActions?<Button variant="secondary" onClick={()=>{setStatus('');setOffset(0)}}>Показать все действия</Button>:data.can_configure?<Button variant="secondary" onClick={openRules}>Настроить правило</Button>:<Link className="fat-button fat-button-secondary" href="#autopilot-assortment">Проверить ассортимент</Link>}/>}
   {actions.data&&<Pager page={actions.data.pagination} setOffset={setOffset}/>}
  </section>
  <AutopilotReadiness onEconomics={setSelected}/>
  {user.permissions.includes('finance.read')&&<FinanceJournal/>}
  {data.can_configure&&<details ref={rules} id="autopilot-rules" className={styles.panel}><summary>Правила и бюджеты</summary><Budget key={data.control.version} control={data.control} done={refresh}/><PolicyEditor policies={data.policies} capabilities={data.capabilities} done={refresh}/></details>}
  {selected&&<Dialog open onOpenChange={open=>{if(!open)setSelected(null)}} title={'Экономика · '+selected.name}><EconomicsEditor product={selected} done={()=>{setSelected(null);refresh()}}/></Dialog>}
  {detail&&<Dialog open side onOpenChange={open=>{if(!open)setDetail(null)}} title="Решение автопилота"><ActionDetail initial={detail} canDecide={data.can_configure} done={()=>{setDetail(null);refresh()}}/></Dialog>}
 </div>;
}
