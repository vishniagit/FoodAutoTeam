'use client';
import Link from 'next/link';
import {Select,DateInput} from '../../ui';
import type {PnlEditor} from './pnlEditor';
import styles from './Pnl.module.css';
export function PnlSettingsForm({editor}:{editor:PnlEditor}){
 const readonly=editor.readonly||editor.save.isPending;
 return (<section className={styles.settingsBody}><p>Учёт по начислению. Метод себестоимости: существующие версии на дату операции. Выплаты площадок и оплаты поставщикам сверяются отдельно от P&L.</p><div className={styles.fields}>
 <Select disabled={readonly} label="Доставка до МП и фулфилмент" value={editor.form.settings.delivery_treatment} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,delivery_treatment:e.target.value as typeof editor.form.settings.delivery_treatment}})}><option value="unconfirmed">Нужно подтвердить</option><option value="journal_opex">Отдельные расходы в журнале, вне себестоимости</option><option value="included_in_cogs">Уже включены в себестоимость проданных товаров</option></Select>
 <Select disabled={readonly} label="Учёт самовыкупов" value={editor.form.settings.self_buyouts} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,self_buyouts:e.target.value as typeof editor.form.settings.self_buyouts}})}><option value="unconfirmed">Нужно подтвердить</option><option value="as_source">Как в отчётах источников</option><option value="manual_adjusted">Учтена ручная корректировка по документу</option></Select>
 <label>Налоговый режим<input disabled={readonly} value={editor.form.settings.tax_regime} maxLength={200} placeholder="Указать по данным бухгалтера" onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,tax_regime:e.target.value}})}/></label>
 <Select disabled={readonly} label="Статус НДС" value={editor.form.settings.vat_status} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,vat_status:e.target.value as typeof editor.form.settings.vat_status}})}><option value="unknown">Не подтверждён</option><option value="payer">Плательщик НДС</option><option value="not_payer">Не плательщик НДС</option></Select>
 <label>Налоговая ставка, % (если подтверждена)<input disabled={readonly} type="number" min="0" max="100" step="0.0001" value={editor.form.settings.tax_rate} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,tax_rate:e.target.value}})}/></label>
 <label>Ставка НДС, % (если применима)<input disabled={readonly} type="number" min="0" max="100" step="0.0001" value={editor.form.settings.vat_rate} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,vat_rate:e.target.value}})}/></label>
 <DateInput label="Настройки действуют с" disabled={readonly} type="date" value={editor.form.settings.tax_effective_from} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,tax_effective_from:e.target.value}})}/>
 <label>Примечание к учёту<textarea disabled={readonly} maxLength={1000} value={editor.form.settings.accounting_note} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,accounting_note:e.target.value}})}/></label></div>
 <p className="fat-muted">Ставки сохраняются как основание учёта и не запускают автоматический налоговый расчёт. Начисленные налоги месяца укажите отдельной строкой по расчёту бухгалтера.</p>
 <label className={styles.check}><input disabled={readonly} type="checkbox" checked={editor.form.settings.business_expenses_confirmed} onChange={e=>editor.change({...editor.form,settings:{...editor.form.settings,business_expenses_confirmed:e.target.checked}})}/>Все расходы этого месяца внесены в журнал и проверены</label>
 <p className="fat-muted">Подтверждение полноты не заменяет разнесение операций. <Link className="fat-link" href="/finance/expenses">Открыть журнал расходов</Link></p></section>);
}
