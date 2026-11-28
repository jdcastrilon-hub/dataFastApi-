"""contabilidad: fecha y usuario de registro (inmutables) en t_comprobantecontable

Revision ID: f1a9c3d52e84
Revises: b8d4f2a6c910

fec_doc = fecha que vale (causacion, define el periodo); fecha_registro = cuando se digito, se llena una sola vez al
crear y NO se actualiza; fecha_mod = ultima modificacion (auditoria, cambia al editar).
Spec: docs/tecnica/specs/contabilidad/comprobante-manual.md
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'f1a9c3d52e84'
down_revision: Union[str, Sequence[str], None] = 'b8d4f2a6c910'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN fecha_registro timestamp NOT NULL DEFAULT now()")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN usuario_registro varchar(50)")


def downgrade() -> None:
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN usuario_registro")
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN fecha_registro")
