"""t_fe_evento: tipo ELIMINACION (la factura sin validar se elimino en el proveedor desde el monitor del administrador)

Revision ID: e7c1f4a8b653
Revises: d6b9e3f7a042
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e7c1f4a8b653'
down_revision: Union[str, Sequence[str], None] = 'd6b9e3f7a042'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.t_fe_evento DROP CONSTRAINT ck_t_fe_evento_tipo")
    op.execute("""ALTER TABLE public.t_fe_evento ADD CONSTRAINT ck_t_fe_evento_tipo
                  CHECK (tipo IN ('CREADA', 'INTENTO', 'REENVIO', 'EDICION', 'RECUPERADA', 'ELIMINACION'))""")


def downgrade() -> None:
    op.execute("DELETE FROM public.t_fe_evento WHERE tipo = 'ELIMINACION'")
    op.execute("ALTER TABLE public.t_fe_evento DROP CONSTRAINT ck_t_fe_evento_tipo")
    op.execute("""ALTER TABLE public.t_fe_evento ADD CONSTRAINT ck_t_fe_evento_tipo
                  CHECK (tipo IN ('CREADA', 'INTENTO', 'REENVIO', 'EDICION', 'RECUPERADA'))""")
