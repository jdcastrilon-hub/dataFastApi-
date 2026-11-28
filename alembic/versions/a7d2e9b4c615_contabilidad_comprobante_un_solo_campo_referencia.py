"""contabilidad: un solo campo de descripcion en la cabecera del comprobante (referencia)

Revision ID: a7d2e9b4c615
Revises: f1a9c3d52e84

La cabecera tenia dos textos (concepto 250 obligatorio y referencia 100 opcional). Se deja uno solo, `referencia`,
varchar(250) y obligatorio: describe el asiento y, si aplica, cita el documento soporte. El detalle por linea sigue
siendo opcional. La tabla esta vacia, por eso se hace sin migrar datos.
Spec: docs/tecnica/specs/contabilidad/comprobante-manual.md
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a7d2e9b4c615'
down_revision: Union[str, Sequence[str], None] = 'f1a9c3d52e84'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN referencia")
    op.execute("ALTER TABLE public.t_comprobantecontable RENAME COLUMN concepto TO referencia")


def downgrade() -> None:
    op.execute("ALTER TABLE public.t_comprobantecontable RENAME COLUMN referencia TO concepto")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN referencia varchar(100)")
