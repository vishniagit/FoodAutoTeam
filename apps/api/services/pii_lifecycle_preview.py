"""Read-only scoped copy inventory. Never a deletion plan or complete PII census."""
from datetime import timezone
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import String, LargeBinary, JSON, cast, func, select, exists, case, or_
from ..models import Task, now
from ..security import permissions
from ..workspace_models import Customer, Deal, CRMActivity, Review, Idea
from ..buyer_conversation_models import BuyerThread, BuyerMessage, BuyerThreadEvent
from ..review_analysis_models import ReviewAnalysis, ReviewIdeaLink

MAX_REFS = 100
MAX_SCANNED = 1000
MAX_BYTES = 2 * 1024 * 1024
JSON_LIMIT = 65536
RIGHTS = {'buyer_thread': 'reviews.read', 'review': 'reviews.read', 'crm_customer': 'crm.read'}


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    resource: Literal['buyer_thread', 'review', 'crm_customer']
    id: str = Field(min_length=1, max_length=100)
    purpose: str | None = Field(default=None, min_length=3, max_length=200)
    retention_days: StrictInt | None = Field(default=None, ge=1, le=36500)
    authority_ref: str | None = Field(default=None, min_length=3, max_length=200)

    @field_validator('id')
    @classmethod
    def identity(cls, value):
        if any(ord(c) < 33 for c in value):
            raise ValueError('Use an opaque record identifier')
        return value

    @field_validator('purpose', 'authority_ref')
    @classmethod
    def note(cls, value):
        if value is not None and (len(value.strip()) < 3 or any(ord(c) < 32 for c in value)):
            raise ValueError('Use a plain bounded declaration')
        return value.strip() if value else value


def byte_length(db, column):
    value = cast(column, String)
    return func.coalesce(func.octet_length(value) if db.get_bind().dialect.name == 'postgresql'
                         else func.length(cast(value, LargeBinary)), 0)


def valid_json(db, column):
    return func.json_valid(column) == 1 if db.get_bind().dialect.name == 'sqlite' else column.is_not(None)


def inventory(db, user, body: PreviewInput):
    # Check before any database call; no actor/financial payload participates.
    if RIGHTS[body.resource] not in permissions(user):
        raise HTTPException(403, 'Нет права читать выбранную категорию')
    tenant = user['tenant_id']
    instant = now()
    refs, counts, blockers = [], {}, []

    def collect(model, where, fields=(), immutable=False, cap=16000, identity=None):
        conditions = (model.tenant_id == tenant, *where)
        count, size = db.execute(select(func.count(), func.coalesce(func.sum(sum(
            (byte_length(db, field) for field in fields), 0)), 0)).select_from(model).where(*conditions)).one()
        if count > MAX_SCANNED or size > MAX_BYTES:
            blockers.append('source_bound_exceeded')
            return []
        # Bounds stay on the actual materializing query, not merely a preflight.
        bounds = [byte_length(db, field) <= cap for field in fields]
        bounds += [byte_length(db, model.id) <= 100, func.length(model.id) >= 1]
        for field in fields:
            if isinstance(field.type, JSON):
                if db.get_bind().dialect.name == 'sqlite':
                    parsed = case((valid_json(db, field), field), else_='null')
                    shape = func.json_type(parsed).in_(['object', 'array'])
                else:
                    from sqlalchemy.dialects.postgresql import JSONB
                    shape = func.jsonb_typeof(cast(field, JSONB)).in_(['object', 'array'])
                bounds.append(or_(field.is_(None), shape) if field.nullable else shape)
        bounded_count = db.scalar(select(func.count()).select_from(model).where(*conditions, *bounds))
        if bounded_count != count:
            blockers.append('payload_bound_exceeded')
            return []
        if len(refs) + count > MAX_REFS:
            blockers.append('reference_bound_exceeded')
            return []
        rows = db.execute(select(model.id, model.created_at).where(*conditions, *bounds)
                          .order_by(model.created_at, model.id).limit(MAX_REFS + 1)).all()
        if len(rows) != count:
            blockers.append('source_changed_during_read')
            return []
        if identity is not None and not rows:
            raise HTTPException(404, 'Запись недоступна')
        counts[model.__tablename__] = len(rows)
        for row in rows:
            stamp = row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at.astimezone(timezone.utc)
            if stamp > instant or stamp.year < 2000:
                blockers.append('source_date_unknown')
            refs.append({'resource': model.__tablename__, 'id': row.id, 'registered_at': stamp.isoformat(),
                         'immutable_payload': immutable})
        return [row.id for row in rows]

    if body.resource == 'buyer_thread':
        collect(BuyerThread, (BuyerThread.id == body.id,), (BuyerThread.draft, BuyerThread.source_ref, BuyerThread.sla), cap=JSON_LIMIT, identity=body.id)
        collect(BuyerMessage, (BuyerMessage.thread_id == body.id,), (BuyerMessage.text, BuyerMessage.source_ref), immutable=True)
        collect(BuyerThreadEvent, (BuyerThreadEvent.thread_id == body.id,), (BuyerThreadEvent.snapshot,), immutable=True, cap=JSON_LIMIT)
        categories = ['free_text', 'source_reference', 'event_snapshot']
        unresolved = ['audit_free_text_not_scanned', 'backup_copies_not_scanned', 'unstructured_external_references_not_scanned']
    elif body.resource == 'crm_customer':
        collect(Customer, (Customer.id == body.id,), (Customer.name, Customer.email, Customer.phone, Customer.note), identity=body.id)
        deals = collect(Deal, (Deal.customer_id == body.id,), (Deal.title, Deal.loss_reason))
        # Parent chains are checked again inside each actual query.
        owned_deals = select(Deal.id).where(Deal.tenant_id == tenant, Deal.customer_id == body.id, Deal.id.in_(deals))
        activities = collect(CRMActivity, (CRMActivity.deal_id.in_(owned_deals),), (CRMActivity.text,))
        if 'tasks.read' in permissions(user):
            from .task_visibility import task_predicates
            financial_scope = () if 'finance.read' in permissions(user) else (Task.role != 'finance',)
            collect(Task, (*task_predicates(user), *financial_scope, Task.object_ref.in_(activities), Task.source == 'crm_followup'), (Task.title, Task.checklist, Task.sla_snapshot), cap=JSON_LIMIT)
        else:
            blockers.append('related_task_scope_not_authorized')
        categories = ['contact_fields', 'customer_name', 'free_text', 'copied_task_title']
        unresolved = ['audit_stage_reason_not_scanned', 'backup_copies_not_scanned', 'other_unstructured_task_references_not_scanned']
        if 'finance.read' not in permissions(user):
            unresolved.append('finance_task_scope_not_authorized_not_inspected')
    else:
        collect(Review, (Review.id == body.id,), (Review.text, Review.draft, Review.source_id), identity=body.id)
        # Membership query inspects registered JSON in the DB; no text JSON is transferred.
        total, oversized = db.execute(select(func.count(), func.coalesce(func.sum(
            byte_length(db, ReviewAnalysis.input_snapshot) + byte_length(db, ReviewAnalysis.result_snapshot)), 0))
            .where(ReviewAnalysis.tenant_id == tenant)).one()
        if total > MAX_SCANNED or oversized > MAX_BYTES:
            blockers.append('analysis_source_bound_exceeded')
            analyses = []
        else:
            shape = valid_json(db, ReviewAnalysis.input_snapshot)
            if db.get_bind().dialect.name == 'sqlite':
                parsed = case((shape, ReviewAnalysis.input_snapshot), else_='{}')
                shape = shape & (func.json_type(parsed, '$.reviews') == 'array')
            else:
                from sqlalchemy.dialects.postgresql import JSONB
                shape = shape & (func.jsonb_typeof(cast(ReviewAnalysis.input_snapshot, JSONB)['reviews']) == 'array')
            safe = (shape, byte_length(db, ReviewAnalysis.input_snapshot) <= JSON_LIMIT,
                    byte_length(db, ReviewAnalysis.result_snapshot) <= JSON_LIMIT)
            if db.scalar(select(func.count()).select_from(ReviewAnalysis).where(ReviewAnalysis.tenant_id == tenant, *safe)) != total:
                blockers.append('analysis_shape_or_payload_unknown')
                analyses = []
            else:
                # CASE also guards a racing invalid/oversized row inside the actual membership expression.
                safe_source = case((shape & (byte_length(db, ReviewAnalysis.input_snapshot) <= JSON_LIMIT),
                                    cast(ReviewAnalysis.input_snapshot, String)), else_='{"reviews":[]}')
                if db.get_bind().dialect.name == 'sqlite':
                    entries = func.json_each(safe_source, '$.reviews').table_valued('key', 'value')
                    entry = case((func.json_valid(entries.c.value) == 1, entries.c.value), else_='{}')
                    membership = exists(select(1).select_from(entries).where(func.json_extract(entry, '$.id') == body.id))
                else:
                    entries = func.jsonb_array_elements(cast(safe_source, JSONB)['reviews']).table_valued('value')
                    membership = exists(select(1).select_from(entries).where(entries.c.value.op('->>')('id') == body.id))
                analyses = collect(ReviewAnalysis, (*safe, membership),
                                   (ReviewAnalysis.input_snapshot, ReviewAnalysis.result_snapshot), immutable=True, cap=JSON_LIMIT)
        if analyses and 'ideas.read' in permissions(user):
            parent = select(Idea.id).where(Idea.tenant_id == tenant)
            collect(ReviewIdeaLink, (ReviewIdeaLink.analysis_id.in_(analyses), ReviewIdeaLink.idea_id.in_(parent)), immutable=True)
        elif analyses:
            blockers.append('related_idea_scope_not_authorized')
        categories = ['free_text', 'analysis_snapshot_and_quote', 'manual_source_identifier']
        unresolved = ['idea_concept_copies_not_scanned', 'audit_free_text_not_scanned', 'backup_copies_not_scanned']

    missing = [field for field in ('purpose', 'retention_days', 'authority_ref') if getattr(body, field) is None]
    return {'resource': body.resource, 'id': body.id, 'as_of': instant.isoformat(),
            'state': 'insufficient' if blockers else 'scoped_inventory',
            'counts': None if blockers else counts, 'references': [] if blockers else refs,
            'categories_basis': 'registered_field_schema_not_detected_personal_entities', 'categories': categories,
            'complete_within_supported_scope': not blockers, 'lifecycle_graph_complete': False,
            'payload_integrity': 'not_checked_metadata_inventory_only',
            'blockers': sorted(set(blockers)), 'unresolved_scopes': unresolved,
            'declaration': {'state': 'unknown' if missing else 'manually_declared_unverified', 'missing_fields': missing},
            'policy': {'enabled': False, 'persisted': False, 'automatic_cleanup': False},
            'deletion_supported': False, 'execution_eligible': False, 'external_writes': 0,
            'limits': {'references': MAX_REFS, 'scanned_rows_per_resource': MAX_SCANNED, 'source_bytes': MAX_BYTES},
            'limitations': ['No text, contacts, amounts or private source hashes returned',
                            'Read inventory is not deletion or legal/company acceptance',
                            'Regex masks do not guarantee anonymity or measured 98 percent recall']}
