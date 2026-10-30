'use client';

import {useState} from 'react';
import {currency} from './calculations';
import s from './CalculationCenter.module.css';

type Candidate={sheet:string;line:number;name:string;cost:string;conflict:boolean};
type Product={code:string;name:string;current:string|null;candidates:Candidate[]};
type Check={kind:string;sheet:string;line:number;code:string;message:string;reported?:string;reviewed?:string};
export type WorkbookReview={active:number;missing:Product[];changed:Product[];unmatched:{line:number;code:string;name:string}[];checks:Check[];formula_errors:{sheet:string;count:number}[];note:string};

export function UnitCostWorkbookReview({review}:{review:WorkbookReview}){
 const [visible,setVisible]=useState(15);
 const groups=Object.entries(review.checks.reduce<Record<string,number>>((result,item)=>({...result,[item.kind]:(result[item.kind]??0)+1}),{}));
 const labels:Record<string,string>={ads_omitted:'Реклама вне прибыли',ads_rate:'Расхождения ставки рекламы',missing_fulfillment:'Не заполнен фулфилмент',overhead_reference:'Ошибки распределения общих расходов',bundle_components:'Требуют сверки компоненты наборов'};
 return <div className={s.panel} aria-label="Сверка всей книги">
  <p><strong>Сверка всей книги</strong> · активных товаров {review.active} · без себестоимости {review.missing.length} · изменённых цен {review.changed.length}</p>
  <p className={s.muted}>{review.note}</p>
  {review.changed.length>0&&<details><summary>Изменённые цены: {review.changed.length}</summary><ul>{review.changed.map(item=><li key={item.code}>{item.name} · {item.code}: сейчас {currency(item.current)}; {item.candidates.map((c,i)=><span key={i}>{c.sheet}, строка {c.line}: {currency(c.cost)}{c.conflict?' — конфликт комплектаций':''}; </span>)}</li>)}</ul></details>}
  <details><summary>Товары без себестоимости: {review.missing.length}</summary><ul>{review.missing.map(item=><li key={item.code}><strong>{item.name}</strong> · {item.code}<ul>{item.candidates.length?item.candidates.map((c,i)=><li key={i}>{c.sheet}, строка {c.line}: {currency(c.cost)} · {c.name}{c.conflict?' — конфликт комплектаций':''}</li>):<li>Нет цены с точным кодом. Требуется сверка источника и единицы товара.</li>}</ul></li>)}</ul></details>
  {review.unmatched.length>0&&<details><summary>Не найдены коды основного листа: {review.unmatched.length}</summary><ul>{review.unmatched.map(item=><li key={item.line}>{item.code} · {item.name} · строка {item.line}</li>)}</ul></details>}
  {groups.length>0&&<details><summary>Проверка расчётов: {review.checks.length} замечаний</summary><ul>{groups.map(([kind,count])=><li key={kind}>{labels[kind]??kind}: {count}</li>)}</ul><ul>{review.checks.slice(0,visible).map((item,i)=><li key={i}>{item.sheet}, строка {item.line}{item.code?' · '+item.code:''}: {item.message}{item.reviewed!==undefined&&<> В таблице {currency(item.reported)}; {item.kind==='bundle_components'?'сумма отдельных компонентов':'после учёта рекламы'} {currency(item.reviewed)}.</>}</li>)}</ul>{visible<review.checks.length&&<button type="button" onClick={()=>setVisible(n=>n+30)}>Показать ещё замечания</button>}</details>}
  {review.formula_errors.length>0&&<details><summary>Ошибки формул по листам</summary><ul>{review.formula_errors.map(item=><li key={item.sheet}>{item.sheet}: {item.count}</li>)}</ul><p className={s.muted}>Показаны сохранённые результаты XLSX. Формулы не выполняются; замечания не меняют исходный файл.</p></details>}
 </div>;
}
