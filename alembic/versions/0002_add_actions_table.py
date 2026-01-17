"""add actions table

Revision ID: 0002_add_actions_table
Revises: 0001_create_incidents_table
Create Date: 2025-12-05 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0002_add_actions_table'
down_revision = '0001_create_incidents_table'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'actions',
        sa.Column('id', sa.String(), primary_key=True, nullable=False),
        sa.Column('incident_id', sa.String(), nullable=False, index=True),
        sa.Column('tool', sa.String(), nullable=False),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('params', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(), nullable=False, default='pending'),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('approved_by', sa.String(), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('executed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table('actions')
