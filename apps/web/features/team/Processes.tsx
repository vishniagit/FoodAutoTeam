'use client';
import {useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {Badge,Button,EntityHeader,ErrorState,Skeleton,EmptyState,Select,DateInput} from '../../ui';
import styles from './Processes.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
type Step={key:string;title:string;role:string;days:number;note:string;checklist:string[];doc?:string;result_required?:boolean;result_label?:string};
type StepResult={revision:number;outcome:'confirmed'|'needs_review'|'not_confirmed';source_ref:string;note:string;observed_on:string;recorded_at:string;recorded_by:string;responsible_name:string;basis:'manual_attestation';external_verified:false};
type RunStep={key:string;title:string;role:string;role_name:string;due_on:string;task_id:string|null;status:string;status_name:string;late:boolean;task_version?:number;result_required?:boolean;result_label?:string;result_state?:string;result?:StepResult|null;result_history?:StepResult[];can_record_result?:boolean;responsible_name?:string|null};
type Run={id:string;version:number;title:string;started_on:string;state:'running'|'done'|'cancelled';done:number;total:number;current:number|null;late:boolean;steps:RunStep[]};
type Process={id:string;version:number;title:string;purpose:string;trigger:string;active:boolean;owner_role:string;owner_name:string;steps:(Step&{role_name:string;doc_title?:string|null})[];days:number;roles:string[];
 running:Run[];finished:Run[];launched:number;can_launch:boolean};
type Data={items:Process[];roles:Record<string,string>;docs:{code:string;title:string}[];today:string;can:{write:boolean}};
type Draft={title:string;purpose:string;trigger:string;owner_role:string;active:boolean;steps:Step[]};
const day=(x:string)=>new Date(x+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long'});
/** Deadline of each step when the launch starts on a day: steps go one after another, each takes its days. */
export function schedule(steps:{days:number}[],start:string){const d=new Date(start+'T12:00:00');return steps.map(s=>{d.setDate(d.getDate()+s.days);return d.toISOString().slice(0,10);});}
/** Checklist items from a text area: one per line, blanks dropped. */
export function lines(text:string){return text.split('\n').map(l=>l.replace(/^[-•*\d.)\s]+/,'').trim()).filter(Boolean).slice(0,20);}
/** Days in words: 0 — the same day, then 1 день, 2 дня, 5 дней. */
export function days(n:number){if(!n)return 'в тот же день';const t=n%10,h=n%100;return n+' '+(t===1&&h!==11?'день':t>=2&&t<=4&&(h<12||h>14)?'дня':'дней');}
const step=(i:number,title:string,role:string,d:number,note='',checklist:string[]=[]):Step=>({key:'s'+(i+1),title,role,days:d,note,checklist});
const TEMPLATES:Draft[]=[
 {title:'Запуск новинки на маркетплейсах',purpose:'Новый продукт доходит от решения до первой поставки без пропущенных шагов',trigger:'Когда идею утвердили на комитете',owner_role:'product_manager',active:true,
  steps:[step(0,'Утвердить цену и себестоимость','head',2),step(1,'Заказать и оценить образцы','buyer',10,'Образцы от 2–3 поставщиков',['Вкус','Упаковка','Документы']),step(2,'Согласовать состав и этикетку','product_manager',5),
   step(3,'Сделать дизайн упаковки','designer',7),step(4,'Получить первую партию','buyer',20),step(5,'Завести карточки на WB и Ozon','marketplace_manager',3,'',['Фото','Описание','Характеристики']),step(6,'Отгрузить первую поставку','logistician',5)]},
 {title:'Поставка на склад маркетплейса',purpose:'Товар доезжает до склада площадки до того, как закончится',trigger:'Когда запаса на площадке меньше чем на 3 недели',owner_role:'logistician',active:true,
  steps:[step(0,'Решить, что и сколько везти','buyer',1,'По экрану «Закупки и склад»'),step(1,'Создать поставку в кабинете и выбрать слот','logistician',1),step(2,'Собрать, промаркировать и отгрузить','logistician',2,'',['Этикетки на коробки','Накладная','Фото паллет']),step(3,'Проверить приёмку на складе','logistician',3)]},
 {title:'Приёмка партии от поставщика',purpose:'Принимаем только то, что заказали, и сразу разбираем расхождения',trigger:'Когда поставщик сообщил дату отгрузки',owner_role:'buyer',active:true,
  steps:[step(0,'Согласовать дату и время машины','buyer',1),step(1,'Принять и пересчитать','logistician',1,'',['Сверить накладную с заказом','Проверить срок годности','Проверить маркировку']),step(2,'Разобрать расхождения с поставщиком','buyer',3),step(3,'Оплатить по факту приёмки','finance',2)]},
 {title:'Разбор негативного отзыва',purpose:'Покупатель получает ответ, а причина — решение',trigger:'Когда пришёл отзыв на 1–3 звезды',owner_role:'marketplace_manager',active:true,
  steps:[step(0,'Ответить покупателю','marketplace_manager',1),step(1,'Найти причину: партия, упаковка, доставка','product_manager',3),step(2,'Решить, что исправить','head',2)]}];
const TONE:Record<string,'neutral'|'warning'|'success'|'error'>={done:'success',cancelled:'neutral',in_progress:'warning',waiting:'warning'};
/** Team processes: who does what and in how many days; a launch sets the tasks. */
export function Processes(){
 const confirm=useConfirm();const client=useQueryClient();const [edit,setEdit]=useState<{process:Process|null;draft:Draft}|null>(null);const [launch,setLaunch]=useState<Process|null>(null);const [resultTarget,setResultTarget]=useState<{runId:string;stepKey:string}|null>(null);
 const query=useQuery({queryKey:['processes'],queryFn:()=>api<Data>('/v2/team/processes')});
 const refresh=()=>void client.invalidateQueries({queryKey:['processes']});
 const stop=useMutation({mutationFn:(r:Run)=>api('/v2/team/process-runs/'+r.id+'/cancel','POST',{version:r.version}),onSettled:refresh});
 const blank:Draft={title:'',purpose:'',trigger:'',owner_role:'head',active:true,steps:[step(0,'','head',1)]};
 const header=<EntityHeader title="Процессы" description="Как команда делает повторяющуюся работу: шаги, кто отвечает и сколько дней" action={query.data?.can.write?<Button onClick={()=>setEdit({process:null,draft:blank})}>Новый процесс</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,running=d.items.flatMap(p=>p.running.map(r=>({run:r,process:p})));
 const selectedRun=d.items.flatMap(p=>[...p.running,...p.finished]).find(r=>r.id===resultTarget?.runId),selectedStep=selectedRun?.steps.find(s=>s.key===resultTarget?.stepKey);
 const chooseResult=(run:Run,step:RunStep)=>setResultTarget({runId:run.id,stepKey:step.key});
 const ask=async(r:Run)=>{if(await confirm({title:`Остановить «${r.title}»?`,description:'Невыполненные задачи этого запуска будут отменены.',confirmLabel:'Остановить',danger:true}))stop.mutate(r);};
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {running.length>0&&<section className={styles.block} aria-labelledby="runs-title" data-help-anchor><HelpHeading as="h2" help={{id:'team-processes.0a0b830a'}} id="runs-title">Идут сейчас · {running.length}</HelpHeading>
   <ul className={styles.runs}>{running.map(({run,process})=><RunRow key={run.id} run={run} process={process.title} stop={process.can_launch?()=>ask(run):undefined} record={step=>chooseResult(run,step)}/>)}</ul>
   {stop.error&&<ErrorState error={stop.error}/>}</section>}
  {d.items.length?<section className={styles.block} aria-labelledby="processes-title" data-help-anchor><HelpHeading as="h2" help={{id:'team-processes.ae8d8352'}} id="processes-title">Процессы · {d.items.length}</HelpHeading>
   <ul className={styles.processes}>{d.items.map(p=><li key={p.id} className={styles.process} data-active={p.active}>
    <div className={styles.head}><h3>{p.title}</h3>{!p.active&&<Badge tone="neutral">Выключен</Badge>}</div>
    {p.purpose&&<p className={styles.purpose}>{p.purpose}</p>}
    <small className={styles.meta}>{p.trigger&&<span>{p.trigger}</span>}<span>Отвечает: {p.owner_name}</span><span>Всего {days(p.days)}</span>{p.launched>0&&<span>Запусков: {p.launched}</span>}</small>
    <ol className={styles.steps}>{p.steps.map(s=><li key={s.key}><div><b>{s.title}</b><span className={styles.role}>{s.role_name}</span><span className={styles.days}>{days(s.days)}</span></div>
     {s.note&&<p>{s.note}</p>}{s.checklist.length>0&&<p className={styles.check}>Проверить: {s.checklist.join(' · ')}</p>}{s.doc&&<p className={styles.check}>Инструкция: {s.doc_title?<Link className="fat-link" href={'/team/knowledge?doc='+encodeURIComponent(s.doc)}>{s.doc_title}</Link>:'документ в архиве или удалён'}</p>}</li>)}</ol>
    {p.finished.length>0&&<details className={styles.finished}><summary>Прошлые запуски · {p.finished.length}</summary><ul>{p.finished.map(r=><RunRow key={r.id} run={r} process={p.title} record={step=>chooseResult(r,step)}/>)}</ul></details>}
    <div className={styles.actions}>{p.can_launch&&<Button onClick={()=>setLaunch(p)}>Запустить</Button>}{d.can.write&&<Button variant="secondary" onClick={()=>setEdit({process:p,draft:{title:p.title,purpose:p.purpose,trigger:p.trigger,owner_role:p.owner_role,active:p.active,steps:p.steps.map(s=>({key:s.key,title:s.title,role:s.role,days:s.days,note:s.note,checklist:s.checklist,doc:s.doc_title?s.doc:'',result_required:s.result_required??false,result_label:s.result_label??''}))}})}>Изменить</Button>}</div>
   </li>)}</ul></section>
  :<section className={styles.block}><EmptyState title="Процессов пока нет" action={d.can.write?<Button onClick={()=>setEdit({process:null,draft:blank})}>Создать процесс с нуля</Button>:undefined} description={d.can.write?'Начните с готового шаблона и поправьте под себя: шаги, ответственных и сроки.':'Руководитель ещё не описал процессы команды.'}/>
   {d.can.write&&<ul className={styles.templates}>{TEMPLATES.map(t=><li key={t.title}><button className="fat-control" onClick={()=>setEdit({process:null,draft:structuredClone(t)})}><b>{t.title}</b><small>{t.steps.length} шагов · {days(t.steps.reduce((a,s)=>a+s.days,0))}</small><span>{t.purpose}</span></button></li>)}</ul>}</section>}
  <Dialog open={!!edit} onOpenChange={o=>{if(!o)setEdit(null);}} title={edit?.process?'Изменить процесс':'Новый процесс'}>{edit&&<Editor data={d} process={edit.process} initial={edit.draft} done={()=>{setEdit(null);refresh();}}/>}</Dialog>
  <Dialog open={!!resultTarget} onOpenChange={o=>{if(!o)setResultTarget(null);}} title="Результат внешнего шага">{selectedRun&&selectedStep&&<ResultForm run={selectedRun} step={selectedStep} today={d.today} refresh={refresh} done={()=>{setResultTarget(null);refresh();}}/>}</Dialog>
  <Dialog open={!!launch} onOpenChange={o=>{if(!o)setLaunch(null);}} title={launch?'Запустить: '+launch.title:''}>{launch&&<Launch process={launch} today={d.today} done={()=>{setLaunch(null);refresh();}}/>}</Dialog>
 </>;}
const RESULT_NAMES:Record<string,string>={missing:'Нет подтверждённого результата',stale:'Основание задачи изменилось',confirmed:'Подтверждено человеком',needs_review:'Требуется сверка',not_confirmed:'Результат не подтверждён'};
function RunRow({run,process,stop,record}:{run:Run;process:string;stop?:()=>void;record:(step:RunStep)=>void}){const now=run.current===null?null:run.steps[run.current];
 return <li className={styles.run}>
  <div className={styles.runHead}><b>{run.title}</b><small>{process} · с {day(run.started_on)}</small>{run.state==='cancelled'&&<Badge tone="neutral">Остановлен</Badge>}{run.late&&<Badge tone="error">Есть просрочка</Badge>}</div>
  <div className={styles.bar} role="img" aria-label={`Сделано ${run.done} из ${run.total}`}><span style={{width:Math.round(run.done*100/run.total)+'%'}}/></div>
  {now&&<p className={styles.now}>Сейчас: <b>{now.title}</b> · {now.role_name} · до {day(now.due_on)}{now.task_id&&<> · <Link className="fat-link" href={'/tasks/'+now.task_id}>задача</Link></>}</p>}
  <details open><summary>Все шаги · сделано {run.done} из {run.total}</summary><ol className={styles.runSteps}>{run.steps.map(s=><li key={s.key}><span>{s.title}</span><small>{s.role_name} · до {day(s.due_on)}</small>
   <Badge tone={s.late?'error':TONE[s.status]??'neutral'}>{s.late?'Просрочено':s.status_name}</Badge>{s.task_id&&<Link className="fat-link" href={'/tasks/'+s.task_id} aria-label={'Задача: '+s.title}>→</Link>}
   {s.result_required&&<div className={styles.result}><strong>{s.result_label||'Документированный результат'}</strong><Badge tone={s.result_state==='confirmed'?'success':'warning'}>{RESULT_NAMES[s.result_state??'missing']??'Требуется проверка'}</Badge>
    {s.result&&<><p>{s.result.note}</p><p>Документ: {s.result.source_ref}</p><small>Наблюдение: {day(s.result.observed_on)} · Ответственный: {s.result.responsible_name} · Записал: {s.result.recorded_by}</small><small>Ручное подтверждение. Внешняя система автоматически не проверялась.</small></>}
    {!s.responsible_name&&s.task_id&&<p><Link className="fat-link" href={'/tasks/'+s.task_id}>Назначьте активного исполнителя задачи</Link></p>}
    {s.can_record_result&&<Button variant="secondary" size="small" onClick={()=>record(s)}>{s.result?'Уточнить результат':'Записать результат'}</Button>}
    {(s.result_history?.length??0)>1&&<details><summary>История результата · {s.result_history?.length}</summary><ol>{s.result_history?.map(r=><li key={r.revision}>Версия {r.revision}: {RESULT_NAMES[r.outcome]} · {r.source_ref} · {r.note}</li>)}</ol></details>}
   </div>}
  </li>)}</ol></details>
  {stop&&<div className={styles.actions}><Button variant="secondary" onClick={stop}>Остановить</Button></div>}
 </li>;}
function ResultForm({run,step,today,refresh,done}:{run:Run;step:RunStep;today:string;refresh:()=>void;done:()=>void}){
 const [v,setV]=useState({outcome:'',source_ref:'',note:'',observed_on:today}),[uncertain,setUncertain]=useState(false);
 const attempt=useRef<({version:number;task_version:number;idempotency_key:string}&typeof v)|null>(null);
 const save=useMutation({mutationFn:()=>{attempt.current??={...v,version:run.version,task_version:step.task_version??0,idempotency_key:crypto.randomUUID()};return api('/v2/team/process-runs/'+run.id+'/steps/'+step.key+'/results','POST',attempt.current);},onSuccess:done,onError:(error:Error)=>{const status=(error as Error&{status?:number}).status;if(status&&status<500&&status!==408){attempt.current=null;setUncertain(false);refresh();}else setUncertain(true);}});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref="/team/processes" className={styles.form} onSubmit={()=>save.mutateAsync()}><p>{step.title} · {step.responsible_name}</p><p className="fat-muted">Запишите наблюдаемый результат и документ. Эта запись подтверждает проверку человеком, а не ответ внешней системы.</p>
  <fieldset disabled={save.isPending||uncertain} className={styles.part}><Select label="Результат проверки" value={v.outcome} required onChange={e=>setV({...v,outcome:e.target.value})}><option value="">Выберите результат проверки</option><option value="confirmed">Подтверждено человеком</option><option value="needs_review">Есть расхождение, нужна сверка</option><option value="not_confirmed">Нет подтверждения</option></Select>
   <label>Документ или ссылка на результат<input value={v.source_ref} onChange={e=>setV({...v,source_ref:e.target.value})} minLength={3} maxLength={1000} required placeholder="УПД, публикация, обращение или запись в системе"/></label>
   <label>Что проверено и получено<textarea rows={3} value={v.note} onChange={e=>setV({...v,note:e.target.value})} minLength={3} maxLength={2000} required/></label>
   <DateInput label="Дата наблюдения" value={v.observed_on} max={today} min="2000-01-01" onChange={event=>setV({...v,observed_on:event.target.value})} required/>
  </fieldset>{save.error&&<ErrorState error={save.error}/>} {uncertain&&<p role="status">Ответ сервера не подтверждён. Повтор отправит прежние данные с тем же ключом и не создаст вторую запись.</p>}
  <Button type="submit" disabled={save.isPending}>{uncertain?'Повторить прежний запрос':'Сохранить результат'}</Button>
 </GuardedForm>;
}
function Launch({process,today,done}:{process:Process;today:string;done:()=>void}){const [v,setV]=useState({title:'',start:today});
 const plan=schedule(process.steps,v.start||today);
 const save=useMutation({mutationFn:()=>api('/v2/team/processes/'+process.id+'/runs','POST',{version:process.version,title:v.title.trim(),start_on:v.start}),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} unsafeCreate reviewHref="/team/processes" className={styles.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <label>Что запускаем<input value={v.title} onChange={e=>setV({...v,title:e.target.value})} required minLength={3} maxLength={120} placeholder="Например: Мюсли ягодные, поставка 12"/></label>
  <DateInput label="Начало" value={v.start} onChange={e=>setV({...v,start:e.target.value})} required/>
  <p className="fat-muted">Каждому ответственному придёт задача со своим сроком:</p>
  <ol className={styles.preview}>{process.steps.map((s,i)=><li key={s.key}><span>{s.title}</span><small>{s.role_name} · до {day(plan[i])}</small></li>)}</ol>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||v.title.trim().length<3}>Запустить и поставить задачи</Button></GuardedForm>;}
function Editor({data,process,initial,done}:{data:Data;process:Process|null;initial:Draft;done:()=>void}){const [v,setV]=useState<Draft>(initial);
 const [notes,setNotes]=useState(()=>initial.steps.map(s=>s.checklist.join('\n')));
 const setStep=(i:number,patch:Partial<Step>)=>setV({...v,steps:v.steps.map((s,j)=>j===i?{...s,...patch}:s)});
 const nextKey=()=>{let n=v.steps.length+1;while(v.steps.some(s=>s.key==='s'+n))n++;return 's'+n;};
 const move=(i:number,to:number)=>{const s=[...v.steps],n=[...notes];[s[i],s[to]]=[s[to],s[i]];[n[i],n[to]]=[n[to],n[i]];setV({...v,steps:s});setNotes(n);};
 const save=useMutation({mutationFn:()=>{const body={...v,title:v.title.trim(),steps:v.steps.map((s,i)=>({...s,checklist:lines(notes[i]??'')}))};
  return process?api('/v2/team/processes/'+process.id,'PUT',{...body,version:process.version}):api('/v2/team/processes','POST',body);},onSuccess:done});
 const roles=Object.entries(data.roles);
 return <GuardedForm draft={{v,notes}} busy={save.isPending} error={save.error} unsafeCreate={!process} reviewHref="/team/processes" className={styles.form} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  {!process&&<div className="fat-chips" role="group" aria-label="Шаблон">{TEMPLATES.map(t=><button className="fat-control" type="button" key={t.title} onClick={()=>{const c=structuredClone(t);setV(c);setNotes(c.steps.map(x=>x.checklist.join('\n')));}}>{t.title}</button>)}</div>}
  <label>Название<input value={v.title} onChange={e=>setV({...v,title:e.target.value})} required minLength={3} maxLength={200}/></label>
  <label>Зачем<input value={v.purpose} onChange={e=>setV({...v,purpose:e.target.value})} maxLength={2000} placeholder="Какой результат даёт процесс"/></label>
  <div className={styles.pair}><label>Когда запускать<input value={v.trigger} onChange={e=>setV({...v,trigger:e.target.value})} maxLength={500} placeholder="Например: когда пришёл отзыв на 1–3 звезды"/></label>
   <Select label="Кто отвечает за процесс" value={v.owner_role} onChange={e=>setV({...v,owner_role:e.target.value})}>{roles.map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select></div>
  {v.steps.map((s,i)=><fieldset key={s.key} className={styles.part}><legend>Шаг {i+1}</legend>
   <label>Что сделать<input value={s.title} onChange={e=>setStep(i,{title:e.target.value})} required minLength={2} maxLength={150}/></label>
   <div className={styles.pair}><Select label="Кто делает" value={s.role} onChange={e=>setStep(i,{role:e.target.value})}>{roles.map(([k,n])=><option key={k} value={k}>{n}</option>)}</Select>
    <label>Дней на шаг<input type="number" min={0} max={60} value={s.days} onChange={e=>setStep(i,{days:Number(e.target.value)})} required/></label></div>
   <label>Подсказка исполнителю<textarea rows={2} value={s.note} onChange={e=>setStep(i,{note:e.target.value})} maxLength={2000}/></label>
   <label>Что проверить, по пункту в строке<textarea rows={2} value={notes[i]??''} onChange={e=>setNotes(notes.map((n,j)=>j===i?e.target.value:n))}/></label>
   <label className={styles.toggle}><input type="checkbox" checked={s.result_required??false} onChange={e=>setStep(i,{result_required:e.target.checked})}/>Для завершения нужен документированный результат</label>
   {s.result_required&&<label>Какой результат подтвердить<input value={s.result_label??''} onChange={e=>setStep(i,{result_label:e.target.value})} maxLength={200} placeholder="Например: УПД с кодами, публикация блогера, ответ покупателю"/></label>}
   <Select label="Инструкция из базы знаний" value={s.doc??''} onChange={e=>setStep(i,{doc:e.target.value})}><option value="">Без инструкции</option>{data.docs.map(d=><option key={d.code} value={d.code}>{d.title}</option>)}</Select>
   <div className={styles.actions}>{i>0&&<Button type="button" variant="secondary" onClick={()=>move(i,i-1)}>Выше</Button>}{i<v.steps.length-1&&<Button type="button" variant="secondary" onClick={()=>move(i,i+1)}>Ниже</Button>}
    {v.steps.length>1&&<Button type="button" variant="secondary" onClick={()=>{setV({...v,steps:v.steps.filter((_,j)=>j!==i)});setNotes(notes.filter((_,j)=>j!==i));}}>Убрать шаг</Button>}</div></fieldset>)}
  {v.steps.length<30&&<Button type="button" variant="secondary" onClick={()=>{setV({...v,steps:[...v.steps,{key:nextKey(),title:'',role:v.steps[v.steps.length-1]?.role??'head',days:1,note:'',checklist:[]}]});setNotes([...notes,'']);}}>Добавить шаг</Button>}
  {process&&<label className={styles.toggle}><input type="checkbox" checked={v.active} onChange={e=>setV({...v,active:e.target.checked})}/>Процесс используется (выключенный нельзя запустить)</label>}
  <p className="fat-muted">Всего {days(v.steps.reduce((a,s)=>a+(s.days||0),0))}.{process&&' Уже идущие запуски продолжатся по прежним шагам.'}</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>{process?'Сохранить':'Создать процесс'}</Button></GuardedForm>;}
