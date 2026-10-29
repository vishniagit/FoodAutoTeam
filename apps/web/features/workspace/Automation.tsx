'use client';
import {useState} from 'react';
import styles from '../../ui/OverviewTiles.module.css';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedForm} from '../../ui/FormGuard';
import {EntityHeader,Badge,Button,ErrorState,Skeleton,InlineDisclosure,Select} from '../../ui';
import {useSession} from './AppShell';
import {ContextHelp} from '../../ui/ContextHelp';
type Rule={code:string;name:string;role:string;mode:string;version:number;config:Record<string,number>;last_result:{signals:number;created:number;closed:number;pending?:number;groups?:number}|null};
const modeHelp:Record<string,string>={
 disabled:'Правило выключено: проверка по этому правилу не выполняется.',
 observe:'Правило ищет проблемы и показывает результаты. Задачи не создаются и не закрываются.',
 active:'Правило создаёт задачу при обнаружении проблемы и закрывает её после устранения подтверждённой причины.',
};
const labels:Record<string,string>={days:'Порог запаса, дней',lead_days:'Срок поставки, дней',drop_percent:'Падение продаж, %',min_units:'Не меньше продаж в неделю, шт.',min_sold:'Не меньше продаж за 30 дней, шт.',rating:'Оценка не выше',min_reviews:'Не меньше отзывов за 30 дней и за 60 дней до этого',hours:'Вопрос ждёт ответа дольше, часов',drr:'Доля рекламных расходов в выручке (ДРР), %',min_spend:'Расход на рекламу за неделю не меньше, ₽'};
export function Automation(){
 const [savedCode,setSavedCode]=useState('');
 const query=useQuery({queryKey:['signal-rules'],queryFn:()=>api<{items:Rule[]}>('/v2/automation/rules')}),client=useQueryClient();
 const run=useMutation({mutationFn:()=>api('/v2/automation/run','POST'),onSuccess:()=>{void client.invalidateQueries({queryKey:['signal-rules']});void client.invalidateQueries({queryKey:['day']});}});
 return <div className={styles.workspace}><EntityHeader title="Автоматизация" description="Выберите, какие проблемы отслеживать и когда создавать задачи" action={<Button disabled={run.isPending} aria-busy={run.isPending} onClick={()=>run.mutate()}>{run.isPending?'Проверяем правила…':'Проверить сейчас'}</Button>}/>
  {run.error&&<ErrorState error={run.error}/>} {query.error&&query.data&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{run.isSuccess&&!run.isPending&&<p className="fat-success-state" role="status">Проверка выполнена. Результаты обновлены в карточках правил.</p>}
  <details className="fat-panel fat-disclosure"><summary>Как работают режимы</summary><p>Сначала выберите режим и настройте пороги в карточке, затем нажмите «Сохранить». Кнопка «Проверить сейчас» запускает проверку по сохранённым настройкам. Недоступные данные не считаются исправленной проблемой.</p></details>
  {query.isPending?<Skeleton/>:query.error&&!query.data?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:<div className="fat-grid">{query.data.items.map(r=><RuleCard key={r.code} rule={r} saved={savedCode===r.code} onSaved={()=>setSavedCode(r.code)}/>)}</div>}
 </div>;
}
function RuleCard({rule,saved,onSaved}:{rule:Rule;saved:boolean;onSaved:()=>void}){
 const user=useSession(),[mode,setMode]=useState(rule.mode),[config,setConfig]=useState(rule.config),client=useQueryClient();
 const [basis,setBasis]=useState({version:rule.version,mode:rule.mode,config:rule.config});
 const changed=mode!==basis.mode||JSON.stringify(config)!==JSON.stringify(basis.config);
 const save=useMutation({mutationFn:()=>api<{version:number}>('/v2/automation/rules','PATCH',{code:rule.code,version:basis.version,mode,config}),onSuccess:result=>{setBasis({version:result.version,mode,config});onSaved();void client.invalidateQueries({queryKey:['signal-rules']});}});
 return <section className="fat-panel fat-form-card"><GuardedForm draft={{mode,config}} clean={!changed} busy={save.isPending} error={save.error} reviewHref="/settings/automation" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <div className="fat-record-line"><Badge>{rule.code}</Badge><small className="fat-muted">Ответственный: {user.role_names[rule.role]??rule.role}</small></div><h2>{rule.name}</h2>
  <Select label="Режим" aria-describedby={`automation-mode-${rule.code}`} value={mode} onChange={e=>setMode(e.target.value)}><option value="disabled">Выключено</option><option value="observe">Наблюдать</option><option value="active">Создавать задачи</option></Select><small id={`automation-mode-${rule.code}`} className="fat-field-help">{modeHelp[mode]}</small>
  {rule.code==='S2'&&<p className="fat-muted fat-caption">Проблема открывается и закрывается после двух подтверждений подряд. Повторная проверка сразу не считается новым подтверждением.</p>}
  {rule.code==='S13'&&<p className="fat-muted fat-caption">Обычный сбой должен длиться 6 часов. Окончательный отказ доступа требует внимания сразу; лимит запросов не создаёт задачу.</p>}
  {rule.code==='S3'&&<p className="fat-muted fat-caption">Товары и возможные причины собираются в одну задачу на неделю.</p>}
  {rule.code==='S9'&&<p className="fat-muted fat-caption">Карточки собраны по типу ошибки. Полный список находится в сводной задаче.</p>}
  {Object.keys(config).length>0&&<InlineDisclosure title="Пороги и условия" count={Object.keys(config).length} storageKey={'foodautoteam:inner:rule:'+rule.code} defaultOpen><div className="fat-field-grid">{Object.entries(config).map(([key,value])=><label key={key}>{labels[key]??key}<input type="number" value={value} min={key==='lead_days'?0:key==='min_reviews'?2:key==='min_spend'?100:1} max={key==='rating'?5:key==='drop_percent'?100:key==='min_units'||key==='min_sold'?10000:key==='min_reviews'?1000:key==='hours'?720:key==='drr'?100:key==='min_spend'?1000000:365} onChange={e=>setConfig({...config,[key]:Number(e.target.value)})}/></label>)}</div></InlineDisclosure>}
  {save.error&&<ErrorState error={save.error}/>}<div className="fat-block-actions"><Button type="submit" variant="secondary" disabled={save.isPending||!changed} aria-busy={save.isPending}>{save.isPending?'Сохраняем…':'Сохранить'}</Button>{changed?<small role="status">Изменения не сохранены</small>:saved&&<small className="fat-saved-note" role="status">Настройки сохранены</small>}</div>
  {rule.last_result?<InlineDisclosure title="Последняя проверка" storageKey={'foodautoteam:inner:rule-result:'+rule.code}><dl className="fat-info-grid"><div><dt>Случаев в данных<ContextHelp help={{id:'workspace-automation.0da3f201'}}/></dt><dd>{rule.last_result.signals}</dd></div><div><dt>Создано задач<ContextHelp help={{id:'workspace-automation.f1b9247f'}}/></dt><dd>{rule.last_result.created}</dd></div><div><dt>Закрыто задач<ContextHelp help={{id:'workspace-automation.d47275c0'}}/></dt><dd>{rule.last_result.closed}</dd></div>{rule.last_result.pending!==undefined&&<div><dt>Ожидают подтверждения<ContextHelp help={{id:'workspace-automation.3f0213b5'}}/></dt><dd>{rule.last_result.pending}</dd></div>}{rule.last_result.groups!==undefined&&<div><dt>Сводных задач<ContextHelp help={{id:'workspace-automation.990cd5c1'}}/></dt><dd>{rule.last_result.groups}</dd></div>}</dl></InlineDisclosure>:<p className="fat-muted fat-footnote">Результатов пока нет. Сохраните настройки и запустите проверку.</p>}
 </GuardedForm></section>;
}
