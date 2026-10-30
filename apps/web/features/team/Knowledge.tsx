'use client';
import {SearchInput} from '../../ui/SearchInput';
import {GuardedDialog as Dialog,GuardedForm} from '../../ui/FormGuard';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,EntityHeader,ErrorState,EmptyState,Skeleton,DateInput} from '../../ui';
import styles from './Knowledge.module.css';
import {loadKnowledge,type KnowledgeSection as Section,type KnowledgeDocument as Doc,type KnowledgeData as Data} from '../../lib/knowledge';
import {KnowledgeHome} from './KnowledgeHome';
import {ContextHelp} from '../../ui/ContextHelp';
type Old={revision:number;title:string;owner:string;source_ref:string;effective_from:string;review_on:string;sections:Section[]};
const day=(x:string)=>new Date(x.slice(0,10)+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
const plus=(d:string,n:number)=>{const x=new Date(d+'T12:00:00');x.setDate(x.getDate()+n);return x.toISOString().slice(0,10);};
const LAT:Record<string,string>={а:'a',б:'b',в:'v',г:'g',д:'d',е:'e',ё:'e',ж:'zh',з:'z',и:'i',й:'y',к:'k',л:'l',м:'m',н:'n',о:'o',п:'p',р:'r',с:'s',т:'t',у:'u',ф:'f',х:'h',ц:'ts',ч:'ch',ш:'sh',щ:'sch',ъ:'',ы:'y',ь:'',э:'e',ю:'yu',я:'ya'};
/** Document code from its title: Latin letters, digits and dashes, starting with a letter, plus a suffix so equal titles do not collide. */
export function slug(title:string,suffix:string){const base=title.toLowerCase().split('').map(c=>LAT[c]??c).join('').replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,60);return (/^[a-z]/.test(base)?base:'doc-'+base).replace(/-+$/,'')+'-'+suffix;}
/** A key for a new section that does not repeat the keys already in the document. */
export function sectionKey(sections:{key:string}[]){let n=sections.length+1;while(sections.some(s=>s.key==='s'+n))n++;return 's'+n;}
/** Documents whose title or text contains every word of the query; with the first matching section title. */
export function find(items:Doc[],query:string){const words=query.toLowerCase().replace(/ё/g,'е').split(/\s+/).filter(Boolean);if(!words.length)return items.map(doc=>({doc,hit:''}));
 const norm=(s:string)=>s.toLowerCase().replace(/ё/g,'е');
 return items.flatMap(doc=>{const all=norm(doc.title+' '+doc.sections.map(s=>s.title+' '+s.text).join(' '));if(!words.every(w=>all.includes(w)))return [];
  const sec=doc.sections.find(s=>words.some(w=>norm(s.title+' '+s.text).includes(w)));return [{doc,hit:sec&&!words.every(w=>norm(doc.title).includes(w))?sec.title:''}];});}
const TEMPLATES:Record<string,Section[]>={
 empty:[{key:'s1',title:'',text:''}],
 rule:[{key:'s1',title:'Зачем',text:''},{key:'s2',title:'Кто отвечает',text:''},{key:'s3',title:'Порядок действий',text:''},{key:'s4',title:'Если что-то пошло не так',text:''}],
 howto:[{key:'s1',title:'Когда нужна',text:''},{key:'s2',title:'Шаги',text:''},{key:'s3',title:'Частые ошибки',text:''}],
 checklist:[{key:'s1',title:'Перед началом',text:''},{key:'s2',title:'Проверить',text:''},{key:'s3',title:'После',text:''}]};
const TEMPLATE_NAMES={empty:'Пустой',rule:'Регламент',howto:'Инструкция',checklist:'Чек-лист'};
const REVIEW={stale:'Пора перепроверить',soon:'Скоро проверка',ok:''};
/** Knowledge base: team rules and instructions with an owner, review date and versions. */
export function Knowledge({doc:link}:{doc?:string}={}){return <KnowledgeView key={link??'index'} link={link}/>}
function KnowledgeView({link}:{link?:string}){const client=useQueryClient();const [q,setQ]=useState('');const [view,setView]=useState('all');const [open,setOpen]=useState<string|null>(null);const [edit,setEdit]=useState<Doc|'new'|null>(null);const [old,setOld]=useState<{id:string;data:Old}|null>(null);
 const query=useQuery({queryKey:['knowledge'],queryFn:loadKnowledge});
 const refresh=()=>void client.invalidateQueries({queryKey:['knowledge']});
 const archive=useMutation({mutationFn:(d:Doc)=>api('/knowledge/'+d.id+'/archive','PATCH',{version:d.version,archived:!d.archived}),onSettled:refresh});
 const past=useMutation({mutationFn:({doc,id}:{doc:Doc;id:string})=>api<{content:Old}>('/knowledge/'+doc.id+'/versions/'+id),onSuccess:(r,v)=>setOld({id:v.doc.id,data:r.content})});
 const header=<EntityHeader title="База знаний" description="Регламенты и инструкции команды: как у нас принято делать" action={query.data?.can.write?<Button onClick={()=>setEdit('new')}>Новый документ</Button>:undefined}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;
 if(!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const d=query.data,live=d.items.filter(i=>!i.archived),check=live.filter(i=>i.review!=='ok');
 const pool=view==='check'?check:view==='archive'?d.items.filter(i=>i.archived):live;
 const landing=!link&&open===null&&view==='all'&&!q.trim();
 const found=find(pool,q),linked=live.find(doc=>(doc.id===link||doc.code===link)&&doc.readable),current=landing?undefined:found.find(f=>f.doc.id===open)?.doc??(open===null&&link&&!q&&view==='all'?linked:found[0]?.doc);
 const missing=!!link&&open===null&&!q&&view==='all'&&!linked;
 const views=[['all','Все',live.length],['check','На проверку',check.length],...(d.can.write?[['archive','Архив',d.items.length-live.length]]:[])] as [string,string,number][];
 const shown=old&&current&&old.id===current.id?old.data:current;
 return <>{header}{link&&<p><Link className="fat-link" href="/team/knowledge">Все инструкции и документы</Link></p>}{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}
  {d.items.length?<div className={landing?styles.landing:styles.layout}>
   <aside className={landing?styles.search:styles.side}>
    <SearchInput type="search" value={q} maxLength={160} label="Поиск по базе знаний" placeholder="Приёмка, этикетка, возврат" onValueChange={setQ}/>
    <div className="fat-chips" role="group" aria-label="Документы">{views.map(([k,label,n])=><button className="fat-control" key={k} aria-pressed={view===k} onClick={()=>{setView(k);setOld(null);}}>{label} · {n}</button>)}</div>
    {!landing&&<p className="fat-muted" role="status">Показано: {found.length} из {pool.length}</p>}
    {!landing&&(found.length?<ul className={styles.list}>{found.map(({doc,hit})=><li key={doc.id}><button className="fat-record-option" aria-current={doc.id===current?.id} onClick={()=>{setOpen(doc.id);setOld(null);if(window.matchMedia('(max-width:800px)').matches)requestAnimationFrame(()=>window.document.getElementById('kb-doc')?.scrollIntoView({block:'start'}));}}>
     <strong>{doc.title}</strong><small>{hit?<>Раздел «{hit}»</>:doc.owner}{doc.review!=='ok'&&!doc.archived&&<span className={styles.flag} data-review={doc.review}>{REVIEW[doc.review]}</span>}</small></button></li>)}</ul>
     :<p className="fat-muted">{q?'Документы не найдены. Измените запрос.':'Документов с таким состоянием нет.'}</p>)}
   </aside>
   {landing&&<KnowledgeHome documents={live}/>}
   {current&&shown&&<article id="kb-doc" tabIndex={-1} className={styles.doc} aria-label={shown.title}>
    <KnowledgeAnchor id={current.id} sections={shown.sections}/>
    {old&&old.id===current.id&&<p className={styles.banner}>Старая версия {old.data.revision}. <button className="fat-link-button" onClick={()=>setOld(null)}>Вернуться к текущей</button></p>}
    <div className={styles.head}><h2>{shown.title}</h2>{!old&&current.archived?<Badge tone="neutral">В архиве</Badge>:!old&&current.review!=='ok'?<Badge tone={current.review==='stale'?'error':'warning'}>{REVIEW[current.review]}</Badge>:null}{!old&&current.upcoming&&<Badge tone="warning">Действует с {day(current.effective_from)}</Badge>}</div>
    <dl className={styles.meta}><div><dt>Отвечает<ContextHelp help={{id:'team-knowledge.5f977805'}}/></dt><dd>{shown.owner}</dd></div><div><dt>Действует с<ContextHelp help={{id:'team-knowledge.f91ef8ab'}}/></dt><dd>{day(shown.effective_from)}</dd></div><div><dt>Перепроверить до<ContextHelp help={{id:'team-knowledge.8cc5541a'}}/></dt><dd>{day(shown.review_on)}</dd></div>
     <div><dt>Основание<ContextHelp help={{id:'team-knowledge.481d8f73'}}/></dt><dd>{shown.source_ref}</dd></div><div><dt>Видят<ContextHelp help={{id:'team-knowledge.2d3c7d70'}}/></dt><dd>{current.access_roles.map(r=>d.roles[r]??r).join(', ')}</dd></div></dl>
    {shown.sections.length>1&&<nav className={styles.toc} aria-label="Разделы">{shown.sections.map(s=><a className="fat-link" key={s.key} href={'#kb-'+s.key}>{s.title}</a>)}</nav>}
    {shown.sections.map(s=><section key={s.key} id={'kb-'+s.key} className={styles.section} tabIndex={-1}><h3>{s.title}</h3><p>{s.text}</p></section>)}
    {!current.readable&&<p className="fat-muted">Ваших ролей нет среди тех, кто видит документ: вы видите его как редактор.</p>}
    <div className={styles.foot}>
     <details><summary>Версии · {current.history.length}</summary><ul>{current.history.map(h=><li key={h.id}>{h.current?<b>Версия {h.revision} · текущая</b>:<button className="fat-link-button" disabled={past.isPending} onClick={()=>past.mutate({doc:current,id:h.id})}>Версия {h.revision}</button>} · {day(h.created_at)}{h.title!==current.title&&<> · «{h.title}»</>}</li>)}</ul></details>
     {d.can.write&&!old&&<div className={styles.actions}>{!current.archived&&<Button variant="secondary" onClick={()=>setEdit(current)}>Изменить</Button>}<Button variant="secondary" disabled={archive.isPending} onClick={()=>archive.mutate(current)}>{current.archived?'Вернуть из архива':'В архив'}</Button></div>}
    </div>
    {(archive.error||past.error)&&<ErrorState error={archive.error??past.error}/>}
   </article>}
   {!current&&!landing&&(missing?<EmptyState title="Документ недоступен" description="Документ не найден, находится в архиве или недоступен вашей роли." href="/team/knowledge" label="Открыть базу знаний"/>:<EmptyState title="Документов по этому фильтру нет" description="Сбросьте поиск и фильтр, чтобы вернуться к документам команды." action={<Button variant="secondary" onClick={()=>{setQ('');setView(live.length?'all':'archive');}}>Показать документы</Button>}/>)}
  </div>:missing?<EmptyState title="Документ недоступен" description="Документ не найден, находится в архиве или недоступен вашей роли." href="/team/knowledge" label="Открыть базу знаний"/>:<EmptyState title="Документов пока нет" action={d.can.write?<Button onClick={()=>setEdit('new')}>Добавить первый документ</Button>:undefined} description={d.can.write?'Начните с того, что чаще всего спрашивают новички: приёмка партии, подготовка поставки, ответы на отзывы.':'Руководитель ещё не добавил документы.'}/>}
  <Dialog open={!!edit} onOpenChange={o=>{if(!o)setEdit(null);}} title={edit==='new'?'Новый документ':'Изменить документ'}>{edit&&<Editor data={d} doc={edit==='new'?null:edit} done={id=>{setEdit(null);setOpen(id);setView('all');setQ('');refresh();}}/>}</Dialog>
 </>;}
function KnowledgeAnchor({id,sections}:{id:string;sections:Section[]}){
 useEffect(()=>{
  const reveal=()=>{let hash;try{hash=decodeURIComponent(window.location.hash.slice(1))}catch{return}
   const key=hash.replace(/^kb-/,'');if(hash!=='kb-doc'&&!sections.some(section=>section.key===key))return;
   const target=document.getElementById(hash==='kb-doc'?'kb-doc':'kb-'+key);target?.scrollIntoView({block:'start'});target?.focus({preventScroll:true});
  };
  const frame=requestAnimationFrame(reveal);window.addEventListener('hashchange',reveal);return()=>{cancelAnimationFrame(frame);window.removeEventListener('hashchange',reveal)};
 },[id,sections]);
 return null;
}
function Editor({data,doc,done}:{data:Data;doc:Doc|null;done:(id:string)=>void}){
 const [v,setV]=useState(()=>({title:doc?.title??'',owner:doc?.owner??'',source:doc?.source_ref??'',from:doc?.effective_from??data.today,review:doc?.review_on&&doc.review_on>data.today?doc.review_on:plus(data.today,180)}));
 const [roles,setRoles]=useState<string[]>(()=>doc?.access_roles??Object.keys(data.roles));
 const [sections,setSections]=useState<Section[]>(()=>doc?doc.sections.map(s=>({...s})):TEMPLATES.rule.map(s=>({...s})));
 const [suffix]=useState(()=>Math.random().toString(36).slice(2,6));
 const set=(k:keyof typeof v)=>(e:{target:{value:string}})=>setV({...v,[k]:e.target.value});
 const change=(i:number,k:'title'|'text',value:string)=>setSections(sections.map((s,j)=>j===i?{...s,[k]:value}:s));
 const save=useMutation({mutationFn:async()=>{const body={title:v.title.trim(),owner:v.owner.trim(),source_ref:v.source.trim(),effective_from:v.from,review_on:v.review,access_roles:roles,sections:sections.map(s=>({...s,title:s.title.trim(),text:s.text.trim()}))};
  const r=doc?await api<{document:{id:string}}>('/knowledge/'+doc.id+'/versions','POST',{...body,version:doc.version}):await api<{document:{id:string}}>('/knowledge','POST',{...body,code:slug(v.title,suffix)});return r.document.id;},onSuccess:done});
 return <GuardedForm draft={{v,roles,sections}} busy={save.isPending} error={save.error} reviewHref={"/team/knowledge"} unsafeCreate={!doc} className={styles.editor} onSubmit={e=>{e.preventDefault();return save.mutateAsync();}}>
  {!doc&&<div className="fat-chips" role="group" aria-label="Шаблон">{Object.entries(TEMPLATE_NAMES).map(([k,label])=><button className="fat-control" type="button" key={k} onClick={()=>setSections(TEMPLATES[k].map(s=>({...s})))}>{label}</button>)}</div>}
  <label>Название<input value={v.title} onChange={set('title')} required minLength={3} maxLength={200} placeholder="Например: Приёмка партии на складе"/></label>
  <div className={styles.pair}><label>Кто отвечает<input value={v.owner} onChange={set('owner')} required minLength={2} maxLength={200} placeholder="Роль или имя"/></label><label>Основание<input value={v.source} onChange={set('source')} required minLength={3} maxLength={500} placeholder="Решение руководителя от 10.10"/></label></div>
  <div className={styles.pair}><DateInput label="Действует с" value={v.from} onChange={set('from')} required/><DateInput label="Перепроверить до" min={v.from} value={v.review} onChange={set('review')} required/></div>
  <fieldset className={styles.roles}><legend>Кто видит</legend>{Object.entries(data.roles).map(([k,label])=><label key={k}><input type="checkbox" checked={roles.includes(k)} onChange={e=>setRoles(e.target.checked?[...roles,k]:roles.filter(r=>r!==k))}/>{label}</label>)}</fieldset>
  {sections.map((s,i)=><fieldset key={s.key} className={styles.part}><legend>Раздел {i+1}</legend>
   <label>Заголовок<input value={s.title} onChange={e=>change(i,'title',e.target.value)} required minLength={2} maxLength={200}/></label>
   <label>Текст<textarea rows={5} value={s.text} onChange={e=>change(i,'text',e.target.value)} required minLength={3} maxLength={15000}/></label>
   {sections.length>1&&<Button type="button" variant="secondary" onClick={()=>setSections(sections.filter((_,j)=>j!==i))}>Убрать раздел</Button>}</fieldset>)}
  {sections.length<20&&<Button type="button" variant="secondary" onClick={()=>setSections([...sections,{key:sectionKey(sections),title:'',text:''}])}>Добавить раздел</Button>}
  {doc&&<p className="fat-muted">Сохранится новая версия {doc.revision+1}; прежние останутся в истории.</p>}
  {save.error&&<ErrorState error={save.error}/>}<Button type="submit" disabled={save.isPending||!roles.length}>{doc?'Сохранить версию':'Создать документ'}</Button></GuardedForm>;}
