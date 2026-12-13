"""solicitudes de impresion

Revision ID: 84754799f7e7
Revises: b4530f13d448
Create Date: 2026-12-12 05:15:14.437419

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '84754799f7e7'
down_revision: Union[str, Sequence[str], None] = 'b4530f13d448'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Número correlativo visible (S-0001); no revela cuántos pedidos tiene cada persona.
    op.execute("CREATE SEQUENCE IF NOT EXISTS print_request_number_seq START 1")
    op.create_table('print_requests',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('number', sa.Integer(), server_default=sa.text("nextval('print_request_number_seq')"), nullable=False),
    sa.Column('requester_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('width_mm', sa.Numeric(precision=8, scale=1), nullable=True),
    sa.Column('depth_mm', sa.Numeric(precision=8, scale=1), nullable=True),
    sa.Column('height_mm', sa.Numeric(precision=8, scale=1), nullable=True),
    sa.Column('color', sa.String(length=80), nullable=False),
    sa.Column('material', sa.String(length=40), nullable=True),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('priority', sa.Enum('low', 'normal', 'high', 'urgent', name='request_priority', native_enum=False, length=32), nullable=False),
    sa.Column('needed_by', sa.Date(), nullable=True),
    sa.Column('status', sa.Enum('received', 'reviewing', 'approved', 'queued', 'printing', 'post_processing', 'ready', 'delivered', 'rejected', 'cancelled', name='request_status', native_enum=False, length=32), nullable=False),
    sa.Column('progress_pct', sa.Integer(), nullable=False),
    sa.Column('status_note', sa.String(length=500), nullable=True),
    sa.Column('internal_priority', sa.Integer(), nullable=False),
    sa.Column('internal_notes', sa.Text(), nullable=True),
    sa.Column('printer_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('progress_pct between 0 and 100', name='ck_request_progress'),
    sa.CheckConstraint('quantity between 1 and 10000', name='ck_request_quantity'),
    sa.ForeignKeyConstraint(['printer_id'], ['printers.id'], ),
    sa.ForeignKeyConstraint(['requester_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_print_requests_created_at'), 'print_requests', ['created_at'], unique=False)
    op.create_index(op.f('ix_print_requests_number'), 'print_requests', ['number'], unique=True)
    op.create_index(op.f('ix_print_requests_requester_id'), 'print_requests', ['requester_id'], unique=False)
    op.create_index(op.f('ix_print_requests_status'), 'print_requests', ['status'], unique=False)
    op.create_table('print_request_events',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('request_id', sa.UUID(), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('status', sa.Enum('received', 'reviewing', 'approved', 'queued', 'printing', 'post_processing', 'ready', 'delivered', 'rejected', 'cancelled', name='request_status', native_enum=False, length=32), nullable=False),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('by_user_id', sa.UUID(), nullable=True),
    sa.ForeignKeyConstraint(['by_user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['request_id'], ['print_requests.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_print_request_events_request_id'), 'print_request_events', ['request_id'], unique=False)
    op.create_table('print_request_files',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('request_id', sa.UUID(), nullable=False),
    sa.Column('filename', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('content_type', sa.String(length=80), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('data', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['request_id'], ['print_requests.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_print_request_files_request_id'), 'print_request_files', ['request_id'], unique=False)
    op.add_column('users', sa.Column('company', sa.String(length=160), nullable=True))
    op.add_column('users', sa.Column('job_title', sa.String(length=120), nullable=True))
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_column('users', 'job_title')
    op.drop_column('users', 'company')
    op.drop_index(op.f('ix_print_request_files_request_id'), table_name='print_request_files')
    op.drop_table('print_request_files')
    op.drop_index(op.f('ix_print_request_events_request_id'), table_name='print_request_events')
    op.drop_table('print_request_events')
    op.drop_index(op.f('ix_print_requests_status'), table_name='print_requests')
    op.drop_index(op.f('ix_print_requests_requester_id'), table_name='print_requests')
    op.drop_index(op.f('ix_print_requests_number'), table_name='print_requests')
    op.drop_index(op.f('ix_print_requests_created_at'), table_name='print_requests')
    op.drop_table('print_requests')
    # ### end Alembic commands ###
    op.execute("DROP SEQUENCE IF EXISTS print_request_number_seq")
