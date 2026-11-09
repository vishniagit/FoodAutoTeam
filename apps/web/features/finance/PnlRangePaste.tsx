'use client';
import {useState} from 'react';
import {Button} from '../../ui';
import {GuardedDialog} from '../../ui/FormGuard';
import {helpMoney} from '../../lib/contextHelp';
import {cents,exactInput} from './pnlMath';
import type {PnlEditor} from './pnlEditor';
import type {PnlRow} from './pnl';
import styles from './Pnl.module.css';

export type RangePaste={rows:PnlRow[];text:string};
export function rangeRows(input:RangePaste){
 if(input.text.length>1024*1024||input.text.split('\n').length>1000)return [{row:undefined,amount:'',note:'',error:'Вставьте не больше 1000 строк и 1 МБ за раз'}];
 return input.text.replace(/\r/g,'').replace(/\n$/,'').split('\n').map((line,index)=>{
  const [amount='',note='',...extra]=line.split('\t'),row=input.rows[index],value=exactInput(amount);
  return {row,amount:value,note:note.trim(),error:!row?'Диапазон выходит за список статей':extra.length?'Вставьте одну колонку сумм или две: сумма и основание':cents(value)===null?'Сумма не распознана':null};
 });
}
export function PnlRangePaste({input,editor,close}:{input:RangePaste;editor:PnlEditor;close:()=>void}){
 const [replace,setReplace]=useState(false),rows=rangeRows(input),valid=rows.filter(item=>!item.error);
 const overwrites=valid.some(item=>!!item.row?.custom||editor.form.lines.find(line=>line.code===item.row?.code)?.mode!=='auto');
 const apply=()=>{if(!valid.length||overwrites&&!replace)return;editor.bulk(valid.map(item=>({code:item.row!.code,values:{mode:'replace',amount:item.amount,source_note:item.note||'Вставка диапазона из таблицы',verified:false,allocation:null}})));close()};
 return <GuardedDialog open title="Предпросмотр диапазона" onOpenChange={open=>{if(!open)close()}} side><div className={styles.articleManager}><p>Суммы распределены по видимым статьям, начиная с выбранной. Итоги пропускаются. После переноса проверьте основания и сохраните месяц.</p><ol className={styles.pastePreview}>{rows.map((item,index)=><li key={index}><strong>{item.row?.label??'Лишняя строка'}</strong><span>{item.error?<span className={styles.fieldError}>{item.error}</span>:helpMoney(item.amount)}</span><small>{item.note||'Вставка диапазона из таблицы'}</small></li>)}</ol>{overwrites&&<label className={styles.check}><input type="checkbox" checked={replace} onChange={event=>setReplace(event.target.checked)}/>Я проверил замену существующих ручных сумм</label>}<Button type="button" disabled={!valid.length||overwrites&&!replace||editor.save.isPending} onClick={apply}>Перенести в черновик: {valid.length}</Button><p className={styles.muted}>Отметки проверки сняты. На сервер ничего не записывается.</p></div></GuardedDialog>;
}
