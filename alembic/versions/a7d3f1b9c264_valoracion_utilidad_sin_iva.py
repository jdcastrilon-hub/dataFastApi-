"""monitorstock_valoracion_vista1: la utilidad se mide entre costo neto y precio SIN IVA

Revision ID: a7d3f1b9c264
Revises: a3d8e1f5c762
Create Date: 2026-11-10 00:00:00.000000

El reporte de Valoracion de Inventario calculaba la utilidad contra el precio
CON IVA: (precio_con_iva - costo_neto). El IVA no es ingreso ni costo (solo pasa
por la empresa), asi que esa utilidad quedaba inflada: Xuxa Masculina mostraba
4.800 / 40% cuando la utilidad real es 10.084,03 - 7.200 = 2.884,03 (28,60% de
margen sobre el precio sin IVA).

Cambia en la funcion de la vista (y por herencia en los KPI, que la consumen):
- utilidad_unitaria = precio_sin_iva - costo_unitario
- porc_utilidad     = utilidad / precio_sin_iva (margen, misma definicion de antes)
- utilidad_total    = cantidad * (precio_sin_iva - costo_unitario)
No cambia valor_venta (sigue siendo "Valor de venta con IVA") ni ninguna firma.

Parte de la definicion VIVA de la funcion y reemplaza solo esas tres expresiones.
"""
import re

from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = 'a7d3f1b9c264'
down_revision = 'a3d8e1f5c762'
branch_labels = None
depends_on = None

_FIRMA = ("public.monitorstock_valoracion_vista1(integer, integer, integer, integer, integer, "
          "integer, integer, integer[], boolean)")

_COMENTARIO_CON = "-- Utilidad contra el precio CON IVA; % utilidad = utilidad / precio con IVA (margen)"
_COMENTARIO_SIN = ("-- Utilidad contra el precio SIN IVA (el IVA no es ingreso ni costo); "
                   "% utilidad = utilidad / precio sin IVA (margen)")

# (patron tolerante a espacios, texto con IVA, texto sin IVA)
_EXPRESIONES = [
    (r"THEN PR\.con_iva - P\.costo_unitario END",
     "THEN PR.con_iva - P.costo_unitario END",
     "THEN PR.sin_iva - P.costo_unitario END"),
    (r"THEN ROUND\(\(PR\.con_iva - P\.costo_unitario\) / PR\.con_iva \* 100, 2\) END",
     "THEN ROUND((PR.con_iva - P.costo_unitario) / PR.con_iva * 100, 2) END",
     "THEN ROUND((PR.sin_iva - P.costo_unitario) / PR.sin_iva * 100, 2) END"),
    (r"THEN EX\.cant \* \(PR\.con_iva - P\.costo_unitario\) END",
     "THEN EX.cant * (PR.con_iva - P.costo_unitario) END",
     "THEN EX.cant * (PR.sin_iva - P.costo_unitario) END"),
]


def _definicion_viva() -> str:
    return op.get_bind().execute(
        text(f"SELECT pg_get_functiondef('{_FIRMA}'::regprocedure)")
    ).scalar()


def _reemplazar(src: str, desde: int, hacia: int) -> str:
    """desde/hacia: 1 = version con IVA, 2 = version sin IVA (indice en _EXPRESIONES)."""
    textos = {1: _COMENTARIO_CON, 2: _COMENTARIO_SIN}
    if src.count(textos[desde]) != 1:
        raise RuntimeError("monitorstock_valoracion_vista1 en vivo no tiene el comentario esperado; revisar antes de migrar")
    src = src.replace(textos[desde], textos[hacia])

    for patron, con_iva, sin_iva in _EXPRESIONES:
        origen, destino = (con_iva, sin_iva) if desde == 1 else (sin_iva, con_iva)
        regex = re.compile(r"CASE WHEN PR\.(con_iva|sin_iva) IS NOT NULL AND P\.costo_unitario > 0\s+"
                           + re.escape(origen))
        coincidencias = regex.findall(src)
        if len(coincidencias) != 1:
            raise RuntimeError(f"expresion esperada no encontrada una sola vez: {origen}")
        src = regex.sub(
            lambda m: (f"CASE WHEN PR.{'sin_iva' if hacia == 2 else 'con_iva'} IS NOT NULL "
                       f"AND P.costo_unitario > 0\n             {destino}"),
            src, count=1)
    return src


def upgrade() -> None:
    op.execute(_reemplazar(_definicion_viva(), 1, 2))


def downgrade() -> None:
    op.execute(_reemplazar(_definicion_viva(), 2, 1))
