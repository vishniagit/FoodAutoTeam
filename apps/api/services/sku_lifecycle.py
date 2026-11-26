"""Switching products off and on: «Пауза» (temporary, with a return date) and
«Выведен» (archive). A switched-off product leaves operational work — attention,
hints, automatic tasks, autopilot, purchasing and price actions — while sales,
P&L and history keep it."""
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from . import calc_settings
from ..models import SKU, SkuStatusEvent

OFF = ("paused", "archived")
REASONS = {
    "discontinued": "Выведен из ассортимента",
    "season": "Сезонность",
    "no_supply": "Нет сырья или поставки",
    "card_rework": "Переделка карточки",
    "low_sales": "Низкие продажи",
    "quality": "Качество или претензии",
    "supplier": "Проблема с поставщиком",
    "marketplace_block": "Блокировка на площадке",
    "other": "Другое",
}
LABELS = {"active": "Активен", "draft": "Черновик", "paused": "Пауза", "archived": "Выведен"}


def working(column=SKU.status):
    """SQL condition: the product takes part in operational work."""
    return column.not_in(OFF)


def is_off(status):
    return status in OFF


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def _previous(db, sku):
    """Status a paused product returns to (active or draft)."""
    # Extending a pause records paused → paused; skip those to find the working status.
    last = db.scalar(select(SkuStatusEvent.from_status).where(SkuStatusEvent.tenant_id == sku.tenant_id,
        SkuStatusEvent.sku_id == sku.id, SkuStatusEvent.to_status == "paused",
        SkuStatusEvent.from_status.in_(("active", "draft"))).order_by(SkuStatusEvent.created_at.desc()).limit(1))
    return last if last in ("active", "draft") else "active"


def reasons(db, tenant):
    stored = json.loads(calc_settings.get(db, tenant, 'catalog.lifecycle_reasons'))
    return {code: {'id': code, 'label': entry.get('label', REASONS.get(code, code)).strip(),
                   'hidden': entry.get('hidden', False), 'action': entry.get('action'),
                   'resume_days': entry.get('resume_days'), 'system': code in REASONS}
            for code in dict.fromkeys((*REASONS, *stored)) if (entry := stored.get(code, {})) or code in REASONS}


def reason_label(sku):
    return sku.status_reason_label or REASONS.get(sku.status_reason)


def validate(status, reason, note, resume_on, allowed=REASONS):
    if status not in ("active", "paused", "archived"):
        raise HTTPException(422, "Неизвестный статус товара")
    if status in OFF and reason not in allowed:
        raise HTTPException(422, "Укажите причину отключения")
    if reason == "other" and not (note or "").strip():
        raise HTTPException(422, "Для причины «Другое» напишите комментарий")
    if resume_on is not None:
        if status != "paused":
            raise HTTPException(422, "Дата возврата указывается только для паузы")
        if resume_on < today():
            raise HTTPException(422, "Дата возврата уже прошла")


def change(db, user, ids, status, reason=None, note=None, resume_on=None, *, audit_context=None):
    """Bulk status change. Returns what actually happened to each product."""
    from .audit import log
    from .fill_v2 import settle_tasks
    from .operations import claim
    from ..domains.catalog import invalidate_approvals
    available = reasons(db, user['tenant_id'])
    allowed = {code for code, entry in available.items() if not entry['hidden']}
    if (audit_context or {}).get('source') == 'catalog_matrix':
        allowed.update(REASONS)
    validate(status, reason, note, resume_on, allowed)
    label = available[reason]['label'] if reason in available and status in OFF else None
    note = (note or "").strip()[:500] or None
    ids = list(dict.fromkeys(ids))
    rows = list(db.scalars(select(SKU).where(SKU.tenant_id == user["tenant_id"], SKU.id.in_(ids)).order_by(SKU.id).with_for_update()))
    if len(rows) != len(ids):
        raise HTTPException(404, "Часть товаров не найдена")
    items, changed = [], 0
    for sku in rows:
        before = sku.status
        if status == "active":
            if before not in OFF:
                items.append({"id": sku.id, "status": before, "changed": False}); continue
            # A paused product comes back as it was; an archived one comes back as a
            # draft and becomes working through approval, as before.
            target = _previous(db, sku) if before == "paused" else "draft"
        else:
            target = status
            if before == target and sku.status_reason == reason and sku.status_note == note and sku.resume_on == resume_on:
                items.append({"id": sku.id, "status": before, "changed": False}); continue
        claim(db, sku, sku.version)
        sku.status = target
        sku.status_reason, sku.status_note, sku.resume_on = (reason, note, resume_on) if target in OFF else (None, None, None)
        sku.status_reason_label = label
        detail = {"id": sku.id, "code": sku.code, "from": before, "to": target, "reason": reason, "note": note,
                  "reason_label": label, "resume_on": resume_on.isoformat() if resume_on else None, **(audit_context or {})}
        if target in OFF and before not in OFF:
            invalidate_approvals(db, sku, user)
            cancelled, stopped = settle_tasks(db, user, sku)
            detail |= {"tasks_cancelled": cancelled, "schedules_stopped": stopped}
        action = {"paused": "catalog.paused", "archived": "catalog.archived"}.get(target, "catalog.restored")
        log(db, user, action, detail)
        db.add(SkuStatusEvent(tenant_id=sku.tenant_id, sku_id=sku.id, from_status=before, to_status=target,
            reason=reason if target in OFF else None, reason_label=label, note=note, resume_on=resume_on if target == "paused" else None,
            actor=user["id"], actor_name=(user.get("name") or "")[:200]))
        changed += 1
        items.append({"id": sku.id, "status": target, "changed": True})
    return {"changed": changed, "items": items}


def history(db, tenant, sku_id, limit=50):
    rows = db.scalars(select(SkuStatusEvent).where(SkuStatusEvent.tenant_id == tenant, SkuStatusEvent.sku_id == sku_id)
        .order_by(SkuStatusEvent.created_at.desc()).limit(limit))
    return [{"at": r.created_at, "from": r.from_status, "to": r.to_status, "from_label": LABELS.get(r.from_status, r.from_status),
             "to_label": LABELS.get(r.to_status, r.to_status), "reason": r.reason, "reason_label": r.reason_label or REASONS.get(r.reason),
             "note": r.note, "resume_on": r.resume_on, "actor": r.actor_name or r.actor} for r in rows]


def state(sku):
    return {"status": sku.status, "label": LABELS.get(sku.status, sku.status), "off": is_off(sku.status),
            "reason": sku.status_reason, "reason_label": reason_label(sku), "note": sku.status_note,
            "resume_on": sku.resume_on}


def candidates(db, tenant, days=None):
    """Working products without sales for `days` days and without stock, plus
    paused products whose return date has come."""
    from ..report_models import FactSKUDay
    days = calc_settings.get(db, tenant, 'catalog.idle_days') if days is None else days
    since = today() - timedelta(days=days)
    last_sale = dict(db.execute(select(FactSKUDay.sku_id, func.max(FactSKUDay.day)).where(FactSKUDay.tenant_id == tenant,
        FactSKUDay.sku_id.is_not(None), FactSKUDay.units > 0).group_by(FactSKUDay.sku_id)).all())
    idle = []
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status == "active", SKU.is_component.is_(False)).order_by(SKU.name)):
        sold = last_sale.get(sku.id)
        if (sold is None or sold < since) and (sku.stock or 0) <= 0:
            idle.append({"id": sku.id, "code": sku.code, "name": sku.name, "last_sale": sold, "stock": sku.stock or 0})
    due = [{"id": s.id, "code": s.code, "name": s.name, "resume_on": s.resume_on, "reason_label": reason_label(s)}
           for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status == "paused", SKU.resume_on.is_not(None),
               SKU.resume_on <= today()).order_by(SKU.resume_on, SKU.name))]
    return {"days": days, "idle": idle, "resume_due": due}
