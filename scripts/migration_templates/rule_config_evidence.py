"""Future49 TEMPLATE ONLY, not discoverable by Alembic. No legacy value toggles.

At GO inline the evidence table/DDL into the actual migration and add
config_version to shared Rule metadata. Current code/worker remain untouched.
"""
from alembic import op
import sqlalchemy as sa
from apps.api.rule_config_models import RuleConfigEvidence


def upgrade():
    op.add_column('rules',sa.Column('config_version',sa.Integer(),nullable=False,server_default='1'))
    RuleConfigEvidence.__table__.create(op.get_bind())


def downgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':op.execute('LOCK TABLE rules,rule_config_evidence IN ACCESS EXCLUSIVE MODE')
    else:op.execute('UPDATE rules SET id=id WHERE 1=0')
    if bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM rule_config_evidence)')) or bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM rules WHERE config_version!=1)')):
        raise RuntimeError('Cannot downgrade used rule configuration history')
    op.drop_table('rule_config_evidence')
    if bind.dialect.name=='postgresql':op.execute('DROP FUNCTION slim_rule_config_guard()')
    with op.batch_alter_table('rules') as batch:batch.drop_column('config_version')
