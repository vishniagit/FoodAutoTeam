'use client';
import {ListCount} from '../../ui/ListToolbar';
import {textMatches} from '../../lib/textSearch';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import styles from './People.module.css';
import {SearchInput} from '../../ui/SearchInput';
import {TeamSetup} from './TeamSetup';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';
type Person={id:string;version:number;name:string;roles:string[];role_names:string[];active:boolean;linked:boolean;is_self:boolean;open:number;overdue:number;done_30:number;open_by_role:Record<string,number>;subject?:string|null};
type Role={key:string;name:string;changes:string[];sees:string[];approves:boolean;people:string[];open:number;free:number};
type Data={items:Person[];roles:Role[];uncovered:string[];active:number;can:{write:boolean}};
type Draft={name:string;roles:string[];subject:string;active:boolean};
/** Open tasks that go back to the role queue after the edit: all of them when the person is switched off or
 * their sign-in changes, otherwise those of the roles taken away. */
export function released(p:{open:number;active:boolean;subject?:string|null;open_by_role:Record<string,number>},next:Draft){
 if(!p.active)return 0;
 if(!next.active||(next.subject.trim()||null)!==(p.subject??null))return p.open;
 return Object.entries(p.open_by_role).filter(([r])=>!next.roles.includes(r)).reduce((s,[,n])=>s+n,0);}
/** People matching every word of the search in their name or role names. */
export function matches(p:{name:string;role_names:string[]},q:string){return textMatches(q,p.name,...p.role_names);}
const plural=(n:number,one:string,few:string,many:string)=>{const a=n%10,b=n%100;return a===1&&b!==11?one:a>=2&&a<=4&&(b<12||b>14)?few:many;};
/** Team members: roles, sign-in, open work, and what each role may change. */
export function People(){const client=useQueryClient();const [view,setView]=useState('active');const [q,setQ]=useState('');const [edit,setEdit]=useState<Person|'new'|null>(null);const [note,setNote]=useState('');
 const query=useQuery({queryKey:['people'],queryFn:()=>api<Data>('/v2/team/people')});
 const header=<EntityHeader title="Сотрудники" description="Кто в команде, в каких ролях, сколько у кого задач и что может каждая роль" action={query.data?.can.write?<Button onClick={()=>{setNote('');setEdit('new');}}>Добавить сотрудника</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,off=d.items.length-d.active,names=Object.fromEntries(d.roles.map(r=>[r.key,r.name]));
 const shown=d.items.filter(p=>(view==='all'||(view==='active')===p.active)&&matches(p,q));
 const views=[['active','Работают',d.active],['off','Отключены',off],['all','Все',d.items.length]] as const;
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{d.can.write&&<TeamSetup/>}
  {d.uncovered.length>0&&<section className={styles.alert}><h2>{d.active?'За ролями никто не закреплён':'В команде пока никого нет'}</h2>
   <p>Задачи ставятся на роль. Пока в роли нет сотрудника, задачи копятся в общей очереди и уведомления никому не приходят: {d.uncovered.map((k,i)=>{const r=d.roles.find(x=>x.key===k)!;return <span key={k}>{i>0&&', '}<Link className="fat-link" href={'/tasks?role='+k}>{r.name.toLowerCase()} — {r.open}</Link></span>;})}.</p></section>}
  {note&&<p className={styles.saved} role="status">{note}</p>}
  <div data-ui="filters" className={styles.tools}><div className="fat-chips" role="group" aria-label="Сотрудники">{views.map(([k,label,n])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>setView(k)}>{label} · {n}</button>)}</div>
   <SearchInput type="search" value={q} onValueChange={setQ} placeholder="Имя или роль" label="Поиск сотрудника"/></div>
  <ListCount shown={shown.length} total={d.items.length}/>
  {shown.length?<ul className={styles.people} aria-label="Список сотрудников">{shown.map(p=><li key={p.id} className={styles.person} data-active={p.active}>
   <div className={styles.who}><span className={styles.avatar} aria-hidden>{p.name.split(/\s+/).map(w=>w[0]).slice(0,2).join('').toUpperCase()}</span>
    <div><strong data-ui="record-title">{p.name}</strong>{p.is_self&&<small> · это вы</small>}
     <div className={styles.badges}>{p.role_names.map(r=><span key={r} className={styles.role}>{r}</span>)}{!p.active&&<Badge tone="error">Отключён</Badge>}{p.active&&!p.linked&&<Badge tone="warning">Не входит в систему</Badge>}</div></div></div>
   <dl className={styles.load}><div><dt>В работе<ContextHelp help={{id:'team-people.9db2ea4b'}}/></dt><dd>{p.open}</dd></div><div><dt>Просрочено<ContextHelp help={{id:'team-people.e978d577'}}/></dt><dd data-bad={p.overdue>0}>{p.overdue}</dd></div><div><dt>Сделано за 30 дней<ContextHelp help={{id:'team-people.ad53386b'}}/></dt><dd>{p.done_30}</dd></div></dl>
   {d.can.write&&<Button variant="secondary" onClick={()=>{setNote('');setEdit(p);}}>Изменить</Button>}
  </li>)}</ul>:<EmptyState title={d.items.length?'Никого не нашли':'Сотрудников пока нет'} description={d.items.length?'Попробуйте другое имя или роль.':'Добавьте сотрудников и их роли — тогда задачи ролей будут приходить конкретным людям.'} action={d.items.length?<Button variant="secondary" onClick={()=>{setQ('');setView('all');}}>Показать сотрудников</Button>:d.can.write?<Button onClick={()=>{setNote('');setEdit('new');}}>Добавить первого сотрудника</Button>:undefined}/>}
  <p className="fat-muted">Кто чем загружен по срокам, видно на странице <Link className="fat-link" href="/team/workload">«Нагрузка»</Link>.</p>
  <HelpHeading as="h2" help={{id:'team-people.5a818e60'}} className={styles.title}>Что может каждая роль</HelpHeading>
  <ul className={styles.roles}>{d.roles.map(r=><li key={r.key}><div className={styles.roleHead}><strong>{r.name}</strong>{r.open>0&&<Link className="fat-link" href={'/tasks?role='+r.key}>{r.open} {plural(r.open,'задача','задачи','задач')}{r.free?`, ${r.free} без исполнителя`:''}</Link>}</div>
   <div><b>Меняет:</b> {r.changes.length?r.changes.join(', '):'только свои задачи'}{r.approves&&'; согласует заказы, цены и решения'}</div>
   {r.sees.length>0&&<div><b>Видит также:</b> {r.sees.join(', ')}</div>}
   <div className={styles.who2}>{r.people.length?r.people.join(', '):<span className={styles.none}>Никого</span>}</div></li>)}</ul>
  <p className="fat-muted">Все видят задачи, товары и команду. Настроить доступ подробнее — <Link className="fat-link" href="/settings/access">Настройки → Доступ</Link>.</p>
  <Dialog open={!!edit} onOpenChange={o=>{if(!o)setEdit(null);}} title={edit==='new'?'Новый сотрудник':'Изменить сотрудника'}>{edit&&<Editor person={edit==='new'?null:edit} roles={d.roles} names={names}
   done={(text:string)=>{setEdit(null);setNote(text);void client.invalidateQueries({queryKey:['people']});}}/>}</Dialog>
 </>;}
function Editor({person:p,roles,names,done}:{person:Person|null;roles:Role[];names:Record<string,string>;done:(text:string)=>void}){
 const [v,setV]=useState<Draft>(()=>({name:p?.name??'',roles:p?.roles??[],subject:p?.subject??'',active:p?.active??true}));
 const back=p?released(p,v):0,self=!!p?.is_self;
 const toggle=(k:string)=>setV({...v,roles:v.roles.includes(k)?v.roles.filter(r=>r!==k):[...v.roles,k]});
 const save=useMutation({mutationFn:()=>{const body={name:v.name.trim(),roles:v.roles,subject:v.subject.trim()||null};
  return p?api<{released_tasks?:number}>('/employees/'+p.id,'PUT',{...body,version:p.version,active:v.active}):api<{released_tasks?:number}>('/employees','POST',body);},
  onSuccess:r=>done(p?`Сохранено: ${v.name.trim()}.`+(r.released_tasks?` В очередь роли вернулось задач: ${r.released_tasks}.`:''):`${v.name.trim()} в команде.`)});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} unsafeCreate={!p} reviewHref="/team/people" className={styles.form} onSubmit={e=>{e.preventDefault();if(v.roles.length)return save.mutateAsync();}}>
  <label>Имя и фамилия<input value={v.name} onChange={e=>setV({...v,name:e.target.value})} required minLength={2} maxLength={200}/></label>
  <fieldset className={styles.choose}><legend>Роли</legend>{roles.map(r=><label key={r.key}><input type="checkbox" checked={v.roles.includes(r.key)} onChange={()=>toggle(r.key)}/><span>{r.name}<small>{r.changes.length?'меняет '+r.changes.slice(0,3).join(', ')+(r.changes.length>3?' и ещё':''):'свои задачи'}</small></span></label>)}</fieldset>
  {!v.roles.length&&<p className={styles.warn}>Выберите хотя бы одну роль.</p>}
  <label>ID входа<input value={v.subject} onChange={e=>setV({...v,subject:e.target.value})} maxLength={200} disabled={self} placeholder="Из системы входа, например логин или e-mail"/></label>
  <p className="fat-muted">По ID входа система узнаёт сотрудника, когда он входит. Пусто — сотрудник есть в команде, но войти не может.{self&&' Свой ID входа изменить нельзя.'}</p>
  {p&&<label className={styles.toggle}><input type="checkbox" checked={v.active} disabled={self} onChange={e=>setV({...v,active:e.target.checked})}/>Работает в команде{self&&' (себя отключить нельзя)'}</label>}
  {p&&!v.active&&p.active&&<p className={styles.warn}>Сотрудник не сможет войти, его открытые задачи вернутся в очереди ролей.</p>}
  {back>0&&<p className={styles.warn}>Вернутся в общую очередь {back} {plural(back,'задача','задачи','задач')}: {Object.entries(p!.open_by_role).filter(([r])=>!v.active||!v.roles.includes(r)||(v.subject.trim()||null)!==(p!.subject??null)).map(([r,n])=>`${names[r]??r} — ${n}`).join(', ')}.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!v.roles.length}>{p?'Сохранить':'Добавить'}</Button></GuardedForm>;}
