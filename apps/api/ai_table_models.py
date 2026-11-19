"""Tenant-scoped spreadsheet storage. Money in cells is integer kopecks."""
from datetime import datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

J = JSON().with_variant(JSONB(), 'postgresql')


class AITable(Entity, Base):
    __tablename__ = 'ai_tables'
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(4000), default='')
    owner: Mapped[str] = mapped_column(String(200))
    acl: Mapped[dict] = mapped_column(J, default=dict)
    source_kind: Mapped[str] = mapped_column(String(20), default='user')
    version: Mapped[int] = mapped_column(Integer, default=1)
    binding: Mapped[dict | None] = mapped_column(J, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (CheckConstraint("source_kind IN ('user','system')", name='ck_ai_tables_source'),)


class AITableColumn(Entity, Base):
    __tablename__ = 'ai_table_columns'
    table_id: Mapped[str] = mapped_column(ForeignKey('ai_tables.id'))
    key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(20))
    config: Mapped[dict] = mapped_column(J, default=dict)
    position: Mapped[int] = mapped_column(Integer, default=0)
    width: Mapped[int] = mapped_column(Integer, default=160)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint('table_id', 'key', name='uq_ai_column_key'),
                      Index('ix_ai_columns_table', 'tenant_id', 'table_id', 'position'))


class AITableRow(Entity, Base):
    __tablename__ = 'ai_table_rows'
    table_id: Mapped[str] = mapped_column(ForeignKey('ai_tables.id'))
    cells: Mapped[dict] = mapped_column(J, default=dict)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str] = mapped_column(String(200))
    updated_by: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index('ix_ai_rows_page', 'tenant_id', 'table_id', 'position', 'id'),
                      Index('ix_ai_rows_cells', 'cells', postgresql_using='gin'))


class AITableView(Entity, Base):
    __tablename__ = 'ai_table_views'
    table_id: Mapped[str] = mapped_column(ForeignKey('ai_tables.id'))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default='grid')
    filters: Mapped[list] = mapped_column(J, default=list)
    sorts: Mapped[list] = mapped_column(J, default=list)
    group_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hidden_columns: Mapped[list] = mapped_column(J, default=list)
    column_widths: Mapped[dict] = mapped_column(J, default=dict)
    layout: Mapped[dict] = mapped_column(J, default=dict, server_default='{}')
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("kind IN ('grid','kanban','gallery','chart')", name='ck_ai_view_kind'),
                      Index('ix_ai_views_table', 'tenant_id', 'table_id'))


class AITableSourceView(Entity, Base):
    """T24: a saved view of a read-only system source (`system:<key>`), personal to its owner.

    Same shape as AITableView; system sources are not rows of ai_tables, so they get their own table."""
    __tablename__ = 'ai_table_source_views'
    source: Mapped[str] = mapped_column(String(64))
    owner: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default='grid')
    filters: Mapped[list] = mapped_column(J, default=list)
    sorts: Mapped[list] = mapped_column(J, default=list)
    group_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hidden_columns: Mapped[list] = mapped_column(J, default=list)
    column_widths: Mapped[dict] = mapped_column(J, default=dict)
    layout: Mapped[dict] = mapped_column(J, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("kind IN ('grid','kanban','gallery','chart')", name='ck_ai_source_view_kind'),
                      Index('ix_ai_source_views_owner', 'tenant_id', 'source', 'owner'))


class AICellRun(Entity, Base):
    __tablename__ = 'ai_cell_runs'
    table_id: Mapped[str] = mapped_column(ForeignKey('ai_tables.id'))
    row_id: Mapped[str] = mapped_column(ForeignKey('ai_table_rows.id'))
    column_id: Mapped[str] = mapped_column(ForeignKey('ai_table_columns.id'))
    batch_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), default='queued')
    output: Mapped[dict | None] = mapped_column(J, nullable=True)
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(J)
    requested_by: Mapped[str] = mapped_column(String(200))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (CheckConstraint("status IN ('queued','deferred','running','done','failed','accepted','rejected')", name='ck_ai_cell_status'),
                      Index('ix_ai_runs_batch', 'tenant_id', 'batch_id'),
                      Index('ix_ai_runs_table', 'tenant_id', 'table_id', 'created_at'))


class AITableCellHistory(Entity, Base):
    __tablename__ = 'ai_table_cell_history'
    table_id: Mapped[str] = mapped_column(ForeignKey('ai_tables.id'))
    row_id: Mapped[str] = mapped_column(ForeignKey('ai_table_rows.id'))
    column_key: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(200))
    before: Mapped[dict] = mapped_column(J)
    after: Mapped[dict] = mapped_column(J)
    row_version: Mapped[int] = mapped_column(Integer)
    # One id per user action (edit, paste, accept, delete, undo) so it can be undone as a whole.
    change_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    __table_args__ = (Index('ix_ai_history_row', 'tenant_id', 'table_id', 'row_id', 'created_at'),
                      Index('ix_ai_history_change', 'tenant_id', 'table_id', 'change_id'))
