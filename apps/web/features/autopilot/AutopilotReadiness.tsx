'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {useSession} from '../workspace/AppShell';
import {Badge,Button,EmptyState,ErrorState,Skeleton} from '../../ui';
import {DataTable} from '../../ui/DataTable';
import {type Product,type PageInfo,explain,providerName} from './model';
import styles from '../discovery/Research.module.css';
import own from './Autopilot.module.css';
import {ContextHelp,HelpHeading} from '../../ui/ContextHelp';

function ReasonList({values}:{values:string[]}){
 return <div className={own.reason}>{values.length?explain(values[0]):'Данные готовы'}{values.length>1&&<details><summary aria-label={'Остальные причины: '+(values.length-1)}>+{values.length-1}</summary><ul>{values.slice(1).map(reason=><li key={reason}>{explain(reason)}</li>)}</ul></details>}</div>;
}
export function AutopilotReadiness({onEconomics}:{onEconomics:(product:Product)=>void}){
 const [offset,setOffset]=useState(0),[rowOffset,setRowOffset]=useState(0),user=useSession();
 const query=useQuery({queryKey:['autopilot','readiness',offset],queryFn:()=>api<{items:Product[];pagination:PageInfo}>('/v2/autopilot/readiness?'+new URLSearchParams({offset:String(offset),limit:'20'}))});
 const items=query.data?.items??[],page=query.data?.pagination,start=rowOffset<0?Math.max(0,Math.ceil(items.length/20)-1)*20:rowOffset;
 const previous=()=>{if(start>0)setRowOffset(start-20);else{setOffset(Math.max(0,offset-(page?.limit??20)));setRowOffset(-1)}};
 const next=()=>{if(start+20<items.length)setRowOffset(start+20);else{setOffset(offset+(page?.limit??20));setRowOffset(0)}};
 return <section id="autopilot-assortment" className={styles.panel+' '+own.readiness}><HelpHeading as="h2" help={{id:'autopilot-autopilot-readiness.b8800735'}}>Весь ассортимент</HelpHeading><p className={styles.muted}>Готовность действующих товаров. Упаковка переводится во внутренние единицы; отсутствие данных сохраняет причину блокировки.</p>
 {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:!query.data?.items.length?<EmptyState title="Ассортимент пока пуст" description="Подключите кабинет и загрузите товары." href="/settings/integrations" label="Открыть подключения"/>:<DataTable data={items.slice(start,start+20)} label="Готовность ассортимента" stickyColumn="name" mobileCards columns={[
  {id:'name',header:'Товар',meta:{help:{id:'autopilot-autopilot-readiness.638867d5'} as const},enableSorting:false,cell:({row:{original:p}})=><><Link className="fat-link" href={'/products/'+encodeURIComponent(p.sku_id)}>{p.name}</Link><small className={own.code}>{p.code}</small><details className={own.mobileDetails}><summary>Подробности</summary><dl><dt>Остаток<ContextHelp help={{id:'autopilot-autopilot-readiness.c13a87fc'}}/></dt><dd>{p.stock??'Неизвестен'}</dd><dt>Цены<ContextHelp help={{id:'autopilot-autopilot-readiness.73613bbd'}}/></dt><dd>{p.price_reasons.length?p.price_reasons.map(explain).join('; '):'Данные готовы'}</dd><dt>Пополнение<ContextHelp help={{id:'autopilot-autopilot-readiness.f6aedd80'}}/></dt><dd>{p.supply_reasons.length?p.supply_reasons.map(explain).join('; '):'Данные готовы'}</dd></dl></details></>},
  {id:'provider',header:'Площадка',meta:{help:{id:'autopilot-autopilot-readiness.bf4f87eb'} as const},cell:({row:{original:p}})=><Badge tone={p.provider}>{providerName(p.provider)}</Badge>},
  {id:'stock',header:'Остаток',meta:{help:{id:'autopilot-autopilot-readiness.c13a87fc'} as const},cell:({row:{original:p}})=>p.stock??'Остаток неизвестен'},
  {id:'price',header:'Цены',meta:{help:{id:'autopilot-autopilot-readiness.73613bbd'} as const},enableSorting:false,cell:({row:{original:p}})=><><div className={own.desktop}><ReasonList values={p.price_reasons}/></div><p className={own.mobileCause}>{p.price_reasons[0]||p.supply_reasons[0]?explain(p.price_reasons[0]??p.supply_reasons[0]):'Данные готовы'}</p></>},
  {id:'supply',header:'Пополнение',meta:{help:{id:'autopilot-autopilot-readiness.f6aedd80'} as const},enableSorting:false,cell:({row:{original:p}})=><ReasonList values={p.supply_reasons}/>},
  {id:'economics',header:'Экономика',meta:{help:{id:'autopilot-autopilot-readiness.22159730'} as const},enableSorting:false,cell:({row:{original:p}})=>p.provider&&user.permissions.includes('finance.write')?<Button variant="secondary" onClick={()=>onEconomics(p)}>{p.economics?'Обновить экономику':'Подтвердить экономику'}</Button>:<span className={styles.muted}>{p.economics?'Подтверждена':'Не подтверждена'}</span>},
 ]}/>}
 {page&&items.length>0&&<nav className={styles.actions} aria-label="Страницы ассортимента"><Button variant="secondary" disabled={!offset&&!start} onClick={previous}>Назад</Button><span>Показано {Math.min(20,items.length-start)} позиций · товаров {page.total}</span><Button variant="secondary" disabled={start+20>=items.length&&!page.has_more} onClick={next}>Далее</Button></nav>}
 </section>;
}
