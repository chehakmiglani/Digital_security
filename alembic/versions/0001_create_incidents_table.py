"""create incidents table

Revision ID: 0001_create_incidents_table
Revises: 
Create Date: 2025-11-02 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0001_create_incidents_table'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'incidents',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('severity', sa.String(), nullable=True),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('resource_ref', sa.String(), nullable=True),
        sa.Column('actor', sa.String(), nullable=True),
        sa.Column('raw_alert_json', sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_table('incidents')
