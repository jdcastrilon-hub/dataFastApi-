"""turno_id_emp

Revision ID: 3547c49fed33
Revises: 9b86ba28b0a9
Create Date: 2026-10-25 10:52:54.937620

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3547c49fed33'
down_revision: Union[str, Sequence[str], None] = '9b86ba28b0a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # t_abrirturno no tenia empresa: se deducia por m_cajas.id_emp y las
    # validaciones de "ya tienes un turno abierto" miraban solo el usuario, asi que
    # un turno abierto en la empresa 1 bloqueaba (y se mezclaba con) la empresa 8.
    # Un usuario puede tener un turno abierto por empresa, cada uno es un proceso
    # independiente.
    op.execute("ALTER TABLE public.t_abrirturno ADD COLUMN id_emp integer")
    op.execute("""
        UPDATE public.t_abrirturno t
        SET id_emp = c.id_emp
        FROM public.m_cajas c
        WHERE c.id = t.id_caja
    """)
    op.execute("""
        ALTER TABLE public.t_abrirturno
            ALTER COLUMN id_emp SET NOT NULL,
            ADD CONSTRAINT t_abrirturno_id_emp_fk
                FOREIGN KEY (id_emp) REFERENCES public.md_empresas(id_emp)
    """)
    # La regla "un turno abierto por usuario y por empresa" la garantiza la base
    # de datos (tambien ante dos guardados simultaneos).
    op.execute("""
        CREATE UNIQUE INDEX t_abrirturno_un_abierto_x_usuario_emp
            ON public.t_abrirturno (usuario, id_emp)
            WHERE status = true
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP INDEX IF EXISTS public.t_abrirturno_un_abierto_x_usuario_emp")
    op.execute("ALTER TABLE public.t_abrirturno DROP CONSTRAINT IF EXISTS t_abrirturno_id_emp_fk")
    op.execute("ALTER TABLE public.t_abrirturno DROP COLUMN IF EXISTS id_emp")
