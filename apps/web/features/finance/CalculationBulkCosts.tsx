'use client';
import Link from 'next/link';
import {useState} from 'react';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState,Select,Skeleton} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import {calculationRoot,currency,sixPlaces,type CostReview} from './calculations';
import s from './CalculationCenter.module.css';
import {HelpHeading,HelpField} from '../../ui/ContextHelp';

type Selection={source_row_id:string;source_version:number;expected_version:number;unit:string};
type Payload={effective_on:string;note:string;request_key:string;items:(Selection&{sku_id:string})[]};

export function CalculationBulkCosts({asOf,write}:{asOf:string;write:boolean}){
 const client=useQueryClient();
 const review=useQuery({queryKey:['calculation-cost-candidates',asOf],queryFn:()=>api<CostReview>(calculationRoot+'/cost-candidates?as_of='+asOf)});
 const [search,setSearch]=useState(''),[visible,setVisible]=useState(15),[group,setGroup]=useState('');
 const [chosen,setChosen]=useState<Record<string,Selection>>({}),[effective,setEffective]=useState(''),[note,setNote]=useState(''),[checked,setChecked]=useState(false),[attempt,setAttempt]=useState<Payload|null>(null);
 const save=useMutation({mutationFn:(body:Payload)=>api<{total:number;unchanged:boolean}>(calculationRoot+'/costs/confirm-bulk','POST',body),onSuccess:()=>{setChosen({});setChecked(false);for(const key of ['calculation-overview','calculation-costs','calculation-source-rows','calculation-cost-candidates','products-costs','finance-overview'])void client.invalidateQueries({queryKey:[key]})}});
 if(review.isPending)return <Skeleton/>;
 if(review.error||!review.data)return <ErrorState error={review.error} retry={()=>void review.refetch()}/>;
 const items=review.data.items.filter(item=>item.candidates.length>0),filtered=items.filter(item=>(item.name+' '+item.code).toLowerCase().includes(search.toLowerCase()));
 const groups=new Map(items.flatMap(item=>item.candidates.map(row=>[row.source_group,row.document+' · '+row.sheet] as const)));
 const locked=save.isPending||!!attempt;
 function select(sku:string,rowId:string){const product=items.find(item=>item.id===sku),row=product?.candidates.find(candidate=>candidate.id===rowId);setChosen(previous=>{const next={...previous};if(!row||!product)delete next[sku];else next[sku]={source_row_id:row.id,source_version:row.version,expected_version:product.cost_version,unit:row.unit??''};return next});setChecked(false)}
 function chooseGroup(){const next={...chosen};for(const item of filtered){const candidates=item.candidates.filter(row=>row.source_group===group&&['review','linked'].includes(row.status)&&Number(row.cost)>0);if(candidates.length===1){const row=candidates[0];next[item.id]={source_row_id:row.id,source_version:row.version,expected_version:item.cost_version,unit:row.unit??''}}}setChosen(next);setChecked(false)}
 const ready=Object.keys(chosen).length>0&&Object.values(chosen).every(row=>row.unit.trim())&&effective&&note.trim().length>=3&&checked;
 return <section className={s.panel} data-help-anchor><HelpHeading as="h2" help={{id:'finance-calculation-bulk-costs.0f9ef76a'}}>Подтверждение стоимости группой</HelpHeading><p className={s.muted}>Сравните источники, выберите по одному для каждого товара и подтвердите единицы продажи. Дата и основание общие для группы. До подтверждения каталог не меняется.</p>
  {!!review.data.unmatched.length&&<p className={s.warning}>Нет подтверждённой связи у {review.data.unmatched.length} строк стоимости. <Link href="/finance/calculations/sources?unmatched=1">Сверить коды и комплектацию</Link></p>}
  <GuardedForm draft={{chosen,effective,note,checked}} busy={save.isPending} error={save.error} uncertainResult={!!attempt&&!!save.error} className={s.form} onSubmit={event=>{event.preventDefault();if(!ready&&!attempt)return;const body=attempt??{effective_on:effective,note,request_key:crypto.randomUUID(),items:Object.entries(chosen).map(([sku_id,row])=>({sku_id,...row}))};setAttempt(body);return save.mutateAsync(body)}}>
   <fieldset disabled={locked}><div className={s.toolbar}><label>Поиск в группе<input value={search} onChange={event=>{setSearch(event.target.value);setVisible(15)}}/></label><Select label="Источник для группы" value={group} onChange={event=>setGroup(event.target.value)}><option value="">Выберите документ и лист</option>{Array.from(groups,([key,label])=><option key={key} value={key}>{label}</option>)}</Select><Button type="button" variant="secondary" disabled={!group||!write} onClick={chooseGroup}>Выбрать источник для найденных</Button></div>
    <p className={s.muted}>Показано {Math.min(visible,filtered.length)} из {filtered.length} товаров · выбрано {Object.keys(chosen).length}. Поиск проверяет весь список.</p>
    <div className={s.rowList}>{filtered.slice(0,visible).map(item=><article className={s.source} key={item.id} data-ui="record-card"><div><strong>{item.name}</strong><p className={s.muted}>{item.code} · текущая стоимость: {item.cost?currency(item.cost):'не подтверждена'}</p></div>
     <div className={s.costCandidates}>{item.candidates.map(row=><label className={s.candidate} key={row.id}><input type="radio" name={'cost-'+item.id} aria-label={'Выбрать '+row.sheet+', строка '+row.source_line+' для '+item.code} checked={chosen[item.id]?.source_row_id===row.id} disabled={!write||!['review','linked'].includes(row.status)||!(Number(row.cost)>0)} onChange={()=>select(item.id,row.id)}/><span><strong>{currency(row.cost)}</strong> · {row.document} · {row.sheet}, строка {row.source_line}{item.cost&&row.cost&&Number(item.cost)>0&&<small>Изменение: {((Number(row.cost)/Number(item.cost)-1)*100).toLocaleString('ru-RU',{maximumFractionDigits:1})}%</small>}<small>В источнике: {row.cost??'нет данных'} ₽{row.cost&&sixPlaces(row.cost)!==row.cost?' · сохраняется '+sixPlaces(row.cost)+' ₽':''}</small><small>{row.unit||'Единицу продажи нужно подтвердить'}{row.status==='applied'?' · уже сохранено':row.status==='rejected'?' · отклонено':row.status==='proposed'?' · связь по старому артикулу требует подтверждения':''}</small>{row.status==='proposed'&&<small>Связь ещё не подтверждена.</small>}{!!row.issues.length&&<small>Проверить: {row.issues.join('; ')}</small>}</span></label>)}</div>{!!item.storefronts?.length&&<details><summary>Сведения витрин WB / Ozon</summary>{item.storefronts.map((row,index)=><p key={index}>{row.provider.toUpperCase()} · {row.sheet}, строка {row.source_line}: цена продажи {currency(row.selling_price)}. Себестоимости в витрине нет.</p>)}</details>}
     {item.candidates.filter(row=>row.status==='proposed').map(row=><Link key={row.id} href={'/finance/calculations/sources?source_row='+encodeURIComponent(row.id)}>Сверить строку «{row.sheet}», {row.source_line}</Link>)}
     {chosen[item.id]&&<><label>Единица продажи для {item.code}<input required maxLength={60} value={chosen[item.id].unit} onChange={event=>{setChosen({...chosen,[item.id]:{...chosen[item.id],unit:event.target.value}});setChecked(false)}} placeholder="Например, набор 6 штук"/></label><Button type="button" variant="ghost" onClick={()=>select(item.id,'')}>Убрать из группы</Button></>}
    </article>)}</div>
    {filtered.length>visible&&<Button type="button" variant="secondary" onClick={()=>setVisible(count=>count+15)}>Показать ещё 15 товаров</Button>}
    {!filtered.length&&<p className={s.empty}>Подходящих строк стоимости нет.</p>}
    {write&&<><div className={s.fieldGrid}><HelpField help={{id:'calculation.effective'}}>Дата действия группы<input type="date" required max={asOf} value={effective} onChange={event=>{setEffective(event.target.value);setChecked(false)}}/></HelpField><HelpField help={{id:'calculation.source-ref'}}>Основание подтверждения группы<input required minLength={3} maxLength={1000} value={note} onChange={event=>{setNote(event.target.value);setChecked(false)}} placeholder="Документ, проверенные даты и единицы"/></HelpField></div><HelpField help={{id:'calculation.cost-state'}} className={s.check}><input type="checkbox" checked={checked} onChange={event=>setChecked(event.target.checked)}/>Источники, комплектация и дата выбранных товаров проверены</HelpField></>}
   </fieldset>
   {save.error&&<ErrorState error={save.error}/>}
   {save.isSuccess?<p role="status" className={s.notice}>Подтверждено товаров: {save.data.total}. Стоимость сохранена с источниками и датой.</p>:write&&<Button type="submit" disabled={save.isPending||(!ready&&!attempt)}>{save.isPending?'Сохраняем группу…':attempt?'Повторить тот же запрос':'Подтвердить выбранные'}</Button>}
   {attempt&&!save.isPending&&<Button type="button" variant="secondary" onClick={()=>{setAttempt(null);setChosen({});setChecked(false);save.reset();void review.refetch()}}>Начать новую сверку</Button>}
  </GuardedForm>
 </section>;
}
