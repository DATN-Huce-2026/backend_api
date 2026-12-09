"""add courses and doctor review of workout sessions

Revision ID: c41a7e9d2b63
Revises: 8f4d2c6b1e07
Create Date: 2026-12-09 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c41a7e9d2b63'
down_revision: Union[str, Sequence[str], None] = '8f4d2c6b1e07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'courses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('doctor_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('status', sa.Enum('active', 'completed', 'cancelled', name='course_status'), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['doctor_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['patient_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_courses_doctor_id'), 'courses', ['doctor_id'], unique=False)
    op.create_index(op.f('ix_courses_patient_id'), 'courses', ['patient_id'], unique=False)
    op.create_index(
        'uq_courses_one_active_per_patient',
        'courses',
        ['patient_id'],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.add_column('prescriptions', sa.Column('course_id', sa.Integer(), nullable=True))
    op.add_column('prescriptions', sa.Column('day_index', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_prescriptions_course_id'), 'prescriptions', ['course_id'], unique=False)
    op.create_foreign_key(
        'prescriptions_course_id_fkey', 'prescriptions', 'courses', ['course_id'], ['id'], ondelete='CASCADE'
    )

    review_result = sa.Enum('passed', 'needs_retry', name='review_result')
    review_result.create(op.get_bind(), checkfirst=True)
    op.add_column('workout_sessions', sa.Column('review_result', review_result, nullable=True))
    op.add_column('workout_sessions', sa.Column('reviewed_by_id', sa.Integer(), nullable=True))
    op.add_column('workout_sessions', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_workout_sessions_reviewed_at'), 'workout_sessions', ['reviewed_at'], unique=False)
    op.create_foreign_key(
        'workout_sessions_reviewed_by_id_fkey', 'workout_sessions', 'users', ['reviewed_by_id'], ['id'], ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('workout_sessions_reviewed_by_id_fkey', 'workout_sessions', type_='foreignkey')
    op.drop_index(op.f('ix_workout_sessions_reviewed_at'), table_name='workout_sessions')
    op.drop_column('workout_sessions', 'reviewed_at')
    op.drop_column('workout_sessions', 'reviewed_by_id')
    op.drop_column('workout_sessions', 'review_result')
    sa.Enum(name='review_result').drop(op.get_bind(), checkfirst=True)

    op.drop_constraint('prescriptions_course_id_fkey', 'prescriptions', type_='foreignkey')
    op.drop_index(op.f('ix_prescriptions_course_id'), table_name='prescriptions')
    op.drop_column('prescriptions', 'day_index')
    op.drop_column('prescriptions', 'course_id')

    op.drop_index('uq_courses_one_active_per_patient', table_name='courses', postgresql_where=sa.text("status = 'active'"))
    op.drop_index(op.f('ix_courses_patient_id'), table_name='courses')
    op.drop_index(op.f('ix_courses_doctor_id'), table_name='courses')
    op.drop_table('courses')
    sa.Enum(name='course_status').drop(op.get_bind(), checkfirst=True)
