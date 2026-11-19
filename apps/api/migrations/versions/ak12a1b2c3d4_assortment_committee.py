"""AK12: admission, committee policy, meetings and immutable decision evidence."""
from alembic import op
import sqlalchemy as sa

revision = 'ak12a1b2c3d4'
down_revision = 't24a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.add_column('ideas', sa.Column('committee_managed', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table('assortment_committee_policies',
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.Column('author', sa.String(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'version')
    )
    op.create_index(op.f('ix_assortment_committee_policies_tenant_id'), 'assortment_committee_policies', ['tenant_id'], unique=False)
    op.create_table('idea_committee_cases',
    sa.Column('idea_id', sa.String(), nullable=False),
    sa.Column('idea_version', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.String(), nullable=False),
    sa.Column('triage_by', sa.String(), nullable=True),
    sa.Column('triage_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('admitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('research_ref', sa.String(), nullable=True),
    sa.Column('snapshot_id', sa.String(), nullable=True),
    sa.Column('reviews', sa.JSON(), nullable=False),
    sa.Column('filter_result', sa.String(length=20), nullable=True),
    sa.Column('reason', sa.String(length=2000), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['idea_id'], ['ideas.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'idea_id')
    )
    op.create_index('ix_committee_queue', 'idea_committee_cases', ['tenant_id', 'state', 'admitted_at'], unique=False)
    op.create_index(op.f('ix_idea_committee_cases_tenant_id'), 'idea_committee_cases', ['tenant_id'], unique=False)
    op.create_table('assortment_material_snapshots',
    sa.Column('case_id', sa.String(), nullable=False),
    sa.Column('idea_version', sa.Integer(), nullable=False),
    sa.Column('research_ref', sa.String(), nullable=False),
    sa.Column('shortlist_ref', sa.String(), nullable=True),
    sa.Column('policy_version', sa.Integer(), nullable=True),
    sa.Column('schema_version', sa.Integer(), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['case_id'], ['idea_committee_cases.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_assortment_material_snapshots_case_id'), 'assortment_material_snapshots', ['case_id'], unique=False)
    op.create_index(op.f('ix_assortment_material_snapshots_tenant_id'), 'assortment_material_snapshots', ['tenant_id'], unique=False)
    op.create_table('assortment_meetings',
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('extraordinary', sa.Boolean(), nullable=False),
    sa.Column('chair_subject', sa.String(), nullable=True),
    sa.Column('secretary_subject', sa.String(), nullable=True),
    sa.Column('replacements', sa.JSON(), nullable=False),
    sa.Column('selected_case_ids', sa.JSON(), nullable=True),
    sa.Column('policy_version', sa.Integer(), nullable=True),
    sa.Column('policy_snapshot', sa.JSON(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_assortment_meetings_tenant_id'), 'assortment_meetings', ['tenant_id'], unique=False)
    op.create_index('ix_committee_meeting_start', 'assortment_meetings', ['tenant_id', 'starts_at'], unique=False)
    op.create_index('uq_committee_weekly_draft', 'assortment_meetings', ['tenant_id'], unique=True, postgresql_where=sa.text("state = 'draft' AND NOT extraordinary"), sqlite_where=sa.text("state = 'draft' AND NOT extraordinary"))
    op.create_table('assortment_meeting_members',
    sa.Column('meeting_id', sa.String(), nullable=False),
    sa.Column('seat_id', sa.String(), nullable=False),
    sa.Column('employee_id', sa.String(), nullable=False),
    sa.Column('subject', sa.String(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('roles', sa.JSON(), nullable=False),
    sa.Column('voting', sa.Boolean(), nullable=False),
    sa.Column('chair', sa.Boolean(), nullable=False),
    sa.Column('substitute', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['meeting_id'], ['assortment_meetings.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('meeting_id', 'seat_id'),
    sa.UniqueConstraint('meeting_id', 'subject')
    )
    op.create_index(op.f('ix_assortment_meeting_members_meeting_id'), 'assortment_meeting_members', ['meeting_id'], unique=False)
    op.create_index(op.f('ix_assortment_meeting_members_tenant_id'), 'assortment_meeting_members', ['tenant_id'], unique=False)
    op.create_table('assortment_agenda_items',
    sa.Column('meeting_id', sa.String(), nullable=False),
    sa.Column('case_id', sa.String(), nullable=False),
    sa.Column('snapshot_id', sa.String(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('round_no', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=2000), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['case_id'], ['idea_committee_cases.id'], ),
    sa.ForeignKeyConstraint(['meeting_id'], ['assortment_meetings.id'], ),
    sa.ForeignKeyConstraint(['snapshot_id'], ['assortment_material_snapshots.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('case_id', 'round_no'),
    sa.UniqueConstraint('meeting_id', 'position')
    )
    op.create_index(op.f('ix_assortment_agenda_items_tenant_id'), 'assortment_agenda_items', ['tenant_id'], unique=False)
    op.create_index('uq_committee_active_case', 'assortment_agenda_items', ['tenant_id', 'case_id'], unique=True, postgresql_where=sa.text("state IN ('scheduled', 'open')"), sqlite_where=sa.text("state IN ('scheduled', 'open')"))
    op.create_table('assortment_scores',
    sa.Column('item_id', sa.String(), nullable=False),
    sa.Column('snapshot_id', sa.String(), nullable=False),
    sa.Column('criterion', sa.String(length=24), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('author', sa.String(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['assortment_agenda_items.id'], ),
    sa.ForeignKeyConstraint(['snapshot_id'], ['assortment_material_snapshots.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('item_id', 'criterion', 'revision')
    )
    op.create_index(op.f('ix_assortment_scores_tenant_id'), 'assortment_scores', ['tenant_id'], unique=False)
    op.create_table('assortment_votes',
    sa.Column('item_id', sa.String(), nullable=False),
    sa.Column('member_id', sa.String(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('choice', sa.String(length=20), nullable=False),
    sa.Column('comment', sa.String(length=2000), nullable=False),
    sa.Column('special_opinion', sa.String(length=2000), nullable=False),
    sa.Column('include_opinion', sa.Boolean(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['item_id'], ['assortment_agenda_items.id'], ),
    sa.ForeignKeyConstraint(['member_id'], ['assortment_meeting_members.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('item_id', 'member_id', 'revision')
    )
    op.create_index(op.f('ix_assortment_votes_tenant_id'), 'assortment_votes', ['tenant_id'], unique=False)
    op.create_table('assortment_decisions',
    sa.Column('item_id', sa.String(), nullable=False),
    sa.Column('case_id', sa.String(), nullable=False),
    sa.Column('snapshot_id', sa.String(), nullable=False),
    sa.Column('outcome', sa.String(length=20), nullable=False),
    sa.Column('reason', sa.String(length=2000), nullable=False),
    sa.Column('author', sa.String(), nullable=False),
    sa.Column('idea_version_before', sa.Integer(), nullable=False),
    sa.Column('idea_version_after', sa.Integer(), nullable=False),
    sa.Column('approval_execution_id', sa.String(), nullable=True),
    sa.Column('supersedes_id', sa.String(), nullable=True),
    sa.Column('result', sa.JSON(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['case_id'], ['idea_committee_cases.id'], ),
    sa.ForeignKeyConstraint(['item_id'], ['assortment_agenda_items.id'], ),
    sa.ForeignKeyConstraint(['snapshot_id'], ['assortment_material_snapshots.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('item_id')
    )
    op.create_index(op.f('ix_assortment_decisions_tenant_id'), 'assortment_decisions', ['tenant_id'], unique=False)
    op.create_index('ix_committee_decision_case', 'assortment_decisions', ['case_id', 'idea_version_after'], unique=False)
    op.create_table('assortment_decision_conditions',
    sa.Column('decision_id', sa.String(), nullable=False),
    sa.Column('requirement', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=True),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['decision_id'], ['assortment_decisions.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_assortment_decision_conditions_decision_id'), 'assortment_decision_conditions', ['decision_id'], unique=False)
    op.create_index(op.f('ix_assortment_decision_conditions_tenant_id'), 'assortment_decision_conditions', ['tenant_id'], unique=False)
    op.create_table('assortment_protocols',
    sa.Column('meeting_id', sa.String(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('previous_id', sa.String(), nullable=True),
    sa.Column('author', sa.String(), nullable=False),
    sa.Column('amendment', sa.String(length=2000), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['meeting_id'], ['assortment_meetings.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('meeting_id', 'revision')
    )
    op.create_index(op.f('ix_assortment_protocols_tenant_id'), 'assortment_protocols', ['tenant_id'], unique=False)
    op.create_table('assortment_committee_commands',
    sa.Column('request_key', sa.String(length=120), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('target_id', sa.String(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'request_key')
    )
    op.create_index(op.f('ix_assortment_committee_commands_tenant_id'), 'assortment_committee_commands', ['tenant_id'], unique=False)


def downgrade():
    op.drop_table('assortment_committee_commands')
    op.drop_table('assortment_protocols')
    op.drop_table('assortment_decision_conditions')
    op.drop_table('assortment_decisions')
    op.drop_table('assortment_votes')
    op.drop_table('assortment_scores')
    op.drop_table('assortment_agenda_items')
    op.drop_table('assortment_meeting_members')
    op.drop_table('assortment_meetings')
    op.drop_table('assortment_material_snapshots')
    op.drop_table('idea_committee_cases')
    op.drop_table('assortment_committee_policies')
    with op.batch_alter_table('ideas') as batch:
        batch.drop_column('committee_managed')
