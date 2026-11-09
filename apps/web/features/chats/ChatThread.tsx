'use client';
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from '../workspace/AppShell';
import {ActionMenu,Button,ErrorState,Skeleton} from '../../ui';
import {useFormGuard} from '../../ui/FormGuard';
import {draftKey,emptyDraft,fileAccept,fullDate,mergeMessages,shortTime,statusLabel,type Chat,type ChatFile,type ChatMessage,type Draft,type History,type Updates} from './types';
import styles from './Chats.module.css';

const mimeByExtension:Record<string,string>={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',pdf:'application/pdf',txt:'text/plain',csv:'text/csv',xlsx:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};
const lost=(e:Error)=>{const status=(e as {status?:number}).status;return !status||status===408||status>=500};
const forbidden=(e:Error|null)=>[403,404].includes((e as {status?:number}|null)?.status??0);
function encode(file:File){return new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(Error('Не удалось прочитать файл'));reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(file)})}

export function ChatThread({chat,focusMessage,modalOpen,onAction,onJump,onDenied,changed}:{chat:Chat;focusMessage?:string;modalOpen:boolean;onAction:(message:ChatMessage,action:'task'|'edit'|'delete'|'history')=>void;onJump:(id:string)=>void;onDenied:()=>void;changed:()=>void}){
 const user=useSession(),scope=sessionScope(user),client=useQueryClient(),storageKey=draftKey(scope,chat.id);
 const [items,setItems]=useState<ChatMessage[]>([]),[before,setBefore]=useState<number|null>(null),[more,setMore]=useState(false),[atLatest,setAtLatest]=useState(true),[atBottom,setAtBottom]=useState(true),[loadingOlder,setLoadingOlder]=useState(false),[historyError,setHistoryError]=useState<Error|null>(null);
 const [draft,setDraft]=useState<Draft>(emptyDraft),[restored,setRestored]=useState(false),[storageError,setStorageError]=useState(false),[sendBusy,setSendBusy]=useState(false),[sendError,setSendError]=useState<Error|null>(null),[uploadBusy,setUploadBusy]=useState(false),[uploadError,setUploadError]=useState<Error|null>(null),[queuedNames,setQueuedNames]=useState<string[]>([]),[visible,setVisible]=useState(true),[online,setOnline]=useState(true);
 const queueSize=queuedNames.length;
 const cursor=useRef(0),list=useRef<HTMLDivElement>(null),textInput=useRef<HTMLTextAreaElement>(null),visibleIds=useRef(new Set<string>()),scroll=useRef<{kind:'bottom'|'focus'|'prepend';height?:number;top?:number}|null>(null),alive=useRef(true),pendingSend=useRef(false),pendingRead=useRef(false),lastRead=useRef(chat.last_read_seq),queue=useRef<{file:File;key:string}[]>([]),inUpload=useRef(false);
 const history=useQuery({queryKey:['chat-history',scope,chat.id,focusMessage??'latest'],queryFn:()=>api<History>(`/v2/chats/${chat.id}/messages${focusMessage?'?around='+encodeURIComponent(focusMessage):''}`),refetchOnWindowFocus:false,retry:false});
 const [started,setStarted]=useState(false);
 const poll=useQuery({queryKey:['chat-updates',scope,chat.id],queryFn:()=>{const ids=[...visibleIds.current].slice(0,100);return api<Updates>(`/v2/chats/${chat.id}/updates?after_seq=${cursor.current}&message_ids=${encodeURIComponent(ids.join(','))}`)},enabled:started&&visible&&online,refetchInterval:2000,retry:false});
 useFormGuard(draft,sendBusy||uploadBusy,!storageError,!!draft.attempt||queueSize>0);
 useEffect(()=>{alive.current=true;const update=()=>{setVisible(document.visibilityState!=='hidden');setOnline(navigator.onLine)};update();document.addEventListener('visibilitychange',update);window.addEventListener('online',update);window.addEventListener('offline',update);return()=>{alive.current=false;document.removeEventListener('visibilitychange',update);window.removeEventListener('online',update);window.removeEventListener('offline',update)}},[]);
 // Browser storage is restored after hydration.
 // eslint-disable-next-line react-hooks/set-state-in-effect
 useEffect(()=>{try{const saved=sessionStorage.getItem(storageKey);if(saved){const value=JSON.parse(saved) as Draft;if(typeof value.text==='string'&&value.text.length<=4000&&Array.isArray(value.files)&&value.files.length<=5)setDraft({...emptyDraft(),...value})}}catch{setStorageError(true)}setRestored(true)},[storageKey]);
 // Report storage availability as part of synchronizing the external draft.
 // eslint-disable-next-line react-hooks/set-state-in-effect
 useEffect(()=>{if(!restored)return;try{if(draft.text||draft.reply||draft.files.length||draft.attempt)sessionStorage.setItem(storageKey,JSON.stringify(draft));else sessionStorage.removeItem(storageKey);setStorageError(false)}catch{setStorageError(true)}},[draft,restored,storageKey]);
 // A new fetched history replaces the local cursor-backed page.
 // eslint-disable-next-line react-hooks/set-state-in-effect
 useEffect(()=>{if(!history.data)return;const page=history.data;cursor.current=page.cursor;scroll.current={kind:focusMessage?'focus':'bottom'};setItems(page.items);setBefore(page.before_seq);setMore(page.has_more);setAtLatest(page.at_latest);setStarted(true)},[history.data,focusMessage]);
 useEffect(()=>{if(forbidden(history.error)||forbidden(poll.error))onDenied()},[history.error,poll.error,onDenied]);
 useEffect(()=>{const update=poll.data;if(!update||update.cursor<cursor.current)return;cursor.current=update.cursor;
  if(atBottom&&atLatest&&update.items.some(m=>!items.some(old=>old.id===m.id)))scroll.current={kind:'bottom'};
  setItems(previous=>{const merged=mergeMessages(previous,update.items,atLatest);return merged.map(m=>({...m,tasks:m.tasks.map(t=>{const state=update.task_states.find(s=>s.id===t.id&&s.message_id===m.id);return state?{...t,status:state.status}:t})}))});
  if(update.settings_changed)changed();if(update.has_more)queueMicrotask(()=>{if(alive.current)void poll.refetch()});
 // Read results once; scrolling and local draft changes must not replay a response.
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[poll.data]);
 useLayoutEffect(()=>{const element=list.current,move=scroll.current;if(!element||!move)return;scroll.current=null;
  if(move.kind==='prepend')element.scrollTop=(move.top??0)+element.scrollHeight-(move.height??0);
  else if(move.kind==='focus'&&focusMessage)element.querySelector<HTMLElement>('[data-message-id="'+CSS.escape(focusMessage)+'"]')?.scrollIntoView({block:'center'});
  else element.scrollTop=element.scrollHeight;
  setAtBottom(element.scrollHeight-element.scrollTop-element.clientHeight<60);
 },[items,focusMessage]);
 useEffect(()=>{const element=list.current;if(!element)return;if(typeof IntersectionObserver==='undefined'){visibleIds.current=new Set(items.slice(-50).map(m=>m.id));return}
  const observer=new IntersectionObserver(entries=>{for(const entry of entries){const id=(entry.target as HTMLElement).dataset.messageId;if(!id)continue;if(entry.isIntersecting)visibleIds.current.add(id);else visibleIds.current.delete(id)}},{root:element});
  element.querySelectorAll('[data-message-id]').forEach(node=>observer.observe(node));return()=>{observer.disconnect();visibleIds.current.clear()};
 },[items]);
 const last=items.at(-1)?.seq??0;
 useEffect(()=>{if(!last||!atLatest||!atBottom||!visible||!online||modalOpen||pendingRead.current||last<=lastRead.current)return;pendingRead.current=true;
  api(`/v2/chats/${chat.id}/read`,'POST',{last_message_seq:last}).then(()=>{if(alive.current){lastRead.current=Math.max(lastRead.current,last);changed();void client.invalidateQueries({queryKey:['chat-summary']})}}).catch(()=>{/* Next poll retries the personal receipt. */}).finally(()=>{pendingRead.current=false});
 },[last,atLatest,atBottom,visible,online,modalOpen,poll.dataUpdatedAt,chat.id,changed,client]);

 async function older(){if(!before||loadingOlder)return;setLoadingOlder(true);setHistoryError(null);try{const page=await api<History>(`/v2/chats/${chat.id}/messages?before_seq=${before}`);if(!alive.current)return;scroll.current={kind:'prepend',height:list.current?.scrollHeight,top:list.current?.scrollTop};setItems(old=>mergeMessages(old,page.items));setBefore(page.before_seq);setMore(page.has_more)}catch(e){if(alive.current)setHistoryError(e as Error)}finally{if(alive.current)setLoadingOlder(false)}}
 async function latest(){setHistoryError(null);try{const page=await api<History>(`/v2/chats/${chat.id}/messages`);if(!alive.current)return;cursor.current=page.cursor;scroll.current={kind:'bottom'};setItems(page.items);setBefore(page.before_seq);setMore(page.has_more);setAtLatest(true);setAtBottom(true)}catch(e){if(alive.current)setHistoryError(e as Error)}}
 async function send(){if(pendingSend.current||!chat.can_send||!online||!restored||queue.current.length||uploadBusy)return;
  const body=draft.attempt??{text:draft.text.trim(),reply_to_id:draft.reply?.id??null,file_ids:draft.files.map(f=>f.id),request_key:crypto.randomUUID()};if(!body.text&&!body.file_ids.length)return;
  pendingSend.current=true;setSendBusy(true);setSendError(null);setDraft(d=>({...d,attempt:body}));
  try{const message=await api<ChatMessage>(`/v2/chats/${chat.id}/messages`,'POST',body);if(!alive.current)return;scroll.current={kind:'bottom'};if(atLatest)setItems(old=>mergeMessages(old,[message]));else await latest();setDraft(emptyDraft());changed();void poll.refetch()}
  catch(e){if(alive.current){const error=e as Error;setSendError(error);if(!lost(error))setDraft(d=>({...d,attempt:null}));if(forbidden(error))onDenied()}}
  finally{pendingSend.current=false;if(alive.current)setSendBusy(false)}
 }
 async function uploadQueue(){if(inUpload.current||!online)return;inUpload.current=true;setUploadBusy(true);setUploadError(null);
  try{while(queue.current.length){const entry=queue.current[0];const ext=entry.file.name.split('.').at(-1)?.toLowerCase()??'';const mime=mimeByExtension[ext];if(!mime)throw Error('Допустимы PNG, JPEG, PDF, TXT, CSV, XLSX и DOCX');
    if(entry.file.size>5*1024*1024)throw Error('Файл превышает 5 МБ');const encoded=await encode(entry.file);
    const uploaded=await api<ChatFile>(`/v2/chats/${chat.id}/files`,'POST',{file_name:entry.file.name,mime_type:mime,content_base64:encoded,request_key:entry.key});
    if(!alive.current)return;setDraft(d=>({...d,files:[...d.files.filter(f=>f.id!==uploaded.id),uploaded]}));queue.current.shift();setQueuedNames(queue.current.map(e=>e.file.name));
   }}catch(e){if(alive.current){setUploadError(e as Error);if(forbidden(e as Error))onDenied()}}finally{inUpload.current=false;if(alive.current)setUploadBusy(false)}
 }
 const editDraft=(text:string)=>setDraft(d=>({...d,text}));
 const reply=useCallback((message:ChatMessage)=>{setDraft(d=>({...d,reply:{id:message.id,author:message.author,text:message.text||'Файл'}}));textInput.current?.focus()},[]);
 return <>
  <div ref={list} className={styles.messages} role="log" tabIndex={0} aria-label="Переписка группы" aria-live="polite" onScroll={e=>{const el=e.currentTarget;setAtBottom(el.scrollHeight-el.scrollTop-el.clientHeight<60)}}>
   {history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:<>{more&&<Button className={styles.more} variant="secondary" disabled={loadingOlder} onClick={()=>void older()}>{loadingOlder?'Загружаем…':'Предыдущие сообщения'}</Button>}{items.length===0&&<p className={styles.empty}>Начните рабочее обсуждение. Из сообщения можно создать задачу участнику группы.</p>}
   {items.map((m,index)=><MessageView key={m.id} m={m} previous={items[index-1]} canSend={chat.can_send} canModerate={user.roles.some(r=>r==='head'||r==='admin')} focusMessage={focusMessage} onReply={reply} onAction={onAction} onJump={onJump}/>)}</>}
  </div>
  {(historyError||poll.error)&&<div className={styles.error}><ErrorState error={historyError??poll.error} retry={()=>void poll.refetch()}/></div>}
  {(!atLatest||!atBottom)&&<Button variant="ghost" onClick={()=>void latest()}>К последним сообщениям</Button>}
  {!online&&<p className={styles.notice}>Нет соединения. Черновик сохранён; отправка станет доступна после подключения.</p>}
  {chat.can_send?<form className={styles.composer} onSubmit={e=>{e.preventDefault();void send()}}>
   {draft.reply&&<div className={styles.filesDraft}><strong>Ответ: {draft.reply.author}</strong><span>{draft.reply.text}</span><Button type="button" variant="ghost" disabled={sendBusy||!!draft.attempt} onClick={()=>setDraft(d=>({...d,reply:null}))}>Убрать ответ</Button></div>}
   <label className={styles.composerLabel}>Сообщение в группу<textarea ref={textInput} rows={2} value={draft.text} maxLength={4000} disabled={!restored||sendBusy||!!draft.attempt} onChange={e=>editDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();void send()}}}/></label>
   {!!draft.files.length&&<div className={styles.filesDraft}>{draft.files.map(f=><div key={f.id}><span>{f.file_name}</span><Button type="button" variant="ghost" disabled={sendBusy||!!draft.attempt} onClick={()=>setDraft(d=>({...d,files:d.files.filter(x=>x.id!==f.id)}))}>Убрать файл</Button></div>)}</div>}
   <div className={styles.composerFooter}><label className={styles.composerLabel}>Фото и файлы · до 5 МБ<input className={styles.fileInput} type="file" multiple accept={fileAccept} disabled={!online||sendBusy||uploadBusy||!!draft.attempt||draft.files.length>=5} onChange={e=>{const selected=Array.from(e.target.files??[]);if(selected.length+draft.files.length+queue.current.length>5){setUploadError(Error('Можно прикрепить до пяти файлов'));return}queue.current.push(...selected.map(file=>({file,key:crypto.randomUUID()})));setQueuedNames(queue.current.map(e=>e.file.name));e.target.value='';void uploadQueue()}}/></label><Button type="submit" disabled={!online||!restored||sendBusy||uploadBusy||queueSize>0||(!draft.text.trim()&&!draft.files.length)}>{sendBusy?'Отправляем…':draft.attempt?'Повторить отправку':'Отправить'}</Button></div>
   {draft.attempt&&!sendBusy&&<p className={styles.note}>Повтор будет отправлен с прежним ключом, без дубликата сообщения.</p>}
   {queueSize>0&&<div className={styles.notice}><p>Не загружено: {queuedNames.join(', ')}</p><div className={styles.actions}><Button type="button" variant="secondary" disabled={!online||uploadBusy} onClick={()=>void uploadQueue()}>Повторить загрузку</Button><Button type="button" variant="ghost" disabled={uploadBusy} onClick={()=>{queue.current=[];setQueuedNames([]);setUploadError(null)}}>Убрать незагруженные файлы</Button></div></div>}
   {storageError&&<p role="status">Браузер не сохранил черновик. Перед выходом скопируйте введённый текст.</p>}{sendError&&<ErrorState error={sendError}/>} {uploadError&&<ErrorState error={uploadError}/>}
  </form>:<p className={styles.notice}>{chat.archived?'Группа в архиве. История сохранена.':!chat.joined?'Вы просматриваете группу как руководитель. Вступите для переписки.':'Переписка доступна только для чтения.'}</p>}
 </>;
}

function MessageView({m,previous,canSend,canModerate,focusMessage,onReply,onAction,onJump}:{m:ChatMessage;previous?:ChatMessage;canSend:boolean;canModerate:boolean;focusMessage?:string;onReply:(m:ChatMessage)=>void;onAction:(m:ChatMessage,action:'task'|'edit'|'delete'|'history')=>void;onJump:(id:string)=>void}){
 const day=new Date(m.created_at).toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow'}),newDay=!previous||day!==new Date(previous.created_at).toLocaleDateString('ru-RU',{timeZone:'Europe/Moscow'});const actions=[
     ...(canSend&&!m.deleted?[{key:'reply',label:'Ответить',onSelect:()=>onReply(m)},{key:'task',label:m.tasks.length?'Создать ещё задачу':'Создать задачу',onSelect:()=>onAction(m,'task')}]:[]),
     ...(canSend&&m.mine&&!m.deleted?[{key:'edit',label:'Изменить',onSelect:()=>onAction(m,'edit')}]:[]),
     ...(canSend&&!m.deleted&&(m.mine||canModerate)?[{key:'delete',label:'Удалить',onSelect:()=>onAction(m,'delete')}]:[]),
     ...(m.mine||canModerate?[{key:'history',label:'История сообщения',onSelect:()=>onAction(m,'history')}]:[])];
    return <div key={m.id} style={{display:'contents'}}>{newDay&&<p className={styles.day}>{day}</p>}<article className={styles.message} data-message-id={m.id} data-mine={m.mine} data-focus={m.id===focusMessage} aria-label={'Сообщение: '+m.author}>
     <header><strong>{m.author}</strong>{actions.length>0&&<ActionMenu label="Действия" ariaLabel={'Действия сообщения '+m.seq} variant="ghost" items={actions}/>}</header>
     {m.reply&&<button type="button" className={styles.reply} onClick={()=>onJump(m.reply!.id)}><strong>{m.reply.author}</strong><span>{m.reply.text}</span></button>}
     <p>{m.deleted?'Сообщение удалено':m.text}</p>
     {!!m.files.length&&<ul className={styles.files}>{m.files.map(f=><li key={f.id}>{f.mime_type.startsWith('image/')&&<a href={f.href} target="_blank" rel="noopener noreferrer"><Image src={f.href+'?inline=true'} alt={f.file_name} width={640} height={480} unoptimized/></a>}<a href={f.href} download={f.file_name}>{f.file_name}</a> <small>{Math.ceil(f.size/1024)} КБ</small></li>)}</ul>}
     {m.tasks.map(t=><div className={styles.task} key={t.id}><strong>{t.title}</strong><span>{statusLabel[t.status]??t.status}</span>{t.href?<Link href={t.href}>Открыть задачу</Link>:<span className={styles.note}>Полная карточка доступна по правам задачи</span>}</div>)}
     <time title={fullDate(m.created_at)}>{shortTime(m.created_at)}{m.edited?' · изменено':''}</time>
    </article></div>
}
