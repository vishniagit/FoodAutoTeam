'use client';
import {useState} from 'react';
import Link from 'next/link';
import Image from 'next/image';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Badge,Button,ErrorState,EmptyState,Skeleton} from '../../ui';
type Question={id:string;text:string;created_at:string;day:string;hours:number|null;status:string;answer:string|null;nm_id:string;sku_id:string|null;name:string;code:string;photo_url:string|null;url:string;
 topics?:{code:string;title:string}[];suggestion?:string|null;missing?:string[]};
type History={days:number;questions:number;answered:number;median_hours:number|null;late:number;topics:{code:string;title:string;count:number}[];products:{sku_id:string|null;name:string;count:number}[]};
type Data={history:History;waiting:Question[];answered:Question[];enabled:boolean;updated_at:string|null;limitation:string;summary:{waiting:number;over_day:number;drafted:number;topics:{code:string;title:string;count:number}[]}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function age(hours:number|null){if(hours===null)return '';if(hours<1)return 'меньше часа';if(hours<48)return hours+' ч';const days=Math.floor(hours/24);return days+' '+(days%10===1&&days%100!==11?'день':[2,3,4].includes(days%10)&&![12,13,14].includes(days%100)?'дня':'дней');}
function Answer({q}:{q:Question}){const [text,setText]=useState(q.suggestion??'Здравствуйте! '),[copied,setCopied]=useState(false);
 async function copy(){try{await navigator.clipboard.writeText(text);setCopied(true);setTimeout(()=>setCopied(false),2000);}catch{setCopied(false);}}
 return <div className="fat-answer"><label><span>Ответ{q.suggestion?<small> · из характеристик карточки WB — проверьте перед отправкой</small>:<small> · в карточке нет данных для ответа</small>}</span><textarea rows={4} value={text} onChange={e=>setText(e.target.value)}/></label>
  {q.missing&&q.missing.length>0&&<small className="fat-muted">В карточке WB не заполнено: {q.missing.join(', ').toLowerCase()} — <Link href={q.sku_id?'/products/'+q.sku_id+'/content':'/products/content'}>контент карточки</Link>.</small>}
  <div className="fat-row"><Button variant="secondary" onClick={()=>void copy()} disabled={text.trim().length<15}>{copied?'Скопировано':'Скопировать'}</Button><a className="fat-button fat-button-secondary" href="https://seller.wildberries.ru/feedback-and-questions/questions" target="_blank" rel="noreferrer">Ответить в кабинете WB</a></div></div>;}
function Card({q}:{q:Question}){const late=(q.hours??0)>=24;return <li className={'fat-review'+(late&&q.status==='waiting'?' fat-review-bad':'')}>
 <div className="fat-review-head"><Badge tone="wb">WB</Badge>{q.topics?.map(t=><Badge key={t.code}>{t.title}</Badge>)}<small>{q.status==='waiting'?(late?<span className="fat-negative">ждёт {age(q.hours)}</span>:'ждёт '+age(q.hours)):short(q.day)}</small></div>
 <div className="fat-review-product">{q.photo_url&&<Image src={q.photo_url} alt="" width={28} height={28} unoptimized/>}{q.sku_id?<Link href={'/products/'+q.sku_id+'/content'}>{q.name}</Link>:<span>{q.name}</span>}<a href={q.url} target="_blank" rel="noreferrer" className="fat-muted">WB {q.nm_id} ↗</a></div>
 <p>{q.text}</p>{q.answer&&<blockquote><small>Ответ продавца</small>{q.answer}</blockquote>}
 {q.status==='waiting'&&<Answer q={q}/>}</li>;}
export function Questions(){const [view,setView]=useState<'waiting'|'answered'>('waiting');
 const query=useQuery({queryKey:['sales-questions'],queryFn:()=>api<Data>('/v2/sales/reviews/questions')});
 const header=<><Link href="/sales/reviews">← Отзывы</Link><EntityHeader title="Вопросы покупателей" description="Что спрашивают о товарах до покупки и на что ещё нет ответа" action={<a className="fat-button fat-button-secondary" href="https://seller.wildberries.ru/feedback-and-questions/questions" target="_blank" rel="noreferrer">Кабинет WB</a>}/></>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary,h=d.history;const rows=view==='waiting'?d.waiting:d.answered;
 return <>{header}
 <p className="fat-notice">{d.enabled?'':'Загрузка вопросов WB выключена — включите поток «Вопросы» в подключениях. '}{d.limitation}</p>
 <div className="fat-kpis">
  <article className={'fat-kpi'+(s.over_day?' fat-kpi-alert':'')}><span>Ждут ответа</span><strong>{number(s.waiting)}</strong><small>больше суток — {s.over_day}</small></article>
  <article className="fat-kpi"><span>Ответ готов из карточки</span><strong>{number(s.drafted)}</strong><small>{s.topics.map(t=>t.title.toLowerCase()+' — '+t.count).join(', ')||'состав, срок, КБЖУ, вес'}</small></article>
  <article className={'fat-kpi'+(h.median_hours!==null&&h.median_hours>=24?' fat-kpi-alert':'')}><span>Время ответа за {h.days} дней</span><strong>{h.median_hours===null?'—':age(h.median_hours)}</strong><small>медиана · позже суток — {h.late} из {h.answered}</small></article>
 </div>
 <div className="fat-segmented fat-view-switch" role="group" aria-label="Показать"><button aria-pressed={view==='waiting'} onClick={()=>setView('waiting')}>Ждут ответа · {d.waiting.length}</button><button aria-pressed={view==='answered'} onClick={()=>setView('answered')}>С ответом</button></div>
 {rows.length?<ul className="fat-reviews">{rows.map(q=><Card key={q.id} q={q}/>)}</ul>:<EmptyState title={view==='waiting'?'На все вопросы есть ответ':'Вопросов с ответом нет'} description="Вопросы загружаются с WB каждый час."/>}
 {h.questions>0&&<div className="fat-grid"><section className="fat-panel"><h2>О чём спрашивали за {h.days} дней</h2><ul className="fat-list">{h.topics.map(t=><li key={t.code}><span>{t.title}</span> <strong>{t.count}</strong></li>)}</ul><p className="fat-muted">Частые вопросы — повод дописать ответ в описание карточки.</p></section>
  <section className="fat-panel"><h2>Больше всего вопросов</h2><ul className="fat-list">{h.products.map(p=><li key={p.name}>{p.sku_id?<Link href={'/products/'+p.sku_id+'/content'}>{p.name}</Link>:<span>{p.name}</span>}<small>{p.count} вопр.</small></li>)}</ul></section></div>}
 <p className="fat-muted fat-footnote">Сайт не отправляет ответы на WB. Если вопрос о составе, сроке годности, калорийности или весе, ответ собирается из характеристик карточки — проверьте его, скопируйте в кабинет WB; после следующей загрузки вопрос уйдёт из списка. Правило S15 ставит задачу менеджеру маркетплейсов, если вопрос ждёт дольше суток. Обновлено: {timestamp(d.updated_at)}.</p>
 </>;}
