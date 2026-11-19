"""Supplier RFQs, correspondence and confidential quote versions."""
from alembic import op
import sqlalchemy as sa

revision = 'pp2a1b2c3d4e'
down_revision = 'pp1a1b2c3d4e'


def upgrade():
    op.create_table('supplier_idea_rfqs',
    sa.Column('brief_id', sa.String(), nullable=False),
    sa.Column('shortlist_id', sa.String(), nullable=False),
    sa.Column('candidate_id', sa.String(), nullable=False),
    sa.Column('candidate_name', sa.String(length=300), nullable=False),
    sa.Column('linked_rfq_id', sa.String(), nullable=True),
    sa.Column('target', sa.JSON(), nullable=False),
    sa.Column('idea_min_margin_pct', sa.Numeric(precision=8, scale=2), nullable=True),
    sa.Column('sample_units', sa.Integer(), nullable=True),
    sa.Column('deadline', sa.Date(), nullable=False),
    sa.Column('subject', sa.String(length=500), nullable=False),
    sa.Column('letter', sa.Text(), nullable=False),
    sa.Column('letter_hash', sa.String(length=64), nullable=False),
    sa.Column('actor', sa.String(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('request_key', sa.String(length=80), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['brief_id'], ['supplier_research_briefs.id'], ),
    sa.ForeignKeyConstraint(['candidate_id'], ['discovery_candidates.id'], ),
    sa.ForeignKeyConstraint(['linked_rfq_id'], ['rfq_requests.id'], ),
    sa.ForeignKeyConstraint(['shortlist_id'], ['supplier_research_shortlists.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'request_key', name='uq_idea_rfq_request')
    )
    op.create_index('ix_idea_rfq_brief', 'supplier_idea_rfqs', ['tenant_id', 'brief_id'], unique=False)
    op.create_index(op.f('ix_supplier_idea_rfqs_tenant_id'), 'supplier_idea_rfqs', ['tenant_id'], unique=False)
    op.create_index('uq_idea_rfq_active', 'supplier_idea_rfqs', ['brief_id', 'candidate_id'], unique=True, sqlite_where=sa.text("status IN ('draft', 'sent', 'answered')"), postgresql_where=sa.text("status IN ('draft', 'sent', 'answered')"))
    op.create_table('supplier_offer_versions',
    sa.Column('idea_rfq_id', sa.String(), nullable=True),
    sa.Column('rfq_id', sa.String(), nullable=True),
    sa.Column('candidate_id', sa.String(), nullable=False),
    sa.Column('attachment_id', sa.String(), nullable=True),
    sa.Column('linked_supplier_quote_id', sa.String(), nullable=True),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('source', sa.String(length=500), nullable=True),
    sa.Column('terms', sa.JSON(), nullable=False),
    sa.Column('document', sa.JSON(), nullable=True),
    sa.Column('finance', sa.JSON(), nullable=True),
    sa.Column('created_by', sa.String(), nullable=False),
    sa.Column('confirmed_by', sa.String(), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finance_by', sa.String(), nullable=True),
    sa.Column('finance_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('request_key', sa.String(length=80), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('(idea_rfq_id IS NULL) <> (rfq_id IS NULL)', name='ck_supplier_offer_one_parent'),
    sa.ForeignKeyConstraint(['attachment_id'], ['attachments.id'], ),
    sa.ForeignKeyConstraint(['candidate_id'], ['discovery_candidates.id'], ),
    sa.ForeignKeyConstraint(['idea_rfq_id'], ['supplier_idea_rfqs.id'], ),
    sa.ForeignKeyConstraint(['linked_supplier_quote_id'], ['supplier_quotes.id'], ),
    sa.ForeignKeyConstraint(['rfq_id'], ['rfq_requests.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('idea_rfq_id', 'revision', name='uq_supplier_offer_revision'),
    sa.UniqueConstraint('rfq_id', 'revision', name='uq_supplier_offer_existing_revision'),
    sa.UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_offer_request')
    )
    op.create_index(op.f('ix_supplier_offer_versions_tenant_id'), 'supplier_offer_versions', ['tenant_id'], unique=False)
    op.create_index('uq_supplier_offer_confirmed', 'supplier_offer_versions', ['idea_rfq_id'], unique=True, sqlite_where=sa.text("status = 'confirmed' AND idea_rfq_id IS NOT NULL"), postgresql_where=sa.text("status = 'confirmed' AND idea_rfq_id IS NOT NULL"))
    op.create_index('uq_supplier_offer_draft', 'supplier_offer_versions', ['idea_rfq_id'], unique=True, sqlite_where=sa.text("status = 'draft' AND idea_rfq_id IS NOT NULL"), postgresql_where=sa.text("status = 'draft' AND idea_rfq_id IS NOT NULL"))
    op.create_table('supplier_idea_rfq_events',
    sa.Column('rfq_id', sa.String(), nullable=False),
    sa.Column('offer_id', sa.String(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('party', sa.String(length=250), nullable=True),
    sa.Column('channel', sa.String(length=80), nullable=True),
    sa.Column('note', sa.String(length=1500), nullable=True),
    sa.Column('letter_hash', sa.String(length=64), nullable=True),
    sa.Column('actor', sa.String(), nullable=False),
    sa.Column('request_key', sa.String(length=80), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['offer_id'], ['supplier_offer_versions.id'], ),
    sa.ForeignKeyConstraint(['rfq_id'], ['supplier_idea_rfqs.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'request_key', name='uq_idea_rfq_event_request')
    )
    op.create_index('ix_idea_rfq_event_history', 'supplier_idea_rfq_events', ['rfq_id', 'occurred_at'], unique=False)
    op.create_index(op.f('ix_supplier_idea_rfq_events_tenant_id'), 'supplier_idea_rfq_events', ['tenant_id'], unique=False)

def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM supplier_idea_rfqs LIMIT 1')).scalar():
        raise RuntimeError('Нельзя удалить историю запросов и КП по идеям')
    if op.get_bind().execute(sa.text('SELECT 1 FROM supplier_offer_versions LIMIT 1')).scalar():
        raise RuntimeError('Нельзя удалить сохранённые версии КП')
    op.drop_table('supplier_idea_rfq_events')
    op.drop_table('supplier_offer_versions')
    op.drop_table('supplier_idea_rfqs')
