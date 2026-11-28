"""contabilidad: sp_contable_insertar -> sp_contable_comprobante

Revision ID: d9b4e7a2c158
Revises: b6f3a9d1c845

Convencion de nombres de los procedimientos que escriben el ledger p_contable: sp_contable_<proceso>, donde
<proceso> es el que genera el asiento (comprobante, compras, ventas, ajustes, ...), para saber de donde viene
cada impacto. El del comprobante manual se llamaba sp_contable_insertar, que no dice a que proceso pertenece.
Solo cambia el nombre: la logica no se toca.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd9b4e7a2c158'
down_revision: Union[str, Sequence[str], None] = 'b6f3a9d1c845'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER PROCEDURE public.sp_contable_insertar(character varying, bigint, character varying) "
               "RENAME TO sp_contable_comprobante")


def downgrade() -> None:
    op.execute("ALTER PROCEDURE public.sp_contable_comprobante(character varying, bigint, character varying) "
               "RENAME TO sp_contable_insertar")
