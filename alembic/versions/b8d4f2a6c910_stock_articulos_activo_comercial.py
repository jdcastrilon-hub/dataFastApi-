"""stock: m_articulos.activo_comercial - "se vende" (vendible al publico), independiente de que el articulo este activo en inventario

Revision ID: b8d4f2a6c910
Revises: e4c8a1d70b36
Create Date: 2026-11-19 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (seccion "Decidido: activo_stock y activo_comercial")

Un articulo puede estar en stock y no ofrecerse en venta (insumos, materia prima). El campo vive en el
articulo y no en la bodega ni en el estado: dice QUE es el articulo, no donde estan sus unidades, y se
aplica de la misma forma a la busqueda de venta, a las listas de precios y a los reportes.

- activo_comercial boolean NOT NULL DEFAULT true. Los articulos existentes quedan en true: ningun
  comportamiento actual cambia.
- Efecto en esta entrega: la busqueda de articulos de la venta (directa y POS) solo ofrece los vendibles.
  El rechazo en base de datos al guardar una venta con un articulo no vendible va con el paso de venta.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'b8d4f2a6c910'
down_revision = 'e4c8a1d70b36'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.m_articulos ADD COLUMN activo_comercial boolean NOT NULL DEFAULT true")
    op.execute("COMMENT ON COLUMN public.m_articulos.activo_comercial IS 'true: el articulo se ofrece en venta (busqueda de venta, listas de precios). false: solo uso interno (ej. insumo, materia prima).'")


def downgrade() -> None:
    op.execute("ALTER TABLE public.m_articulos DROP COLUMN activo_comercial")
