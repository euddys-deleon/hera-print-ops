"""libros inmutables

Revision ID: 3d675d9ab2cb
Revises: 65a5f972418b
Create Date: 2026-12-11 20:32:37.561480

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3d675d9ab2cb'
down_revision: Union[str, Sequence[str], None] = '65a5f972418b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Prohíbe UPDATE y DELETE en el libro de inventario y en la auditoría."""
    op.execute("""
        CREATE OR REPLACE FUNCTION hera_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'La tabla % es de solo inserción', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
    """)
    for table in ("inventory_movements", "audit_log"):
        op.execute(f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION hera_append_only();
        """)


def downgrade() -> None:
    for table in ("inventory_movements", "audit_log"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS hera_append_only()")
