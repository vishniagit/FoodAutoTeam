'use client';
import {useState} from 'react';
import Link from 'next/link';
import {MessageSquare,Star,TriangleAlert} from 'lucide-react';
import {MetricTiles} from '../../ui/OverviewTiles';
import styles from '../../ui/OverviewTiles.module.css';
import Image from 'next/image';
import {usePathname} from 'next/navigation';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {number,timestamp} from '../../lib/format';
import {EntityHeader,Tabs,Badge,Button,ErrorState,EmptyState,Skeleton,Stars} from '../../ui';
import {routes,allowed} from '../../lib/nav';
import {useSession} from '../workspace/AppShell';
type Review={id:string;channel:string;rating:number;text:string;status:string;safety_flag:boolean;day:string;answer:string|null;sku_id:string|null;name:string;code:string;photo_url:string|null;version?:number;draft?:string|null;suggestion?:{template:string;title:string;text:string}|null};
type Overview={sources:{provider:string;name:string;enabled:boolean;updated_at:string|null;limitation:string|null}[];open:Review[];answered:Review[];products:{id:string;name:string;code:string;photo_url:string|null;reviews:number;average:string;negative:number}[];summary:{open:number;negative_open:number;safety_open:number;average_30:string|null;count_30:number}};
const short=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short'});
function Answer({r}:{r:Review}){const user=useSession(),client=useQueryClient();const [text,setText]=useState(r.draft??r.suggestion?.text??''),[copied,setCopied]=useState(false);
 const canWrite=user.permissions.includes('reviews.write');const refresh=()=>void client.invalidateQueries({queryKey:['sales-reviews']});
 const save=useMutation({mutationFn:()=>api('/reviews/'+r.id+'/draft','PUT',{version:r.version,draft:text}),onSuccess:refresh,onError:refresh});
 const done=useMutation({mutationFn:()=>api('/v2/sales/reviews/'+r.id+'/answered','POST',{version:r.version,text}),onSuccess:refresh,onError:refresh});
 async function copy(){try{await navigator.clipboard.writeText(text);setCopied(true);setTimeout(()=>setCopied(false),2000);}catch{setCopied(false);}}
 return <div className="fat-answer"><label><span>Ответ{r.suggestion&&<small> · шаблон «{r.suggestion.title}»{r.draft?' · сохранён черновик':''}</small>}</span><textarea rows={4} value={text} onChange={e=>setText(e.target.value)} readOnly={!canWrite}/></label>
  <div className="fat-row"><Button variant="secondary" onClick={()=>void copy()} disabled={!text.trim()}>{copied?'Скопировано':'Скопировать'}</Button>{canWrite&&<><Button variant="secondary" disabled={save.isPending||text.trim().length<3||text===(r.draft??'')} onClick={()=>save.mutate()}>Сохранить черновик</Button><Button disabled={done.isPending} onClick={()=>done.mutate()}>Ответ отправлен</Button></>}</div>
  {r.safety_flag&&<small className="fat-muted">Отзыв о безопасности: перед ответом сообщите руководителю и отделу качества.</small>}
  {(save.error||done.error)&&<ErrorState error={(save.error??done.error) as Error}/>}</div>;}
function Card({r}:{r:Review}){return <li className={'fat-review'+(r.safety_flag?' fat-review-danger':r.rating<=3?' fat-review-bad':'')}>
 <div className="fat-review-head"><span className={'fat-stars fat-stars-'+r.rating} aria-label={r.rating+' из 5'}><Stars value={r.rating}/></span><Badge tone={r.channel==='WB'?'wb':'ozon'}>{r.channel}</Badge>{r.safety_flag&&<Badge tone="error">Безопасность продукта</Badge>}<small>{short(r.day)}</small></div>
 <div className="fat-review-product">{r.photo_url&&<Image src={r.photo_url} alt="" width={28} height={28} unoptimized/>}{r.sku_id?<Link className="fat-link" href={'/products/'+r.sku_id+'/sales'}>{r.name}</Link>:<span>{r.name}</span>}</div>
 <p>{r.text}</p>{r.answer?<blockquote><small>Ответ продавца</small>{r.answer}</blockquote>:r.status==='answered'&&r.draft?<blockquote><small>Ответ отправлен в кабинете</small>{r.draft}</blockquote>:null}
 {r.version!==undefined&&['new','draft','escalated'].includes(r.status)&&<details className="fat-review-reply"><summary>{r.draft?'Редактировать черновик ответа':'Подготовить ответ'}</summary><Answer r={r}/></details>}
</li>;}
export function Reviews(){const user=useSession(),path=usePathname();const [view,setView]=useState<'open'|'answered'|'products'>('open');
 const query=useQuery({queryKey:['sales-reviews'],queryFn:()=>api<Overview>('/v2/sales/reviews')});
 const tabs=routes.filter(i=>(i.href==='/sales'||i.href.startsWith('/sales/'))&&allowed(i,user.permissions)).map(i=>i.href==='/sales'?{...i,label:'Сводка'}:i);
 const header=<EntityHeader title="Отзывы покупателей" description="На что ответить и как оценивают товары" action={<div className="fat-row"><Link className="fat-button fat-button-secondary" href="/sales/reviews/questions">Вопросы покупателей</Link><Link className="fat-button fat-button-secondary" href="/sales/reviews/insights">Что говорят покупатели</Link><Link className="fat-button fat-button-secondary" href="/sales/reviews/templates">Шаблоны ответов</Link><a className="fat-button fat-button-secondary" href="https://seller.wildberries.ru/feedback-and-questions/feedbacks" target="_blank" rel="noreferrer">Кабинет WB</a></div>}/>;
 if(query.isPending)return <>{header}<Tabs active={path} items={tabs}/><Skeleton/></>;
 if(query.error||!query.data)return <>{header}<Tabs active={path} items={tabs}/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,s=d.summary;
 return <div className={styles.workspace}>{header}<Tabs active={path} items={tabs}/>
 {d.sources.filter(x=>x.limitation||!x.enabled).map(x=><p key={x.provider} className="fat-notice">{x.limitation??`${x.name}: загрузка отзывов выключена — включите поток «Отзывы» в подключениях.`}</p>)}
 <MetricTiles items={[{label:'Без ответа',value:number(s.open),icon:MessageSquare,tone:s.safety_open?'rose':'violet',featured:!s.safety_open,note:`${s.negative_open} негативных · ${s.safety_open} о безопасности`},{label:'Средняя оценка за 30 дней',value:s.average_30?number(s.average_30)+' ★':'—',icon:Star,tone:'amber',note:number(s.count_30)+' отзывов'},{label:'Товары с оценкой ниже 4,5',value:d.products.filter(p=>Number(p.average)<4.5).length,icon:TriangleAlert,tone:'rose',note:'За 30 дней'}]}/>
 <div className="fat-segmented fat-view-switch" role="group" aria-label="Показать"><button className="fat-control" aria-pressed={view==='open'} onClick={()=>setView('open')}>Ждут ответа · {d.open.length}</button><button className="fat-control" aria-pressed={view==='products'} onClick={()=>setView('products')}>Оценки товаров</button><button className="fat-control" aria-pressed={view==='answered'} onClick={()=>setView('answered')}>С ответом</button></div>
 {view==='products'?(d.products.length?<section className="fat-panel fat-flush"><div className="fat-table-wrap fat-borderless" style={{borderTop:0}}><table className="fat-table fat-sales"><thead><tr><th>Товар</th><th className="fat-num">Средняя оценка</th><th className="fat-num">Отзывов за 30 дней</th><th className="fat-num">Из них 1–3 ★</th></tr></thead><tbody>{d.products.map(p=><tr key={p.id}><td><div className="fat-product-cell">{p.photo_url?<Image src={p.photo_url} alt="" width={40} height={40} unoptimized/>:<span className="fat-photo-empty"/>}<div><Link className="fat-link" href={'/products/'+p.id+'/sales'}>{p.name}</Link><small>{p.code}</small></div></div></td><td className="fat-num" data-label="Средняя"><Badge tone={Number(p.average)<4?'error':Number(p.average)<4.5?'warning':'success'}>{number(p.average)} ★</Badge></td><td className="fat-num" data-label="Отзывов">{number(p.reviews)}</td><td className="fat-num" data-label="1–3 ★">{p.negative||<span className="fat-muted">0</span>}</td></tr>)}</tbody></table></div></section>:<EmptyState title="Оценок пока нет" description="За 30 дней отзывов по связанным товарам нет."/>)
 :(view==='open'?d.open:d.answered).length?<ul className="fat-reviews">{(view==='open'?d.open:d.answered).map(r=><Card key={r.id} r={r}/>)}</ul>:<EmptyState title={view==='open'?'На все отзывы есть ответ':'Отзывов с ответом нет'} description="Отзывы загружаются с площадки каждый час."/>}
 <p className="fat-muted fat-footnote">Сайт не отправляет ответы на площадку: к каждому отзыву подобран ответ по шаблону — поправьте его, скопируйте в кабинет площадки и отметьте «Ответ отправлен». Отзывы со словами об отравлении, плесени, просрочке и т. п. помечаются «Безопасность продукта» и идут первыми. Обновлено: {d.sources.filter(x=>x.enabled).map(x=>`${x.name} ${timestamp(x.updated_at)}`).join(', ')||'—'}. Тексты ответов — <Link className="fat-link" href="/sales/reviews/templates">шаблоны</Link>.</p>
 </div>;}
