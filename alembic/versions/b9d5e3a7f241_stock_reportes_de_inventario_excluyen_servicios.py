"""stock: los reportes de inventario y de costos excluyen los servicios; Valoracion no cuenta inactivos como "sin precio"

Revision ID: b9d5e3a7f241
Revises: a8c4e1f7b352
Create Date: 2026-11-29 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (paso 4)

- Un servicio (m_tiposervicio.maneja_inventario = false) no tiene existencias ni costo, pero salia como
  "Sin Bodega" con cantidad y costo 0 en Inventario, Valoracion y Costos, y sumaba en sus totales. Se excluye
  con un INNER JOIN al tipo del articulo (misma bandera que lee stock_articulo_mueve_inventario; el JOIN evita
  llamar la funcion una vez por fila). Funciones: monitorstock_vista1, monitorstock_kpi,
  monitorstock_valoracion_vista1 (su KPI suma sobre ella), monitorcompra_costo y monitorcompras_kpi_costos.
  Stock Minimo, Vencimientos y kardex no cambian (un servicio no tiene minimo, lotes ni movimientos).
- monitorstock_valoracion_kpi: un articulo inactivo (activo_comercial = false) sigue en la lista y suma su
  valor a costo (la mercancia existe), pero ya no cuenta en "sin precio".

Las rutinas NO se reescriben con una copia del texto (se editan tambien en vivo): se reemplaza solo un
fragmento sobre la definicion vigente al aplicar y se aborta si no aparece exactamente una vez.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'b9d5e3a7f241'
down_revision = 'a8c4e1f7b352'
branch_labels = None
depends_on = None


_JOIN = "\n    inner join m_tiposervicio TPR on TPR.id = A.id_tiposervicio and TPR.maneja_inventario"

_KPI_SIN_PRECIO = "COUNT(*) FILTER (WHERE V.precio_sin_iva IS NULL)"
_KPI_SIN_PRECIO_ACTIVOS = "COUNT(*) FILTER (WHERE V.precio_sin_iva IS NULL AND ART.activo_comercial)"
_KPI_ORIGEN = "param_subcategoria_id, 0, 0, param_articulos, false) V"
_KPI_ORIGEN_CON_ARTICULO = "param_subcategoria_id, 0, 0, param_articulos, false) V\n    INNER JOIN public.m_articulos ART ON ART.id_articulo = V.id_articulo"

# (rutina, fragmento original, fragmento nuevo)
_CAMBIOS = [
    ("monitorstock_vista1", "from m_articulos A", "from m_articulos A" + _JOIN),
    ("monitorstock_kpi", "from m_articulos A", "from m_articulos A" + _JOIN),
    ("monitorstock_valoracion_vista1", "FROM m_articulos A", "FROM m_articulos A" + _JOIN),
    ("monitorcompra_costo", "from m_articulos A", "from m_articulos A" + _JOIN),
    ("monitorcompras_kpi_costos", "m_articulos A", "m_articulos A" + _JOIN),
    ("monitorstock_valoracion_kpi", _KPI_SIN_PRECIO, _KPI_SIN_PRECIO_ACTIVOS),
    ("monitorstock_valoracion_kpi", _KPI_ORIGEN, _KPI_ORIGEN_CON_ARTICULO),
]


def _reemplazar_en_rutina(nombre: str, antes: str, despues: str) -> None:
    """Cambia un unico fragmento de la definicion vigente de la rutina y la vuelve a crear."""
    comillas = lambda t: "'" + t.replace("'", "''") + "'"
    op.execute(f"""
        DO $migracion$
        DECLARE
            v_def text := pg_get_functiondef('public.{nombre}'::regproc);
            v_antes text := {comillas(antes)};
        BEGIN
            IF (length(v_def) - length(replace(v_def, v_antes, ''))) / length(v_antes) <> 1 THEN
                RAISE EXCEPTION 'La rutina {nombre} no contiene exactamente una vez el fragmento esperado: revisarla';
            END IF;
            EXECUTE replace(v_def, v_antes, {comillas(despues)});
        END
        $migracion$
    """)


def upgrade() -> None:
    for nombre, antes, despues in _CAMBIOS:
        _reemplazar_en_rutina(nombre, antes, despues)


def downgrade() -> None:
    for nombre, antes, despues in reversed(_CAMBIOS):
        _reemplazar_en_rutina(nombre, despues, antes)
