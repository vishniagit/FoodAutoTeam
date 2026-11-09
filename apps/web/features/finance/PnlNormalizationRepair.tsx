'use client';
import {useState} from 'react';
import {useMutation,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Button,ErrorState} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {helpMoney} from '../../lib/contextHelp';
import {monthName,type PnlReport} from './pnl';
import styles from './Pnl.module.css';

type RepairPreview={preview_hash:string;summary:{checked_rows:number;stale_rows:number;legacy_rows:number;delta:string;months:Record<string,string>;errors:unknown[]}};
export const normalizationErrors=(errors:unknown)=>Array.isArray(errors)?errors.length:typeof errors==='number'?errors:errors?1:0;
export function PnlNormalizationRepair({data}:{data:PnlReport}){
 const normalization=data.readiness?.sources.normalization;
 if(!data.can_transition||!normalization||!normalization.stale_rows&&!normalizationErrors(normalization.errors))return null;
 return <RepairDialog data={data}/>;
}
function RepairDialog({data}:{data:PnlReport}){
 const [open,setOpen]=useState(false),client=useQueryClient();
 const range={since:data.since,until:data.until};
 const preview=useMutation({mutationFn:()=>api<RepairPreview>('/pnl/source-normalization/preview','POST',range)});
 const apply=useMutation({mutationFn:()=>api<{id:string;replayed:boolean}>('/pnl/source-normalization/apply','POST',{...range,preview_hash:preview.data!.preview_hash}),onSuccess:()=>{
  setOpen(false);void client.invalidateQueries({queryKey:['pnl']});void client.invalidateQueries({queryKey:['pnl-period']});void client.invalidateQueries({queryKey:['pnl-validations']});
 }});
 const check=()=>{apply.reset();preview.reset();setOpen(true);preview.mutate()};
 return <><Button id="pnl-normalization" type="button" variant="secondary" disabled={apply.isPending} onClick={check}>Предпросмотр пересчёта исходников</Button>
 {apply.isSuccess&&<p role="status">Пересчёт применён. Отчёт обновляется; изменённые ручные основания требуют повторной сверки.</p>}
 <GuardedDialog open={open} title="Пересчёт исходников Яндекс Маркета" onOpenChange={value=>{if(!apply.isPending)setOpen(value)}}><div className={styles.stack}>
 <p>{monthName(data.month)}. Система повторно разбирает сохранённые исходники по текущим правилам учёта скидок и показывает изменения до применения.</p>
 {preview.isPending&&<p role="status">Сравнение исходников с сохранёнными строками…</p>}{preview.error&&<ErrorState error={preview.error} retry={()=>preview.mutate()}/>}
 {preview.data&&<><p>Проверено строк: {preview.data.summary.checked_rows}. С изменёнными суммами: {preview.data.summary.stale_rows}. С прежней версией разбора: {preview.data.summary.legacy_rows}.</p><p>Изменение выручки по исходникам: <strong>{helpMoney(preview.data.summary.delta)}</strong>.</p>
 <ul>{Object.entries(preview.data.summary.months).map(([month,delta])=><li key={month}>{monthName(month)}: {helpMoney(delta)}</li>)}</ul>
 <p>Сохранённые исходники и ручные суммы сохраняются. Закрытые срезы остаются зафиксированными. Подтверждение ручного ввода с изменившимся основанием потребуется повторно.</p>
 {!!normalizationErrors(preview.data.summary.errors)&&<p role="alert">Не удалось проверить исходники {normalizationErrors(preview.data.summary.errors)} строк. Применение недоступно; требуется разбор источника.</p>}
 <GuardedForm draft={preview.data.preview_hash} busy={apply.isPending} error={apply.error} onSubmit={()=>apply.mutateAsync()}><Button disabled={apply.isPending||!!apply.error||!!normalizationErrors(preview.data.summary.errors)||preview.data.summary.legacy_rows===0&&preview.data.summary.stale_rows===0}>{apply.isPending?'Применение…':'Применить проверенный пересчёт'}</Button>{apply.error&&<ErrorState error={apply.error}/>}</GuardedForm>
 <Button type="button" variant="ghost" disabled={apply.isPending||preview.isPending} onClick={check}>Повторить предпросмотр</Button></>}
 </div></GuardedDialog></>;
}
