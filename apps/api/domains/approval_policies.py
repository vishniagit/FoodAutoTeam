from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..approval_policy_models import ApprovalPolicy
from ..security import ROLES, db_session, permissions, require
from ..services import approval_objects as objects
from ..services.approval_gates import KINDS, policy_dict, requirements
from ..services.audit import log

router = APIRouter(prefix='/approval-policies', tags=['approval-policies'])


class PolicyInput(BaseModel):
    version: int = Field(ge=0)
    enabled: bool = False
    forbid_self_decision: bool | None = None
    roles: list[str] = Field(default_factory=lambda: ['head'], min_length=1, max_length=8)
    mode: Literal['sequential', 'parallel'] = 'sequential'
    amount_threshold: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    change_pct_threshold: Decimal | None = Field(default=None, gt=0, le=999999.99, max_digits=8, decimal_places=2)
    threshold_roles: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode='after')
    def validate_roles(self):
        combined = self.roles + self.threshold_roles
        if len(set(combined)) != len(combined) or len(combined) > 8 or any(r not in ROLES or r == 'viewer' for r in combined):
            raise ValueError('Укажите уникальные согласующие роли, кроме наблюдателя (до восьми)')
        if self.amount_threshold is not None and self.change_pct_threshold is not None:
            raise ValueError('Выберите один вид порога')
        if (self.amount_threshold is None and self.change_pct_threshold is None) != (not self.threshold_roles):
            raise ValueError('Для порога нужны сумма и дополнительные роли')
        return self


def check_kind(kind):
    if kind not in KINDS:
        raise HTTPException(404, 'Политика не найдена')


@router.get('')
def list_policies(response: Response, user=Depends(require('approvals.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    saved = {p.object_type: p for p in db.scalars(select(ApprovalPolicy).where(ApprovalPolicy.tenant_id == user['tenant_id']))}
    # Thresholds are configuration data available only to those who can configure policies.
    result = []
    for kind in KINDS:
        if not objects.can_read(kind, user): continue
        value = policy_dict(saved.get(kind), kind)
        value['allowed_roles'] = [role for role in ROLES if role != 'viewer' and objects.can_read(kind, {'roles': [role]})]
        if 'approvals.configure' not in permissions(user):
            value.pop('amount_threshold')
            value.pop('change_pct_threshold')
        result.append(value)
    return result


@router.put('/{kind}')
def save_policy(kind: str, body: PolicyInput, response: Response,
                user=Depends(require('approvals.configure')), db=Depends(db_session)):
    check_kind(kind)
    if kind=='expense_request' and (not body.enabled or 'head' not in body.roles):
        raise HTTPException(422,'Для расхода обязательно действующее согласование руководителя')
    if kind not in {'purchase_order','expense_request'} and body.amount_threshold is not None:
        raise HTTPException(422, 'Денежный порог поддерживается для заказа поставщику')
    if kind not in {'price_change','advertising_change'} and body.change_pct_threshold is not None:
        raise HTTPException(422,'Процентный порог поддерживается для цены и рекламного бюджета')
    incompatible = [r for r in body.roles + body.threshold_roles if not objects.can_read(kind, {'roles': [r]})]
    if incompatible:
        raise HTTPException(422, 'Роли без права чтения объекта: ' + ', '.join(incompatible))
    row = db.scalar(select(ApprovalPolicy).where(ApprovalPolicy.tenant_id == user['tenant_id'], ApprovalPolicy.object_type == kind))
    values = body.model_dump(exclude={'version'})
    if values['forbid_self_decision'] is None:
        values['forbid_self_decision'] = kind in ('price_change','expense_request','purchase_order')
    if row is None:
        if body.version != 0: raise HTTPException(409, 'Политика изменилась; обновите страницу')
        row = ApprovalPolicy(tenant_id=user['tenant_id'], object_type=kind, version=1, **values)
        db.add(row)
    else:
        result = db.execute(update(ApprovalPolicy).where(ApprovalPolicy.id == row.id,
            ApprovalPolicy.tenant_id == user['tenant_id'], ApprovalPolicy.version == body.version)
            .values(**values, version=body.version + 1), execution_options={'synchronize_session': False})
        if not result.rowcount: raise HTTPException(409, 'Политика изменилась; обновите страницу')
    log(db, user, 'approval.policy_updated', {'object_type': kind, **body.model_dump(mode='json'), 'version': body.version + 1})
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Политика уже создана; обновите страницу')
    db.refresh(row)
    response.headers['Cache-Control'] = 'no-store'
    return policy_dict(row)


@router.get('/{kind}/objects/{identity}')
def object_requirements(kind: str, identity: str, response: Response,
                        user=Depends(require('approvals.read')), db=Depends(db_session)):
    check_kind(kind)
    if not objects.can_read(kind, user): raise HTTPException(403)
    row = objects.object_row(db, kind, identity, user['tenant_id'])
    if not row: raise HTTPException(404)
    if kind=='expense_request' and row.is_payroll:
        from ..services.cash_ledger import payroll_required
        payroll_required(db,user)
    value = requirements(db, user['tenant_id'], kind, row)
    if 'approvals.configure' not in permissions(user) and not permissions(user) & {'finance.read', 'procurement.order.write'}:
        value.pop('amount', None)
        value.pop('amount_threshold', None)
    response.headers['Cache-Control'] = 'no-store'
    return {**value, 'object_version': objects.object_version(kind,row)}
