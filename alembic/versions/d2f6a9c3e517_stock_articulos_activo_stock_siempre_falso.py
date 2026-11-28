"""stock: m_articulos.activo_stock queda en false para todos; "Activo" pasa a ser activo_comercial

Revision ID: d2f6a9c3e517
Revises: d9b4e7a2c158
Create Date: 2026-11-21 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md

Decision del usuario (2026-11-21): el formulario de articulos muestra UN solo interruptor "Activo" y ese
interruptor es m_articulos.activo_comercial. activo_stock (que ninguna funcion leia, salvo Inventario fisico)
deja de usarse: siempre se guarda en false y ya no se muestra.

- Se ponen en false los articulos existentes y el default de la columna pasa a false.
- La columna NO se elimina (el baseline la declara NOT NULL y la Carga Masiva y las pantallas aun la
  escriben): se deja como columna en desuso.
- Inventario fisico leia activo_stock para decidir que articulos entran a la hoja de conteo aunque tengan
  existencia 0; ahora lee el tipo del articulo (m_tiposervicio.maneja_inventario), que es la regla correcta
  (un insumo no vendible tambien se cuenta; un servicio nunca). Ese cambio esta en el repository, no aqui.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'd2f6a9c3e517'
down_revision = 'd9b4e7a2c158'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE public.m_articulos SET activo_stock = false WHERE activo_stock IS DISTINCT FROM false")
    op.execute("ALTER TABLE public.m_articulos ALTER COLUMN activo_stock SET DEFAULT false")
    op.execute("COMMENT ON COLUMN public.m_articulos.activo_stock IS 'EN DESUSO: siempre false. El interruptor Activo del articulo es activo_comercial.'")


def downgrade() -> None:
    op.execute("COMMENT ON COLUMN public.m_articulos.activo_stock IS NULL")
    op.execute("ALTER TABLE public.m_articulos ALTER COLUMN activo_stock DROP DEFAULT")
    # El valor anterior de cada articulo no se conserva: se restablece en true, que era el valor de todos
    op.execute("UPDATE public.m_articulos SET activo_stock = true")
