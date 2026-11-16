"""Allow genuinely unscheduled tasks, preserving all existing deadlines.

Revision ID: p31a6b7c8d9e
Revises: f5a6b7c8d9e0
"""
from alembic import op
import sqlalchemy as sa

revision = 'p31a6b7c8d9e'
down_revision = 'f5a6b7c8d9e0'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('tasks') as batch:
        batch.alter_column('due_at', existing_type=sa.DateTime(timezone=True), nullable=True)


def downgrade():
    # A downgrade must never invent deadlines or silently discard unscheduled work.
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM tasks WHERE due_at IS NULL')):
        raise RuntimeError('Назначьте сроки задачам без срока перед откатом P31')
    with op.batch_alter_table('tasks') as batch:
        batch.alter_column('due_at', existing_type=sa.DateTime(timezone=True), nullable=False)
