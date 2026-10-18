"""arqueo_ciego_turno

Revision ID: 6f422bb134ac
Revises: 8e3c5e24f5c6
Create Date: 2026-10-06 19:53:55.813922

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6f422bb134ac'
down_revision: Union[str, Sequence[str], None] = '8e3c5e24f5c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Arqueo ciego persistido: el conteo de efectivo que el cajero entrega ANTES
    # de ver el valor del sistema queda guardado en el turno (1 a 1, sin
    # reconteo: el UPDATE que lo escribe solo aplica si imp_arqueo IS NULL). Asi
    # salir del formulario y volver ya no vuelve a pedir el dato sabiendo la
    # respuesta. No se usa t_cierreturno: esa tabla es el cierre ya hecho
    # (NOT NULL en importes, UNIQUE(id_turno), alimenta la lista de cierres).
    op.execute("""
        ALTER TABLE public.t_abrirturno
            ADD COLUMN imp_arqueo numeric(14,2),
            ADD COLUMN fecha_arqueo timestamp,
            ADD COLUMN usuario_arqueo varchar(16)
    """)

    # Copia del conteo ciego al cerrar, para auditoria (contrastar lo contado a
    # ciegas contra lo que quedo en la grilla despues de ajustar). Nullable: los
    # cierres anteriores a esta migracion no tienen arqueo.
    op.execute("""
        ALTER TABLE public.t_cierreturno
            ADD COLUMN imp_arqueo_ciego numeric(14,2)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE public.t_cierreturno DROP COLUMN IF EXISTS imp_arqueo_ciego")
    op.execute("""
        ALTER TABLE public.t_abrirturno
            DROP COLUMN IF EXISTS usuario_arqueo,
            DROP COLUMN IF EXISTS fecha_arqueo,
            DROP COLUMN IF EXISTS imp_arqueo
    """)
