"""add manual import source type

Revision ID: 9c7b8ac942be
Revises: 268277ed866e
Create Date: 2026-12-29 20:12:56.497811

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c7b8ac942be'
down_revision: Union[str, None] = '268277ed866e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # The column itself was VARCHAR(10), sized for "playwright" (10
    # chars), the longest value at the time it was first created -
    # "manual_import" (14 chars) does not fit, so the column has to be
    # widened, not just the CHECK constraint. Autogenerate's plain
    # alter_column (type VARCHAR -> VARCHAR, since native_enum=False)
    # does neither: it leaves the length unchanged and does not touch
    # the existing named CHECK constraint either, which still only
    # allows ('api', 'rss', 'playwright') - both have to be done
    # explicitly. (Found live: saving the first manually-imported job
    # raised psycopg.errors.StringDataRightTruncation on this column.)
    op.alter_column('job_sources', 'source_type', type_=sa.String(length=20))
    op.drop_constraint('source_type', 'job_sources', type_='check')
    op.create_check_constraint(
        'source_type',
        'job_sources',
        "source_type IN ('api', 'rss', 'playwright', 'manual_import')",
    )


def downgrade() -> None:
    op.drop_constraint('source_type', 'job_sources', type_='check')
    op.create_check_constraint(
        'source_type',
        'job_sources',
        "source_type IN ('api', 'rss', 'playwright')",
    )
    op.alter_column('job_sources', 'source_type', type_=sa.String(length=10))
