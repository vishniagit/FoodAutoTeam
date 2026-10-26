'use client';
import {useSearchParams} from 'next/navigation';
import {useState} from 'react';
import Link from 'next/link';
import {MessageCircle,FileCheck,Clock3} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Image from 'next/image';
import {useQuery} from '@tanstack/react-query';
import {marketplaceProvider} from '../../lib/marketplaceContext';
import {usePeriod} from '../../ui/PeriodPicker';
import {api} from '../../lib/api';
import {useFormGuard} from '../../ui/FormGuard';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Badge,Button,ErrorState,EmptyState,Skeleton} from '../../ui';
import {SourceNotices,type MarketplaceSource} from './SourceNotices';
import {HelpHeading} from '../../ui/ContextHelp';
import {responseHelpContext} from '../../lib/contextHelp';
type Question={id:string;channel:string;cabinet_url:string;text:string;created_at:string;day:string;hours:number|null;status:string;answer:string|null;nm_id:string;sku_id:string|null;name:string;code:string;photo_url:string|null;url:string;
 topics?:{code:string;title:string}[];suggestion?:string|null;missing?:string[]};
type History={days:number;questions:number;answered:number;median_hours:number|null;late:number;topics:{code:string;title:string;count:number}[];products:{sku_id:string|null;name:string;count:number}[]};
type Data={sources?:MarketplaceSource[];history:History;waiting:Question[];answered:Question[];enabled:boolean;updated_at:string|null;limitation:string;summary:{waiting:number;over_day:number;drafted:number;topics:{code:string;title:string;count:number}[]}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
export function age(hours:number|null){if(hours===null)return '';if(hours<1)return 'меньше часа';if(hours<48)return hours+' ч';const days=Math.floor(hours/24);return days+' '+(days%10===1&&days%100!==11?'день':[2,3,4].includes(days%10)&&![12,13,14].includes(days%100)?'дня':'дней');}
function Answer({q,text,setText}:{q:Question;text:string;setText:(text:string)=>void}){const [copied,setCopied]=useState(false);
 async function copy(){try{await navigator.clipboard.writeText(text);setCopied(true);setTimeout(()=>setCopied(false),2000);}catch{setCopied(false);}}
 return <div className="fat-answer"><label><span>Ответ{q.suggestion?<small> · из характеристик карточки {q.channel} — проверьте перед отправкой</small>:<small> · в карточке нет данных для ответа</small>}</span><textarea rows={4} value={text} onChange={e=>setText(e.target.value)}/></label>
  {q.missing&&q.missing.length>0&&<small className="fat-muted">В карточке {q.channel} не заполнено: {q.missing.join(', ').toLowerCase()} — <Link className="fat-link" href={q.sku_id?'/products/'+q.sku_id+'/content':'/products/content'}>контент карточки</Link>.</small>}
  <div className="fat-row"><Button variant="secondary" onClick={()=>void copy()} disabled={text.trim().length<15}>{copied?'Скопировано':'Скопировать'}</Button><a className="fat-button fat-button-secondary" href={q.cabinet_url} target="_blank" rel="noreferrer">Ответить в кабинете {q.channel}</a></div></div>;}
function Card({q,text,setText}:{q:Question;text:string;setText:(text:string)=>void}){const late=(q.hours??0)>=24;return <li className={'fat-review'+(late&&q.status==='waiting'?' fat-review-bad':'')}>
 <div className="fat-review-head"><Badge tone={q.channel==='Ozon'?'ozon':'wb'}>{q.channel}</Badge>{q.topics?.map(t=><Badge key={t.code}>{t.title}</Badge>)}<small>{q.status==='waiting'?(late?<span className="fat-negative">ждёт {age(q.hours)}</span>:'ждёт '+age(q.hours)):short(q.day)}</small></div>
 <div className="fat-review-product">{q.photo_url&&<Image src={q.photo_url} alt="" width={28} height={28} unoptimized/>}{q.sku_id?<Link className="fat-link" href={'/products/'+q.sku_id+'/content'}>{q.name}</Link>:<span>{q.name}</span>}<a href={q.url} target="_blank" rel="noreferrer" className="fat-link fat-muted">{q.channel} {q.nm_id} ↗</a></div>
 <p>{q.text}</p>{q.answer&&<blockquote><small>Ответ продавца</small>{q.answer}</blockquote>}
 {q.status==='waiting'&&<details className="fat-review-reply"><summary>Подготовить ответ</summary><Answer q={q} text={text} setText={setText}/></details>}</li>;}
export function Questions(){const params=useSearchParams(),provider=marketplaceProvider(params),period=usePeriod();const [view,setView]=useState<'waiting'|'answered'>('waiting');const [drafts,setDrafts]=useState<Record<string,string>>({});useFormGuard(drafts,false);
 const query=useQuery({queryKey:['sales-questions',provider,period],queryFn:()=>api<Data>('/v2/sales/reviews/questions?provider='+provider+period)});
 const header=<EntityHeader title="Вопросы покупателей" description="Что спрашивают о товарах до покупки и на что ещё нет ответа"/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary,h=d.history;const rows=view==='waiting'?d.waiting:d.answered;
 return <div className={styles.workspace}>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 <SourceNotices sources={d.sources}/>
 <MetricTiles items={[{label:'Ждут ответа',help:{id:'sales-questions.30671367',context:{value:s.waiting,unit:'number'}} as const,value:number(s.waiting),icon:MessageCircle,tone:s.over_day?'rose':'violet',featured:!s.over_day,note:`Больше суток — ${s.over_day}`},{label:'Ответ готов из карточки',help:{id:'sales-questions.84b447e7',context:{value:s.drafted,unit:'number'}} as const,value:number(s.drafted),icon:FileCheck,tone:'blue',note:s.topics.map(t=>t.title.toLowerCase()+' — '+t.count).join(', ')||'состав, срок, КБЖУ, вес'},{label:`Время ответа за ${h.days} дней`,value:h.median_hours===null?'—':age(h.median_hours),icon:Clock3,tone:h.median_hours!==null&&h.median_hours>=24?'amber':'mint',note:`Медиана · позже суток — ${h.late} из ${h.answered}`}]} help={{id:'sales-questions.block',context:responseHelpContext(d)}}/>
 <div className="fat-segmented fat-view-switch" role="group" aria-label="Показать"><button className="fat-control" aria-pressed={view==='waiting'} onClick={()=>setView('waiting')}>Ждут ответа · {d.waiting.length}</button><button className="fat-control" aria-pressed={view==='answered'} onClick={()=>setView('answered')}>Обработанные</button></div>
 {rows.length?<ul className="fat-reviews">{rows.map(q=><Card key={q.id} q={q} text={drafts[q.id]??q.suggestion??'Здравствуйте! '} setText={text=>setDrafts(current=>({...current,[q.id]:text}))}/>)}</ul>:<EmptyState title={view==='waiting'?'Нет вопросов, ожидающих ответа':'Обработанных вопросов нет'} description="Здесь показываются вопросы с подключённых площадок."/>}
 {h.questions>0&&<div className="fat-grid"><section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-questions.75f20fc6'}}>О чём спрашивали за {h.days} дней</HelpHeading><ul className="fat-list">{h.topics.map(t=><li key={t.code}><span>{t.title}</span> <strong>{t.count}</strong></li>)}</ul><p className="fat-muted">Частые вопросы — повод дописать ответ в описание карточки.</p></section>
  <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'sales-questions.16d7eb35'}}>Больше всего вопросов</HelpHeading><ul className="fat-list">{h.products.map(p=><li key={p.name}>{p.sku_id?<Link className="fat-link" href={'/products/'+p.sku_id+'/content'}>{p.name}</Link>:<span>{p.name}</span>}<small>{p.count} вопр.</small></li>)}</ul></section></div>}
 <p className="fat-muted fat-footnote">Ответ о составе, сроке годности, калорийности или весе собирается из характеристик карточки соответствующей площадки. Проверьте текст и скопируйте его в кабинет площадки; после следующей загрузки статус обновится. Обработанный статус Ozon не подтверждает отправку ответа продавцом. Правило S15 ставит задачу менеджеру маркетплейсов, если вопрос ждёт дольше суток. Обновлено: {timestamp(d.updated_at)}.</p>
 </div>;}
