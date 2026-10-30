'use client';
import {Fragment,useState,type FormEvent,type KeyboardEvent,type ReactNode} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {BookOpen,Database,MessageCircleQuestion,Plus,History,ThumbsDown,ThumbsUp,Trash2} from 'lucide-react';
import {api} from '../../lib/api';
import {routeFor} from '../../lib/nav';
import {toolByPath} from '../../lib/retainedTools';
import {Button,Dialog,ErrorState,Skeleton} from '../../ui';
import styles from './Assistant.module.css';
import {useNotice} from '../../ui/Toast';

export type AssistantSource={kind:'help'|'data';title:string;href:string};
export type AssistantMessage={id:string;role:'user'|'assistant';text:string;sources:AssistantSource[];rating:1|-1|null;created_at?:string};
type Budget={monthly_limit:string|null;spent:string;reserved:string};
type Status={available:boolean;problems:string[];enabled:boolean;route_version:number;provider:'openai'|'codex';model:string;configurable:boolean;budget:Budget;tenant_budget:Budget;retention_days:number;hourly_limit:number;data_sources:string[]};
type Conversation={id:string;title:string;updated_at:string};

const SUGGESTIONS:[string,string[]][]=[
 ['/finance/pnl',['Как заполнить P&L за месяц?','Что значит «Требуют внимания» в P&L?','Какая чистая прибыль в этом месяце?']],
 ['/finance',['Из чего складывается прибыль в обзоре финансов?','Как добавить расход?','Что такое ДДС и чем он отличается от P&L?']],
 ['/sales',['Как изменились продажи в этом месяце?','Где посмотреть ДРР по рекламе?','Как работает анализ цены?']],
 ['/supply',['Что пора заказать у поставщиков?','Как задать срок поставки и MOQ?','Почему товар попал в рекомендации?']],
 ['/products',['Какие товары требуют внимания?','Как создать карточку товара?','Что входит в готовность карточки?']],
 ['/team',['Как пригласить сотрудника?','Чем роли отличаются по правам?','Как назначить руководителя?']],
 ['/settings',['Какие правила сигналов сейчас выключены?','Что нужно настроить для резервного копирования?','Как подключить маркетплейс?']],
];
const GENERAL=['С чего начать настройку системы?','Что сейчас требует внимания?','Как пригласить сотрудника?'];
export function suggestions(path:string){return SUGGESTIONS.find(([prefix])=>path===prefix||path.startsWith(prefix+'/'))?.[1]??GENERAL;}
/** «Explain this page»: the page's name finds its help section, its path picks the data. */
export function explainQuestion(path:string){const label=toolByPath(path)?.label??routeFor(path)?.label;return label?`Объясни страницу «${label}»: что на ней показано и что сделать дальше?`:'Объясни эту страницу: что на ней показано и что сделать дальше?';}

const PATH=/(^|[\s(«"])(\/[a-z][\w\-/]*(?:\?[\w=&-]+)?)/g;
/** Screen paths such as /finance/pnl become links; Markdown bold marks are dropped. */
function inline(raw:string,close:()=>void){
 const text=raw.replaceAll('**',''),parts:ReactNode[]=[];let last=0;
 for(const match of text.matchAll(PATH)){const start=match.index+match[1].length,href=match[2].replace(/[.,;:]+$/,'');parts.push(text.slice(last,start),<Link key={start} href={href} onClick={close}>{href}</Link>);last=start+href.length;}
 parts.push(text.slice(last));return parts;
}
/** Plain text with «- » lists; no HTML from the model reaches the page. */
export function AnswerText({text,close}:{text:string;close:()=>void}){
 return <>{text.split(/\n{2,}/).map((block,index)=>{const lines=block.split('\n').filter(Boolean);const items=lines.every(line=>/^\s*[-•*]\s+/.test(line));
  return items?<ul key={index}>{lines.map((line,i)=><li key={i}>{inline(line.replace(/^\s*[-•*]\s+/,''),close)}</li>)}</ul>:<p key={index}>{lines.map((line,i)=><Fragment key={i}>{i>0&&<br/>}{inline(line.replace(/^\s*[-•*]\s+/,'• '),close)}</Fragment>)}</p>;})}</>;
}

export function AssistantButton({path}:{path:string}){
 const [open,setOpen]=useState(false);
 return <><Button variant="secondary" aria-label="Помощник" title="Помощник" onClick={()=>setOpen(true)}><MessageCircleQuestion size={18} aria-hidden="true"/></Button><AssistantPanel open={open} onOpenChange={setOpen} path={path}/></>;
}

type Answered={conversation_id:string;message:AssistantMessage};
type Answer={status:'pending'}|({status:'done'}&Answered)|{status:'failed';error:string};
const pause=(ms:number)=>new Promise(resolve=>setTimeout(resolve,ms));
/** The question is answered in the background on the server; the page asks every two seconds until the reply is stored. */
export async function askInBackground(body:Record<string,unknown>,every=2000,limit=300):Promise<Answered>{
 const sent=await api<Answered|{call_id:string;status:'pending'}>('/assistant/ask','POST',{...body,background:true});
 if(!('call_id' in sent))return sent;
 for(let tries=0;tries<limit;tries++){
  await pause(every);
  const state=await api<Answer>(`/assistant/answers/${sent.call_id}`);
  if(state.status==='done')return {conversation_id:state.conversation_id,message:state.message};
  if(state.status==='failed')throw new Error(state.error);
 }
 throw new Error('Ответ не пришёл за 10 минут. Задайте вопрос ещё раз.');
}
export function AssistantPanel({open,onOpenChange,path}:{open:boolean;onOpenChange:(value:boolean)=>void;path:string}){
 const client=useQueryClient();
 const [conversation,setConversation]=useState<string|null>(null),[thread,setThread]=useState<AssistantMessage[]>([]),[draft,setDraft]=useState(''),[view,setView]=useState<'chat'|'history'>('chat'),[failed,setFailed]=useState<{error:Error;question:string}|null>(null);
 const status=useQuery({queryKey:['assistant','status'],queryFn:()=>api<Status>('/assistant/status'),enabled:open});
 const history=useQuery({queryKey:['assistant','conversations'],queryFn:()=>api<{items:Conversation[]}>('/assistant/conversations'),enabled:open&&view==='history'});
 const close=()=>onOpenChange(false);
 const ask=useMutation({mutationFn:(question:string)=>askInBackground({question,page:path.split('?')[0],conversation_id:conversation,idempotency_key:crypto.randomUUID()}),
  onMutate:question=>{setFailed(null);setDraft('');setThread(items=>[...items,{id:'pending-'+items.length,role:'user',text:question,sources:[],rating:null}]);},
  onSuccess:result=>{setConversation(result.conversation_id);setThread(items=>[...items,result.message]);void client.invalidateQueries({queryKey:['assistant']});},
  onError:(error,question)=>{setThread(items=>items.slice(0,-1));setDraft(question);setFailed({error,question});}});
 const rate=useMutation({mutationFn:({id,rating}:{id:string;rating:1|-1|null})=>api<AssistantMessage>(`/assistant/messages/${id}/rating`,'PUT',{rating}),
  onSuccess:message=>setThread(items=>items.map(item=>item.id===message.id?{...item,rating:message.rating}:item))});
 const [problem,setProblem]=useState<Error|null>(null);
 async function attempt(action:()=>Promise<void>){setProblem(null);try{await action();}catch(error){setProblem(error as Error);}}
 const openConversation=(id:string)=>attempt(async()=>{const data=await api<{id:string;messages:AssistantMessage[]}>('/assistant/conversations/'+id);setConversation(data.id);setThread(data.messages);setView('chat');setFailed(null);});
 const remove=(id:string)=>attempt(async()=>{await api('/assistant/conversations/'+id,'DELETE');if(id===conversation)fresh();await history.refetch();});
 function fresh(){setConversation(null);setThread([]);setFailed(null);setView('chat');}
 function submit(event?:FormEvent){event?.preventDefault();const question=draft.trim();if(question.length>=2&&!ask.isPending)ask.mutate(question);}
 function key(event:KeyboardEvent<HTMLTextAreaElement>){if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing){event.preventDefault();submit();}}
 const ready=status.data?.available;
 return <Dialog side open={open} onOpenChange={onOpenChange} title="Помощник" description="Ответы по справке и текущим данным системы">
  <div className={styles.panel} data-ui="assistant">
   <div className={styles.toolbar}><Button size="small" variant="secondary" onClick={fresh} disabled={!thread.length&&view==='chat'}><Plus size={16} aria-hidden="true"/>Новый разговор</Button><Button size="small" variant="ghost" aria-pressed={view==='history'} onClick={()=>setView(view==='history'?'chat':'history')}><History size={16} aria-hidden="true"/>История</Button></div>
   {status.isPending?<Skeleton/>:status.error?<ErrorState error={status.error} retry={()=>void status.refetch()}/>:view==='history'?
    <section aria-label="История разговоров" className={styles.history}><p className="fat-muted">Хранится {status.data.retention_days} дней, видна только вам.</p>
     {problem&&<p role="alert" className={styles.error}>{problem.message}</p>}
     {history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:history.data.items.length===0?<p>Разговоров пока нет.</p>:
      <ul className="fat-list">{history.data.items.map(item=><li key={item.id} className={styles.historyItem}><button type="button" className="fat-result-link" onClick={()=>void openConversation(item.id)}>{item.title}<br/><small>{new Date(item.updated_at).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'})}</small></button><Button size="small" variant="ghost" aria-label={'Удалить разговор: '+item.title} onClick={()=>void remove(item.id)}><Trash2 size={16} aria-hidden="true"/></Button></li>)}</ul>}
    </section>:<>
    {!ready&&<section className={styles.notice} role="status"><strong>Помощник пока не работает</strong><ul>{status.data.problems.map(problem=><li key={problem}>{problem}</li>)}</ul></section>}
    <ol className={styles.thread} aria-label="Разговор" aria-live="polite">
     {thread.map(message=><li key={message.id} className={message.role==='user'?styles.question:styles.answer}>
      {message.role==='user'?<p>{message.text}</p>:<AnswerText text={message.text} close={close}/>}
      {message.sources.length>0&&<ul className={styles.sources} aria-label="Источники">{message.sources.map(source=><li key={source.kind+source.href+source.title}>{source.kind==='help'?<BookOpen size={14} aria-hidden="true"/>:<Database size={14} aria-hidden="true"/>}<Link href={source.href} onClick={close}>{source.title}</Link></li>)}</ul>}
      {message.role==='assistant'&&<div className={styles.rating}><Button size="small" variant="ghost" aria-label="Полезный ответ" aria-pressed={message.rating===1} onClick={()=>rate.mutate({id:message.id,rating:message.rating===1?null:1})}><ThumbsUp size={15} aria-hidden="true"/></Button><Button size="small" variant="ghost" aria-label="Неточный ответ" aria-pressed={message.rating===-1} onClick={()=>rate.mutate({id:message.id,rating:message.rating===-1?null:-1})}><ThumbsDown size={15} aria-hidden="true"/></Button></div>}
     </li>)}
     {ask.isPending&&<li className={styles.answer}><p className="fat-muted" role="status">Ищу ответ в справке и данных… обычно до минуты.</p></li>}
    </ol>
    {failed&&<ErrorState error={failed.error} retry={()=>ask.mutate(failed.question)}/>}
    {ready&&thread.length===0&&!ask.isPending&&<section aria-label="Подсказки" className={styles.suggestions}><p className="fat-muted">Спросите о работе системы или о текущих данных. Например:</p>{[explainQuestion(path.split('?')[0]),...suggestions(path.split('?')[0])].map(text=><button type="button" key={text} className={styles.suggestion} onClick={()=>ask.mutate(text)}>{text}</button>)}</section>}
    <form className={styles.form} onSubmit={submit}>
     <label className="fat-sr" htmlFor="assistant-question">Вопрос помощнику</label>
     <textarea id="assistant-question" value={draft} maxLength={2000} rows={3} placeholder={ready?'Ваш вопрос… Enter — отправить, Shift+Enter — новая строка':'Помощник выключен'} disabled={!ready} onChange={event=>setDraft(event.target.value)} onKeyDown={key}/>
     <div className={styles.actions}><Button type="button" variant="secondary" disabled={!ready||ask.isPending} onClick={()=>ask.mutate(explainQuestion(path.split('?')[0]))}><BookOpen size={16} aria-hidden="true"/>Объяснить страницу</Button><Button type="submit" disabled={!ready||ask.isPending||draft.trim().length<2}>Спросить</Button></div>
    </form>
    <p className={styles.note}>Вопрос и нужные для ответа данные отправляются в OpenAI без имён, телефонов и почты. Не вводите персональные данные. Помощник ничего не меняет в системе.</p>
    <AssistantSettings status={status.data}/>
   </>}
  </div>
 </Dialog>;
}

function AssistantSettings({status}:{status:Status}){
 const [notice,note]=useNotice(),client=useQueryClient(),[limit,setLimit]=useState(status.budget.monthly_limit??''),[enabled,setEnabled]=useState(status.enabled);
 const save=useMutation({mutationFn:()=>api<Status>('/assistant/settings','PUT',{enabled,monthly_limit:limit||'0',route_version:status.route_version}),onSuccess:data=>{client.setQueryData(['assistant','status'],data);notice('Сохранено')}});
 const configurable=status.configurable;
 // Opened once when there is something to fix; saving must not fold the form under the administrator.
 const [initiallyOpen]=useState(!status.available&&configurable);
 return <details className={styles.settings} open={initiallyOpen}><summary>Настройки помощника</summary>
  <dl className={styles.facts}><dt>Модель</dt><dd>{status.model}</dd>{status.provider==='codex'&&<><dt>Оплата</dt><dd>по подписке ChatGPT, токены не списываются с бюджета</dd></>}<dt>Потрачено в этом месяце</dt><dd>{money(status.budget.spent)}{status.budget.monthly_limit!==null&&<> из {money(status.budget.monthly_limit)}</>}</dd>{status.tenant_budget.monthly_limit!==null&&<><dt>Общий ИИ-лимит организации</dt><dd>{money(status.tenant_budget.spent)} из {money(status.tenant_budget.monthly_limit)}</dd></>}<dt>Вопросов в час</dt><dd>до {status.hourly_limit}</dd><dt>Данные, которые читает помощник</dt><dd>{status.data_sources.join(', ')}</dd></dl>
  {configurable?<form className={styles.settingsForm} onSubmit={event=>{event.preventDefault();save.mutate();}}>
   <label><input type="checkbox" checked={enabled} onChange={event=>setEnabled(event.target.checked)}/>Помощник включён</label>
   <label className={styles.limit}>Лимит в месяц, ₽<input type="number" inputMode="decimal" min="0" step="0.01" required value={limit} onChange={event=>setLimit(event.target.value)}/></label>
   <Button type="submit" variant="secondary" disabled={save.isPending}>Сохранить</Button>
   {save.error&&<p role="alert" className={styles.error}>{save.error.message}</p>}{note}
  </form>:<p className="fat-muted">Включить помощник можно после настройки сервера: {status.problems.filter(problem=>!problem.includes('выключен')).join(' ')}</p>}
 </details>;
}
function money(value:string){return Number(value).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+' ₽';}
