"""Frozen sources of internal DRY price/budget decisions; no external application."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select,text
from ..models import SKU
from ..workspace_models import ProductPolicy
from ..change_models import PriceChange, AdvertisingPolicy
from ..price_economics_models import PriceRecommendationEvidence
from . import price_economics


def source(db,tenant,sku_id,system,campaign=None,lock=False):
    # SQLite ignores FOR UPDATE: acquire its transaction write lock before reading sources.
    if lock and db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    query=select(SKU).where(SKU.tenant_id==tenant,SKU.id==sku_id)
    sku=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if sku is None:raise HTTPException(404,'Товар не найден')
    if campaign is None:
        economics_query=price_economics.policy_query(tenant,sku_id,system)
        db.scalar(economics_query.with_for_update() if lock else economics_query)
    if sku.status=='archived':raise HTTPException(422,'Товар архивный')
    sku_snapshot={'id':sku.id,'version':sku.version,'price':format(sku.price,'.2f'),'status':sku.status,'system':system}
    if campaign is None:
        query=select(ProductPolicy).where(ProductPolicy.tenant_id==tenant,ProductPolicy.sku_id==sku.id)
        policy=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
        if policy is None:raise HTTPException(422,'Сначала заполните ценовой коридор SKU')
        limits={key:format(getattr(policy,key),'.2f') for key in ('price_floor','price_ceiling','max_price_step_pct')}
        limits.update({'id':policy.id,'source':'internal_product_policy','external_tariffs_verified':False})
    else:
        query=select(AdvertisingPolicy).where(AdvertisingPolicy.tenant_id==tenant,AdvertisingPolicy.sku_id==sku.id,
            AdvertisingPolicy.system==system,AdvertisingPolicy.campaign==campaign)
        policy=db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
        if policy is None:raise HTTPException(422,'Сначала задайте подтверждённый командой рекламный бюджет и потолок')
        limits={'id':policy.id,'version':policy.version,'baseline_budget':format(policy.baseline_budget,'.2f'),
            'budget_ceiling':format(policy.budget_ceiling,'.2f'),'source_note':policy.source_note,
            'campaign':campaign,'budget_basis':'daily_RUB_manual','external_budget_verified':False}
    return sku_snapshot,limits


def current(db,row,lock=False):
    try:
        snapshot,limits=source(db,row.tenant_id,row.sku_id,row.system,
            None if isinstance(row,PriceChange) else row.campaign,lock=lock)
    except HTTPException:
        return False
    if isinstance(row,PriceChange):
        try:
            binding=economics_binding(db,row.tenant_id,row.sku_id,row.system,row.amount,row.economics_evidence_id,lock)
        except HTTPException:return False
        if binding:snapshot={**snapshot,'economics_binding':binding}
    return row.source_snapshot==snapshot and row.limits_snapshot==limits


def require_current(db,row):
    if not current(db,row,lock=True):raise HTTPException(409,'Товар или контрольные лимиты изменились; создайте новый предпросмотр')


def percentage(before,after):
    return (abs(after-before)*100/before).quantize(Decimal('.00000001')) if before else None


def economics_binding(db,tenant,sku_id,system,amount,evidence_id=None,lock=False):
    # Every writer uses SKU -> economics policy -> ProductPolicy.
    if lock and db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    if lock and not db.scalar(select(SKU.id).where(SKU.tenant_id==tenant,SKU.id==sku_id).with_for_update()):raise HTTPException(404,'Товар не найден')
    query=price_economics.policy_query(tenant,sku_id,system).execution_options(populate_existing=True)
    policy=db.scalar(query.with_for_update() if lock else query)
    if policy is None or not policy.enabled:
        if evidence_id:raise HTTPException(409,'Экономическая политика выключена; нужен новый непроверенный предпросмотр')
        return None
    if not evidence_id:raise HTTPException(409,'Включённой политике нужно свежее свидетельство экономики выбранной цены')
    evidence=db.scalar(select(PriceRecommendationEvidence).where(PriceRecommendationEvidence.id==evidence_id,PriceRecommendationEvidence.tenant_id==tenant,
        PriceRecommendationEvidence.sku_id==sku_id,PriceRecommendationEvidence.system==system))
    if evidence is None:raise HTTPException(404,'Свидетельство экономики не найдено')
    user={'id':'system:price-economics-validation','tenant_id':tenant,'roles':['head']}
    value=price_economics.preview(db,user,sku_id,system,lock=lock,target_price=evidence.source_snapshot.get('requested_price'))
    if evidence.policy_version!=policy.version or evidence.preview_hash!=value['preview_hash'] or evidence.source_hash!=value['source_hash'] or evidence.business_date.isoformat()!=value['business_date']:
        raise HTTPException(409,'Экономика цены изменилась; нужен новый предпросмотр и свидетельство')
    if value['result']['state']=='blocked':raise HTTPException(422,'Выбранная цена не проходит действующую экономическую проверку')
    if Decimal(value['result']['recommended_price'])!=amount:raise HTTPException(422,'Цена не совпадает с точной ценой экономического свидетельства')
    return {'evidence_id':evidence.id,'source_hash':evidence.source_hash,'preview_hash':evidence.preview_hash,'policy_version':evidence.policy_version,
        'business_date':evidence.business_date.isoformat(),'target_price':format(amount,'.2f'),'verification':'manual_economics_binding_not_external_verification'}


def require_external_economics(db,row):
    """Future adapters must call this even for approved legacy or disabled flows."""
    if not isinstance(row,PriceChange) or row.status!='approved' or not row.economics_evidence_id or not current(db,row,lock=True):
        raise HTTPException(409,'Внешняя запись требует текущей проверенной экономической привязки')
    return economics_binding(db,row.tenant_id,row.sku_id,row.system,row.amount,row.economics_evidence_id,True)


def visible_price_sources(result,user):
    from ..security import permissions
    if user and 'finance.read' in permissions(user):return result
    value=dict(result)
    source=value.get('source_snapshot') or {}
    allowed={'id','version','price','status','system'}
    value['source_snapshot']={key:source[key] for key in allowed if key in source}
    binding=source.get('economics_binding')
    if binding:
        value['source_snapshot']['economics_binding']={key:binding[key] for key in ('evidence_id','policy_version','business_date','target_price','verification') if key in binding}
    limits=value.get('limits_snapshot') or {}
    value['limits_snapshot']={key:limits[key] for key in ('price_floor','price_ceiling','max_price_step_pct','id','source','external_tariffs_verified') if key in limits}
    return value
