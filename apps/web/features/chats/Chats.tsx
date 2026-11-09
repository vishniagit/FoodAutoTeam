'use client';
import {useCallback,useEffect,useState} from 'react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from '../workspace/AppShell';
import {ActionMenu,Button,EntityHeader,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import {GroupForm,MessageAction,TaskFromMessage} from './ChatForms';
import {ChatThread} from './ChatThread';
import {draftKey,fullDate,type Chat,type ChatMessage} from './types';
import {useViewportPanel} from '../../ui/useShellMetrics';
import styles from './Chats.module.css';

type Identity={available:boolean;employee_id?:string;name?:string;leader?:boolean;can_create:boolean;reason?:string};
export function GroupChats(){const user=useSession();return <ChatsWorkspace key={sessionScope(user)}/>;}
function ChatsWorkspace(){
 const panel=useViewportPanel();
 const user=useSession(),scope=sessionScope(user),params=useSearchParams(),router=useRouter(),client=useQueryClient(),selected=params.get('chat')??'',focus=params.get('message')??undefined;
 const [q,setQ]=useState(''),[searchMode,setSearchMode]=useState<'groups'|'messages'>('groups'),[searchHere,setSearchHere]=useState(false),[listScope,setListScope]=useState('mine'),[archived,setArchived]=useState(false),[offset,setOffset]=useState(0),[create,setCreate]=useState(false),[searchOffset,setSearchOffset]=useState(0);
 const identity=useQuery({queryKey:['chat-identity',scope],queryFn:()=>api<Identity>('/v2/chats/identity'),retry:false});
 const chats=useQuery({queryKey:['chat-groups',scope,q,listScope,archived,offset],queryFn:()=>api<{items:Chat[];has_more:boolean}>(`/v2/chats?q=${encodeURIComponent(searchMode==='groups'?q:'')}&scope=${listScope}&archived=${archived}&offset=${offset}`),enabled:!!identity.data?.available,refetchInterval:5000,retry:false});
 const search=useQuery({queryKey:['chat-search',scope,q,searchHere?selected:'',searchOffset],queryFn:()=>api<{items:ChatMessage[];has_more:boolean}>(`/v2/chats/search?q=${encodeURIComponent(q)}${searchHere&&selected?'&chat_id='+encodeURIComponent(selected):''}&offset=${searchOffset}`),enabled:!!identity.data?.available&&searchMode==='messages'&&q.trim().length>=2,retry:false});
 const changed=useCallback(()=>{void client.invalidateQueries({queryKey:['chat-groups']});void client.invalidateQueries({queryKey:['chat-summary']});void client.invalidateQueries({queryKey:['chat-detail']});void client.invalidateQueries({queryKey:['chat-updates']})},[client]);
 const open=(id:string,message?:string)=>router.push('/chats?chat='+encodeURIComponent(id)+(message?'&message='+encodeURIComponent(message):''));
 return <div className={styles.workspace} data-open={!!selected}>{selected&&<h1 className={styles.mobileHeading}>Чаты</h1>}<EntityHeader title="Чаты" description="Рабочие группы, переписка и задачи из сообщений" action={identity.data?.can_create?<Button onClick={()=>setCreate(true)}>Новая группа</Button>:undefined}/>
  {identity.isPending?<Skeleton/>:identity.error?<ErrorState error={identity.error} retry={()=>void identity.refetch()}/>:!identity.data?.available?<section className={styles.notice}><p>{identity.data?.reason}</p><Link href="/team/people">Открыть сотрудников и личные входы</Link></section>:<div ref={panel} className={styles.layout} data-open={!!selected}>
   <aside className={styles.sidebar} aria-label="Рабочие группы"><div className={styles.filters}><SearchInput label="Поиск чатов и сообщений" placeholder="Группа или текст сообщения" type="search" value={q} maxLength={120} onValueChange={v=>{setQ(v);setOffset(0);setSearchOffset(0)}}/>
   <div className={styles.actions}><Button variant={searchMode==='groups'?'primary':'ghost'} onClick={()=>setSearchMode('groups')}>Группы</Button><Button variant={searchMode==='messages'?'primary':'ghost'} onClick={()=>setSearchMode('messages')}>Сообщения</Button></div>
   {searchMode==='groups'?<>{identity.data.leader&&<Select label="Список групп" value={listScope} onChange={e=>{setListScope(e.target.value);setOffset(0)}}><option value="mine">Мои группы</option><option value="all">Все рабочие группы</option></Select>}<label className={styles.check}><input type="checkbox" checked={archived} onChange={e=>{setArchived(e.target.checked);setOffset(0)}}/>Показать архив</label></>:selected&&<label className={styles.check}><input type="checkbox" checked={searchHere} onChange={e=>{setSearchHere(e.target.checked);setSearchOffset(0)}}/>В выбранной группе</label>}</div>
   <div className={styles.groups}>{searchMode==='messages'?q.trim().length<2?<p className={styles.note}>Введите не менее двух символов.</p>:search.isPending?<Skeleton/>:search.error?<ErrorState error={search.error} retry={()=>void search.refetch()}/>:<>{!search.data?.items.length&&<p>Сообщения не найдены.</p>}{search.data?.items.map(m=><Link className={styles.group} href={`/chats?chat=${encodeURIComponent(m.chat_id)}&message=${encodeURIComponent(m.id)}`} key={m.id}><strong>{m.chat_title??m.author}</strong><p>{m.author} · {fullDate(m.created_at)}</p><p>{m.text.slice(0,240)}</p></Link>)}<div className={styles.actions}><Button variant="ghost" disabled={!searchOffset} onClick={()=>setSearchOffset(n=>Math.max(0,n-50))}>Назад</Button><Button variant="ghost" disabled={!search.data?.has_more} onClick={()=>setSearchOffset(n=>n+50)}>Ещё результаты</Button></div></>:
    chats.isPending?<Skeleton/>:chats.error?<ErrorState error={chats.error} retry={()=>void chats.refetch()}/>:<>{!chats.data?.items.length&&<p className={styles.note}>Групп по этому отбору нет.</p>}{chats.data?.items.map(c=><Link key={c.id} className={styles.group} href={'/chats?chat='+encodeURIComponent(c.id)} aria-current={selected===c.id?'page':undefined}><div className={styles.groupTop}><strong>{c.title}</strong>{c.unread_count>0&&<span className={styles.badge} aria-label={'Непрочитано '+c.unread_count}>{c.unread_count}</span>}</div>{c.last_message?<><p>{c.last_message.author}: {c.last_message.text}</p><p>{fullDate(c.last_message.at)}</p></>:<p>Сообщений пока нет</p>}{c.muted&&<p>Уведомления отключены</p>}{c.archived&&<p>Архив</p>}</Link>)}<div className={styles.actions}><Button variant="ghost" disabled={!offset} onClick={()=>setOffset(n=>Math.max(0,n-50))}>Назад</Button><Button variant="ghost" disabled={!chats.data?.has_more} onClick={()=>setOffset(n=>n+50)}>Ещё группы</Button></div></>}
   </div></aside>
   {selected?<RoomGate key={selected} id={selected} focusMessage={focus} employeeId={identity.data.employee_id!} changed={changed} onJump={message=>open(selected,message)}/>:<section className={styles.room}><div className={styles.empty}>Выберите рабочую группу или создайте новую.</div></section>}
  </div>}
  <GuardedDialog open={create} onOpenChange={setCreate} title="Новая рабочая группа">{create&&identity.data?.employee_id&&<GroupForm employeeId={identity.data.employee_id} done={id=>{setCreate(false);changed();open(id)}}/>}</GuardedDialog>
 </div>;
}

function RoomGate({id,focusMessage,employeeId,changed,onJump}:{id:string;focusMessage?:string;employeeId:string;changed:()=>void;onJump:(id:string)=>void}){
 const user=useSession(),scope=sessionScope(user),client=useQueryClient(),[denied,setDenied]=useState(false),[settings,setSettings]=useState<Chat|null>(null),[action,setAction]=useState<{message:ChatMessage;kind:'task'|'edit'|'delete'|'history'}|null>(null);
 const chat=useQuery({queryKey:['chat-detail',scope,id],queryFn:()=>api<Chat>('/v2/chats/'+encodeURIComponent(id)),refetchInterval:5000,retry:false});
 const mutation=useMutation({mutationFn:(kind:'join'|'leave'|'mute')=>api(`/v2/chats/${id}/${kind}`,'POST',kind==='mute'?{muted:!chat.data?.muted}:undefined),onSuccess:()=>changed()});
 const onDenied=useCallback(()=>{setDenied(true);setSettings(null);setAction(null);try{sessionStorage.removeItem(draftKey(scope,id))}catch{/* Storage can be disabled. */}for(const key of ['chat-history','chat-updates','chat-search'])client.removeQueries({queryKey:[key,scope]});changed()},[scope,id,client,changed]);
 const blocked=[403,404].includes((chat.error as {status?:number}|null)?.status??0);
 // Revoke private dialogs and drafts when a metadata refresh denies access.
 // eslint-disable-next-line react-hooks/set-state-in-effect
 useEffect(()=>{if(blocked&&!denied)onDenied()},[blocked,denied,onDenied]);
 const closeAction=()=>{setAction(null);changed()};
 const row=chat.data;
 return <section className={styles.room} aria-label="Выбранная рабочая группа"><header className={styles.roomHeader}><Link className={styles.mobileBack} href="/chats">← Группы</Link><h2 title={row?.title??'Рабочая группа'}>{row?.title??'Рабочая группа'}</h2>{row&&!denied&&!blocked&&<ActionMenu label="Группа" ariaLabel="Действия группы" variant="ghost" items={[
    ...(row.can_join?[{key:'join',label:'Вступить в группу',disabled:mutation.isPending,onSelect:()=>mutation.mutate('join')}]:[]),
    {key:'mute',label:row.muted?'Включить уведомления':'Без уведомлений',disabled:mutation.isPending,onSelect:()=>mutation.mutate('mute')},
    ...(row.can_manage||row.joined?[{key:'settings',label:'Настройки группы',onSelect:()=>setSettings(row)}]:[]),
   ]}/>}</header>
  {chat.isPending?<Skeleton/>:denied||blocked?<div className={styles.error}><p>Доступ к группе изменился. Переписка и её файлы закрыты.</p><Link href="/chats">Вернуться к группам</Link></div>:!row?<ErrorState error={chat.error} retry={()=>void chat.refetch()}/>:<><p className={styles.note}>{row.members.filter(m=>m.active).length} участников · руководители читают</p><ChatThread key={id+':'+(focusMessage??'latest')} chat={row} focusMessage={focusMessage} modalOpen={!!settings||!!action} onAction={(message,kind)=>setAction({message,kind})} onJump={onJump} onDenied={onDenied} changed={changed}/></>}
  {mutation.error&&<ErrorState error={mutation.error}/>}
  <GuardedDialog open={!!settings&&!denied&&!blocked} onOpenChange={open=>{if(!open)setSettings(null)}} title="Настройки рабочей группы">{settings&&<>{settings.can_manage?<GroupForm chat={settings} employeeId={employeeId} done={()=>{setSettings(null);changed()}}/>:<p>Состав группы меняет владелец или руководитель.</p>}{settings.owner_id!==employeeId&&settings.joined&&<Button variant="ghost" disabled={mutation.isPending} onClick={()=>mutation.mutate('leave')}>Выйти из группы</Button>}</>}</GuardedDialog>
  <GuardedDialog open={!!action&&!denied&&!blocked} onOpenChange={open=>{if(!open)setAction(null)}} title={action?.kind==='task'?'Задача из сообщения':action?.kind==='edit'?'Изменить сообщение':action?.kind==='delete'?'Удалить сообщение':'История сообщения'}>{action&&row&&(action.kind==='task'?<TaskFromMessage key={action.message.id} chat={row} message={action.message} done={changed}/>:<MessageAction key={action.message.id+action.kind} chat={row} message={action.message} action={action.kind} done={closeAction}/>)}</GuardedDialog>
 </section>;
}
