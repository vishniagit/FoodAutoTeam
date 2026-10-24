'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useMutation} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Badge,Button,ErrorState,Select} from '../../ui';
import {GuardedForm} from '../../ui/FormGuard';
import type {PnlReport} from './pnl';
import styles from './Pnl.module.css';
const draft=(data:PnlReport)=>({version:data.version,source_hash:data.source_hash,settings:{...data.settings,tax_rate:data.settings.tax_rate??'',vat_rate:data.settings.vat_rate??'',tax_effective_from:data.settings.tax_effective_from??''},lines:data.rows.map(row=>({code:row.code,...row.manual,amount:row.manual.amount??''}))});

export function PnlForm({data,saved,refresh}:{data:PnlReport;saved:(value:PnlReport)=>void;refresh:()=>void}){
 const [form,setForm]=useState(()=>draft(data));
 const save=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month,'PUT',{...form,settings:{...form.settings,tax_rate:form.settings.tax_rate||null,vat_rate:form.settings.vat_rate||null,tax_effective_from:form.settings.tax_effective_from||null},lines:form.lines.map(row=>({...row,amount:row.amount.trim()?row.amount.replace(/\s/g,'').replace(',','.'):null}))}),onSuccess:value=>{setForm(draft(value));saved(value)}});
 const readonly=!data.can_write||data.status==='closed';
 const changed=(next:typeof form)=>{save.reset();setForm(next)};
 const line=(code:string,values:Partial<(typeof form.lines)[number]>)=>changed({...form,lines:form.lines.map(row=>row.code===code?{...row,...values}:row)});
 const stale=data.source_hash!==form.source_hash||data.version!==form.version;
 return <GuardedForm draft={form} busy={save.isPending} clean={save.isSuccess} error={save.error} onSubmit={()=>save.mutateAsync()} className={styles.form}>
 {readonly&&<p className="fat-notice">{data.status==='closed'?'Месяц закрыт. Для изменения сначала откройте корректировку в разделе «Полнота».':'Форма доступна для просмотра. Для сохранения нужно право finance.write.'}</p>}
 <fieldset disabled={readonly}><section className="fat-panel"><h2>Основания расчёта</h2><p>Учёт по начислению. Метод себестоимости: существующие версии на дату операции. Выплаты площадок и оплаты поставщикам сверяются отдельно от P&L.</p><div className={styles.fields}>
 <Select label="Доставка до МП и фулфилмент" value={form.settings.delivery_treatment} onChange={e=>changed({...form,settings:{...form.settings,delivery_treatment:e.target.value as typeof form.settings.delivery_treatment}})}><option value="unconfirmed">Нужно подтвердить</option><option value="journal_opex">Отдельные расходы в журнале, вне себестоимости</option><option value="included_in_cogs">Уже включены в себестоимость проданных товаров</option></Select>
 <Select label="Учёт самовыкупов" value={form.settings.self_buyouts} onChange={e=>changed({...form,settings:{...form.settings,self_buyouts:e.target.value as typeof form.settings.self_buyouts}})}><option value="unconfirmed">Нужно подтвердить</option><option value="as_source">Как в отчётах источников</option><option value="manual_adjusted">Учтена ручная корректировка по документу</option></Select>
 <label>Налоговый режим<input value={form.settings.tax_regime} maxLength={200} placeholder="Указать по данным бухгалтера" onChange={e=>changed({...form,settings:{...form.settings,tax_regime:e.target.value}})}/></label>
 <Select label="Статус НДС" value={form.settings.vat_status} onChange={e=>changed({...form,settings:{...form.settings,vat_status:e.target.value as typeof form.settings.vat_status}})}><option value="unknown">Не подтверждён</option><option value="payer">Плательщик НДС</option><option value="not_payer">Не плательщик НДС</option></Select>
 <label>Налоговая ставка, % (если подтверждена)<input type="number" min="0" max="100" step="0.0001" value={form.settings.tax_rate} onChange={e=>changed({...form,settings:{...form.settings,tax_rate:e.target.value}})}/></label>
 <label>Ставка НДС, % (если применима)<input type="number" min="0" max="100" step="0.0001" value={form.settings.vat_rate} onChange={e=>changed({...form,settings:{...form.settings,vat_rate:e.target.value}})}/></label>
 <label>Настройки действуют с<input type="date" value={form.settings.tax_effective_from} onChange={e=>changed({...form,settings:{...form.settings,tax_effective_from:e.target.value}})}/></label>
 <label>Примечание к учёту<textarea maxLength={1000} value={form.settings.accounting_note} onChange={e=>changed({...form,settings:{...form.settings,accounting_note:e.target.value}})}/></label></div>
 <p className="fat-muted">Ставки сохраняются как основание учёта и не запускают автоматический налоговый расчёт. Начисленные налоги месяца укажите отдельной строкой по расчёту бухгалтера.</p>
 <label className={styles.check}><input type="checkbox" checked={form.settings.business_expenses_confirmed} onChange={e=>changed({...form,settings:{...form.settings,business_expenses_confirmed:e.target.checked}})}/>Все расходы этого месяца внесены в журнал и проверены</label>
 <p className="fat-muted">Подтверждение полноты не заменяет разнесение операций. <Link className="fat-link" href="/finance/expenses">Открыть журнал расходов</Link></p></section>
 <section className="fat-panel"><h2>Ручные суммы по статьям</h2><p>«Дополнить» прибавляет только сумму, которой ещё нет в системе. «Итог вручную» заменяет сумму этой статьи в P&L. Не добавляйте упаковку, фулфилмент или доставку повторно, если они уже включены в себестоимость.</p><p className="fat-muted">Команда и офис вводятся общей суммой без ФИО. Детализация ФОТ остаётся в защищённом журнале.</p>
 {data.rows.map(row=>{const input=form.lines.find(line=>line.code===row.code)!;return <details className={styles.line} key={row.code} open={input.mode!=='auto'||!row.auto.complete}><summary>{row.label} · из системы {row.auto.amount===null?'нет данных':helpMoney(row.auto.amount)} <Badge tone={row.complete?'success':'warning'}>{row.complete?'Подтверждено':'Проверить'}</Badge></summary><div className={styles.fields}>
 <Select label={row.label+' — способ заполнения'} value={input.mode} onChange={e=>line(row.code,{mode:e.target.value as typeof input.mode,amount:e.target.value==='auto'?'':input.amount,verified:false})}><option value="auto">Из системы</option><option value="add" disabled={row.auto.amount===null}>Дополнить вручную</option><option value="replace">Итог вручную</option></Select>
 {input.mode!=='auto'&&<><label>{row.label} — ручная сумма, ₽ за месяц<input required inputMode="decimal" value={input.amount} maxLength={22} onChange={e=>line(row.code,{amount:e.target.value,verified:false})}/></label><label>{row.label} — документ или основание<textarea required minLength={3} maxLength={1000} value={input.source_note} onChange={e=>line(row.code,{source_note:e.target.value,verified:false})}/></label><label className={styles.check}><input type="checkbox" checked={input.verified} onChange={e=>line(row.code,{verified:e.target.checked})}/>Сумма проверена по указанному источнику</label></>}
 </div><p className="fat-muted">{row.auto.source}</p><div className={styles.toolbar}><Link className="fat-link" href={row.auto.href+(row.auto.href.includes('/pnl')?'?month='+data.month:'')}>Открыть исходные данные</Link><Button type="button" variant="ghost" onClick={()=>line(row.code,{mode:'replace',amount:'0.00',source_note:'Отсутствие суммы за выбранный месяц подтверждено ответственным',verified:true})}>Подтвердить ноль: {row.label}</Button></div></details>})}</section>
 </fieldset>
 {stale&&<section className="fat-notice"><p>На сервере появились обновлённые данные. Введённые вами суммы сохранены в форме.</p>{data.version===form.version?<Button type="button" variant="secondary" onClick={()=>changed({...form,source_hash:data.source_hash})}>Принять обновлённые автоданные, сохранив ввод</Button>:<Button type="button" variant="secondary" onClick={()=>{if(window.confirm('Заменить введённые значения актуальной формой? Несохранённые правки будут сброшены.'))setForm(draft(data))}}>Перечитать актуальную форму</Button>}</section>}
 <div className={styles.toolbar}>{!readonly&&<Button disabled={save.isPending||stale}>Сохранить ручные данные</Button>}<Button type="button" variant="secondary" disabled={save.isPending} onClick={refresh}>Проверить обновления источников</Button></div>
 {save.error&&<ErrorState error={save.error}/>} {save.isSuccess&&<p role="status" className="fat-notice">Форма сохранена. Исходные отчёты и журнал не изменены.</p>}
 </GuardedForm>;
}
