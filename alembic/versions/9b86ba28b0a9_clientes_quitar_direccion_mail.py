"""clientes_quitar_direccion_mail

Revision ID: 9b86ba28b0a9
Revises: c3a9d41e7b60
Create Date: 2026-10-25 09:31:58.061065

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9b86ba28b0a9'
down_revision: Union[str, Sequence[str], None] = 'c3a9d41e7b60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # La direccion y el mail del cliente ya viven en la persona (m_personas),
    # igual que en proveedores (m_proveedores nunca tuvo estas columnas). Tener
    # una copia propia en m_clientes duplicaba el dato y ya habia divergido
    # ('NA', 'correo' vs el valor real de la persona). Ningun reporte, vista ni
    # procedimiento las lee (verificado 2026-10-25).
    op.execute("""
        ALTER TABLE public.m_clientes
            DROP COLUMN IF EXISTS direccion,
            DROP COLUMN IF EXISTS mail
    """)


def downgrade() -> None:
    """Downgrade schema."""
    # Se restauran como NOT NULL con un valor de relleno; los valores originales
    # no se pueden recuperar (en la persona sigue el dato vigente).
    op.execute("""
        ALTER TABLE public.m_clientes
            ADD COLUMN direccion varchar(50) NOT NULL DEFAULT 'NA',
            ADD COLUMN mail varchar(60) NOT NULL DEFAULT 'NA'
    """)
    op.execute("""
        ALTER TABLE public.m_clientes
            ALTER COLUMN direccion DROP DEFAULT,
            ALTER COLUMN mail DROP DEFAULT
    """)
