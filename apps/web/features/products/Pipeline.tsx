'use client';
import {useRequestIdentity} from '../../lib/useRequestIdentity';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {ProductGuide} from './ProductGuide';
import {scopedHref} from '../../lib/productContext';
import {useSession} from '../workspace/AppShell';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,EntityHeader,ErrorState,EmptyState,Skeleton} from '../../ui';
import styles from './Pipeline.module.css';
import {CircleCheck,Circle} from 'lucide-react';
type Fact={label:string;value:string};
type Check={label:string;done:boolean;value:string;href:string};
type Item={kind:'idea'|'request'|'draft'|'launch';id:string;title:string;stage:string;next:string;version:number;facts?:Fact[];concept?:string;price?:string;cost?:string;margin_ok?:boolean;
 status?:string;idea_title?:string;code?:string;checks?:Check[];done?:number;total?:number;approval?:string|null;
 tone?:string;days?:number|null;stale?:boolean;first_sale?:string|null};
type Data={stages:{key:string;label:string;count:number}[];items:Item[];rejected:number;launched:number;stuck?:number;selling?:Record<Launch,number>;stale_days?:Record<string,number>;can:{ideas:boolean;decide:boolean;launch:boolean}};
const ONE:Record<string,string>={idea:'Идея',committee:'На комитете',approved:'Утверждена',request:'Заявка на запуск',draft:'Готовим к запуску',selling:'Старт продаж'};
export type Launch='unknown'|'going'|'one_channel'|'falling'|'waiting'|'stalled';
/** A product at the start of sales, in a word. */
export const LAUNCH:Record<Launch,string>={unknown:'Нужна проверка данных',going:'Продажи идут',one_channel:'Одна площадка',falling:'Продажи падают',waiting:'Ждёт первой продажи',stalled:'Продажи остановились'};
const dayWord=(n:number)=>{const t=n%10,h=n%100;return t===1&&h!==11?'день':t>=2&&t<=4&&(h<12||h>14)?'дня':'дней';};
/** The start of sales and stuck stages in one line; empty when there is nothing to say. */
export function funnelNote(d:Pick<Data,'selling'|'stuck'>){const s=d.selling;const parts:string[]=[];
 if(s){const bad=(['unknown','stalled','waiting','falling','one_channel'] as Launch[]).filter(k=>s[k]).map(k=>`${LAUNCH[k].toLowerCase()} — ${s[k]}`);const all=Object.values(s).reduce((a,b)=>a+b,0);
  if(all)parts.push(`Старт продаж: ${all}${bad.length?' ('+bad.join(', ')+')':''}`);}
 if(d.stuck)parts.push(`застряли на стадии — ${d.stuck}`);
 return parts.join(' · ');}
export type Ask={title:string;label:string;submit:string;value?:string;run:(reason:string)=>Promise<unknown>};
/** New products from idea to launch: each at its stage, with the next step. */
export function Pipeline(){const user=useSession();const client=useQueryClient();const [stage,setStage]=useState('');const [ask,setAsk]=useState<Ask|null>(null);const [idea,setIdea]=useState(false);const [launch,setLaunch]=useState<Item|null>(null);
 const actionIdentity=useRequestIdentity();
 const query=useQuery({queryKey:['pipeline'],queryFn:()=>api<Data>('/v2/products/pipeline')});
 const refresh=()=>{void client.invalidateQueries({queryKey:['pipeline']});void client.invalidateQueries({queryKey:['products']});};
 const act=useMutation({mutationFn:(run:()=>Promise<unknown>)=>run(),onSettled:refresh});
 const header=<EntityHeader title="Новые продукты" description="От идеи до первых продаж: стадия и следующий шаг каждой новинки" action={query.data?.can.ideas?<Button onClick={()=>setIdea(true)}>Новая идея</Button>:undefined} menu={<><Link className="fat-button fat-button-ghost" href="/products/ideas">Реестр идей с оценками</Link><Link className="fat-button fat-button-ghost" href="/products/samples">Образцы от поставщиков</Link></>}/>;
 if(query.isPending)return <>{header}<ProductGuide section="new"/><Skeleton/></>;
 if(!query.data)return <>{header}<ProductGuide section="new"/><ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,can=d.can,shown=d.items.filter(i=>!stage||i.stage===stage);
 const checkHref=(item:Item,href:string)=>{const path=href.split('?')[0];if(item.kind!=='draft'&&item.kind!=='launch')return href;if(path==='/products/fill')return '/products/'+item.id+'/data';if(path==='/products/costs')return '/products/'+item.id+'/economics';return scopedHref(path,item.id);};
 const ideaAction=(i:Item,action:string,reason='')=>api('/ideas/'+i.id,'PATCH',{version:i.version,action,reason});
 const requestAction=(i:Item,action:string,reason:string)=>{const {request_id:requestId,...payload}=actionIdentity({request_id:i.id,version:i.version,action,reason});return api('/sku-launch/requests/'+requestId+'/actions','POST',payload)};
 const buttons=(i:Item)=>{
  if(i.kind==='idea'&&i.stage==='idea'&&can.ideas)return <Button variant="secondary" disabled={act.isPending} onClick={()=>act.mutate(()=>ideaAction(i,'submit'))}>На комитет</Button>;
  if(i.kind==='idea'&&i.stage==='committee'&&can.decide)return <><Button variant="secondary" onClick={()=>setAsk({title:'Утвердить идею',label:'Комментарий',submit:'Утвердить',value:'Берём в работу',run:r=>ideaAction(i,'approve',r)})}>Утвердить</Button>
   <Button variant="secondary" onClick={()=>setAsk({title:'Отклонить идею',label:'Почему отклоняем',submit:'Отклонить',run:r=>ideaAction(i,'reject',r)})}>Отклонить</Button></>;
  if(i.kind==='idea'&&i.stage==='approved'&&can.launch)return <Button variant="secondary" onClick={()=>setLaunch(i)}>Заявка на запуск</Button>;
  if(i.kind==='request'&&i.status==='pending'&&can.launch)return <><Button variant="secondary" onClick={()=>setAsk({title:'Одобрить заявку на запуск',label:'Что проверено',submit:'Одобрить',value:'Данные заявки проверены',run:r=>requestAction(i,'approve',r)})}>Одобрить</Button>
   <Button variant="secondary" onClick={()=>setAsk({title:'Отклонить заявку',label:'Почему отклоняем',submit:'Отклонить',run:r=>requestAction(i,'reject',r)})}>Отклонить</Button></>;
  if(i.kind==='request'&&i.status==='approved'&&can.launch)return <Button variant="secondary" onClick={()=>setAsk({title:'Создать черновик товара',label:'Комментарий',submit:'Создать черновик',value:'Заводим черновик для подготовки к запуску',run:r=>requestAction(i,'create_draft',r)})}>Создать черновик товара</Button>;
  if(i.kind==='draft'&&i.done===i.total&&!i.approval)return <Link className="fat-button fat-button-secondary" href="/tasks/approvals">Согласования</Link>;
  return null;};
 const open=(i:Item)=>i.kind==='launch'?'/products/'+i.id+'/sales':i.kind==='draft'?'/products/'+i.id:'';
 const summary=[funnelNote(d),'запущено из идей: '+d.launched,'отклонено идей: '+d.rejected].filter(Boolean).join(' · ');
 return <>{header}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}<ProductGuide section="new"/>
  <div className="fat-chips" role="group" aria-label="Стадии" data-help-anchor><button className="fat-control" aria-pressed={!stage} onClick={()=>setStage('')}>Все · {d.items.length}</button>{d.stages.filter(s=>s.count||stage===s.key).map(s=><button className="fat-control" key={s.key} aria-pressed={stage===s.key} onClick={()=>setStage(s.key)}>{s.label} · {s.count}</button>)}<ContextHelp help={{id:'pipeline.stage'}}/></div>
  <p className={styles.summary}>{summary.charAt(0).toUpperCase()+summary.slice(1)}</p>
  {act.error&&<ErrorState error={act.error}/>}
  {shown.length?<ul className={styles.list}>{shown.map(i=><li key={i.kind+i.id} className={styles.item} data-ui="record-card">
   <div className={styles.body}>
    <div className={styles.head}>{open(i)?<Link className={styles.title} href={open(i)}>{i.title}</Link>:<strong>{i.title}</strong>}<span className={styles.state} data-tone={i.kind==='launch'?i.tone??'neutral':i.stage==='draft'?'success':i.stage==='committee'||i.stage==='request'?'warning':'neutral'}>{i.kind==='launch'&&i.status?LAUNCH[i.status as Launch]:ONE[i.stage]}</span>{i.stale&&<span className={styles.state} data-tone="warning">{`${i.days} ${dayWord(i.days??0)} на стадии`}</span>}</div>
    {i.concept&&<p className={styles.concept}>{i.concept}</p>}
    {i.facts&&<small className={styles.meta}>{i.facts.map(f=><span key={f.label}>{f.label}: {f.value}</span>)}{i.idea_title&&i.idea_title!==i.title&&<span>идея «{i.idea_title}»</span>}</small>}
    {i.checks&&<><small className={styles.meta}><span>Готово {i.done} из {i.total}</span>{i.approval&&<span>согласование: {i.approval==='pending'?'идёт':i.approval==='approved'?'утверждено':'отклонено'}</span>}</small>
     <ul className={styles.checks}>{i.checks.map(c=><li key={c.label} data-done={c.done}><span aria-hidden="true">{c.done?<CircleCheck size={15} strokeWidth={1.8}/>:<Circle size={15} strokeWidth={1.8}/>}</span>{c.href==='/products/costs'&&!user.permissions.includes('finance.read')?<span title="Заполняет финансист или руководитель">{c.label} · финансисту</span>:<Link className="fat-link" href={checkHref(i,c.href)}>{c.label}</Link>}<small>{c.value}</small></li>)}</ul></>}
    <p className={styles.next}><strong>Дальше</strong><span>{i.next}</span><ContextHelp help={{id:i.kind==='launch'?'pipeline.launch-state':i.stale?'pipeline.stale':'pipeline.facts',context:{value:i.days,unit:'number',source:'Стадия: '+i.stage,warnings:d.stale_days?.[i.stage]!=null?['Порог стадии: '+d.stale_days[i.stage]+' дней.']:[]}}}/></p>
   </div>
   <div className={styles.actions}>{buttons(i)}</div>
  </li>)}</ul>:<EmptyState title={stage?'На этой стадии новинок нет':'Новинок пока нет'} description="Новинка начинается с идеи: название, концепция, ожидаемая цена и себестоимость."/>}
  <Dialog open={!!ask} onOpenChange={open=>{if(!open)setAsk(null);}} title={ask?.title??''}>{ask&&<ReasonForm ask={ask} done={()=>{setAsk(null);refresh();}}/>}</Dialog>
  <Dialog open={idea} onOpenChange={setIdea} title="Новая идея">{idea&&<IdeaForm done={()=>{setIdea(false);refresh();}}/>}</Dialog>
  <Dialog open={!!launch} onOpenChange={open=>{if(!open)setLaunch(null);}} title="Заявка на запуск">{launch&&<LaunchForm idea={launch} done={()=>{setLaunch(null);refresh();}}/>}</Dialog>
 </>;}
export function ReasonForm({ask,done}:{ask:Ask;done:()=>void}){const [reason,setReason]=useState(ask.value??'');const save=useMutation({mutationFn:()=>ask.run(reason.trim()),onSuccess:done});
 return <GuardedForm draft={reason} busy={save.isPending} error={save.error} reviewHref={"/products/new"} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><label>{ask.label}<textarea rows={3} value={reason} maxLength={2000} onChange={e=>setReason(e.target.value)}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||reason.trim().length<3}>{ask.submit}</Button></GuardedForm>;}
export function IdeaForm({done}:{done:()=>void}){const identity=useRequestIdentity();const [v,setV]=useState({title:'',concept:'',price:'',cost:''});const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const money=(x:string)=>x.replace(/\s/g,'').replace(',','.');
 const save=useMutation({mutationFn:()=>api('/ideas','POST',identity({title:v.title.trim(),concept:v.concept.trim(),price:money(v.price),cost:money(v.cost)},'request_id')),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/products/ideas"} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <label>Название<input value={v.title} onChange={set('title')} required minLength={3} maxLength={200} placeholder="Например: пастила яблочная без сахара"/></label>
  <label>Концепция<textarea rows={3} value={v.concept} onChange={set('concept')} required minLength={3} maxLength={4000} placeholder="Для кого, чем отличается, формат и упаковка"/></label>
  <HelpField help={{id:'pipeline.idea-margin'}}>Ожидаемая цена продажи, ₽<input inputMode="decimal" value={v.price} onChange={set('price')} required/></HelpField>
  <HelpField help={{id:'pipeline.idea-margin'}}>Ожидаемая себестоимость, ₽<input inputMode="decimal" value={v.cost} onChange={set('cost')} required/></HelpField>
  <p className="fat-muted">Предварительная маржа считается с комиссией 30 %. Ориентир 20 % служит предупреждением; решение принимает комитет. Остальные расходы проверяйте в экономике исследования.</p>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Создать идею</Button></GuardedForm>;}
const CHANNELS=['WB','Ozon','Яндекс Маркет'];
export function LaunchForm({idea,done}:{idea:Pick<Item,'id'|'title'|'version'|'price'|'cost'>;done:()=>void}){
 const identity=useRequestIdentity();
 const [v,setV]=useState({code:'',name:idea.title,category:'',brand:'',price:idea.price??'',cost:idea.cost??'',channels:['WB','Ozon'],note:`Идея «${idea.title}» утверждена комитетом`,price_ref:'Расчёт комитета идей',cost_ref:'Расчёт комитета идей'});
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const save=useMutation({mutationFn:()=>api('/sku-launch/requests','POST',identity({idea_id:idea.id,idea_version:idea.version,source_note:v.note.trim(),price_source_ref:v.price_ref.trim(),cost_source_ref:v.cost_ref.trim(),
  product:{code:v.code.trim().toUpperCase(),name:v.name.trim(),category:v.category.trim(),brand:v.brand.trim(),price:v.price.replace(',','.'),cost:v.cost.replace(',','.'),channels:v.channels,stock:0}})),onSuccess:done});
 return <GuardedForm draft={v} busy={save.isPending} error={save.error} reviewHref={"/products/new"} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  <p className="fat-muted">Заявка резервирует внутренний код товара. После одобрения из неё создаётся черновик товара; в работу его переводят через согласование.</p>
  <label>Внутренний код (артикул)<input value={v.code} onChange={set('code')} required minLength={2} maxLength={64} pattern="[\w.\-]+" placeholder="Например: 1201010301"/></label>
  <label>Название товара<input value={v.name} onChange={set('name')} required minLength={3} maxLength={200}/></label>
  <label>Категория<input value={v.category} onChange={set('category')} required minLength={2} maxLength={100}/></label>
  <label>Бренд<input value={v.brand} onChange={set('brand')} maxLength={120}/></label>
  <label>Цена, ₽<input inputMode="decimal" value={v.price} onChange={set('price')} required/></label>
  <label>Себестоимость, ₽<input inputMode="decimal" value={v.cost} onChange={set('cost')} required/></label>
  <fieldset className={styles.channels}><legend>Площадки</legend>{CHANNELS.map(c=><label key={c}><input type="checkbox" checked={v.channels.includes(c)} onChange={e=>setV({...v,channels:e.target.checked?[...v.channels,c]:v.channels.filter(x=>x!==c)})}/>{c}</label>)}</fieldset>
  <label>Основание<textarea rows={2} value={v.note} onChange={set('note')} required minLength={3} maxLength={2000}/></label>
  <label>Откуда цена<input value={v.price_ref} onChange={set('price_ref')} required minLength={3} maxLength={500}/></label>
  <label>Откуда себестоимость<input value={v.cost_ref} onChange={set('cost_ref')} required minLength={3} maxLength={500}/></label>
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending}>Отправить заявку</Button></GuardedForm>;}

import {HelpField,ContextHelp} from '../../ui/ContextHelp';
