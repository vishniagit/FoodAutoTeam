'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm,CancelChanges} from '../../ui/FormGuard';
import type {PnlArticle,PnlCatalog,PnlCustom} from './pnl';
import type {PnlEditor} from './pnlEditor';
import styles from './Pnl.module.css';

export function PnlArticles({editor}:{editor:PnlEditor}){
 const [open,setOpen]=useState(false),[selected,setSelected]=useState(''),[effect,setEffect]=useState<PnlCustom['effect']>('additional'),[editing,setEditing]=useState<PnlArticle|'new'|null>(null);
 const client=useQueryClient(),query=useQuery({queryKey:['pnl-articles'],queryFn:()=>api<PnlCatalog>('/pnl/articles'),enabled:open,refetchOnWindowFocus:false});
 const attached=new Set(editor.form.custom_articles.map(row=>row.article_id)),available=query.data?.items.filter(row=>row.active&&!attached.has(row.id))??[];
 const chosen=available.find(row=>row.id===selected);
 const saved=(article:PnlArticle)=>{client.setQueryData<PnlCatalog>(['pnl-articles'],old=>old?{...old,items:[...old.items.filter(row=>row.id!==article.id),article]}:old);setEditing(null);setSelected(article.active?article.id:'')};
 return <><Button type="button" variant="secondary" disabled={editor.readonly||editor.save.isPending} onClick={()=>setOpen(true)}>Добавить статью</Button><GuardedDialog open={open} onOpenChange={setOpen} title="Собственные статьи P&L" side><div className={styles.articleManager}>
 <p>Справочник общий для компании. Сумма, документ и проверка заполняются отдельно для каждого месяца. Не указывайте персональные данные сотрудников.</p>
 {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
 {editing?<CatalogForm key={typeof editing==='string'?editing:editing.id+':'+editing.version} article={editing==='new'?undefined:editing} catalog={query.data} saved={saved} cancel={()=>setEditing(null)}/>:<>
 <h3>Добавить в выбранный месяц</h3>
 <Select label="Статья из справочника" value={chosen?.id??''} onChange={event=>setSelected(event.target.value)}><option value="">Выберите статью</option>{available.map(row=><option key={row.id} value={row.id}>{row.name} · {query.data!.parents.find(parent=>parent.code===row.parent_code)?.label}</option>)}</Select>
 <Select label="Как учитывать сумму" value={effect} onChange={event=>setEffect(event.target.value as PnlCustom['effect'])}><option value="additional">Дополнительная сумма — влияет на прибыль</option><option value="detail">В том числе — уже учтено</option></Select>
 <p className={styles.notice}>{effect==='additional'?'Добавится к основной статье. Проверьте, что этой суммы ещё нет в источниках и ручном итоге.':'Расшифровка основной статьи. Показывается внутри её состава и повторно не меняет прибыль.'}</p>
 <div className={styles.rowActions}><Button type="button" disabled={!chosen} onClick={()=>{if(chosen){editor.attach(chosen,effect);setOpen(false);setSelected('')}}}>Добавить в черновик месяца</Button><Button type="button" variant="secondary" onClick={()=>setEditing('new')}>Создать статью в справочнике</Button></div>
 <p className={styles.muted}>Месяц изменится после «Сохранить и пересчитать». Создание и изменение справочника сохраняются отдельно.</p>
 <details><summary>Управление справочником ({query.data.items.length})</summary><ul className={styles.catalogList}>{query.data.items.map(row=><li key={row.id}><span><strong>{row.name}</strong><small>{query.data!.parents.find(parent=>parent.code===row.parent_code)?.label}{!row.active?' · В архиве':''}</small></span><Button type="button" variant="ghost" size="small" onClick={()=>setEditing(row)}>Изменить: {row.name}</Button></li>)}</ul>{!query.data.items.length&&<p>Создайте первую статью, например «Сертификация» или «Аренда».</p>}</details>
 </>}
 </>}
 </div></GuardedDialog></>;
}
function CatalogForm({article,catalog,saved,cancel}:{article?:PnlArticle;catalog:PnlCatalog;saved:(article:PnlArticle)=>void;cancel:()=>void}){
 const [name,setName]=useState(article?.name??''),[parent,setParent]=useState(article?.parent_code??'company_opex'),[active,setActive]=useState(article?.active??true);
 const mutation=useMutation({mutationFn:()=>article?api<PnlArticle>('/pnl/articles/'+article.id,'PATCH',{version:article.version,name:name.trim(),active}):api<PnlArticle>('/pnl/articles','POST',{name:name.trim(),parent_code:parent}),onSuccess:saved});
 return <GuardedForm draft={{name,parent,active}} busy={mutation.isPending} error={mutation.error} unsafeCreate={!article} onSubmit={event=>{event.stopPropagation();return mutation.mutateAsync()}} className={styles.articleManager}>
 <h3>{article?'Изменить статью справочника':'Новая статья справочника'}</h3>
 <label>Название статьи<input aria-label="Название статьи" value={name} maxLength={160} required onChange={event=>setName(event.target.value)}/></label>
 <Select label="Основная статья P&L" value={parent} disabled={!!article} onChange={event=>setParent(event.target.value)}>{catalog.parents.map(row=><option key={row.code} value={row.code}>{row.sign<0?'Расход: ':'Доход: '}{row.label}</option>)}</Select>
 {article&&<label className={styles.check}><input type="checkbox" checked={!active} onChange={event=>setActive(!event.target.checked)}/>В архиве — недоступна для новых месяцев</label>}
 <p className={styles.muted}>Направление и этап прибыли определяет основная статья. Изменения справочника не переписывают строки в уже сохранённых месяцах.</p>
 {mutation.error&&<ErrorState error={mutation.error}/>}
 <div className={styles.rowActions}><Button type="submit" disabled={!name.trim()||mutation.isPending}>{article?'Сохранить справочник':'Создать в справочнике'}</Button><CancelChanges onCancel={cancel}/></div>
 </GuardedForm>;
}
