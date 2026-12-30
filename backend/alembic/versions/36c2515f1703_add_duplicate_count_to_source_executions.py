"""add duplicate count to source executions

Revision ID: 36c2515f1703
Revises: 9c7b8ac942be
Create Date: 2026-12-30 19:42:51.343246

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '36c2515f1703'
down_revision: Union[str, None] = '9c7b8ac942be'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Autogenerate also proposed an alter_column on job_sources.source_type
    # (VARCHAR(20) -> an Enum with the exact same values) - a cosmetic,
    # no-op type-label mismatch this project has already seen autogenerate
    # produce for every native_enum=False column reflected back from
    # Postgres; deliberately omitted, same as earlier migrations.
    op.add_column(
        'source_executions',
        sa.Column('duplicate_count', sa.Integer(), nullable=False, server_default='0'),
    )
    op.alter_column('source_executions', 'duplicate_count', server_default=None)


def downgrade() -> None:
    op.drop_column('source_executions', 'duplicate_count')
