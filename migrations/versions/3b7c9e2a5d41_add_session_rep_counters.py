"""add wrong_exercise_reps and large_error_reps to workout_sessions

Revision ID: 3b7c9e2a5d41
Revises: fd1940c786e9
Create Date: 2026-12-07 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3b7c9e2a5d41'
down_revision: Union[str, Sequence[str], None] = 'fd1940c786e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'workout_sessions',
        sa.Column('wrong_exercise_reps', sa.Integer(), server_default='0', nullable=False),
    )
    op.add_column(
        'workout_sessions',
        sa.Column('large_error_reps', sa.Integer(), server_default='0', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('workout_sessions', 'large_error_reps')
    op.drop_column('workout_sessions', 'wrong_exercise_reps')
