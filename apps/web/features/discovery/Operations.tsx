'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {EntityHeader,Button,Badge,Skeleton,ErrorState,EmptyState,KpiRow,Select} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {useSession} from '../workspace/AppShell';
import styles from './Research.module.css';
import local from './Operations.module.css';

type Rule={mode:'disabled'|'observe'|'active';days:number};
type Group={code:string;title:string;check:string;count:number;source_count:number;mode:Rule['mode']|'domain';days:number;href:string};
type Item={id:string;rule:string;title:string;label:string;role:string;href:string;action:string;due_on:string|null;updated_at:string|null};
type Policy={version:number;rules:Record<string,Rule>;can_configure:boolean;last_run_at:string|null;last_result:{created?:number;closed?:number;scanned?:number;blocked?:string;error?:string}};
type Report={as_of:string;groups:Group[];items:Item[];total:number;page_total:number|null;policy:Policy};

export function Operations(){
 const params=useSearchParams(),client=useQueryClient(),user=useSession();
 const [filter,setFilter]=useState(params.get('rule')??''),[offset,setOffset]=useState(0);
 const query=useQuery({queryKey:['lifecycle',filter,offset],queryFn:()=>api<Report>('/v2/lifecycle?'+new URLSearchParams({...(filter?{rule:filter}:{}),offset:String(offset)})),refetchInterval:60000});
 const checked=query.data?.groups.filter(group=>!filter||group.code===filter)??[],hasSources=checked.some(group=>group.source_count>0||group.count>0),hasCases=checked.some(group=>group.count>0),missing=checked.filter(group=>!group.source_count&&group.count===0);
 const refresh=()=>{void client.invalidateQueries({queryKey:['lifecycle']});void client.invalidateQueries({queryKey:['tasks']})};
 const run=useMutation({mutationFn:()=>api('/v2/lifecycle/check','POST'),onSuccess:refresh});
 return <div className={styles.workspace+' '+local.workspace}>
  <EntityHeader title="Центр команды" description="Отклонения, ответственные и следующий шаг команды" primary={user.permissions.includes('autopilot.read')?<Link className="fat-button fat-button-primary" href="/operations/autopilot">Открыть автопилот</Link>:undefined}/>

  {query.isPending?<Skeleton/>:query.error&&!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {query.data.total>0&&<KpiRow items={[{label:'Требуют внимания',value:query.data.total},{label:'Направлений с отклонениями',value:query.data.groups.filter(group=>group.count>0).length},{label:'Направлений с данными',value:query.data.groups.filter(group=>group.source_count>0||group.count>0).length}]}/>}
   <p className={styles.muted}>Данные на {new Date(query.data.as_of).toLocaleString('ru-RU')}. {user.permissions.includes('integrations.read')&&<Link className="fat-link" href="/settings/integrations">Состояние загрузок</Link>}</p>
   {query.data.groups.some(group=>group.count>0)&&<div className={styles.actions} role="group" aria-label="Направления контроля">{query.data.groups.filter(group=>group.count>0).map(g=><button key={g.code} className={'fat-control '+local.chip} aria-pressed={filter===g.code} onClick={()=>{setFilter(filter===g.code?'':g.code);setOffset(0)}}><span className={styles.heading}><strong>{g.title}</strong><Badge tone="warning">{g.count}</Badge></span></button>)}</div>}
   {query.data.total>0&&query.data.groups.some(group=>group.count===0&&group.source_count>0)&&<p className={styles.muted}>Без отклонений: {query.data.groups.filter(group=>group.count===0&&group.source_count>0).map(group=>group.title).join(', ')}.</p>}
   {query.data.total>0&&query.data.groups.some(group=>group.source_count===0&&group.count===0)&&<p className={styles.muted}>Нет исходных записей: {query.data.groups.filter(group=>group.source_count===0&&group.count===0).map(group=>group.title).join(', ')}.</p>}
   <div className={styles.toolbar}><Select label="Показать направление" value={filter} onChange={e=>{setFilter(e.target.value);setOffset(0)}}><option value="">Обзор: первые 3 случая каждого направления</option>{query.data.groups.map(g=><option key={g.code} value={g.code}>{g.title} · {g.count}</option>)}</Select>{filter&&<Button variant="ghost" onClick={()=>{setFilter('');setOffset(0)}}>Сбросить фильтр</Button>}</div>
   {query.isError&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
   {query.data.items.length?<div className={styles.rows}>{query.data.items.map(i=><article key={i.rule+i.id} className={styles.row}><div className={styles.heading}><h2>{i.title}</h2><Badge>{user.role_names[i.role]??i.role}</Badge></div><strong>{i.label}</strong><p>{i.action}</p><div className={styles.metrics}>{i.due_on&&<span>Срок: {i.due_on}</span>}<span>Источник обновлён: {i.updated_at?new Date(i.updated_at).toLocaleString('ru-RU'):'в источнике дата не указана'}</span></div><Link className="fat-button fat-button-secondary" href={i.href}>Открыть рабочий блок</Link></article>)}</div>:<EmptyState title={hasCases?'На этой странице нет случаев':hasSources?'Без отклонений':'Пока нет исходных данных'} description={hasCases?'Измените фильтр или откройте предыдущую страницу.':hasSources?'По доступным проверкам отклонений нет. '+(missing.length?'Нет исходных записей: '+missing.map(group=>group.title).join(', ')+'.':'Все направления с данными проверены.'):'Подключите источники и добавьте записи, чтобы команда могла контролировать отклонения.'} href={user.permissions.includes('integrations.read')?'/settings/integrations':'/tasks?scope=mine'} label={user.permissions.includes('integrations.read')?'Открыть подключения':'Открыть мои задачи'}/>}
   {filter&&<div className={styles.actions}><Button variant="secondary" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-25))}>Назад</Button><span>Страница {offset/25+1} · всего {query.data.page_total}</span><Button variant="secondary" disabled={offset+25>=(query.data.page_total??0)} onClick={()=>setOffset(n=>n+25)}>Далее</Button></div>}
   {query.data.policy.can_configure&&<details className={styles.panel}><summary>Автоматизация внутренних задач</summary><p>Наблюдение показывает случаи. Активный режим проверяет данные каждые 5 минут и создаёт задачу ответственной роли. Закрытая человеком задача не повторяется до устранения и нового появления условия. Внешние операции подтверждаются в соответствующих блоках.</p><p>Сроки партий и документов контролируются существующими правилами в рабочих блоках. Здесь настраиваются отдельные задачи по карантину и другим отклонениям; уже существующие задачи по поставке или оплате используются повторно.</p><PolicyForm key={query.data.policy.version} policy={query.data.policy} groups={query.data.groups} done={refresh}/><div className={styles.actions}><Button variant="secondary" disabled={run.isPending||query.data.policy.version===0} onClick={()=>run.mutate()}>Проверить сейчас</Button></div>{run.error&&<ErrorState error={run.error}/>}<p className={styles.muted}>{query.data.policy.last_run_at?'Последняя проверка: '+new Date(query.data.policy.last_run_at).toLocaleString('ru-RU'):'Проверка ещё не запускалась'}{query.data.policy.last_result.blocked?' · свяжите владельца правил с активным сотрудником и проверьте его права; затем сохраните режимы заново':''}</p>{query.data.policy.last_result.error&&<p role="alert">Проверка не завершена. Подробности доступны в состоянии системы.</p>}{run.isSuccess&&!query.data.policy.last_result.blocked&&!query.data.policy.last_result.error&&<p role="status">Проверка завершена. Создано: {query.data.policy.last_result.created??0}; закрыто: {query.data.policy.last_result.closed??0}; проверено записей: {query.data.policy.last_result.scanned??0}.</p>}</details>}
  </>}
  <KnowledgeFinder/>
 </div>;
}

function PolicyForm({policy,groups,done}:{policy:Policy;groups:Group[];done:()=>void}){
 const [rules,setRules]=useState(policy.rules),[saved,setSaved]=useState(false);
 const save=useMutation({mutationFn:()=>api('/v2/lifecycle/policy','PUT',{version:policy.version,rules}),onSuccess:()=>{setSaved(true);done()}});
 return <GuardedForm draft={rules} clean={saved||JSON.stringify(rules)===JSON.stringify(policy.rules)} busy={save.isPending} error={save.error} reviewHref="/operations" onSubmit={e=>{e.preventDefault();return save.mutateAsync()}} className={styles.form}>
  {groups.filter(g=>rules[g.code]).map(g=><div className={styles.pair} key={g.code}><label>{g.check}<select value={rules[g.code].mode} onChange={e=>{setSaved(false);setRules({...rules,[g.code]:{...rules[g.code],mode:e.target.value as Rule['mode']}})}}><option value="disabled">Выключено</option><option value="observe">Наблюдать</option><option value="active">Создавать задачи</option></select></label></div>)}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Сохранить режимы</Button>
 </GuardedForm>;
}

type Hit={document_id:string;version_id:string;document_title:string;section_title:string;revision:number;source_ref:string;stale:boolean;excerpt:{text:string}};
export function KnowledgeFinder(){
 const [draft,setDraft]=useState(''),[q,setQ]=useState('');
 const query=useQuery({queryKey:['lifecycle-knowledge',q],queryFn:()=>api<{results:Hit[]}>('/knowledge/search?'+new URLSearchParams({q,include_stale:'false',limit:'5'})),enabled:q.length>=2});
 return <section className={styles.panel}><h2>Найти регламент для решения</h2><p className={styles.muted}>Поиск по действующим разделам базы знаний с учётом прав. Показываются точные фрагменты и версии источников.</p><form className={styles.toolbar} onSubmit={e=>{e.preventDefault();setQ(draft.trim())}}><label>Вопрос или тема<input maxLength={200} minLength={2} required value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Например: приёмка образцов"/></label><Button type="submit" variant="secondary">Найти регламент</Button></form>{query.isFetching&&<p role="status">Ищем в базе знаний…</p>}{query.error&&<ErrorState error={query.error}/>}<div className={styles.rows}>{query.data?.results.map(h=><article key={h.version_id+h.section_title} className={styles.source}><h3>{h.document_title} · {h.section_title}</h3><blockquote>{h.excerpt.text}</blockquote><p>Версия {h.revision} · {h.source_ref}</p><Link className="fat-link" href={'/team/knowledge?doc='+h.document_id}>Открыть регламент</Link></article>)}</div>{query.isSuccess&&!query.data.results.length&&<p role="status">В действующих доступных регламентах ответа нет. Уточните запрос или попросите владельца добавить документ.</p>}</section>;
}
