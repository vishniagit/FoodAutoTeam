'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,ExpandableList} from '../../ui';
import {money,number} from '../../lib/format';
import {Delta,change,PROVIDER_COLORS} from '../sales/Sales';
import {HelpHeading} from '../../ui/ContextHelp';
type Provider={provider:string;name:string;complete:boolean;usual_complete:boolean;revenue:string;units:number;usual_revenue:string;usual_units:number};
type Brief={day:string|null;providers:Provider[];attention:{key:string;title:string;note:string;href:string;tone:string}[]};
const weekday=(value:string)=>new Date(value+'T00:00:00').toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long'});
export function MorningBrief(){const query=useQuery({queryKey:['brief'],queryFn:()=>api<Brief>('/v2/me/brief')});
 const data=query.data;if(!data||(!data.day&&!data.attention.length))return null;
 const revenue=data.providers.reduce((s,p)=>s+Number(p.revenue),0),usual=data.providers.reduce((s,p)=>s+Number(p.usual_revenue),0);
 const units=data.providers.reduce((s,p)=>s+p.units,0);
 const partial=data.providers.some(p=>!p.complete);
 const comparable=data.providers.length>0&&data.providers.every(p=>p.complete&&p.usual_complete);
 return <section className="fat-panel fat-brief" data-help-anchor>
  {data.day&&<div className="fat-brief-day"><div><span className="fat-muted">Вчера, {weekday(data.day)}</span><strong>{money(revenue)} · {number(units)} шт.</strong><small>{comparable?<><Delta value={change(revenue,usual)}/> к обычному дню недели ({money(usual)})</>:<>Сравнение появится после загрузки данных за день и прошлые недели.</>}</small>{partial&&<Badge tone="warning">Данные за день неполные</Badge>}</div>
   <ul>{data.providers.map(p=><li key={p.provider}><i style={{background:PROVIDER_COLORS[p.provider]}}/>{p.name}<strong>{money(p.revenue)}</strong><small>{number(p.units)} шт. · {p.complete&&p.usual_complete?<Delta value={change(p.units,p.usual_units)}/>:<span>сравнение пока недоступно</span>}</small></li>)}</ul>
   <Link className="fat-button fat-button-secondary" href="/sales">Продажи →</Link></div>}
  {data.attention.length>0&&<><HelpHeading as="h2" help={{id:'workspace-brief.925c5165'}}>Требует внимания</HelpHeading><ExpandableList className="fat-attention" limit={3}>{data.attention.map(a=><li key={a.key} className={'fat-tone-'+a.tone}><Link className="fat-card-link" href={a.href}><strong>{a.title}</strong><small>{a.note}</small></Link></li>)}</ExpandableList></>}
 </section>;}
