"""t_compras.costo_incluye_iva (captura de costo con/sin IVA en Compra Directa)

Revision ID: 7c3e9a2f1b56
Revises: 10e78c80fa0a
Create Date: 2026-09-27 00:00:00.000000

Permite que el usuario digite el costo de cada linea tal como viene en la
factura fisica del proveedor - a veces neto (sin IVA, comportamiento historico
de este sistema), a veces con IVA incluido (varios proveedores facturan asi).

- td_compras.costo_unit sigue siendo, sin excepcion, el costo NETO (lo que ya
  usan p_costos, el promedio ponderado, el markup y la validacion de precio de
  venta) - no cambia de significado ni de tipo.
- costo_incluye_iva (nuevo, en el encabezado t_compras, NO en td_compras): solo
  indica COMO se digito el costo en esa compra puntual, para que al ver/editar
  despues la grilla vuelva a mostrar los numeros tal como estaban en la
  factura original. El costo "con IVA" en si NO se persiste en ningun lado -
  se deriva siempre en el frontend como costo_unit * (1 + tasa_iva_de_la_linea/100),
  usando la tasa propia de cada linea (una factura puede mezclar articulos con
  distintas tasas).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '7c3e9a2f1b56'
down_revision = '10e78c80fa0a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.t_compras
        ADD COLUMN costo_incluye_iva boolean NOT NULL DEFAULT false;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE public.t_compras DROP COLUMN IF EXISTS costo_incluye_iva")
