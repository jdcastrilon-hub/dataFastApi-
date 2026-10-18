"""sp_compradirecta: el precio de lista se convierte con el IVA del ARTICULO, no el de la linea de compra

Revision ID: 9b5d3e7a2c18
Revises: 8e4a2c7b1d95
Create Date: 2026-10-14 00:00:00.000000

El IVA de una linea de compra (td_compras.id_tasaimp1) es el IVA de ESA compra:
precarga el del maestro pero es editable por linea (el proveedor puede facturar a
otra tarifa). El precio de venta, en cambio, lo paga un cliente y la venta lo
desglosa/suma con el IVA del maestro del articulo (ventadisponiblexbodega).

La conversion con/sin IVA de 8e4a2c7b1d95 usaba el IVA de la linea de compra:
una compra a 10% de un articulo que se vende a 19% dejaba en la lista un neto
calculado con 10% y la venta le sumaba 19% - el total no coincidia con el
precio digitado. Ahora usa m_articulos.id_impuesto, la misma tarifa que usa la
venta.

Parte de la definicion VIVA del SP y cambia solo ese JOIN (los SP de este
proyecto se editan en vivo fuera de las migraciones).
"""
from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = '9b5d3e7a2c18'
down_revision = '8e4a2c7b1d95'
branch_labels = None
depends_on = None

_FIRMA = "public.sp_compradirecta(character varying, integer, character varying, integer)"
_JOIN_LINEA = "left join m_impuesto IMP on IMP.id=B.id_tasaimp1"
_JOIN_ARTICULO = ("left join m_articulos ART on ART.id_articulo=B.id_articulo\n"
                  "                    left join m_impuesto IMP on IMP.id=ART.id_impuesto")


def _definicion_viva() -> str:
    return op.get_bind().execute(
        text(f"SELECT pg_get_functiondef('{_FIRMA}'::regprocedure)")
    ).scalar()


def upgrade() -> None:
    src = _definicion_viva()
    if _JOIN_LINEA not in src:
        raise RuntimeError("sp_compradirecta en vivo no tiene el JOIN esperado; revisar antes de migrar")
    op.execute(src.replace(_JOIN_LINEA, _JOIN_ARTICULO))


def downgrade() -> None:
    src = _definicion_viva()
    op.execute(src.replace(_JOIN_ARTICULO, _JOIN_LINEA))
