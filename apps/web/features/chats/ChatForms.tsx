'use client';
import {useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from '../workspace/AppShell';
import {Button,DateInput,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import type {Chat,ChatMessage,History,Person} from './types';
import styles from './Chats.module.css';

export function GroupForm({chat,employeeId,done}:{chat?:Chat;employeeId:string;done:(id:string)=>void}){
 const user=useSession(),scope=sessionScope(user),[title,setTitle]=useState(chat?.title??''),[ids,setIds]=useState<string[]>(chat?.members.map(m=>m.id)??[employeeId]),[owner,setOwner]=useState(chat?.owner_id??employeeId),[archived,setArchived]=useState(chat?.archived??false),[version,setVersion]=useState(chat?.version??0),[q,setQ]=useState(''),[offset,setOffset]=useState(0),[saved,setSaved]=useState<string|null>(null);
 const [cached,setCached]=useState(()=>new Map((chat?.members??[]).map(p=>[p.id,p]))),key=useRef(crypto.randomUUID());
 const people=useQuery({queryKey:['chat-people',scope,q,offset],queryFn:()=>api<{items:Person[];has_more:boolean}>(`/v2/chats/people?q=${encodeURIComponent(q)}&offset=${offset}`)});
 const known=new Map([...cached,...(people.data?.items??[]).map(p=>[p.id,p] as const)]);
 const save=useMutation({mutationFn:()=>chat?api<{id:string}>(`/v2/chats/${chat.id}`,'PATCH',{version,title,member_ids:ids,owner_id:owner,archived}):api<{id:string}>('/v2/chats','POST',{title,member_ids:ids,request_key:key.current}),onSuccess:r=>setSaved(r.id)});
 useEffect(()=>{if(saved)done(saved)},[saved,done]);
 return <GuardedForm draft={{title,ids,owner,archived}} clean={!!saved} busy={save.isPending} error={save.error} reviewHref="/chats" className={styles.form} onSubmit={()=>save.mutateAsync()}>
  <p>Переписку и файлы видят участники группы, руководитель и администратор. При добавлении сотрудника ему становится доступна сохранённая история.</p>
  <fieldset disabled={save.isPending}><label>Название группы<input value={title} required minLength={2} maxLength={160} onChange={e=>setTitle(e.target.value)}/></label>
  <label>Поиск сотрудников<input type="search" value={q} maxLength={120} onChange={e=>{setQ(e.target.value);setOffset(0)}}/></label>
  {people.isPending?<Skeleton/>:people.error?<ErrorState error={people.error}/>:<fieldset><legend>Участники · {ids.length} из 100</legend>{people.data?.items.map(p=><label className={styles.check} key={p.id}><input type="checkbox" checked={ids.includes(p.id)} disabled={p.id===owner||!ids.includes(p.id)&&ids.length>=100} onChange={e=>{setCached(old=>new Map([...old,[p.id,p]]));setIds(v=>e.target.checked?[...v,p.id]:v.filter(id=>id!==p.id))}}/>{p.name}</label>)}<div className={styles.actions}><Button type="button" variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-50))}>Назад</Button><Button type="button" variant="ghost" disabled={!people.data?.has_more} onClick={()=>setOffset(n=>n+50)}>Ещё сотрудники</Button></div></fieldset>}
  {ids.length>0&&<details><summary>Выбранные участники</summary><ul>{ids.map(id=><li key={id}>{known.get(id)?.name??'Выбранный сотрудник'}{id!==owner&&<Button type="button" variant="ghost" onClick={()=>setIds(v=>v.filter(x=>x!==id))}>Убрать</Button>}</li>)}</ul></details>}
  {chat&&<><Select label="Владелец группы" value={owner} onChange={e=>setOwner(e.target.value)}>{ids.map(id=><option key={id} value={id}>{known.get(id)?.name??'Участник'}</option>)}</Select><label className={styles.check}><input type="checkbox" checked={archived} onChange={e=>setArchived(e.target.checked)}/>Перевести группу в архив</label><p className={styles.note}>Архив сохраняет историю и закрывает отправку сообщений.</p></>}</fieldset>
  {save.error&&<ErrorState error={save.error}/>} {chat&&(save.error as {status?:number}|null)?.status===409&&<Button type="button" variant="secondary" onClick={async()=>{try{const current=await api<Chat>(`/v2/chats/${chat.id}`);setVersion(current.version)}catch{/* Keep the existing error and entered fields. */}}}>Обновить версию, сохранив введённое</Button>}
  <Button type="submit" disabled={save.isPending||!ids.includes(owner)}>{chat?'Сохранить настройки':'Создать группу'}</Button>
 </GuardedForm>;
}

export function TaskFromMessage({chat,message,done}:{chat:Chat;message:ChatMessage;done:()=>void}){
 const user=useSession(),[source,setSource]=useState(message),[fresh,setFresh]=useState<ChatMessage|null>(null),[title,setTitle]=useState((message.text.split('\n')[0]||'Задача по сообщению').slice(0,200)),[assignee,setAssignee]=useState(''),[role,setRole]=useState(''),[priority,setPriority]=useState('normal'),[due,setDue]=useState(()=>new Date(Date.now()+2*86400000).toISOString().slice(0,10)),[fileIds,setFileIds]=useState(message.files.map(f=>f.id)),[created,setCreated]=useState<{task_id:string;href?:string|null}|null>(null),[uncertain,setUncertain]=useState(false),[reloadError,setReloadError]=useState<Error|null>(null);
 const key=useRef(crypto.randomUUID()),attempt=useRef<unknown>(null),members=chat.members.filter(m=>m.active&&m.roles.some(r=>r!=='viewer'));
 const person=members.find(m=>m.id===assignee);
 const save=useMutation({mutationFn:()=>{const body=attempt.current??{message_version:source.version,title,assignee_id:assignee,role,priority,due_on:due,file_ids:fileIds,request_key:key.current};attempt.current=body;return api<{task_id:string;href?:string|null}>(`/v2/chats/${chat.id}/messages/${source.id}/tasks`,'POST',body)},onSuccess:r=>{setCreated(r);setUncertain(false);done()},onError:e=>{const status=(e as {status?:number}).status;const lost=!status||status===408||status>=500;setUncertain(lost);if(!lost)attempt.current=null}});
 if(created)return <div role="status"><p>Задача создана. Её статус будет виден в переписке.</p>{created.href&&<Link href={created.href}>Открыть задачу</Link>}</div>;
 return <GuardedForm draft={{title,assignee,role,priority,due,fileIds}} busy={save.isPending} error={save.error} uncertainResult={uncertain} reviewHref={`/chats?chat=${chat.id}&message=${source.id}`} className={styles.form} onSubmit={()=>save.mutateAsync()}>
  <blockquote className={styles.quote}><strong>{source.author}</strong><p>{source.deleted?'Сообщение удалено':source.text||'Файл'}</p></blockquote>
  <p className={styles.note}>Цитата и выбранные файлы сохранятся в задаче. Полную задачу смогут читать сотрудники по действующим правам её роли, включая руководителей. Переписка группы остаётся доступной её участникам и руководителям.</p>
  <fieldset disabled={save.isPending||uncertain}><label>Название задачи<input value={title} required minLength={3} maxLength={200} onChange={e=>setTitle(e.target.value)}/></label>
  <Select label="Исполнитель задачи" required value={assignee} onChange={e=>{setAssignee(e.target.value);setRole(members.find(m=>m.id===e.target.value)?.roles.find(r=>r!=='viewer')??'')}}><option value="">Выберите участника группы</option>{members.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</Select>
  <Select label="Рабочая роль" required value={role} onChange={e=>setRole(e.target.value)}><option value="">Выберите роль</option>{person?.roles.filter(r=>r!=='viewer').map(r=><option value={r} key={r}>{user.role_names[r]??r}</option>)}</Select>
  <DateInput label="Срок задачи" type="date" value={due} required onChange={e=>setDue(e.target.value)}/><p className={styles.note}>Срок — 18:00 по Москве в выбранный день.</p>
  <Select label="Приоритет задачи" value={priority} onChange={e=>setPriority(e.target.value)}><option value="normal">Обычный</option><option value="high">Высокий</option></Select>
  {source.files.map(f=><label className={styles.check} key={f.id}><input type="checkbox" checked={fileIds.includes(f.id)} onChange={e=>setFileIds(v=>e.target.checked?[...v,f.id]:v.filter(id=>id!==f.id))}/>{f.file_name} — передать в задачу</label>)}</fieldset>
  {save.error&&<ErrorState error={save.error}/>} {uncertain&&<p role="status">Ответ потерян. Повтор отправит тот же запрос и вернёт ту же задачу.</p>}
  {(save.error as {status?:number}|null)?.status===409&&<Button type="button" variant="secondary" onClick={async()=>{try{const page=await api<History>(`/v2/chats/${chat.id}/messages?around=${source.id}`);setFresh(page.items.find(m=>m.id===source.id)??null)}catch(e){setReloadError(e as Error)}}}>Проверить новую версию сообщения</Button>}
  {reloadError&&<ErrorState error={reloadError}/>} {fresh&&<section className={styles.notice}><p>Теперь в сообщении: {fresh.deleted?'Сообщение удалено':fresh.text}</p>{!fresh.deleted&&<Button type="button" variant="secondary" onClick={()=>{setSource(fresh);setFileIds(v=>v.filter(id=>fresh.files.some(f=>f.id===id)));setFresh(null);attempt.current=null}}>Использовать новую версию, сохранив поля задачи</Button>}</section>}
  <Button type="submit" disabled={save.isPending||source.deleted||!assignee||!role}>{uncertain?'Повторить создание':'Создать задачу'}</Button>
 </GuardedForm>;
}

export function MessageAction({chat,message,action,done}:{chat:Chat;message:ChatMessage;action:'edit'|'delete'|'history';done:()=>void}){
 const user=useSession(),[text,setText]=useState(message.text),[version,setVersion]=useState(message.version),[saved,setSaved]=useState(false),[offset,setOffset]=useState(0),[reloadError,setReloadError]=useState<Error|null>(null);
 const history=useQuery({queryKey:['chat-message-history',sessionScope(user),message.id,offset],queryFn:()=>api<{items:{version:number;text:string;deleted:boolean;created_at:string}[];has_more:boolean}>(`/v2/chats/${chat.id}/messages/${message.id}/history?offset=${offset}`),enabled:action==='history'});
 const save=useMutation({mutationFn:()=>api(`/v2/chats/${chat.id}/messages/${message.id}`,'PATCH',{version,action,text}),onSuccess:()=>setSaved(true)});
 useEffect(()=>{if(saved)done()},[saved,done]);
 if(action==='history')return <div>{history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error}/>:<><ol className={styles.revisions}>{history.data?.items.map(r=><li key={r.version}><strong>Версия {r.version}{r.deleted?' · удалено':''}</strong><p>{r.text}</p></li>)}</ol><div className={styles.actions}><Button variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-50))}>Назад</Button><Button variant="ghost" disabled={!history.data?.has_more} onClick={()=>setOffset(n=>n+50)}>Ещё версии</Button></div></>}</div>;
 return <GuardedForm draft={text} clean={saved} busy={save.isPending} error={save.error} className={styles.form} onSubmit={()=>save.mutateAsync()}>
  {action==='delete'?<p>Сообщение будет помечено удалённым. Основания уже созданных задач сохранятся.</p>:<label>Текст сообщения<textarea rows={5} value={text} maxLength={4000} onChange={e=>setText(e.target.value)} required={!message.files.length}/></label>}
  {save.error&&<ErrorState error={save.error}/>} {reloadError&&<ErrorState error={reloadError}/>} {(save.error as {status?:number}|null)?.status===409&&<Button type="button" variant="secondary" onClick={async()=>{try{const page=await api<History>(`/v2/chats/${chat.id}/messages?around=${message.id}`);const current=page.items.find(m=>m.id===message.id);if(current)setVersion(current.version)}catch(e){setReloadError(e as Error)}}}>Обновить версию, сохранив текст</Button>}
  <Button type="submit" disabled={save.isPending}>{action==='delete'?'Удалить сообщение':'Сохранить сообщение'}</Button>
 </GuardedForm>;
}
