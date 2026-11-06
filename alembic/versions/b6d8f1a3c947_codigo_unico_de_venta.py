"""codigo unico de venta y nota credito (idempotencia ante doble envio)

`codigo_unico` nace ANTES de guardar: al entrar a la pantalla de venta / POS / nota
credito el servidor emite el siguiente valor de un contador global de la empresa
(md_numeradores, codigo CODIGO_UNICO) y el formulario lo envia al guardar. Si el
mismo codigo llega dos veces (doble clic, pagina bloqueada, reintento tras perder la
respuesta) el servidor devuelve la venta ya creada en vez de crear otra.

No es el numero de factura (ese sale de la resolucion, sin huecos): este puede tener
huecos. Tambien sera la base del `reference_code` hacia el proveedor electronico.

Las filas historicas quedan en NULL; el indice unico es parcial (solo codigos
informados) y por empresa.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: b6d8f1a3c947
Revises: a9c4e7b1d352
Create Date: 2026-11-03 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b6d8f1a3c947'
down_revision: Union[str, Sequence[str], None] = 'a9c4e7b1d352'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLAS = ("t_facturas", "t_notafactura")


def upgrade() -> None:
    for tabla in TABLAS:
        op.add_column(tabla, sa.Column("codigo_unico", sa.BigInteger, nullable=True))
        op.create_index(
            f"ux_{tabla}_codigo_unico", tabla, ["id_emp", "codigo_unico"],
            unique=True, postgresql_where=sa.text("codigo_unico IS NOT NULL"))


def downgrade() -> None:
    for tabla in reversed(TABLAS):
        op.drop_index(f"ux_{tabla}_codigo_unico", table_name=tabla)
        op.drop_column(tabla, "codigo_unico")
