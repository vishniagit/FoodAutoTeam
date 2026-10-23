'use client';

import {responseHelpContext} from '../../lib/contextHelp';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {api} from '../../lib/api';
import {roleNames} from '../../lib/types';
import {Badge,Button,EntityHeader,ErrorState,Skeleton,Select,DateInput} from '../../ui';
import {useSession} from '../workspace/AppShell';
import list from '../products/Pipeline.module.css';
import styles from '../supply/Suppliers.module.css';
import own from '../supply/Lots.module.css';
import {HelpHeading,ContextHelp} from '../../ui/ContextHelp';
type Owner={owner_role?:string;next_step?:string};
type Setting=Owner&{key:string;title:string;description:string;state:'ready'|'missing'|'incomplete';counts:Record<string,number|string[]>};
type Check=Owner&{key:string;title:string;description:string;status:'pending'|'confirmed'|'rejected'|'expired';version:number;observed_on:string|null;expires_on:string|null;source_note?:string;evidence_note?:string};
type Report={demo_session:boolean;configuration:Setting[];confirmations:Check[];summary:{configuration_ready:number;configuration_total:number;human_confirmed:number;human_total:number;remaining:number}};
const STATE:Record<Setting['state'],[string,'success'|'error'|'warning']>={ready:['Готово','success'],missing:['Не задано','error'],incomplete:['Не полностью','warning']};
const STATUS:Record<Check['status'],[string,'success'|'error'|'warning'|'neutral']>={confirmed:['Подтверждено','success'],pending:['Не проверено','neutral'],rejected:['Не принято','error'],expired:['Подтверждение истекло','warning']};
const WHERE:Record<string,[string,string]>={owner:['/team/people','Сотрудники'],role_coverage:['/team/people','Сотрудники'],catalog:['/products/fill','Дозаполнить товары'],links:['/products/quality','Связи товаров'],
 calendar:['/settings/calendar','Рабочий календарь'],approvals:['/tasks/approvals','Согласования'],norms:['/team/workload','Нагрузка'],freshness:['/settings/integrations','Подключения'],
 process_raci:['/team/processes','Процессы'],business_thresholds:['/sales/prices','Цены'],food_scope:['/products/specs','Пищевая информация'],golden_validation:['/finance','Финансы'],
 deployment_backup:['/settings/system','Проверить восстановление'],training:['/team/knowledge','База знаний'],data_governance:['/settings/access','Доступы'],external_inventory:['/settings/integrations','Подключения']};
const roles=(x:number|string[]|undefined)=>Array.isArray(x)?x.map(r=>roleNames[r]??r).join(', '):'';
/** What a setting check found, in words. */
export function facts(s:Pick<Setting,'key'|'counts'>){const c=s.counts,n=(k:string)=>Number(c[k]??0);
 switch(s.key){
  case 'owner':return `Сотрудников со своим входом: ${n('linked_profiles')}`;
  case 'role_coverage':return `Назначено ролей: ${n('covered_roles')} из ${n('required_roles')}`+(roles(c.missing_roles)?` · нет: ${roles(c.missing_roles)}`:'');
  case 'catalog':return `Активных товаров: ${n('active_skus')}`+(n('incomplete_skus')?` · без названия, категории, бренда или штрихкода: ${n('incomplete_skus')}`:'');
  case 'links':return `Активных товаров: ${n('active_skus')}`+(n('skus_missing_links')?` · без всех связей с 1С и площадками: ${n('skus_missing_links')}`:'');
  case 'calendar':return n('saved_version')?'Календарь сохранён':'Календарь не сохранён — сроки задач считаются без выходных';
  case 'approvals':return `Включено правил согласования: ${n('enabled_policies')}`+(roles(c.unstaffed_roles)?` · нет сотрудника с ролью: ${roles(c.unstaffed_roles)}`:'');
  case 'norms':return `Действующих нормативов времени: ${n('enabled_norms')}`;
  case 'freshness':return `Источников с отметкой свежести: ${n('current_declarations')} из ${n('checked_sources')}`;
  default:return '';}}
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
/** Getting the system ready: what is set up, what is missing and where to fix it, and the team's own checks. */
export function Launch(){const user=useSession(),client=useQueryClient();const [ask,setAsk]=useState<Check|null>(null);
 const query=useQuery({queryKey:['onboarding'],queryFn:()=>api<Report>('/onboarding')});
 const write=user.permissions.includes('team.write');
 const header=<EntityHeader title="Запуск системы" description="Что настроить и проверить, прежде чем команда каждый день работает в системе"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;const link=(key:string)=>WHERE[key]&&<Link className="fat-button fat-button-secondary" href={WHERE[key][0]}>{WHERE[key][1]}</Link>;
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.demo_session&&<p className="fat-notice">Вы в демо-режиме: сотрудники с демо-входом не считаются настоящими.</p>}
  <div data-ui="metrics" className={own.tiles}><article data-warn={s.configuration_ready<s.configuration_total} data-help-anchor><span>Настроено<ContextHelp help={{id:'settings-launch.fact-90435f3d',context:{...responseHelpContext(d),value:s.configuration_ready,unit:'number'}}}/></span><strong data-ui="metric-value">{s.configuration_ready} из {s.configuration_total}</strong></article>
   <article data-warn={s.human_confirmed<s.human_total} data-help-anchor><span>Проверено командой<ContextHelp help={{id:'settings-launch.fact-5e89b575',context:{...responseHelpContext(d),value:s.human_confirmed,unit:'number'}}}/></span><strong data-ui="metric-value">{s.human_confirmed} из {s.human_total}</strong></article><article data-bad={s.remaining>0} data-help-anchor><span>Осталось<ContextHelp help={{id:'settings-launch.fact-76a8eb13',context:{...responseHelpContext(d),value:s.remaining,unit:'number'}}}/></span><strong data-ui="metric-value">{s.remaining}</strong></article></div>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'settings-launch.7f17c7c6'}}>Настройки</HelpHeading><p className="fat-muted">Система проверяет это сама по сохранённым данным.</p>
   <ul className={list.list}>{[...d.configuration].sort((a,b)=>Number(a.state==='ready')-Number(b.state==='ready')).map(x=>{const [label,tone]=STATE[x.state];return <li key={x.key} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{x.title}</strong><Badge tone={tone}>{label}</Badge></div><small className={list.meta}><span>{facts(x)}</span></small></div>
    <p className={list.next}>Следующий шаг: {x.next_step??x.description} Роль ответственного: {roleNames[x.owner_role??'head']??x.owner_role}.</p><div className={list.actions}>{x.state!=='ready'&&link(x.key)}</div></li>;})}</ul></section>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'settings-launch.f5f86fc1'}}>Проверки командой</HelpHeading><p className="fat-muted">Это система проверить не может: руководитель отмечает, кто проверил, что получилось и до какого числа это верно.</p>
   <ul className={list.list}>{[...d.confirmations].sort((a,b)=>Number(a.status==='confirmed')-Number(b.status==='confirmed')).map(x=>{const [label,tone]=STATUS[x.status];return <li key={x.key} className={list.item}><div className={list.body}>
    <div className={list.head}><strong>{x.title}</strong><Badge tone={tone}>{label}</Badge></div>
    <small className={list.meta}><span>{x.description}</span><span>Роль ответственного: {roleNames[x.owner_role??'head']??x.owner_role}</span>{x.observed_on&&<span>проверено {day(x.observed_on)}</span>}{x.expires_on&&<span>действует до {day(x.expires_on)}</span>}</small>
    {x.evidence_note&&<p className={list.next}>{x.evidence_note}{x.source_note?` · ${x.source_note}`:''}</p>}</div>
    <div className={list.actions}>{link(x.key)}{write&&<Button variant={x.status==='confirmed'?'secondary':'primary'} onClick={()=>setAsk(x)}>Отметить</Button>}</div></li>;})}</ul></section>
  <Dialog open={!!ask} onOpenChange={o=>{if(!o)setAsk(null);}} title={ask?.title??''}>{ask&&<CheckForm x={ask} done={()=>{setAsk(null);void client.invalidateQueries({queryKey:['onboarding']});}}/>}</Dialog>
 </>;}
function CheckForm({x,done}:{x:Check;done:()=>void}){const today=new Date().toISOString().slice(0,10);
 const [v,setV]=useState({status:x.status==='expired'?'pending':x.status,who:x.source_note??'',result:x.evidence_note??'',on:x.observed_on??today,until:x.expires_on??''});
 const set=(k:'status'|'who'|'result'|'on'|'until')=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>api('/onboarding/confirmations/'+x.key,'PUT',{version:x.version,status:v.status,source_note:v.who.trim(),evidence_note:v.result.trim(),observed_on:v.on,expires_on:v.until||null}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref="/settings/launch" className={own.form} onSubmit={e=>{e.preventDefault();if(v.on&&v.on<=today&&(!v.until||v.until>=v.on))return save.mutateAsync();}}>
  <p className="fat-muted">{x.description}</p>
  <Select label="Итог" value={v.status} onChange={set('status')}><option value="confirmed">Подтверждаю</option><option value="rejected">Не принято — нужно доработать</option><option value="pending">Ещё не проверено</option></Select>
  <label>Кто и как проверял<input value={v.who} onChange={set('who')} required minLength={3} maxLength={2000} placeholder="Например: руководитель и закупщик на встрече 14.10"/></label>
  <label>Что получилось<textarea rows={3} value={v.result} onChange={set('result')} required minLength={3} maxLength={4000} placeholder="Что именно проверили и к чему пришли"/></label>
  <div className={styles.pair}><DateInput label="Дата проверки" max={today} value={v.on} onChange={set('on')} required/><DateInput label="Действует до" min={v.on} value={v.until} onChange={set('until')}/></div>
  {!!v.until&&v.until<v.on&&<p role="alert">Дата окончания не может быть раньше даты проверки.</p>}{save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!v.on||v.on>today||!!v.until&&v.until<v.on}>Сохранить</Button></GuardedForm>;}
