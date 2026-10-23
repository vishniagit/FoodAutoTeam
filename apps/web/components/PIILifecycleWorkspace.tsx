'use client';
import {AdaptiveTable} from './AdaptiveTable';
import {useLayoutEffect,useRef,useState,type MutableRefObject} from 'react';
import {api} from '../lib/api';
import {date,type User} from '../lib/types';
import './PIILifecycleWorkspace.css';
import {Select} from '../ui';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';

type Resource='buyer_thread'|'review'|'crm_customer';
type Body={resource:Resource;id:string;purpose?:string;retention_days?:number;authority_ref?:string};
type Reference={resource:string;id:string;registered_at:string;immutable_payload:boolean};
type Result={resource:Resource;id:string;as_of:string;state:'insufficient'|'scoped_inventory';counts:Record<string,number>|null;references:Reference[];categories:string[];complete_within_supported_scope:boolean;lifecycle_graph_complete:false;payload_integrity:string;blockers:string[];unresolved_scopes:string[];declaration:{state:string;missing_fields:string[]};policy:{enabled:false;persisted:false;automatic_cleanup:false};deletion_supported:false;execution_eligible:false;external_writes:0};
const names:Record<Resource,string>={buyer_thread:'Диалог или вопрос покупателя',review:'Отзыв',crm_customer:'Клиент CRM'};
const tables:Record<string,string>={buyer_threads:'Диалог',buyer_messages:'Сообщения',buyer_thread_events:'События диалога',reviews:'Отзывы',review_analyses:'Снимки анализа отзывов',review_idea_links:'Связи с идеями',crm_customers:'Клиенты CRM',crm_deals:'Сделки',crm_activities:'Активности CRM',tasks:'Доступные задачи'};
const categories:Record<string,string>={free_text:'Свободный текст',source_reference:'Сведения об источнике',event_snapshot:'Снимок события',contact_fields:'Контактные поля',customer_name:'Имя клиента',copied_task_title:'Копия названия в задаче',analysis_snapshot_and_quote:'Снимок анализа и цитата',manual_source_identifier:'Ручной идентификатор источника'};
const missing:Record<string,string>={purpose:'цель',retention_days:'срок хранения',authority_ref:'полномочие на обработку'};
const scope=(u:User)=>JSON.stringify([u.roles,u.permissions]);
const permitted=(u:User,r:Resource)=>u.permissions.includes(r==='crm_customer'?'crm.read':'reviews.read');
const opaque=(value:string)=>/^[A-Za-z0-9_.:-]{1,100}$/.test(value);
function valid(result:Result,body:Body){
 if(!result||!Array.isArray(result.categories)||!result.categories.every(k=>typeof k==='string'&&Object.hasOwn(categories,k))||!['unknown','manually_declared_unverified'].includes(result.declaration?.state)||!Number.isFinite(new Date(result.as_of).getTime())||result.payload_integrity!=='not_checked_metadata_inventory_only')return false;
 return result&&result.id===body.id&&result.resource===body.resource&&['scoped_inventory','insufficient'].includes(result.state)&&result.lifecycle_graph_complete===false&&result.deletion_supported===false&&result.execution_eligible===false&&result.external_writes===0&&result.policy?.enabled===false&&result.policy.persisted===false&&result.policy.automatic_cleanup===false&&Array.isArray(result.references)&&result.references.length<=100&&result.references.every(r=>Object.hasOwn(tables,r.resource)&&opaque(r.id)&&typeof r.registered_at==='string'&&Number.isFinite(new Date(r.registered_at).getTime())&&typeof r.immutable_payload==='boolean')&&Array.isArray(result.categories)&&result.categories.length<=20&&Array.isArray(result.blockers)&&Array.isArray(result.unresolved_scopes)&&Array.isArray(result.declaration?.missing_fields)&&(result.counts===null||Object.entries(result.counts).every(([key,value])=>Object.hasOwn(tables,key)&&Number.isSafeInteger(value)&&value>=0&&value<=1000))&&(result.state!=='insufficient'||(result.counts===null&&result.references.length===0));
}

export function PIILifecycleWorkspace({user}:{user:User}){
 const latest=useRef(user);useLayoutEffect(()=>{latest.current=user;},[user]);
 const [identity,setIdentity]=useState({user,generation:0});if(identity.user!==user)setIdentity({user,generation:identity.generation+1});
 if(!user.permissions.includes('reviews.read')&&!user.permissions.includes('crm.read'))return <p role="alert">Нет доступа к предпросмотру этих категорий.</p>;
 return <Session key={`${identity.generation}|${scope(user)}`} user={user} latest={latest}/>;
}
function Session({user,latest}:{user:User;latest:MutableRefObject<User>}){
 const alive=useRef(false),pending=useRef(false),initial=useRef(scope(user)),epoch=useRef(0);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=()=>alive.current&&latest.current===user&&scope(user)===initial.current;
 const [resource,setResource]=useState<Resource|''>(''),[id,setId]=useState(''),[purpose,setPurpose]=useState(''),[days,setDays]=useState(''),[authority,setAuthority]=useState('');
 const [result,setResult]=useState<Result|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[page,setPage]=useState(0);
 function changed(){epoch.current++;setResult(null);setPage(0);setError('');}
 async function read(){
  if(!current()||pending.current||!resource||!permitted(user,resource))return;
  const identity=id.trim();
  if(!opaque(identity)){setError('Укажите внутренний идентификатор, без текста сообщения или контактов.');return;}
  const body:Body={resource,id:identity};
  for(const [value,key] of [[purpose,'purpose'],[authority,'authority_ref']] as const){if(value.trim()){if(value.trim().length<3||value.length>200||/[\r\n\x00-\x1f]/.test(value)){setError('Сведения должны содержать от 3 до 200 символов без управляющих знаков.');return;}body[key]=value.trim();}}
  if(days){if(!/^\d+$/.test(days)||!Number.isSafeInteger(Number(days))||Number(days)<1||Number(days)>36500){setError('Срок должен быть целым числом от 1 до 36500 дней.');return;}body.retention_days=Number(days);}
  pending.current=true;setBusy(true);setError('');setResult(null);const request=++epoch.current;
  try{const answer=await api<Result>('/pii-lifecycle/preview','POST',body);if(!current()||epoch.current!==request||!permitted(user,body.resource))return;if(!valid(answer,body))throw new Error('Ответ не соответствует выбранной записи или безопасному предпросмотру.');setResult(answer);setPage(0);}
  catch(e){if(current()&&epoch.current===request)setError(e instanceof Error?e.message:'Не удалось прочитать сведения. Повторите предпросмотр вручную.');}
  finally{pending.current=false;if(current()&&epoch.current===request)setBusy(false);}
 }
 const rows=result?.references.slice(page*25,(page+1)*25)??[];
 return <section className="pii-lifecycle panel" aria-label="Хранение персональных данных"><HelpHeading as="h2" help={{id:'p-i-i-lifecycle-workspace.fdf67559'}}>Предпросмотр хранения данных</HelpHeading><p>Только перечень доступных связанных записей. Тексты и контакты не выводятся. Ничего не удаляется и не меняется.</p><form onSubmit={event=>{event.preventDefault();void read();}}><fieldset disabled={busy}><legend>Выберите запись вручную</legend><Select label="Категория" value={resource} onChange={e=>{changed();setResource(e.target.value as Resource|'');}}><option value="">Выберите категорию</option>{(Object.keys(names) as Resource[]).filter(r=>permitted(user,r)).map(r=><option key={r} value={r}>{names[r]}</option>)}</Select><label>Внутренний идентификатор записи<input value={id} maxLength={100} onChange={e=>{changed();setId(e.target.value);}} placeholder="Не имя, email или текст покупателя"/></label><details><summary>Необязательные сведения компании</summary><p>Пустые поля остаются неизвестными. Ввод не сохраняется и не подтверждает принятую политику. Не вводите контакты, секреты или личные данные.</p><label>Цель обработки<input value={purpose} maxLength={200} onChange={e=>{changed();setPurpose(e.target.value);}}/></label><label>Срок хранения, дней<input inputMode="numeric" value={days} onChange={e=>{changed();setDays(e.target.value);}}/></label><label>Основание полномочий<input value={authority} maxLength={200} onChange={e=>{changed();setAuthority(e.target.value);}}/></label></details><button className="fat-button fat-button-primary" type="submit" disabled={!resource||!id.trim()}>{busy?'Читаем сведения…':'Предпросмотреть связи'}</button></fieldset></form>{error&&<p role="alert">{error}</p>}
 {result&&<section aria-label="Результат предпросмотра"><h3>{result.state==='insufficient'?'Полнота сведений не установлена':'Доступные связи перечислены'}</h3><p>Состояние политики: выключена, не сохранена. Автоочистка отсутствует.</p><p>{result.declaration.state==='unknown'?`Не определены: ${result.declaration.missing_fields.map(k=>missing[k]??'сведения компании').join(', ')}.`:'Сведения указаны вручную, но не подтверждены компанией.'}</p><p>Полный жизненный цикл не проверен. Архивы, произвольные текстовые ссылки и часть копий требуют отдельной проверки. Содержимое и целостность доказательств здесь не проверяются.</p>{result.unresolved_scopes.includes('finance_task_scope_not_authorized_not_inspected')&&<p>Финансовые задачи не входят в доступную область проверки.</p>}
 {result.state==='insufficient'?<p role="status">Из-за ограничения размера, неизвестного источника или прав количественный результат не показан. Это не нулевое количество записей.</p>:<><dl>{Object.entries(result.counts??{}).map(([key,count])=><div key={key}><dt>{tables[key]}</dt><dd>{count}</dd></div>)}</dl><div className="pii-lifecycle-table"><AdaptiveTable><caption>Связанные записи, страница {page+1}</caption><thead><tr><th>Тип записи<ContextHelp help={{id:'p-i-i-lifecycle-workspace.93d1ada3'}}/></th><th>Идентификатор<ContextHelp help={{id:'p-i-i-lifecycle-workspace.754cbaf5'}}/></th><th>Зарегистрирована<ContextHelp help={{id:'p-i-i-lifecycle-workspace.2733f3b5'}}/></th><th>История<ContextHelp help={{id:'p-i-i-lifecycle-workspace.d5fec747'}}/></th></tr></thead><tbody>{rows.map(row=><tr key={`${row.resource}|${row.id}`}><td>{tables[row.resource]}</td><td>{row.id}</td><td>{date(row.registered_at)}</td><td>{row.immutable_payload?'Неизменяемая копия':'Текущее состояние'}</td></tr>)}</tbody></AdaptiveTable></div>{result.references.length===0&&<p>Связанные записи в поддерживаемой области не найдены.</p>}<div className="pii-lifecycle-pages"><button className="fat-button fat-button-secondary" type="button" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Предыдущие записи</button><button className="fat-button fat-button-secondary" type="button" disabled={(page+1)*25>=result.references.length} onClick={()=>setPage(p=>p+1)}>Следующие записи</button></div></>}
 <p>Возможные категории полей по схеме: {result.categories.map(k=>categories[k]??'Непроверенная категория').join(', ')}. Это не результат обнаружения конкретных людей.</p><small>На момент чтения: {date(result.as_of)}. Маскирование известных шаблонов не гарантирует анонимность или подтверждённую полноту обнаружения.</small></section>}</section>;
}
