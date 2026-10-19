'use client';
import {useState} from 'react';
import Link from 'next/link';
import styles from '../../ui/OverviewTiles.module.css';
import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {GuardedForm} from '../../ui/FormGuard';
import {EntityHeader,Badge,Button,ErrorState,Skeleton} from '../../ui';
import {useSession} from '../workspace/AppShell';
type Template={code:string;title:string;text:string;active:boolean;version:number};
const WHEN:Record<string,string>={safety:'Отзыв со словами об отравлении, плесени, просрочке и т. п. Всегда первым.',damaged:'Упаковка лопнула, помята, вскрыта, брак при доставке.',wrong_item:'Оценка 1–4: прислали не тот вкус, не всё из набора, меньше банок.',expiry:'Оценка 1–4: короткий или истёкший срок годности, испорченный товар.',question:'В отзыве есть вопрос.',taste:'Оценка 1–4 и замечание о вкусе или консистенции.',portion:'Замечание о весе, объёме, размере упаковки.',negative:'Оценка 1–2 без подходящей темы.',neutral:'Оценка 3 без подходящей темы.',positive:'Оценка 4–5 с текстом.',positive_short:'Оценка 4–5 без текста.'};
function Editor({t}:{t:Template}){const user=useSession(),client=useQueryClient();const [title,setTitle]=useState(t.title),[text,setText]=useState(t.text),[active,setActive]=useState(t.active);
 const [basis,setBasis]=useState(t);const canWrite=user.permissions.includes('reviews.write');const dirty=title!==basis.title||text!==basis.text||active!==basis.active;
 const save=useMutation({mutationFn:()=>api<Template>('/v2/sales/review-templates/'+t.code,'PUT',{version:basis.version,title,text,active}),onSuccess:row=>{setBasis(row);void client.invalidateQueries({queryKey:['review-templates']});void client.invalidateQueries({queryKey:['sales-reviews']});}});
 const variants=text.split(/\n-{3,}\n/).filter(v=>v.trim()).length;
 return <section className="fat-panel"><div className="fat-panel-head"><h2>{t.title}</h2><div className="fat-row">{!t.active&&<Badge tone="neutral">выключен</Badge>}{t.version===0&&<Badge tone="neutral">по умолчанию</Badge>}<Badge>{variants} {variants===1?'вариант':variants<5?'варианта':'вариантов'}</Badge></div></div>
  <p className="fat-muted">{WHEN[t.code]??''}</p>
  <GuardedForm className="fat-template-form" draft={{title,text,active}} clean={!dirty} busy={save.isPending} error={save.error} reviewHref="/sales/reviews/templates" onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}><label>Название<input value={title} onChange={e=>setTitle(e.target.value)} readOnly={!canWrite}/></label>
  <label>Текст<textarea rows={Math.min(18,Math.max(5,text.split('\n').reduce((s,l)=>s+Math.ceil((l.length+1)/110),0)+1))} value={text} onChange={e=>setText(e.target.value)} readOnly={!canWrite}/></label>
  {canWrite&&<div className="fat-row"><label className="fat-check"><input type="checkbox" checked={active} onChange={e=>setActive(e.target.checked)}/>Предлагать этот шаблон</label><Button type="submit" disabled={!dirty||save.isPending||text.trim().length<10||title.trim().length<3}>Сохранить</Button></div>}
  {save.error&&<ErrorState error={save.error}/>}</GuardedForm></section>;}
export function ReviewTemplates(){const query=useQuery({queryKey:['review-templates'],queryFn:()=>api<{items:Template[]}>('/v2/sales/review-templates')});
 const header=<><Link className="fat-button fat-button-secondary" href="/sales/reviews">← Отзывы</Link><EntityHeader title="Шаблоны ответов на отзывы" description="Сайт сам подбирает шаблон по оценке и теме отзыва; менеджер правит текст перед отправкой"/></>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 return <div className={styles.workspace}>{header}
 {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
 <p className="fat-notice">Несколько вариантов одного шаблона разделяйте строкой <code>---</code>: соседние отзывы получат разные варианты, чтобы ответы не повторялись слово в слово. <code>{'{товар}'}</code> заменяется коротким названием товара. Имя покупателя сайт не хранит — при желании добавьте его вручную в кабинете.</p>
 <div className={styles.templateList}>{query.data.items.map(t=><details className={styles.disclosure} key={t.code}><summary>{t.title} <Badge tone={t.active?'success':'neutral'}>{t.active?'Активен':'Выключен'}</Badge></summary><Editor t={t}/></details>)}</div>
 </div>;}
