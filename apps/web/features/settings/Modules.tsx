'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {filterModuleCatalog,moduleCatalog,moduleHidden,moduleProtected,moduleStatistics,type ModuleFilter,type ModuleNode,type ModuleSettings} from '../../lib/moduleVisibility';
import {useSession} from '../workspace/SessionBoundary';
import {moduleSettingsKey,moduleSettingsQuery} from '../../ui/ModuleVisibilityContext';
import {Button,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {SearchInput} from '../../ui/SearchInput';
import styles from './Modules.module.css';
import {useConfirm} from '../../ui/Confirm';

const catalog=moduleCatalog();
const same=(a:readonly string[],b:readonly string[])=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
function nodeIds(node:ModuleNode):string[]{return [node.id,...node.children.flatMap(nodeIds)]}

export function Modules(){
 const user=useSession(),query=useQuery(moduleSettingsQuery);
 if(!user.permissions.includes('team.write'))return <ErrorState error={Object.assign(new Error('Изменить видимость модулей может руководитель или администратор'),{status:403})}/>;
 return <><EntityHeader title="Модули" description="Выберите разделы и инструменты, которые нужны команде"/>{query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{query.data?<ModulesEditor current={query.data} reload={async()=>{const result=await query.refetch();return result.isSuccess?result.data:undefined}}/>:query.isPending?<Skeleton/>:null}</>;
}

function ModulesEditor({current,reload}:{current:ModuleSettings;reload:()=>Promise<ModuleSettings|undefined>}){
 const confirm=useConfirm();
 const client=useQueryClient(),[edit,setEdit]=useState<{basis:ModuleSettings;draft:string[]}|null>(null),[search,setSearch]=useState(''),[filter,setFilter]=useState<ModuleFilter>('all'),[savedVersion,setSavedVersion]=useState<number|null>(null);
 const basis=edit?.basis??current,draft=edit?.draft??current.hidden_modules,dirty=edit!==null;
 const saved=savedVersion===current.version,stats=moduleStatistics(catalog,draft,basis.hidden_modules);
 const save=useMutation({
  onMutate:()=>client.cancelQueries({queryKey:moduleSettingsKey}),
  mutationFn:()=>api<ModuleSettings>('/v2/settings/modules','PUT',{version:basis.version,hidden_modules:draft}),
  onSuccess:value=>{client.setQueryData(moduleSettingsKey,value);setEdit(null);setSavedVersion(value.version)},
 });
 const change=(next:string[])=>{setEdit(same(next,basis.hidden_modules)?null:{basis,draft:next});setSavedVersion(null);save.reset()};
 const set=(id:string,shown:boolean)=>change(shown?draft.filter(key=>key!==id):[...new Set([...draft,id])]);
 const openSection=(id:string)=>{const space=catalog.find(node=>node.id===id);if(space){const ids=new Set(nodeIds(space));change(draft.filter(key=>!ids.has(key)))}};
 const load=async()=>{
  if(dirty&&!await confirm({title:'Загрузить актуальные настройки?',description:'Ваши несохранённые изменения будут отменены.',confirmLabel:'Загрузить',danger:true}))return;
  const value=await reload();if(value){setEdit(null);setSavedVersion(null);save.reset()}
 };
 const conflict=dirty&&current.version!==basis.version||(save.error as {status?:number}|null)?.status===409;
 const shown=filterModuleCatalog(catalog,search,filter,draft,basis.hidden_modules);
 const status=dirty?'Есть несохранённые изменения':saved?'Настройки сохранены':'Используются сохранённые настройки';
 return <GuardedForm draft={{version:basis.version,hidden_modules:draft}} busy={save.isPending} clean={!dirty} error={save.error} onSubmit={()=>dirty&&!conflict?save.mutateAsync():undefined} className={styles.editor}>
  <p className="fat-muted">Изменения действуют для всей команды после сохранения. Данные, загрузки и автоматизация продолжают работать. Включённый модуль доступен пользователю только при наличии прав.</p>
  <div className={styles.toolbar}><SearchInput label="Найти модуль" placeholder="Название раздела или инструмента…" value={search} onValueChange={setSearch}/><span>Скрыто: {stats.hidden} из {stats.total}</span></div>
  <div className={styles.filters} role="group" aria-label="Показать модули">{([{id:'all',label:'Все'},{id:'hidden',label:'Скрытые'},{id:'changed',label:'Изменённые'}] as const).map(option=><button type="button" key={option.id} className="fat-control" aria-pressed={filter===option.id} onClick={()=>setFilter(option.id)}>{option.label}</button>)}</div>
  {conflict&&<div className="fat-notice" role="status"><p>Настройки изменились. Ваши правки сохранены в этом окне; загрузите актуальную версию перед сохранением.</p><Button type="button" variant="secondary" onClick={()=>void load()}>Загрузить актуальную версию</Button></div>}
  {save.error&&<ErrorState error={save.error}/>}
  <div className={styles.tree} aria-label="Видимость модулей">{shown.map(space=>{
   const sectionStats=moduleStatistics([catalog.find(node=>node.id===space.id)!],draft);
   return <details key={space.id} className={styles.section} open={search.trim()||filter!=='all'?true:undefined}>
    <summary>{space.label}<span>{sectionStats.hidden===0?'Открыт':sectionStats.hidden===sectionStats.total?'Скрыт':'Частично скрыт'} · {sectionStats.total-sectionStats.hidden} из {sectionStats.total}</span></summary>
    {sectionStats.hidden>0&&<div className={styles.sectionActions}><Button type="button" variant="secondary" aria-label={'Открыть всё: '+space.label} onClick={()=>openSection(space.id)}>Открыть весь раздел</Button></div>}
    <ul><ModuleRow node={space} draft={draft} set={set} root/></ul>
   </details>;
  })}</div>
  {!shown.length&&<p role="status">{filter==='changed'?'Изменений пока нет.':filter==='hidden'?'Скрытые модули не найдены.':'Модули не найдены.'}{search.trim()?' Измените поисковый запрос.':''}</p>}
  <div className={styles.savebar} data-ui="module-savebar"><div><strong role="status">{status}</strong>{dirty&&<small>Изменено настроек: {stats.changed}</small>}</div><div className={styles.saveActions}><Button type="submit" disabled={!dirty||conflict||save.isPending}>Сохранить</Button><Button type="button" variant="secondary" disabled={!dirty||save.isPending} onClick={()=>{setEdit(null);setSavedVersion(null);save.reset()}}>Отменить изменения</Button></div></div>
 </GuardedForm>;
}

function ModuleRow({node,draft,set,inherited=false,root=false}:{node:ModuleNode;draft:string[];set:(id:string,shown:boolean)=>void;inherited?:boolean;root?:boolean}){
 const hidden=inherited||moduleHidden(node.id,draft),locked=moduleProtected(node.id);
 return <li className={styles.node} data-module-id={node.id}><label className={styles.toggle}><input type="checkbox" role="switch" checked={!hidden} disabled={locked||inherited} aria-label={(root?'Раздел: ':'Модуль: ')+node.label} onChange={event=>set(node.id,event.target.checked)}/><span>{root?'Показывать раздел целиком':node.label}<small>{locked?'Всегда доступен':inherited?'Скрыт родительским разделом':hidden?'Скрыт':'Открыт'}</small></span></label>{node.children.length>0&&<ul>{node.children.map(child=><ModuleRow key={child.id} node={child} draft={draft} set={set} inherited={hidden}/>)}</ul>}</li>;
}
