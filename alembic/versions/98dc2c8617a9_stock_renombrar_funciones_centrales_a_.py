"""stock renombrar funciones centrales a modulo_nombre

Revision ID: 98dc2c8617a9
Revises: 139b1003621e
Create Date: 2026-10-23

Spec: docs/tecnica/specs/stock/disponibilidad-y-valoracion-por-estado.md

Solo renombres (ALTER FUNCTION y ALTER PROCEDURE ... RENAME TO, sin tocar cuerpos ni datos). Las funciones
creadas en M1 pasan a la convencion modulo_nombre que ya usa el resto de rutinas de la
base (monitorstock_*, compras_obtener_*, sp_core_*):

  fn_existencia            -> stock_existencia              (unidades fisicas, todos los estados)
  fn_disponibilidad_stock  -> stock_disponibilidad          (disponibilidad de TODO el stock, para reportes)
  fn_disponibilidad        -> stock_disponibilidad_articulo (disponibilidad de UN articulo)
  sp_disponibilidad_sembrar_empresa -> sp_stock_sembrar_disponibilidad (siembra de tipos por empresa)
  sp_estado_set_disponible          -> sp_stock_estado_disponible      (casilla "Disponible" de Estados)

La funcion fn_estado_suma_en_tipo nace en M2 (todavia sin aplicar), por lo que M2 ya la crea
con su nombre final: stock_estado_suma_en_tipo.

Va entre M1 y M2 porque M1 ya estaba aplicada cuando se decidio el cambio: su archivo no se
edita. M2 (sin aplicar al momento de crear esta migracion) ya usa los nombres nuevos.
Ninguna rutina existente llamaba a estos objetos, asi que el renombre no rompe nada.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '98dc2c8617a9'
down_revision: Union[str, Sequence[str], None] = '139b1003621e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER FUNCTION public.fn_existencia(integer, integer, integer) RENAME TO stock_existencia")
    op.execute("ALTER FUNCTION public.fn_disponibilidad_stock(integer, varchar) RENAME TO stock_disponibilidad")
    op.execute("ALTER FUNCTION public.fn_disponibilidad(integer, varchar, integer, integer, integer) RENAME TO stock_disponibilidad_articulo")
    op.execute("ALTER PROCEDURE public.sp_disponibilidad_sembrar_empresa(integer) RENAME TO sp_stock_sembrar_disponibilidad")
    op.execute("ALTER PROCEDURE public.sp_estado_set_disponible(integer, boolean) RENAME TO sp_stock_estado_disponible")


def downgrade() -> None:
    op.execute("ALTER PROCEDURE public.sp_stock_estado_disponible(integer, boolean) RENAME TO sp_estado_set_disponible")
    op.execute("ALTER PROCEDURE public.sp_stock_sembrar_disponibilidad(integer) RENAME TO sp_disponibilidad_sembrar_empresa")
    op.execute("ALTER FUNCTION public.stock_disponibilidad_articulo(integer, varchar, integer, integer, integer) RENAME TO fn_disponibilidad")
    op.execute("ALTER FUNCTION public.stock_disponibilidad(integer, varchar) RENAME TO fn_disponibilidad_stock")
    op.execute("ALTER FUNCTION public.stock_existencia(integer, integer, integer) RENAME TO fn_existencia")
