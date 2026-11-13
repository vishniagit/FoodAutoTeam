'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {CancelChanges,GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {monthName,type PnlArticle,type PnlCatalog,type PnlCustom,type PnlReport} from './pnl';
import {sheetLocked} from './pnlSheetModel';
import s from './PnlSheet.module.css';

export function PnlSheetArticles({reports,disabled,onAttach}:{reports:PnlReport[];disabled:boolean;onAttach:(article:PnlArticle,effect:PnlCustom['effect'],months:string[])=>void}){
 const [open,setOpen]=useState(false),[creating,setCreating]=useState(false),[selected,setSelected]=useState(''),[effect,setEffect]=useState<PnlCustom['effect']>('detail'),[months,setMonths]=useState<string[]>(()=>reports.filter(report=>!sheetLocked(report)).slice(-1).map(report=>report.month));
 const query=useQuery({queryKey:['pnl-articles'],queryFn:()=>api<PnlCatalog>('/pnl/articles'),enabled:open,refetchOnWindowFocus:false}),client=useQueryClient();
 const chosen=query.data?.items.find(item=>item.id===selected&&item.active),available=reports.filter(report=>!sheetLocked(report));
 return <><Button type="button" variant="secondary" disabled={disabled||!available.length} onClick={()=>setOpen(true)}>Добавить статью</Button><GuardedDialog open={open} title="Добавить статью в таблицу P&L" side onOpenChange={setOpen}><div className={s.inspector}>
  <p>Справочник общий для компании. Суммы и основания сохраняются отдельно в каждом месяце. Персональные сведения сотрудников в название статьи не включаются.</p>
  {query.isPending?<Skeleton/>:query.error?<ErrorState error={query.error} retry={()=>void query.refetch()}/>:query.data&&<>
   {creating?<CatalogForm catalog={query.data} close={()=>setCreating(false)} saved={article=>{client.setQueryData<PnlCatalog>(['pnl-articles'],value=>value?{...value,items:[...value.items,article]}:value);setSelected(article.id);setCreating(false)}}/>:<>
    <Select label="Статья из справочника P&L" value={chosen?.id??''} onChange={event=>setSelected(event.target.value)}><option value="">Выберите статью</option>{query.data.items.filter(item=>item.active).map(item=><option value={item.id} key={item.id}>{item.name} · {query.data!.parents.find(parent=>parent.code===item.parent_code)?.label}</option>)}</Select>
    <Button type="button" variant="secondary" onClick={()=>setCreating(true)}>Создать новую статью</Button>
    <Select label="Как учитывать новую статью" value={effect} onChange={event=>setEffect(event.target.value as PnlCustom['effect'])}><option value="detail">В том числе — сумма уже включена в основную статью</option><option value="additional">Дополнительно — сумма ещё не включена в основную статью</option></Select>
    <p className={s.notice}>{effect==='detail'?'Расшифровка раскрывает основную сумму и не уменьшает прибыль повторно.':'Дополнительная сумма изменит прибыль сверх основной статьи. Проверьте отсутствие повтора.'}</p>
    <fieldset className={s.fields}><legend>Добавить в месяцы</legend>{available.map(report=><label className={s.check} key={report.month}><input type="checkbox" checked={months.includes(report.month)} onChange={event=>setMonths(current=>event.target.checked?[...current,report.month]:current.filter(month=>month!==report.month))}/>{monthName(report.month)}</label>)}</fieldset>
    <Button type="button" disabled={!chosen||!months.length} onClick={()=>{if(chosen){onAttach(chosen,effect,months);setOpen(false);setSelected('')}}}>Добавить в черновик таблицы</Button>
   </>}
  </>}
 </div></GuardedDialog></>;
}
function CatalogForm({catalog,close,saved}:{catalog:PnlCatalog;close:()=>void;saved:(article:PnlArticle)=>void}){
 const [name,setName]=useState(''),[parent,setParent]=useState(catalog.parents.find(item=>item.code==='company_opex')?.code??catalog.parents[0]?.code??'');
 const create=useMutation({mutationFn:()=>api<PnlArticle>('/pnl/articles','POST',{name:name.trim(),parent_code:parent}),onSuccess:saved});
 return <GuardedForm draft={{name,parent}} busy={create.isPending} error={create.error} unsafeCreate onSubmit={()=>create.mutateAsync()} className={s.fields}>
  <h3>Новая статья справочника</h3><label>Название новой статьи<input required minLength={2} maxLength={160} value={name} onChange={event=>setName(event.target.value)}/></label>
  <Select label="Основная статья для новой строки" value={parent} onChange={event=>setParent(event.target.value)}>{catalog.parents.map(item=><option key={item.code} value={item.code}>{item.label}</option>)}</Select>
  {create.error&&<ErrorState error={create.error}/>}<div className={s.actions}><Button type="submit" disabled={name.trim().length<2||create.isPending}>Создать статью в справочнике</Button><CancelChanges onCancel={close}/></div>
 </GuardedForm>;
}
