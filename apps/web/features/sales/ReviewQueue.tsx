'use client';
import {useLayoutEffect,useRef,useState,type MutableRefObject} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,Stars,Select} from '../../ui';
import {useSession} from '../workspace/AppShell';
import styles from './ReviewQueue.module.css';
import {useConfirm} from '../../ui/Confirm';
type Review={id:string;channel:string;rating:number;text:string;status:string;safety_flag:boolean;day:string;sku_id:string|null;name:string;code:string;version:number;draft:string|null;suggestion:{template:string;title:string;text:string}|null};
type Overview={open:Review[];summary:{open:number;negative_open:number;safety_open:number}};
type Template={code:string;title:string;text:string;active:boolean};
const CABINET:Record<string,string>={WB:'https://seller.wildberries.ru/feedback-and-questions/feedbacks',Ozon:'https://seller.ozon.ru/app/reviews'};
const EMPTY=['','без текста'];
/** Variants of a template: parts separated by a line '---'. */
export function variants(text:string){return text.split(/\n\s*---\s*\n/).map(v=>v.trim()).filter(Boolean);}
/** A template variant for this product, as the server fills it: a long name becomes «товар». */
export function fill(text:string,product:string){const name=(product||'товар').trim();return text.split('{товар}').join(name.length<=40?name:'товар');}
/** Which reviews a filter shows. */
export function pick(r:{rating:number;safety_flag:boolean;draft:string|null;text:string},filter:string){
 if(filter==='safety')return r.safety_flag;if(filter==='negative')return r.rating<=3;if(filter==='drafts')return !!r.draft;
 if(filter==='quick')return r.rating>=4&&!r.safety_flag&&EMPTY.includes(r.text.trim().toLowerCase());return true;}
/** The review to show after `id` is answered or skipped: the next one in the queue, or the first. */
export function after(ids:string[],id:string){const i=ids.indexOf(id);const rest=ids.filter(x=>x!==id);return rest.length?rest[Math.min(Math.max(i,0),rest.length-1)]:null;}
const short=(v:string)=>new Date(v+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
const FILTERS=[['all','Все'],['safety','Безопасность'],['negative','Оценка 1–3'],['drafts','С черновиком'],['quick','Пятёрки без текста']] as const;
/** Answering reviews one by one: template, edit, copy to the cabinet, mark answered, next. */
export function ReviewQueue({focus}:{focus?:string}){const user=useSession(),client=useQueryClient();const [filter,setFilter]=useState('all');const [current,setCurrent]=useState<string|null>(focus??null);const [done,setDone]=useState(0);const [note,setNote]=useState('');const leaveRef=useRef(()=>true);
 const query=useQuery({queryKey:['sales-reviews'],queryFn:()=>api<Overview>('/v2/sales/reviews')});
 const tpl=useQuery({queryKey:['review-templates'],queryFn:()=>api<{items:Template[]}>('/v2/sales/review-templates')});
 const header=<EntityHeader title="Черновики ответов" description="По одному: выбрать шаблон, поправить, скопировать в кабинет площадки и отметить отправку" action={<Link className="fat-button fat-button-secondary" href="/sales/reviews">Все отзывы</Link>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const all=query.data.open,list=all.filter(r=>pick(r,filter)),count=(f:string)=>all.filter(r=>pick(r,f)).length;
 const shown=list.find(r=>r.id===current)??all.find(r=>r.id===current&&focus===current)??list[0]??null;
 const next=(id:string)=>{setNote('');setCurrent(after(list.map(r=>r.id),id));};
 const write=user.permissions.includes('reviews.write');
 return <>{header}
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  <p className={styles.summary}><span>Ждут ответа <b>{all.length}</b></span>{query.data.summary.safety_open>0&&<span className={styles.bad}>Безопасность <b>{query.data.summary.safety_open}</b></span>}<span>С черновиком <b>{count('drafts')}</b></span>{done>0&&<span className={styles.good}>Отмечено сейчас <b>{done}</b></span>}</p>
  <div className="fat-chips" role="group" aria-label="Какие отзывы">{FILTERS.map(([k,label])=><button className="fat-control" key={k} aria-pressed={filter===k} onClick={()=>{if(!leaveRef.current())return;setFilter(k);setCurrent(null);setNote('');}}>{label} · {count(k)}</button>)}</div>
  {note&&<p className={styles.ok} role="status">{note}</p>}
  {shown?<div className={styles.layout}>
   <Answer key={shown.id} leaveRef={leaveRef} r={shown} templates={(tpl.data?.items??[]).filter(t=>t.active)} write={write} position={list.indexOf(shown)+1} total={list.length}
    answered={()=>{setDone(n=>n+1);next(shown.id);void client.invalidateQueries({queryKey:['sales-reviews']});}} skip={()=>next(shown.id)} saved={()=>{setNote('Черновик сохранён.');void client.invalidateQueries({queryKey:['sales-reviews']});}}/>
   <nav className={styles.queue} aria-label="Очередь отзывов"><ol>{list.map(r=><li key={r.id}><button className="fat-record-option" aria-current={r.id===shown.id||undefined} onClick={()=>{if(!leaveRef.current())return;setNote('');setCurrent(r.id);}}>
    <span className={'fat-stars fat-stars-'+r.rating}><Stars value={r.rating}/></span>{r.safety_flag&&<Badge tone="error">Безопасность</Badge>}{r.draft&&<small className={styles.tag}>черновик</small>}
    <span className={styles.line}>{r.text.trim()||'Без текста'}</span><small>{r.name} · {short(r.day)}</small></button></li>)}</ol></nav>
  </div>:<EmptyState action={all.length?<Button variant="secondary" onClick={()=>{setFilter('all');setCurrent(null);setNote('');}}>Показать все отзывы</Button>:undefined} title={all.length?'Здесь пусто':'На все отзывы ответили'} description={all.length?'В этом фильтре отзывов нет — выберите другой.':'Новые отзывы появятся после загрузки с площадок.'} href={all.length?undefined:'/sales/reviews'} label="Все отзывы"/>}
  <p className="fat-muted">Сайт сам ничего не публикует: ответ копируется и вставляется в кабинете площадки, затем отмечается здесь. Тексты шаблонов правятся в разделе <Link className="fat-link" href="/sales/reviews/templates">«Шаблоны ответов»</Link>.</p>
 </>;}
function Answer({r,templates,write,position,total,answered,skip,saved,leaveRef}:{r:Review;templates:Template[];write:boolean;position:number;total:number;answered:()=>void;skip:()=>void;saved:()=>void;leaveRef:MutableRefObject<()=>boolean>}){
 const confirm=useConfirm();
 const [basis,setBasis]=useState({version:r.version,text:r.draft??r.suggestion?.text??''});const pending=useRef(false);
 const [text,setText]=useState(r.draft??r.suggestion?.text??'');const [code,setCode]=useState(r.draft?'':r.suggestion?.template??'');const [turn,setTurn]=useState(()=>{const t=templates.find(x=>x.code===r.suggestion?.template);return t&&!r.draft?Math.max(0,variants(t.text).findIndex(v=>fill(v,r.name)===r.suggestion?.text)):0;});const [copied,setCopied]=useState(false);
 const chosen=templates.find(t=>t.code===code),options=chosen?variants(chosen.text):[];
 const use=(c:string,i=0)=>{const t=templates.find(x=>x.code===c);setCode(c);setTurn(i);if(t){const v=variants(t.text);setText(fill(v[i%v.length]??'',r.name));}};
 const draft=useMutation({mutationFn:()=>api<{version:number}>('/reviews/'+r.id+'/draft','PUT',{version:basis.version,draft:text.trim()}),onSuccess:result=>{setBasis({version:result.version,text:text.trim()});saved()}});
 const send=useMutation({mutationFn:()=>api('/v2/sales/reviews/'+r.id+'/answered','POST',{version:basis.version,text:text.trim()}),onSuccess:answered});
 const busy=draft.isPending||send.isPending,check=useFormGuard(text,busy,text===basis.text);
 useLayoutEffect(()=>{leaveRef.current=check;return()=>{leaveRef.current=()=>true}},[check,leaveRef]);
 async function run(action:()=>Promise<unknown>){if(pending.current)return;pending.current=true;try{await action()}catch{/* Preserve text with the error. */}finally{pending.current=false}}
 async function copy(){try{await navigator.clipboard.writeText(text.trim());setCopied(true);}catch{setCopied(false);}window.open(CABINET[r.channel]??CABINET.WB,'_blank','noopener');}
 return <section className={'fat-review'+(r.safety_flag?' fat-review-danger':r.rating<=3?' fat-review-bad':'')+' '+styles.card} aria-label="Отзыв">
  <div className="fat-review-head"><span className={'fat-stars fat-stars-'+r.rating}><Stars value={r.rating}/></span><Badge tone={r.channel==='WB'?'wb':'ozon'}>{r.channel}</Badge>{r.safety_flag&&<Badge tone="error">Безопасность продукта</Badge>}<small>{position} из {total} · {short(r.day)}</small></div>
  <div className="fat-review-product">{r.sku_id?<Link className="fat-link" href={'/products/'+r.sku_id+'/sales'}>{r.name}</Link>:<span>{r.name}</span>}{r.code&&<small className={styles.code}>{r.code}</small>}</div>
  <p className={styles.text}>{r.text.trim()||'Покупатель поставил оценку без текста.'}</p>
  {r.safety_flag&&<p className={styles.warn}>Отзыв о безопасности: перед ответом сообщите руководителю и контролю качества — задачи им уже поставлены.</p>}
  <div className={styles.pickers}><Select label="Шаблон" value={code} onChange={e=>use(e.target.value)} disabled={!write||busy}><option value="">{r.draft?'Сохранённый черновик':'Свой текст'}</option>{templates.map(t=><option key={t.code} value={t.code}>{t.title}{t.code===r.suggestion?.template?' — подходит':''}</option>)}</Select>
   {options.length>1&&<Button variant="secondary" onClick={()=>use(code,turn+1)} disabled={!write||busy}>Другой вариант ({turn%options.length+1} из {options.length})</Button>}</div>
  <label className={styles.editor}>Ответ<textarea rows={7} value={text} onChange={e=>setText(e.target.value)} readOnly={!write||busy} maxLength={4000}/></label>
  <small className={styles.count}>{text.trim().length} / 4000</small>
  <div className={styles.actions}>
   <Button onClick={()=>void copy()} disabled={text.trim().length<3}>{copied?'Скопировано · кабинет открыт':'Скопировать и открыть кабинет'}</Button>
   {write&&<Button onClick={async()=>{if(await confirm({title:'Ответ уже отправлен в кабинете площадки?',description:'Отзыв будет отмечен как отвеченный.',confirmLabel:'Да, отправлен'}))void run(()=>send.mutateAsync())}} disabled={busy||text.trim().length<3}>Ответ отправлен</Button>}
   {write&&<Button variant="secondary" onClick={()=>void run(()=>draft.mutateAsync())} disabled={busy||text.trim().length<3||text.trim()===(r.draft??'')}>Сохранить черновик</Button>}
   <Button variant="secondary" onClick={()=>{if(check())skip()}} disabled={busy||total<2}>Пропустить</Button>
  </div>
  {(draft.error||send.error)&&<ErrorState error={(draft.error??send.error) as Error}/>}
 </section>;}
