'use client';
import Link from 'next/link';
import {money,number} from '../../lib/format';
import styles from './ReplenishmentDetails.module.css';

export type ProcurementFunding={unit_cost:string|null;amount:string|null;source_ref:string|null;quote_id:string|null;unpaid:string;overdue_payments:string;unplanned_orders:number;currency:string};
export type ReplenishmentEvidence={
 own:{physical:number;available:number;unavailable:number;quarantined:number;expired:number;tracked:number;free:number;reserved_shipments:number;consistent:boolean;over_reserved:boolean};
 available_for_horizon:number;expiring_before_arrival:number;incoming:number;overdue:number;gross_need:number;net_need:string;early_gap:number;
 expected_on:string;horizon_until:string;order_by:string|null;warehouse_as_of:string|null;blockers:string[];horizon_gap?:number;first_gap_on?:string|null;
 orders:{id:string;status:string;outstanding:number;expected_on:string;overdue:boolean;href:string;payment_current?:boolean;payments?:{day:string;label:string;remaining:string;overdue:boolean}[]}[];
 lots:{id:string;lot:string;remaining:number;expires_on:string;quarantined:boolean;usable:boolean}[];lots_total:number;
 channels:{key?:string;provider:string;account?:string|null;stock:number;daily:string;need:number;stockout_on:string|null}[];
};
const orderStatus:Record<string,string>={draft:'Черновик',approved:'Согласован',in_transit:'В пути'};
export function ReplenishmentDetails({pipeline:p,funding,quantity}:{pipeline:ReplenishmentEvidence;funding?:ProcurementFunding;quantity:number|null}){
 return <div className={styles.content}>
  <p>Расчёт до {p.horizon_until}. Все количества — в единицах каталога.</p>
  <dl className={styles.metrics}>
   <div><dt>Потребность площадок</dt><dd>{number(p.gross_need)} шт.</dd></div>
   <div><dt>Свободно на своём складе</dt><dd>{number(p.available_for_horizon)} шт.</dd></div>
   <div><dt>Поступит в срок</dt><dd>{number(p.incoming)} шт.</dd></div>
   <div><dt>Новый заказ с MOQ и упаковкой</dt><dd>{quantity===null?'Нужна проверка':number(quantity)+' шт.'}</dd></div>
  </dl>
  {p.blockers.map(message=><p className="fat-notice" key={message}>{message}</p>)}
  {p.early_gap>0&&<p className="fat-notice">До ожидаемой поставки {p.expected_on} может не хватить {number(p.early_gap)} шт. Проверьте ускорение поставки или отгрузку со своего склада.</p>}
  {quantity===null&&p.horizon_gap!=null&&p.horizon_gap>p.early_gap&&<p className="fat-notice">Между поставками возможен дефицит до {number(p.horizon_gap)} шт.{p.first_gap_on?' Начиная с '+p.first_gap_on+'.':''} Достаточный итоговый запас не закрывает этот разрыв по датам.</p>}
  {p.overdue>0&&<p className="fat-notice">Просрочено к получению {number(p.overdue)} шт. Этот товар не уменьшает новый заказ.</p>}
  <section><h3>Свой склад и годность</h3><p>Физически {number(p.own.physical)} шт.; недоступно {number(p.own.unavailable)}; в открытых планах отгрузок {number(p.own.reserved_shipments)}.</p>
   <p>Карантин {number(p.own.quarantined)} шт.; просрочено {number(p.own.expired)}; истекает до поставки {number(p.expiring_before_arrival)}.</p>
   <p className="fat-muted">{p.warehouse_as_of?'Последняя ведомость 1С: '+p.warehouse_as_of+'.':'Используется зарегистрированный внутренний остаток; дата ведомости 1С не установлена.'} Запас площадок рассчитывается отдельно.</p>
   <Link className="fat-link" href="/supply/warehouse">Сверить свой склад</Link>
  </section>
  {p.channels.length>0&&<section><h3>Потребность по площадкам и кабинетам</h3><ul className="fat-list">{p.channels.map(c=><li key={c.key??c.provider}><strong>{c.provider.toUpperCase()}{c.account?' · '+c.account:''}</strong> · остаток {number(c.stock)} шт. · потребность {number(c.need)} шт.{c.stockout_on&&' · запас до '+c.stockout_on}</li>)}</ul></section>}
  <section><h3>Открытые заказы</h3>{p.orders.length?<ul className="fat-list">{p.orders.map(o=><li key={o.id}><Link className="fat-link" href={o.href}>Заказ {o.id.slice(0,8)}</Link> · {orderStatus[o.status]??o.status} · осталось {number(o.outstanding)} шт. · {o.expected_on}{o.overdue?' · просрочен':''}
   {o.payments&&<div className="fat-muted">{o.payment_current?'Актуальный график оплаты':'График требует пересмотра'}{o.payments.map((payment,i)=><p key={i}>{payment.label}: {money(payment.remaining)} к {payment.day}{payment.overdue?' · срок прошёл':''}</p>)}</div>}
  </li>)}</ul>:<p className="fat-muted">Открытых заказов по товару нет.</p>}</section>
  {funding&&<section><h3>Деньги на закупку</h3><p>Новый заказ: <strong>{funding.amount===null?'нет подтверждённой оценки':money(funding.amount)}</strong>{funding.unit_cost!==null?' · '+money(funding.unit_cost)+' за единицу':''}.</p>
   {funding.source_ref&&<p className="fat-muted">Основание цены: {funding.source_ref}{funding.quote_id?' · полная стоимость по КП на это количество':''}.</p>}
   <p>Осталось по актуальным графикам: {money(funding.unpaid)}; из них с прошедшим сроком: {money(funding.overdue_payments)}.</p>
   {funding.unplanned_orders>0&&<p className="fat-notice">У {funding.unplanned_orders} открытых заказов нет актуального подтверждённого графика. Полная потребность в деньгах пока неизвестна.</p>}
   <Link className="fat-link" href="/finance/cashflow">Графики оплаты поставщикам</Link>
  </section>}
  {p.lots.length>0&&<section><h3>Партии</h3><ul className="fat-list">{p.lots.map(l=><li key={l.id}><Link className="fat-link" href={'/supply/lots?lot='+encodeURIComponent(l.id)}>{l.lot}</Link> · {number(l.remaining)} шт. · годен до {l.expires_on}{l.quarantined?' · карантин':!l.usable?' · недоступна':''}</li>)}</ul>{p.lots_total>p.lots.length&&<Link className="fat-link" href="/supply/lots">Все партии ({p.lots_total})</Link>}</section>}
 </div>;
}
