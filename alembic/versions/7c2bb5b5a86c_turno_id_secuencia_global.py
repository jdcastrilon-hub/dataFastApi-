"""turno_id_secuencia_global

Revision ID: 7c2bb5b5a86c
Revises: 3547c49fed33
Create Date: 2026-10-26 16:33:53.944521

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7c2bb5b5a86c'
down_revision: Union[str, Sequence[str], None] = '3547c49fed33'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # t_abrirturno.id es la PK GLOBAL de la tabla (la referencian td_abrirturno,
    # t_cierreturno y t_movcajas solo por id_turno), pero el numero se tomaba del
    # numerador POR EMPRESA (md_numeradores 'TURNO'): la empresa 8 empezaba en 1 y
    # chocaba con turnos ya existentes de la empresa 1 (PK duplicada), y cada
    # intento fallido consumia un numero. Se pasa a una secuencia unica para toda
    # la tabla; el numero de turno es un identificador, no un consecutivo por empresa.
    op.execute("CREATE SEQUENCE IF NOT EXISTS public.t_abrirturno_id_seq")
    op.execute("""
        SELECT setval('public.t_abrirturno_id_seq',
                      COALESCE((SELECT MAX(id) FROM public.t_abrirturno), 0) + 1,
                      false)
    """)
    op.execute("""
        ALTER TABLE public.t_abrirturno
            ALTER COLUMN id SET DEFAULT nextval('public.t_abrirturno_id_seq')
    """)
    op.execute("ALTER SEQUENCE public.t_abrirturno_id_seq OWNED BY public.t_abrirturno.id")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE public.t_abrirturno ALTER COLUMN id DROP DEFAULT")
    op.execute("DROP SEQUENCE IF EXISTS public.t_abrirturno_id_seq")
