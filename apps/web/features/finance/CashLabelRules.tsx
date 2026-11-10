'use client';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,ErrorState,Select,Skeleton} from '../../ui';
import {CashCategoryCatalog} from './CashCategoryCatalog';
import {cashMoney,cashRoot,type CashDictionary,type CashLabel} from './cash';
import {type CashArticleRule,type CashRuleChoice,type CashRulePreview} from './linkedFinanceSources';
import s from './LinkedFinanceSources.module.css';
const normalized=(value:string)=>value.trim().toLocaleLowerCase('ru-RU').replace(/\s+/g,' ');

export function CashLabelRules({scope,dictionary,onSaved,sourceId,previewLabels,write=true}:{scope:string;dictionary:CashDictionary;onSaved:()=>void;sourceId?:string;previewLabels?:CashLabel[];write?:boolean}){
 const [open,setOpen]=useState<string|null>(null);
 const query=useQuery({queryKey:['cash',scope,'labels',sourceId??'all'],queryFn:()=>api<{items:CashLabel[]}>(cashRoot+'/rules/labels'+(sourceId?'?source_id='+encodeURIComponent(sourceId):'')),enabled:dictionary.payroll_access});
 const rules=useQuery({queryKey:['cash',scope,'rules'],queryFn:()=>api<{items:CashArticleRule[]}>(cashRoot+'/rules'),enabled:dictionary.payroll_access});
 if(!dictionary.payroll_access)return null;
 const labels=new Map<string,CashLabel>();
 for(const label of [...query.data?.items??[],...previewLabels??[]]){const key=JSON.stringify([label.source_id??sourceId??null,label.direction,normalized(label.label)]);if(!labels.has(key))labels.set(key,label)}
 const items=[...labels.values()];
 return <section className={s.panel} aria-label={sourceId?'Сопоставление статей источника':'Статьи из файла без сопоставления'}><h3>{sourceId?'Статьи финансовой таблицы':'Статьи из файла без сопоставления'}</h3>{write&&<CashCategoryCatalog scope={scope} dictionary={dictionary} onSaved={onSaved}/>}<p className={s.muted}>Выберите статью системы и проверьте влияние на факт и план. Ручные подтверждённые значения и защищённые операции сохранятся.</p>
  {query.error&&<ErrorState error={query.error} retry={()=>void query.refetch()}/>}{rules.error&&<ErrorState error={rules.error} retry={()=>void rules.refetch()}/>}<Button type="button" variant="ghost" onClick={()=>{setOpen(null);void query.refetch();void rules.refetch()}}>Обновить статьи и правила</Button>
  {query.isPending&&!previewLabels?<Skeleton label="Загрузка статей"/>:!items.length?<p className={s.muted}>Неразобранных статей нет.</p>:<ul className={s.ruleList}>{items.map(item=>{const key=JSON.stringify([item.source_id??sourceId??null,item.direction,item.label]);const rule=rules.data?.items.find(rule=>rule.label!=null&&normalized(rule.label)===normalized(item.label)&&rule.direction===item.direction&&(rule.source_id??null)===(sourceId??item.source_id??null)&&(rule.applies_to??'all')==='all');return <li key={key} className={s.rule}><header><div><strong>{item.label}</strong><p className={s.muted}>{item.direction==='in'?'Поступление':'Расход'} · {item.count} строк · {cashMoney(item.amount)}</p></div>{write&&<Button type="button" variant="secondary" disabled={rules.isPending||rules.isError} aria-expanded={open===key} onClick={()=>setOpen(open===key?null:key)}>{open===key?'Свернуть':'Выбрать статью'}</Button>}</header>{open===key&&<CashLabelRuleEditor key={rule?.version??item.version??0} item={item} sourceId={sourceId??item.source_id??undefined} rule={rule} knownRules={rules.data?.items??[]} dictionary={dictionary} scope={scope} onSaved={()=>{setOpen(null);void query.refetch();void rules.refetch();onSaved()}}/>}</li>})}</ul>}
 </section>;
}
function CashLabelRuleEditor({item,sourceId,rule,knownRules,dictionary,scope,onSaved}:{item:CashLabel;sourceId?:string;rule?:CashArticleRule;knownRules:CashArticleRule[];dictionary:CashDictionary;scope:string;onSaved:()=>void}){
 const client=useQueryClient(),[category,setCategory]=useState(rule?.category_code??''),[purpose,setPurpose]=useState<'all'|'actual'|'plan'>('all'),[preview,setPreview]=useState<CashRulePreview|null>(null),[notice,setNotice]=useState('');
 const [observedRules]=useState(knownRules);
 const observed=observedRules.find(value=>value.label!=null&&normalized(value.label)===normalized(item.label)&&value.direction===item.direction&&(value.source_id??null)===(sourceId??null)&&(value.applies_to??'all')===purpose)?.version??(purpose==='all'?item.version??0:0);
 const selected=dictionary.categories.find(value=>value.code===category);
 const body:CashRuleChoice={label:item.label,direction:item.direction,category_code:category,kind:selected?.kind??'unclassified',...(sourceId?{source_id:sourceId}:{}),applies_to:purpose,version:observed};
 const check=useMutation({mutationFn:()=>api<CashRulePreview>(cashRoot+'/rules/label/preview','POST',body),onSuccess:value=>{setPreview(value);setNotice('')}});
 const save=useMutation({mutationFn:()=>api<{reclassified:number;version:number}>(cashRoot+'/rules/label','POST',{...body,preview_hash:preview!.preview_hash}),onSuccess:()=>{setNotice('Правило подтверждено. Обновите сравнение источника, чтобы увидеть разнесённые статьи.');void client.invalidateQueries({queryKey:['cash',scope]});onSaved()}});
 const change=()=>{setPreview(null);check.reset();save.reset();setNotice('')};
 return <div className={s.form}>
  <Select label={'Статья системы для «'+item.label+'»'} value={category} disabled={save.isPending||check.isPending} onChange={event=>{setCategory(event.target.value);change()}}><option value="">Выберите статью</option>{dictionary.categories.filter(value=>value.active!==false&&value.kind!=='unclassified'&&(!value.direction||value.direction==='both'||value.direction===item.direction)&&(value.kind!=='salary'||dictionary.payroll_access)).map(value=><option key={value.code} value={value.code}>{value.name}</option>)}</Select>
  <Select label={'Какие суммы разнести для «'+item.label+'»'} value={purpose} disabled={save.isPending||check.isPending} onChange={event=>{setPurpose(event.target.value as typeof purpose);change()}}><option value="all">Факт и план</option><option value="actual">Только фактические операции</option><option value="plan">Только месячные планы</option></Select>
  <p className={s.muted}>{sourceId?'Правило применяется только к этой связанной таблице.':'Правило применяется к загруженным операциям с этой статьёй.'} Версия проверяется перед сохранением.</p>
  <Button type="button" variant="secondary" disabled={!selected||check.isPending||save.isPending} onClick={()=>{save.reset();check.mutate()}}>{check.isPending?'Проверяем влияние…':'Проверить влияние правила'}</Button>
  {check.error&&<ErrorState error={check.error}/>} {preview&&<section className={s.notice} aria-label="Влияние правила"><Badge tone="warning">Нужно подтверждение</Badge><dl className={s.facts}><div><dt>Фактических операций</dt><dd>{preview.operations} · {cashMoney(preview.amounts.actual)}</dd></div><div><dt>Месячных планов</dt><dd>{preview.monthly_plans} · {cashMoney(preview.amounts.plan)}</dd></div><div><dt>Защищённых строк</dt><dd>{preview.protected_count}</dd></div></dl><p>Суммы платежей и планов не меняются. Разнесение будет применено только к доступным строкам.</p><Button type="button" disabled={save.isPending||(save.error as {status?:number}|null)?.status===409} onClick={()=>save.mutate()}>Подтвердить правило</Button></section>}
  {save.error&&<ErrorState error={save.error}/>} {notice&&<p role="status">{notice}</p>}
 </div>;
}
